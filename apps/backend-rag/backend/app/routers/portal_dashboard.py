"""
Portal Dashboard Summary Router.

V2 matter-first dashboard: 3 hero sections returned in a single call.
- `open_actions`: practices that need client input (missing docs or waiting status)
- `upcoming_deadlines`: visa/kitas expiries and practice expiry_date within 30 days
- `unread_messages`: count from portal_messages (team_to_client, read_at IS NULL)

Each data source is wrapped in try/except so a single missing table or column
degrades to an empty list / zero instead of 500-ing the whole dashboard.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException

from backend.app.dependencies import get_database_pool
from backend.app.routers.portal import get_current_client
from backend.app.utils.logging_utils import get_logger
from backend.services.crm.client_attention import (
    EPO,
    ITK,
    STAY,
    VISIT,
    _usable,
    build_client_attention,
    classify_immigration,
)
from backend.services.crm.documents import CLIENT_DOCUMENT_DATE_MIN
from backend.services.portal._document_visibility import (
    document_visibility_clause,
    message_visible_clause,
    practice_visible_clause,
)
from backend.services.portal.recap_service import build_recap

logger = get_logger(__name__)

router = APIRouter(prefix="/api/portal/dashboard", tags=["portal-dashboard"])


def _pending_documents(raw: Any) -> list[str]:
    """`practices.missing_documents` (JSONB) as a list of document names.

    A pool without the jsonb codec hands back JSON text; JSON null, a non-array
    value or unparseable text carry no documents.
    """
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return []
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, str)]


async def _fetch_open_actions(conn: asyncpg.Connection, client_id: int) -> list[dict[str, Any]]:
    try:
        rows = await conn.fetch(
            """
            SELECT p.id, pt.name AS title, pt.code AS type,
                   p.missing_documents AS pending_from_client,
                   p.status, p.updated_at
            FROM practices p
            JOIN practice_types pt ON pt.id = p.practice_type_id
            WHERE p.client_id = $1
              AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
              AND p.status IN ('inquiry', 'in_progress', 'waiting_documents')
              AND ((jsonb_typeof(p.missing_documents::jsonb) = 'array'
                    AND jsonb_array_length(p.missing_documents::jsonb) > 0)
                   OR p.status = 'waiting_documents')
            ORDER BY p.updated_at DESC NULLS LAST
            LIMIT 10
            """,
            client_id,
        )
    except Exception as e:
        logger.warning("open_actions fetch failed: %s", e)
        return []
    return [
        {
            "id": r["id"],
            "title": r["title"],
            "type": r["type"],
            "pending_from_client": _pending_documents(r["pending_from_client"]),
            "status": r["status"],
        }
        for r in rows
    ]


def _says(document: dict[str, Any]) -> tuple[str, Any]:
    """What a document says: the kind of paper and the date on it."""
    read = classify_immigration(document["document_type"], document["visa_type"])
    return (read[0] if read else document["document_type"].lower(), document["expiry_date"])


def _with_a_permit(documents: list[dict[str, Any]], card_date: date | None) -> list[dict[str, Any]]:
    """The documents for the rule of kita, which starts from a permit it can read.

    With no such permit kita says nothing. The client is then told, in this order: a "visa" file
    that nobody has read, a stamp of the stay (ITK) alone, the visa date on the client card. The
    card speaks last: its date can be older than a renewal, or later than the end of the stay.
    """
    kinds = {_says(d)[0] for d in documents}
    if kinds & {STAY, VISIT, EPO}:
        return documents
    unread = [d for d in documents if d["document_type"].lower() == "visa" and not d["visa_type"]]
    if unread:
        return [{**d, "document_type": "visit visa"} if d in unread else d for d in documents]
    end = CLIENT_DOCUMENT_DATE_MIN if ITK in kinds else card_date
    return [*documents, {"document_type": "visit visa", "expiry_date": end}]


async def _fetch_client_deadlines(conn: asyncpg.Connection, client_id: int) -> list[dict[str, Any]]:
    """Permit and passport of the client within 30 days, by the rule of the kita client card.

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
    )["attention"]

    said = {_says(d) for d in documents if d["shown"]}
    hidden = {d["id"] for d in documents if _says(d) not in said}
    deadlines = []
    for item in items:
        if not 0 <= item["days"] <= 30 or item["document_id"] in hidden:
            continue
        if item["kind"] == "passport":
            kind, label = "passport", "Passport expiry"
        else:
            kind = "visa"
            label = "Visa expiry" if item["note"] == "itk_missing" else "End of stay"
        deadlines.append(
            {"id": f"{kind}-{client_id}", "label": label, "due_date": item["date"], "kind": kind}
        )
    return deadlines


async def _fetch_deadlines(conn: asyncpg.Connection, client_id: int) -> list[dict[str, Any]]:
    """Permit and passport of the client + practice expiry_date, all within 30 days."""
    deadlines: list[dict[str, Any]] = []

    try:
        deadlines += await _fetch_client_deadlines(conn, client_id)
    except Exception as e:
        # The type only: the text can echo a date of the client.
        logger.warning("client expiry fetch failed: %s", type(e).__name__)

    # Practice-level expiry (next 30 days)
    try:
        rows = await conn.fetch(
            """
            SELECT p.id, pt.name AS label, p.expiry_date, pt.category AS kind
            FROM practices p
            JOIN practice_types pt ON pt.id = p.practice_type_id
            WHERE p.client_id = $1
              AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
              AND p.expiry_date IS NOT NULL
              AND p.expiry_date > NOW()
              AND p.expiry_date < NOW() + INTERVAL '30 days'
            ORDER BY p.expiry_date ASC
            LIMIT 10
            """,
            client_id,
        )
        for r in rows:
            deadlines.append(
                {
                    "id": f"practice-{r['id']}",
                    "label": r["label"],
                    "due_date": r["expiry_date"].isoformat() if r["expiry_date"] else None,
                    "kind": r["kind"],
                }
            )
    except Exception as e:
        logger.warning("practice expiry fetch failed: %s", e)

    deadlines.sort(key=lambda d: d["due_date"] or "9999")
    return deadlines[:10]


async def _fetch_unread_count(conn: asyncpg.Connection, client_id: int) -> int:
    try:
        n = await conn.fetchval(
            f"""
            SELECT COUNT(*) FROM portal_messages
            WHERE client_id = $1
              AND direction = 'team_to_client'
              AND read_at IS NULL
              AND {message_visible_clause()}
            """,
            client_id,
        )
        return int(n or 0)
    except Exception as e:
        logger.warning("unread count fetch failed: %s", e)
        return 0


@router.get("/summary")
async def summary(
    client: dict = Depends(get_current_client),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Return 3-hero-card data + AI recap in a single round-trip."""
    client_id = client["client_id"]
    async with pool.acquire() as conn:
        # Verify client exists and is not archived. Every other client-scoped
        # portal endpoint resolves the client through PortalService, which
        # filters `... WHERE id = $1 AND deleted_at IS NULL` and 404s
        # (portal.py get_dashboard's "BUG C"); this router talks to the pool
        # directly and had no equivalent check, so an archived client's
        # visa/passport expiry still leaked into "upcoming deadlines" below.
        # Deliberately NOT wrapped in the graceful-degrade try/except used
        # for the three data sources — this is an identity check, not an
        # optional data source, and an unexpected DB error here should 500
        # like it does for the sibling endpoints, not degrade silently.
        client_row = await conn.fetchrow(
            "SELECT id FROM clients WHERE id = $1 AND deleted_at IS NULL",
            client_id,
        )
        if not client_row:
            raise HTTPException(status_code=404, detail="Client not found")

        open_actions = await _fetch_open_actions(conn, client_id)
        deadlines = await _fetch_deadlines(conn, client_id)
        unread = await _fetch_unread_count(conn, client_id)

    # The client recap is facts-locked and deterministic from the audited
    # fields above. Local-Ollama polish is intentionally not part of this
    # request path: an optional style pass must never delay the dashboard.
    # Never 500 the dashboard if the recap fails — degrade to no recap.
    recap: dict[str, Any] | None = None
    try:
        recap = await build_recap(
            open_actions=open_actions,
            upcoming_deadlines=deadlines,
            unread_messages=unread,
            client_name=client.get("name"),
            polish=False,
        )
    except Exception as e:  # defensive: recap is additive, never load-bearing
        logger.warning("recap build failed: %s", e)

    return {
        "open_actions": open_actions,
        "upcoming_deadlines": deadlines,
        "unread_messages": unread,
        "recap": recap,
    }
