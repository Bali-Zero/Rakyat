"""The dates of a client that the portal may tell: the end of the stay and the passport.

One rule for the home, the visa card and the Visa page: a document of the client says the date;
the client card speaks only when no document can. The expiry date of a matter
(`practices.expiry_date`) is never told: it is not read off a document.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import asyncpg

from backend.services.crm.client_attention import (
    EPO,
    ITK,
    STAY,
    VISIT,
    _usable,
    build_client_attention,
    classify_immigration,
)
from backend.services.crm.documents import CLIENT_DOCUMENT_DATE_MAX, CLIENT_DOCUMENT_DATE_MIN
from backend.services.crm.permit_label import FAMILY_MERP, permit_families
from backend.services.portal._document_visibility import (
    document_visibility_clause,
    practice_visible_clause,
)


def _says(document: dict[str, Any]) -> tuple[str, Any]:
    """What a document says: the kind of paper and the date on it."""
    read = classify_immigration(document["document_type"], document["visa_type"])
    return (read[0] if read else document["document_type"].lower(), document["expiry_date"])


def _is_reentry(document: dict[str, Any]) -> bool:
    """A re-entry permit says how long one may come back, not how long one may stay."""
    return FAMILY_MERP in permit_families(document["visa_type"] or "")


def _with_a_permit(documents: list[dict[str, Any]], card_date: date | None) -> list[dict[str, Any]]:
    """The documents for the rule of kita, which starts from a permit it can read.

    With no such permit kita says nothing. The client is then told, in this order: a "visa" file
    whose text kita cannot place, a stamp of the stay (ITK) alone, the visa date on the client card. The
    card speaks last: its date can be older than a renewal, or later than the end of the stay.
    """
    kinds = {_says(d)[0] for d in documents}
    if kinds & {STAY, VISIT, EPO}:
        return documents
    unread = [d for d in documents if _says(d)[0] == "visa" and not _is_reentry(d)]
    if unread:
        return [{**d, "document_type": "visit visa"} if d in unread else d for d in documents]
    end = CLIENT_DOCUMENT_DATE_MIN if ITK in kinds else card_date
    return [*documents, {"document_type": "visit visa", "expiry_date": end}]


async def fetch_client_dates(
    conn: asyncpg.Connection, client_id: int, *, today: date | None = None
) -> list[dict[str, Any]]:
    """Permit and passport of the client, as items of the rule of the kita client card.

    The latest live document wins and an ITK sets the end of a visit. A date is told when a
    document that the client may see says it.
    """
    card = await conn.fetchrow(
        "SELECT visa_expiry_date, passport_expiry FROM clients WHERE id = $1", client_id
    )
    rows = await conn.fetch(
        f"""
        SELECT d.id, d.document_type, d.status, d.expiry_date, d.issue_date, d.created_at,
               d.deleted_at, d.is_archived,
               d.ocr_extracted_data->'raw_response'->>'visa_type' AS visa_type,
               ({document_visibility_clause("d")} AND {practice_visible_clause("d")}) AS shown
        FROM documents d
        WHERE d.client_id = $1 AND d.family_member_id IS NULL AND d.expiry_date IS NOT NULL
        ORDER BY d.id
        """,
        client_id,
    )
    documents = [
        {**d, "ocr_extracted_data": {"raw_response": {"visa_type": d["visa_type"]}}}
        for d in rows
        if _usable(d)
    ]
    items = build_client_attention(
        client={"passport_expiry": card["passport_expiry"]},
        family_members=[],
        documents=_with_a_permit(documents, card["visa_expiry_date"]),
        company_links=[],
        lkpm_reports=[],
        today=today,
    )["attention"]
    said = {_says(d) for d in documents if d["shown"]}
    hidden = {d["id"] for d in documents if _says(d) not in said}
    return [item for item in items if item["document_id"] not in hidden]


async def fetch_stay_end(
    conn: asyncpg.Connection, client_id: int
) -> tuple[date, int | None] | None:
    """The day the stay of the client ends, however far, and the document that says it.

    No document: the client card says it. kita keeps silent on a permit that is far from its end:
    asked on the last day there is, the same rule gives the date of every permit.
    """
    for item in await fetch_client_dates(conn, client_id, today=CLIENT_DOCUMENT_DATE_MAX):
        if item["kind"] == "permit":
            return date.fromisoformat(item["date"]), item["document_id"]
    return None
