"""The dates of a client that the portal may tell: the end of the stay and the passport.

One rule for the home, the visa card and the Visa page: a document of the client says the date;
the client card speaks only when no document can. A permit on which another person was read says
nothing, and neither does the client card when it repeats its date. The expiry date of a matter
(`practices.expiry_date`) is never told: it is not read off a document.
"""

from __future__ import annotations

from datetime import date
from typing import Any, NamedTuple

import asyncpg

from backend.services.crm.client_attention import (
    ENTRY,
    EPO,
    ITK,
    STAY,
    VISIT,
    _usable,
    build_client_attention,
    classify_document,
    given_on,
    live_permit,
    read_immigration,
    to_enter_with,
)
from backend.services.crm.documents import CLIENT_DOCUMENT_DATE_MAX, CLIENT_DOCUMENT_DATE_MIN
from backend.services.crm.paper_holder import names_another
from backend.services.crm.permit_label import FAMILY_MERP, permit_families
from backend.services.portal._document_visibility import (
    document_visibility_clause,
    practice_visible_clause,
)

#: The papers of a stay or a re-entry. A "visa" is a file whose text kita cannot place.
_STAY_PAPERS = {STAY, VISIT, ITK, EPO, ENTRY, FAMILY_MERP, "visa"}


class Stay(NamedTuple):
    """What the portal knows of the stay of a client."""

    end: date | None  # the day it ends or ended, when the client may be told
    over: bool  # the papers say that it is over, told or not
    paper: dict[str, Any] | None  # the client's paper that says the day; None for the client card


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


def _with_a_permit(documents: list[dict[str, Any]], card_date: date | None) -> list[dict[str, Any]]:
    """The documents for the rule of kita, which starts from a permit it can read.

    With no such permit kita says nothing. The client is then told, in this order: a "visa" file
    whose text kita cannot place, a stamp of the stay (ITK) alone, the visa date on the client card. The
    card speaks last: its date can be older than a renewal, or later than the end of the stay. It
    says nothing when it repeats the last day to enter of an e-visa.
    """
    said = {_says(d) for d in documents}
    kinds = {kind for kind, _ in said}
    if kinds & {STAY, VISIT, EPO}:
        return documents
    if "visa" in kinds:
        return [
            {**d, "document_type": "visit visa"} if _says(d)[0] == "visa" else d for d in documents
        ]
    if (ENTRY, card_date) in said:
        card_date = None
    end = CLIENT_DOCUMENT_DATE_MIN if ITK in kinds else card_date
    return [*documents, {"document_type": "visit visa", "expiry_date": end}]


async def _read(
    conn: asyncpg.Connection, client_id: int, today: date | None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The live dated documents of the client, and what the rule of kita makes of them."""
    card = await conn.fetchrow(
        "SELECT full_name, client_type, visa_expiry_date, passport_expiry"
        " FROM clients WHERE id = $1",
        client_id,
    )
    rows = await conn.fetch(
        f"""
        SELECT d.id, d.document_type, d.file_name, d.status, d.expiry_date, d.issue_date,
               d.created_at, d.deleted_at, d.is_archived,
               d.ocr_extracted_data->'raw_response'->>'permit_kind' AS permit_kind,
               d.ocr_extracted_data->'raw_response'->>'visa_type' AS visa_type,
               d.ocr_extracted_data->'raw_response'->>'full_name' AS full_name,
               d.ocr_extracted_data->'raw_response'->>'holder_name' AS holder_name,
               d.ocr_extracted_data->'raw_response'->>'visa_number' AS ocr_visa_number,
               d.ocr_extracted_data->'raw_response'->>'sponsor' AS ocr_sponsor,
               ({document_visibility_clause("d")} AND {practice_visible_clause("d")}) AS shown
        FROM documents d
        WHERE d.client_id = $1 AND d.family_member_id IS NULL AND d.expiry_date IS NOT NULL
        ORDER BY d.id
        """,
        client_id,
    )
    documents = [
        {
            **d,
            "ocr_extracted_data": {
                "raw_response": {
                    key: d[key] for key in ("visa_type", "permit_kind", "full_name", "holder_name")
                }
            },
        }
        for d in rows
        if _usable(d)
    ]
    others = [d for d in documents if _says(d)[0] in _STAY_PAPERS and names_another(d, card)]
    documents = [d for d in documents if d not in others]
    card_date = card["visa_expiry_date"]
    if card_date in {d["expiry_date"] for d in others}:
        card_date = None
    items = build_client_attention(
        client={"passport_expiry": card["passport_expiry"]},
        family_members=[],
        documents=_with_a_permit(documents, card_date),
        company_links=[],
        lkpm_reports=[],
        today=today,
    )["attention"]
    return documents, items


async def fetch_client_dates(
    conn: asyncpg.Connection, client_id: int, *, today: date | None = None
) -> list[dict[str, Any]]:
    """Permit and passport of the client, as items of the rule of the kita client card.

    The latest live document wins and an ITK sets the end of a visit. A date is told when a
    document that the client may see says it.
    """
    documents, items = await _read(conn, client_id, today)
    said = {_says(d) for d in documents if d["shown"]}
    hidden = {d["id"] for d in documents if _says(d) not in said}
    return [item for item in items if item["document_id"] not in hidden]


async def fetch_stay(conn: asyncpg.Connection, client_id: int, today: date) -> Stay:
    """When the stay of the client ends, however far, and the paper that says it.

    kita keeps silent on a permit that is far from its end: asked on the last day there is, the
    same rule gives the date of every permit. It says nothing when an exit permit (EPO) speaks: the
    stay is closed, unless the exit can be the way back in with an e-visa.
    """
    documents, items = await _read(conn, client_id, CLIENT_DOCUMENT_DATE_MAX)
    item = next((i for i in items if i["kind"] == "permit"), None)
    if item is None:
        immigration = [i for i in map(read_immigration, documents) if i]
        live, entry = live_permit(immigration), to_enter_with(immigration)
        closed = live is not None and live.bucket == EPO
        return Stay(None, closed and not (entry and given_on(live) <= entry.expiry), None)
    end = date.fromisoformat(item["date"])
    if item["document_id"] is None:
        # The client card. One that was left behind says nothing about today.
        return Stay(end if end >= today else None, False, None)
    said = next(_says(d) for d in documents if d["id"] == item["document_id"])
    # A paper can be filed twice, once hidden: the client is told by one that they can see.
    shown = [d for d in documents if d["shown"] and _says(d) == said]
    paper = max(shown, key=lambda d: (d["id"] == item["document_id"], d["id"]), default=None)
    return Stay(end if paper else None, end < today, paper)
