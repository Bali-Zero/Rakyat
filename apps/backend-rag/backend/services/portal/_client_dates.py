"""The dates of a client that the portal may tell: the end of the stay and the passport.

One rule for the home, the visa card and the Visa page: `services/crm/stay_dates.py`. The expiry date of a matter
(`practices.expiry_date`) is never told: it is not read off a document.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, NamedTuple

import asyncpg

from backend.services.crm.client_attention import (
    ENTRY,
    EPO,
    VISIT_LABEL,
    _usable,
    build_client_attention,
    classify_document,
    today_wita,
)
from backend.services.crm.permit_label import FAMILY_MERP, permit_families
from backend.services.crm.stay_dates import (
    Case,
    StayDate,
    as_paper,
    decide_stay,
    exit_papers,
    fetch_completed_cases,
    of_another,
    says_a_stay,
    visas_to_enter,
    with_a_permit,
)
from backend.services.portal._document_visibility import (
    document_visibility_clause,
    practice_visible_clause,
)


class Stay(NamedTuple):
    """What the portal knows of the stay of a client."""

    end: date | None  # the day it ends or ended, when the client may be told
    over: bool  # the papers say that it is over, told or not
    paper: dict[str, Any] | None  # the client's paper that says the day; None for the client card
    renewed_by: int | None = None  # the completed case that renewed it, its permit not on file
    since: frozenset[int] = frozenset()  # that case and the ones completed no earlier


def _says(document: dict[str, Any]) -> tuple[str, Any]:
    """What a document says: the kind of paper and the date on it."""
    kind, text = (document["document_type"] or "").lower(), document["visa_type"]
    declared = document["permit_kind"]
    reading = {"raw_response": {"visa_type": text, "permit_kind": declared}}
    read = classify_document({**document, "ocr_extracted_data": reading})
    if read:
        kind = read[0]
    elif declared == "imk" or FAMILY_MERP in permit_families(f"{kind} {text or ''}"):
        # It says how long one may come back, not how long one may stay.
        kind = FAMILY_MERP
    return kind, document["expiry_date"]


def gives_no_stay(document: dict[str, Any]) -> bool:
    """An exit permit (EPO), a re-entry permit, an e-visa to enter with, or a rejected paper."""
    return not _usable(document) or _says(document)[0] in {EPO, ENTRY, FAMILY_MERP}


async def _read(
    conn: asyncpg.Connection, client_id: int, today: date
) -> tuple[list[dict[str, Any]], dict[str, Any], StayDate, list[Case]]:
    """The live dated documents of the client, the client card, when the stay ends, and our
    completed cases."""
    card = dict(
        await conn.fetchrow(
            "SELECT full_name, client_type, visa_expiry_date, passport_expiry"
            " FROM clients WHERE id = $1",
            client_id,
        )
    )
    rows = await conn.fetch(
        f"""
        SELECT d.id, d.document_type, d.file_name, d.status, d.expiry_date, d.issue_date,
               d.created_at, d.deleted_at, d.is_archived,
               d.ocr_extracted_data->'raw_response'->>'permit_kind' AS permit_kind,
               d.ocr_extracted_data->'raw_response'->>'visa_type' AS visa_type,
               jsonb_build_object('raw_response', jsonb_build_object(
                   'visa_type', d.ocr_extracted_data->'raw_response'->>'visa_type',
                   'permit_kind', d.ocr_extracted_data->'raw_response'->>'permit_kind',
                   'entry_deadline', d.ocr_extracted_data->'raw_response'->>'entry_deadline',
                   'full_name', d.ocr_extracted_data->'raw_response'->>'full_name',
                   'holder_name', d.ocr_extracted_data->'raw_response'->>'holder_name'
               )) AS ocr_extracted_data,
               d.ocr_extracted_data->'raw_response'->>'visa_number' AS ocr_visa_number,
               d.ocr_extracted_data->'raw_response'->>'sponsor' AS ocr_sponsor,
               ({document_visibility_clause("d")} AND {practice_visible_clause("d")}) AS shown
        FROM documents d
        WHERE d.client_id = $1 AND d.family_member_id IS NULL
          AND (d.expiry_date IS NOT NULL
               OR d.ocr_extracted_data->'raw_response'->>'permit_kind' = 'evisa')
        ORDER BY d.id
        """,
        client_id,
    )
    papers = list(map(as_paper, rows))
    documents = [d for d in papers if _usable(d) and d["expiry_date"]]
    cases = (await fetch_completed_cases(conn, [client_id], today=today)).get(client_id, [])
    stay = decide_stay(card, papers, cases, today=today, with_deleted=True)
    # A permit of somebody else gives no date here, and is no proof that the client knows one.
    own = [d for d in documents if not of_another(d, card)]
    return own, card, stay, cases


async def fetch_client_dates(
    conn: asyncpg.Connection, client_id: int, *, today: date | None = None
) -> list[dict[str, Any]]:
    """Permit and passport of the client, as items of the rule of the kita client card.

    The latest live document wins and an ITK sets the end of a visit. A date is told when a
    document that the client may see says it. A stay whose end nothing gives is a permit without
    a date: no date is not no deadline. So is one that ended in the last 30 days, noted as
    `date_passed`: we hold no exit record, so it is not told as late.
    """
    today = today or today_wita()
    documents, card, stay, cases = await _read(conn, client_id, today)
    papers = documents
    if stay.document_id is not None:
        exits = exit_papers(cases, [d for d in papers if says_a_stay(d)])
        papers = with_a_permit([*papers, *exits], today)
    elif stay.end:  # the card speaks: the papers that it overrules do not
        papers = [d for d in papers if not classify_document(d) and d["document_type"] != "visa"]
        papers.append({"document_type": "visit visa", "expiry_date": stay.end})
    end = stay.end.isoformat() if stay.end else None
    items = [
        item
        for item in build_client_attention(
            client={"passport_expiry": card["passport_expiry"]},
            family_members=[],
            documents=papers,
            company_links=[],
            lkpm_reports=[],
            today=today,
        )["attention"]
        if item["kind"] != "permit" or item["date"] == end
    ]
    said = {_says(d) for d in documents if d["shown"]}
    hidden = {d["id"] for d in documents if _says(d) not in said}
    told = [item for item in items if item["document_id"] not in hidden]
    # A company has no stay, whatever is filed under it.
    unknown = stay.state in ("entry", "renewed", "misfiled") or (
        stay.state == "unknown" and stay.case_id is not None
    )
    passed = (
        stay.state == "known"
        and stay.document_id is not None
        and timedelta(0) < today - stay.end <= timedelta(days=30)
        and _says(next(d for d in documents if d["id"] == stay.document_id)) in said
    )
    if (unknown or passed) and card["client_type"] != "company":
        note = "date_passed" if passed else None
        told.append({"kind": "permit", "date": None, "days": None, "note": note})
    return told


async def fetch_stay(conn: asyncpg.Connection, client_id: int, today: date) -> Stay:
    """When the stay of the client ends, however far, and the paper that says it.

    Nothing is told while the papers are behind: an exit, a renewal we completed whose permit is not
    on file yet, a last day to enter, a paper of somebody else.
    """
    documents, _, stay, cases = await _read(conn, client_id, today)
    if stay.state == "renewed":
        renewed_on = next(c.completed_on for c in cases if c.id == stay.case_id)
        since = frozenset(c.id for c in cases if c.completed_on >= renewed_on)
        return Stay(None, False, None, stay.case_id, since)
    if stay.end is None:
        # A visit visa that nobody can enter with any more proves no stay of today, when there is no
        # other visa that the person can still enter with: one that a permit followed was used.
        gone = stay.state == "entry" and stay.label == VISIT_LABEL and stay.old_date < today
        to_enter = any(v.expiry >= today for v in visas_to_enter(documents, today))
        return Stay(None, stay.state == "closed" or (gone and not to_enter), None)
    if stay.document_id is None:
        # The client card. One that was left behind says nothing about today.
        return Stay(stay.end if stay.end >= today else None, False, None)
    said = next(_says(d) for d in documents if d["id"] == stay.document_id)
    # A paper can be filed twice, once hidden: the client is told by one that they can see.
    shown = [d for d in documents if d["shown"] and _says(d) == said]
    paper = max(shown, key=lambda d: (d["id"] == stay.document_id, d["id"]), default=None)
    return Stay(stay.end if paper else None, stay.end < today, paper)
