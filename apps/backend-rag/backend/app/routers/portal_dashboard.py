"""
Portal Dashboard Summary Router.

V2 matter-first dashboard: 3 hero sections returned in a single call.
- `open_actions`: practices that need client input (missing docs or waiting status)
- `upcoming_deadlines`: end of stay and passport of the client within 30 days; an end of
  stay that nothing gives, or one that passed in the last 30 days, is listed with no `due_date`
- `unread_messages`: count from portal_messages (team_to_client, read_at IS NULL)

Each data source is wrapped in try/except so a single missing table or column
degrades to an empty list / zero instead of 500-ing the whole dashboard. Its name
goes in `not_read`: an empty list that could not be read is not "nothing there".
"""

from __future__ import annotations

import json
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException

from backend.app.dependencies import get_database_pool
from backend.app.routers.portal import get_current_client
from backend.app.utils.logging_utils import get_logger
from backend.services.crm.practice_state_machine import normalize_state
from backend.services.portal._client_dates import fetch_client_dates
from backend.services.portal._document_visibility import message_visible_clause
from backend.services.portal._handler_and_slots import (
    derive_baton,
    derive_next_step,
    fetch_client_case_officer,
    fetch_pending_required_slots,
    fetch_practice_handlers,
    savepoint_if_in_transaction,
)
from backend.services.portal.recap_service import build_recap

logger = get_logger(__name__)

router = APIRouter(prefix="/api/portal/dashboard", tags=["portal-dashboard"])

_STATUS_TO_PROGRESS = {
    "inquiry": 10,
    "quotation_sent": 20,
    "sending_invoice": 40,
    "payment_pending": 35,
    "waiting_payment": 35,
    "waiting_documents": 30,
    "in_progress": 60,
    "on_process": 60,
    "submitted_to_gov": 75,
    "under_review": 80,
    "approved": 100,
    "completed": 100,
}

_OPEN_FILINGS_SQL = """
    SELECT practice_id, filed_on, expected_by
    FROM practice_filings
    WHERE practice_id = ANY($1::int[])
      AND answer IS NULL
"""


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


async def _fetch_open_actions(
    conn: asyncpg.Connection, client_id: int, not_read: set[str]
) -> list[dict[str, Any]]:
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
        not_read.add("open_actions")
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


async def _fetch_open_filings(
    conn: asyncpg.Connection, practice_ids: list[int]
) -> dict[int, dict[str, Any]]:
    """Return active unanswered filing dates keyed by practice_id (best-effort)."""
    if not practice_ids:
        return {}
    try:
        async with savepoint_if_in_transaction(conn):
            rows = await conn.fetch(_OPEN_FILINGS_SQL, sorted(set(practice_ids)))
    except Exception as exc:
        logger.debug("Portal open filings fetch skipped: %s", type(exc).__name__)
        return {}
    out: dict[int, dict[str, Any]] = {}
    for r in rows or []:
        if "practice_id" not in r or "filed_on" not in r or r["filed_on"] is None:
            continue
        expected = r.get("expected_by")
        out[int(r["practice_id"])] = {
            "filed_on": r["filed_on"].isoformat()
            if hasattr(r["filed_on"], "isoformat")
            else str(r["filed_on"]),
            "expected_by": expected.isoformat()
            if hasattr(expected, "isoformat")
            else (str(expected) if expected else None),
        }
    return out


async def _fetch_open_practices(
    conn: asyncpg.Connection, client_id: int, not_read: set[str]
) -> list[dict[str, Any]]:
    """Return up to 10 prioritized active client-visible open practices, client-turn first.

    Additive companion to ``open_actions``: keeps ``open_actions`` strictly for
    items that truly need the client (preserving #989 truthfulness on the recap)
    while making every active practice visible with its handler, required
    documents, and concrete next step.
    """
    try:
        async with savepoint_if_in_transaction(conn):
            rows = await conn.fetch(
                """
                SELECT p.id, pt.name AS title, pt.code AS type, pt.category,
                       p.missing_documents, p.status, p.updated_at
                FROM practices p
                JOIN practice_types pt ON pt.id = p.practice_type_id
                WHERE p.client_id = $1
                  AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
                  AND (
                    p.status IS NULL
                    OR lower(btrim(p.status)) NOT IN ('completed', 'cancelled', 'canceled', 'rejected')
                  )
                ORDER BY
                  CASE
                    WHEN lower(btrim(COALESCE(p.status, ''))) IN (
                      'waiting_documents', 'sending_invoice', 'payment_pending',
                      'waiting_payment', 'quotation_sent', 'voa_blocked'
                    ) THEN 0
                    ELSE 1
                  END,
                  p.updated_at DESC NULLS LAST, p.id DESC
                LIMIT 100
                """,
                client_id,
            )
    except Exception as e:
        logger.warning("open_practices fetch failed: %s", e)
        not_read.add("open_practices")
        return []

    practice_ids = [int(r["id"]) for r in rows or [] if "id" in r and r["id"] is not None]
    slots_by_practice = await fetch_pending_required_slots(conn, practice_ids)
    handlers_by_practice = await fetch_practice_handlers(conn, client_id, practice_ids)
    filings_by_practice = await _fetch_open_filings(conn, practice_ids)

    items: list[dict[str, Any]] = []
    for r in rows or []:
        if "id" not in r or r["id"] is None:
            continue
        pid = int(r["id"])
        status = r.get("status")
        legacy_missing = _pending_documents(
            r.get("missing_documents")
            if "missing_documents" in r
            else r.get("pending_from_client")
        )
        slots = slots_by_practice.get(pid, [])
        pending_labels = [s["document_label"] for s in slots] or legacy_missing
        has_missing = bool(slots or legacy_missing)
        baton = derive_baton(status, has_missing)
        filing = (
            filings_by_practice.get(pid)
            if normalize_state(status or "") == "on_process"
            else None
        )
        step_code, step_en = derive_next_step(status, slots, legacy_missing, filing)
        updated_raw = r.get("updated_at")
        items.append(
            {
                "id": pid,
                "title": r["title"],
                "type": r.get("type"),
                "category": str(r.get("category") or "other").lower(),
                "status": status,
                "baton": baton,
                "progress": _STATUS_TO_PROGRESS.get(str(status or "").strip().lower(), 50),
                "pending_from_client": pending_labels,
                "missing_docs": slots,
                "handler": handlers_by_practice.get(pid),
                "next_step_code": step_code,
                "next_step": step_en,
                "filing": filing,
                "updated_at": updated_raw.isoformat()
                if hasattr(updated_raw, "isoformat")
                else None,
            }
        )

    items.sort(key=lambda item: 0 if item["baton"] == "your_turn" else 1)
    return items[:10]


async def _fetch_client_deadlines(conn: asyncpg.Connection, client_id: int) -> list[dict[str, Any]]:
    """Permit and passport of the client within 30 days, by the rule of `_client_dates`."""
    deadlines = []
    for item in await fetch_client_dates(conn, client_id):
        if item["days"] is not None and not 0 <= item["days"] <= 30:
            continue
        if item["days"] is None:
            kind, label = "visa", "End of stay: date not confirmed"
            if item.get("note") == "date_passed":
                label = "End of stay: the date on our records has passed"
        elif item["kind"] == "passport":
            kind, label = "passport", "Passport expiry"
        else:
            kind = "visa"
            label = "Visa expiry" if item["note"] == "itk_missing" else "End of stay"
        deadlines.append(
            {"id": f"{kind}-{client_id}", "label": label, "due_date": item["date"], "kind": kind}
        )
    return deadlines


async def _fetch_deadlines(
    conn: asyncpg.Connection, client_id: int, not_read: set[str]
) -> list[dict[str, Any]]:
    """Permit and passport of the client within 30 days, the first to come on top and an end
    of stay without a date last.

    The date of a matter is not a deadline: `practices.expiry_date` is not read off a document.
    """
    deadlines: list[dict[str, Any]] = []
    try:
        deadlines = await _fetch_client_deadlines(conn, client_id)
    except Exception as e:
        # The type only: the text can echo a date of the client.
        logger.warning("client expiry fetch failed: %s", type(e).__name__)
        not_read.add("upcoming_deadlines")
    return sorted(deadlines, key=lambda d: (d["due_date"] is None, d["due_date"] or ""))


async def _fetch_unread_count(conn: asyncpg.Connection, client_id: int, not_read: set[str]) -> int:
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
        not_read.add("unread_messages")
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

        not_read: set[str] = set()
        open_actions = await _fetch_open_actions(conn, client_id, not_read)
        open_practices = await _fetch_open_practices(conn, client_id, not_read)
        case_officer = await fetch_client_case_officer(conn, client_id)
        deadlines = await _fetch_deadlines(conn, client_id, not_read)
        unread = await _fetch_unread_count(conn, client_id, not_read)

    # The client recap is facts-locked and deterministic from the audited
    # fields above. Local-Ollama polish is intentionally not part of this
    # request path: an optional style pass must never delay the dashboard.
    # Never 500 the dashboard if the recap fails — degrade to no recap.
    # None either when something was not read: it would leave that out without a word.
    recap: dict[str, Any] | None = None
    try:
        if not not_read:
            recap = await build_recap(
                open_actions=open_actions,
                # the recap names the next deadline: one without a day is not next
                upcoming_deadlines=[d for d in deadlines if d["due_date"]],
                unread_messages=unread,
                client_name=client.get("name"),
                polish=False,
            )
    except Exception as e:  # defensive: recap is additive, never load-bearing
        logger.warning("recap build failed: %s", e)

    return {
        "open_actions": open_actions,
        "open_practices": open_practices,
        "case_officer": case_officer,
        "upcoming_deadlines": deadlines,
        "unread_messages": unread,
        "not_read": sorted(not_read),
        "recap": recap,
    }
