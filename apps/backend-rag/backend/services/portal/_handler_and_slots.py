"""Shared read-only helpers for client-facing practice handlers, missing required
document slots, and deterministic next steps.

Privacy invariant: staff email addresses NEVER leave this module. Only display
name, role label, and safe team-card avatar paths are projected.
"""

from __future__ import annotations

import inspect
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import asyncpg

from backend.app.utils.logging_utils import get_logger
from backend.services.crm.document_reuse import reuse_proposals_for_practice
from backend.services.crm.waits_for import waits_for_practice

logger = get_logger(__name__)

# Statuses where the client must act (upload docs, review quote, settle invoice).
CLIENT_TURN_STATUSES = frozenset(
    {
        "waiting_documents",
        "sending_invoice",
        "payment_pending",
        "waiting_payment",
        "quotation_sent",
        "voa_blocked",
    }
)

_SAFE_AVATAR_PREFIXES = ("/static/team/", "https://")

_PRACTICE_HANDLERS_SQL = """
    SELECT p.id AS practice_id, tm.full_name, tm.name, tm.role, tm.avatar
    FROM practices p
    JOIN clients c ON c.id = p.client_id
    LEFT JOIN LATERAL (
        SELECT t.full_name, t.name, t.role, t.avatar
        FROM team_members t
        WHERE lower(t.email) = lower(
            COALESCE(NULLIF(btrim(p.assigned_to), ''), NULLIF(btrim(c.assigned_to), ''))
        )
          AND t.role IS DISTINCT FROM 'client'
        ORDER BY t.id
        LIMIT 1
    ) tm ON TRUE
    WHERE p.client_id = $1
      AND p.id = ANY($2::int[])
"""

_CLIENT_CASE_OFFICER_SQL = """
    SELECT tm.full_name, tm.name, tm.role, tm.avatar
    FROM clients c
    LEFT JOIN LATERAL (
        SELECT t.full_name, t.name, t.role, t.avatar
        FROM team_members t
        WHERE lower(t.email) = lower(NULLIF(btrim(c.assigned_to), ''))
          AND t.role IS DISTINCT FROM 'client'
        ORDER BY t.id
        LIMIT 1
    ) tm ON TRUE
    WHERE c.id = $1
      AND c.deleted_at IS NULL
"""

_PENDING_REQUIRED_SLOTS_SQL = """
    SELECT id, practice_id, document_type, document_label, status, is_required
    FROM practice_required_documents
    WHERE practice_id = ANY($1::int[])
      AND status IN ('pending', 'rejected')
    ORDER BY is_required DESC, id ASC
"""

_PRACTICES_IN_A_CASE_SQL = """
    SELECT
        (SELECT array_agg(practice_id ORDER BY practice_id)
         FROM practice_case_members
         WHERE practice_id = ANY($1::int[])) AS in_case,
        (SELECT array_agg(extension_practice_id ORDER BY extension_practice_id)
         FROM practice_stay_dates
         WHERE extension_practice_id = ANY($1::int[])) AS carried
"""


def format_handler(
    full_name: str | None,
    name: str | None,
    role: str | None,
    avatar: str | None,
) -> dict[str, Any] | None:
    """Project a team member into a client-safe contact card without email."""
    display = (full_name or "").strip() or (name or "").strip()
    if not display or "@" in display or "%40" in display.lower():
        return None
    raw_role = (role or "").strip()
    safe_role = (
        raw_role
        if raw_role
        and raw_role.lower() != "client"
        and "@" not in raw_role
        and "%40" not in raw_role.lower()
        else None
    )
    raw_avatar = (avatar or "").strip()
    safe_avatar = (
        raw_avatar
        if raw_avatar
        and raw_avatar.startswith(_SAFE_AVATAR_PREFIXES)
        and "@" not in raw_avatar
        and "%40" not in raw_avatar.lower()
        else None
    )
    return {
        "name": display,
        "role": safe_role,
        "avatar_url": safe_avatar,
    }


def derive_baton(status: str | None, has_missing_docs: bool) -> str:
    """Return ``your_turn`` when the client has an action, else ``our_turn``."""
    st = (status or "").strip().lower()
    if has_missing_docs or st in CLIENT_TURN_STATUSES:
        return "your_turn"
    return "our_turn"


def derive_next_step(
    status: str | None,
    missing_docs: list[dict[str, Any]],
    pending_from_client: list[str],
    filing: dict[str, Any] | None,
) -> tuple[str, str]:
    """Return ``(next_step_code, next_step_en)`` for one open practice."""
    st = (status or "").strip().lower()
    if missing_docs or pending_from_client or st == "waiting_documents":
        return ("upload_documents", "Upload the requested documents")
    if st == "voa_blocked":
        return ("action_needed", "Check the latest request or contact the visa team")
    if st in ("sending_invoice", "payment_pending", "waiting_payment"):
        return ("review_invoice", "Review and settle your invoice")
    if st == "quotation_sent":
        return ("review_quote", "Review your quotation")
    if filing:
        return ("waiting_authority", "Submitted to the authority — waiting for the answer")
    if st in ("on_process", "in_progress", "submitted_to_gov", "under_review"):
        return ("team_working", "Your Bali Zero team is working on this")
    if st == "approved":
        return ("approved", "Approved — preparing final handover")
    return ("reviewing_request", "Your team is reviewing your request")


@asynccontextmanager
async def savepoint_if_in_transaction(conn: asyncpg.Connection) -> AsyncIterator[None]:
    """Isolate best-effort reads inside an open transaction using a SAVEPOINT.

    When a caller holds an open transaction (for example a Postgres integration
    test using ``db_tx`` with a minimal temp schema), a caught
    ``UndefinedTableError`` would otherwise abort the entire transaction for
    every subsequent query on ``conn``.
    """
    in_tx = getattr(conn, "is_in_transaction", None)
    if callable(in_tx) and not inspect.iscoroutinefunction(in_tx) and in_tx() is True:
        async with conn.transaction():
            yield
    else:
        yield


async def _excluded_slot_ids(conn: asyncpg.Connection, practice_ids: list[int]) -> set[int]:
    """Slot ids already satisfied on file or waiting on another practice in the case."""
    if not practice_ids:
        return set()
    try:
        async with savepoint_if_in_transaction(conn):
            row = await conn.fetchrow(_PRACTICES_IN_A_CASE_SQL, sorted(set(practice_ids)))
    except Exception as exc:
        logger.debug("Portal case membership check skipped: %s", type(exc).__name__)
        return set()
    if not row or ("in_case" not in row and "carried" not in row):
        return set()

    in_case = list(row["in_case"] or [])
    carried = list(row["carried"] or [])
    excluded: set[int] = set()

    for pid in sorted({*in_case, *carried}):
        try:
            async with savepoint_if_in_transaction(conn):
                found = await reuse_proposals_for_practice(
                    conn, pid, None, include_intake=False, client_view=True
                )
        except Exception as exc:
            logger.debug("Portal reuse proposals skipped: %s", type(exc).__name__)
            continue
        for proposal in found["proposals"] if found else []:
            slot_id = proposal.get("slot_id")
            if isinstance(slot_id, int):
                excluded.add(slot_id)

    for pid in in_case:
        try:
            async with savepoint_if_in_transaction(conn):
                found = await waits_for_practice(conn, pid, None, client_view=True)
        except Exception as exc:
            logger.debug("Portal waits-for check skipped: %s", type(exc).__name__)
            continue
        for slot in found["slots"] if found else []:
            slot_id = slot.get("slot_id")
            if isinstance(slot_id, int):
                excluded.add(slot_id)

    return excluded


async def fetch_pending_required_slots(
    conn: asyncpg.Connection, practice_ids: list[int]
) -> dict[int, list[dict[str, Any]]]:
    """Return pending/rejected required-document slots truly owed by the client.

    Best-effort: missing tables in minimal schemas or unrelated mock rows degrade
    to an empty dict without breaking callers.
    """
    unique_ids = sorted({int(pid) for pid in practice_ids if pid is not None})
    if not unique_ids:
        return {}
    try:
        async with savepoint_if_in_transaction(conn):
            rows = await conn.fetch(_PENDING_REQUIRED_SLOTS_SQL, unique_ids)
    except Exception as exc:
        logger.warning("Portal pending required slots fetch skipped: %s", type(exc).__name__)
        return {}

    slot_rows = [
        r
        for r in (rows or [])
        if "practice_id" in r and "id" in r and "document_type" in r
    ]
    if not slot_rows:
        return {}

    excluded = await _excluded_slot_ids(
        conn, [int(r["practice_id"]) for r in slot_rows]
    )

    by_practice: dict[int, list[dict[str, Any]]] = {}
    for r in slot_rows:
        slot_id = int(r["id"])
        if slot_id in excluded:
            continue
        pid = int(r["practice_id"])
        doc_type = str(r["document_type"])
        doc_label = str(r.get("document_label") or doc_type).strip() or doc_type
        by_practice.setdefault(pid, []).append(
            {
                "slot_id": slot_id,
                "document_type": doc_type,
                "document_label": doc_label,
                "status": str(r.get("status") or "pending"),
                "is_required": bool(r.get("is_required", True)),
            }
        )
    return by_practice


async def fetch_practice_handlers(
    conn: asyncpg.Connection, client_id: int, practice_ids: list[int]
) -> dict[int, dict[str, Any] | None]:
    """Map ``practice_id`` -> client-safe handler contact card (never email)."""
    unique_ids = sorted({int(pid) for pid in practice_ids if pid is not None})
    if not unique_ids:
        return {}
    try:
        async with savepoint_if_in_transaction(conn):
            rows = await conn.fetch(_PRACTICE_HANDLERS_SQL, client_id, unique_ids)
    except Exception as exc:
        logger.warning("Portal practice handlers fetch skipped: %s", type(exc).__name__)
        return {}

    handlers: dict[int, dict[str, Any] | None] = {}
    for r in rows or []:
        if "practice_id" not in r or "full_name" not in r:
            continue
        handlers[int(r["practice_id"])] = format_handler(
            r.get("full_name"),
            r.get("name"),
            r.get("role"),
            r.get("avatar"),
        )
    return handlers


async def fetch_client_case_officer(
    conn: asyncpg.Connection, client_id: int
) -> dict[str, Any] | None:
    """Return the client's assigned case officer contact card (never email)."""
    try:
        async with savepoint_if_in_transaction(conn):
            row = await conn.fetchrow(_CLIENT_CASE_OFFICER_SQL, client_id)
    except Exception as exc:
        logger.warning("Portal case officer fetch skipped: %s", type(exc).__name__)
        return None
    if not row or ("full_name" not in row and "name" not in row):
        return None
    return format_handler(
        row.get("full_name"),
        row.get("name"),
        row.get("role"),
        row.get("avatar"),
    )
