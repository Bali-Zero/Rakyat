"""The dates of a client that the portal may tell: the end of the stay and the passport.

One rule for the home, the visa card and the Visa page: a document of the client says the date;
the client card speaks only when no document can. The expiry date of a matter
(`practices.expiry_date`) is never told: it is not read off a document.
"""

from __future__ import annotations

from datetime import date
from typing import Any, NamedTuple

import asyncpg

from backend.services.crm.client_attention import (
    EPO,
    ITK,
    STAY,
    VISIT,
    _permit_role,
    _usable,
    build_client_attention,
)
from backend.services.crm.documents import CLIENT_DOCUMENT_DATE_MAX, CLIENT_DOCUMENT_DATE_MIN
from backend.services.crm.permit_label import FAMILY_MERP, resolve_permit_evidence
from backend.services.portal._document_visibility import (
    document_visibility_clause,
    practice_visible_clause,
)

_EXCLUDED = "excluded"


class Stay(NamedTuple):
    """What the portal knows of the stay of a client."""

    end: date | None  # the day it ends or ended, when the client may be told
    over: bool  # the papers say that it is over, told or not
    paper: dict[str, Any] | None  # the client's paper that says the day; None for the client card


def _reading(document: dict[str, Any]) -> dict[str, Any]:
    """Give the date, visibility and details checks the same claims as the CRM profile."""
    return {
        "raw_response": {
            "visa_type": document["visa_type"],
            "visa_index": document.get("ocr_visa_index"),
            "permit_kind": document.get("ocr_permit_kind"),
            "visa_number": document.get("ocr_visa_number"),
            "sponsor": document.get("ocr_sponsor"),
        }
    }


def _says(document: dict[str, Any]) -> tuple[str, Any]:
    """What a document says: the kind of paper and the date on it."""
    kind = (document["document_type"] or "").lower()
    evidence = resolve_permit_evidence(kind, _reading(document))
    if read := _permit_role(evidence):
        kind = read[0]
    elif evidence.reentry_only:
        # A known return must never enter the fallback for an unread visa.
        kind = FAMILY_MERP
    elif kind == "visa" and (evidence.service or (evidence.attachment and not evidence.unplaced)):
        kind = _EXCLUDED
    return kind, document["expiry_date"]


def permit_details(document: dict[str, Any]) -> tuple[str | None, str | None]:
    """Keep number and sponsor together with the admitted reading on this paper."""
    evidence = resolve_permit_evidence(document["document_type"], _reading(document))
    if evidence.reentry_only:
        return None, None
    if evidence.label:
        return evidence.label["permit_number"], evidence.label["permit_sponsor"]
    # A visit without a product label and an unread visa can both carry
    # details. A rejected reading on an identified visit cannot.
    if (
        evidence.unplaced
        or evidence.unlabelled_details
        or (not document["visa_type"] and (document["document_type"] or "").lower() == "visa")
    ):
        return document["ocr_visa_number"], document["ocr_sponsor"]
    return None, None


def gives_no_stay(document: dict[str, Any]) -> bool:
    """An exit permit (EPO), a re-entry permit, or a paper that was rejected."""
    return not _usable(document) or _says(document)[0] in {EPO, FAMILY_MERP, _EXCLUDED}


def _with_a_permit(documents: list[dict[str, Any]], card_date: date | None) -> list[dict[str, Any]]:
    """The documents for the rule of kita, which starts from a permit it can read.

    With no such permit kita says nothing. The client is then told, in this order: a "visa" file
    whose text kita cannot place, a stamp of the stay (ITK) alone, the visa date on the client card. The
    card speaks last: its date can be older than a renewal, or later than the end of the stay.
    """
    kinds = {_says(d)[0] for d in documents}
    if kinds & {STAY, VISIT, EPO}:
        return documents
    if "visa" in kinds:
        return [
            {**d, "document_type": "visit visa"} if _says(d)[0] == "visa" else d for d in documents
        ]
    end = CLIENT_DOCUMENT_DATE_MIN if ITK in kinds else card_date
    return [*documents, {"document_type": "visit visa", "expiry_date": end}]


async def _read(
    conn: asyncpg.Connection, client_id: int, today: date | None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The live dated documents of the client, and what the rule of kita makes of them."""
    card = await conn.fetchrow(
        "SELECT visa_expiry_date, passport_expiry FROM clients WHERE id = $1", client_id
    )
    rows = await conn.fetch(
        f"""
        SELECT d.id, d.document_type, d.status, d.expiry_date, d.issue_date, d.created_at,
               d.deleted_at, d.is_archived,
               d.ocr_extracted_data->'raw_response'->>'visa_type' AS visa_type,
               d.ocr_extracted_data->'raw_response'->>'visa_index' AS ocr_visa_index,
               d.ocr_extracted_data->'raw_response'->>'permit_kind' AS ocr_permit_kind,
               d.ocr_extracted_data->'raw_response'->>'visa_number' AS ocr_visa_number,
               d.ocr_extracted_data->'raw_response'->>'sponsor' AS ocr_sponsor,
               ({document_visibility_clause("d")} AND {practice_visible_clause("d")}) AS shown
        FROM documents d
        WHERE d.client_id = $1 AND d.family_member_id IS NULL AND d.expiry_date IS NOT NULL
        ORDER BY d.id
        """,
        client_id,
    )
    documents = [{**d, "ocr_extracted_data": _reading(d)} for d in rows if _usable(d)]
    items = build_client_attention(
        client={"passport_expiry": card["passport_expiry"]},
        family_members=[],
        documents=_with_a_permit(documents, card["visa_expiry_date"]),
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
    same rule gives the date of every permit. It says nothing when an exit permit (EPO) is the
    latest paper: the stay is closed.
    """
    documents, items = await _read(conn, client_id, CLIENT_DOCUMENT_DATE_MAX)
    item = next((i for i in items if i["kind"] == "permit"), None)
    if item is None:
        return Stay(None, any(_says(d)[0] == EPO for d in documents), None)
    end = date.fromisoformat(item["date"])
    if item["document_id"] is None:
        # The client card. One that was left behind says nothing about today.
        return Stay(end if end >= today else None, False, None)
    said = next(_says(d) for d in documents if d["id"] == item["document_id"])
    # A paper can be filed twice, once hidden: the client is told by one that they can see.
    shown = [d for d in documents if d["shown"] and _says(d) == said]
    paper = max(shown, key=lambda d: (d["id"] == item["document_id"], d["id"]), default=None)
    return Stay(end if paper else None, end < today, paper)
