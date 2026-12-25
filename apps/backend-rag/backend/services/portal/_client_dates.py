"""The dates of a client that the portal may tell: the end of the stay and the passport.

One rule for the home, the visa card and the Visa page: a document of the client says the date;
the client card speaks only when no document can. The expiry date of a matter
(`practices.expiry_date`) is never told: it is not read off a document.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, NamedTuple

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


class Stay(NamedTuple):
    """What the portal knows of the stay of a client."""

    end: date | None  # the day it ends, when the client may be told
    ended: date | None  # the day it ended, if it is over; not to be told
    paper_id: int | None  # the paper that says the day, when the client may see it
    visa_id: int | None  # the permit under a stamp (ITK) that says the day, on the same terms


def _says(document: dict[str, Any]) -> tuple[str, Any]:
    """What a document says: the kind of paper and the date on it."""
    kind = document["document_type"] or ""
    read = classify_immigration(kind, document["visa_type"])
    return (read[0] if read else kind.lower(), document["expiry_date"])


def _gives_a_stay(document: dict[str, Any]) -> bool:
    """The papers that `_with_a_permit` hands to the rule of kita as permits."""
    return _says(document)[0] in {STAY, VISIT, "visa"} and not _is_reentry(document)


def _latest(document: dict[str, Any]) -> tuple[date, date, datetime]:
    """The order in which kita looks for the latest permit."""
    return (document["expiry_date"], document["issue_date"] or date.min, document["created_at"])


def _is_reentry(document: dict[str, Any]) -> bool:
    """A re-entry permit says how long one may come back, not how long one may stay."""
    return FAMILY_MERP in permit_families(document["visa_type"] or "")


def names_a_permit(document: dict[str, Any]) -> bool:
    """An exit permit (EPO) or a re-entry permit gives no stay."""
    return _says(document)[0] != EPO and not _is_reentry(document)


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
    """When the stay of the client ends, however far, and which paper gives it.

    kita keeps silent on a permit that is far from its end: asked on the last day there is, the
    same rule gives the date of every permit. It says nothing when an exit permit (EPO) is the
    latest paper: the stay is closed.
    """
    documents, items = await _read(conn, client_id, CLIENT_DOCUMENT_DATE_MAX)
    item = next((i for i in items if i["kind"] == "permit"), None)
    if item is None:
        closed = [d["expiry_date"] for d in documents if _says(d)[0] == EPO]
        return Stay(None, max(closed, default=None), None, None)
    end = date.fromisoformat(item["date"])
    if item["document_id"] is None:
        # The client card. One that was left behind says nothing about today.
        return Stay(end if end >= today else None, None, None, None)

    def visible(document: dict[str, Any]) -> int | None:
        """The paper, or another that says the same: it can be filed twice, once hidden."""
        same = [d["id"] for d in documents if d["shown"] and _says(d) == _says(document)]
        return document["id"] if document["id"] in same else max(same, default=None)

    paper = next(d for d in documents if d["id"] == item["document_id"])
    under = [d for d in documents if _gives_a_stay(d)] if _says(paper)[0] == ITK else []
    shown = visible(paper)
    return Stay(
        end if shown else None,
        end if end < today else None,
        shown,
        visible(max(under, key=_latest)) if shown and under else None,
    )
