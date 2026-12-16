"""Read-only wa-mirror message timeline API.

This router exposes CRM-safe projections of rows captured by apps/wa-mirror.
It intentionally never returns raw Baileys payloads, quoted-message context,
group internals, local media paths, or signed WhatsApp media URLs.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from backend.app.dependencies import get_database_pool
from backend.app.deps.process_access import process_session, require_visible_process
from backend.app.utils.client_pools import (
    caller_pool_peers,
    can_write_client,
    ensure_client_pools_validated,
)
from backend.app.utils.crm_utils import is_crm_admin
from backend.app.utils.service_accounts import is_human_team_member

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/wa", tags=["wa-mirror"])

DEFAULT_LIMIT = 50
MAX_LIMIT = 100
MAX_BODY_CHARS = 4000

#: The one refusal text for every Q47 refusal (rows 5, 8, 9, 13, 14, 16): it
#: names no client, no caller and no phone, so it cannot fingerprint a row.
ACCESS_REFUSED = "You do not have access to these WhatsApp messages."


class WaMirrorMessageResponse(BaseModel):
    """CRM-safe allowlist for one wa-mirror message."""

    model_config = ConfigDict(extra="forbid")

    id: int
    client_id: int | None
    practice_id: int | None
    direction: str
    team_member_phone: str | None
    counterpart_phone: str | None
    body: str
    body_truncated: bool
    message_date: datetime
    media_type: str
    media_mime: str | None
    has_media: bool
    has_ocr: bool
    source: str = Field(default="wa_mirror")
    # Phase 1 attention queue (migration 188) — optional, NULL = not yet classified
    attention_priority: str | None = Field(default=None, description="HIGH | MEDIUM | LOW | None")
    attention_reason: list[str] | None = None
    attention_resolved: bool = False


class WaMirrorMessagesResponse(BaseModel):
    """Paginated wa-mirror timeline response."""

    model_config = ConfigDict(extra="forbid")

    items: list[WaMirrorMessageResponse]
    limit: int
    offset: int


def _add_param(params: list[Any], value: Any) -> str:
    """Append a query parameter and return its asyncpg placeholder."""
    params.append(value)
    return f"${len(params)}"


def _build_messages_query(
    *,
    client_id: int | None,
    practice_id: int | None,
    prospect_only: bool,
    limit: int,
    offset: int,
    practice_client_id: int | None = None,
    author_peers: list[str] | None = None,
    paged: bool = True,
) -> tuple[str, list[Any]]:
    """Build a parameterized wa-mirror message query.

    ``practice_client_id`` (non-admin practice timelines) narrows the list to rows
    whose client is NULL or the practice's own client, so a row of the same practice
    that carries another client never appears. ``author_peers`` (the Q47 author door)
    narrows it to rows whose ``team_member_email`` is the caller or one of the
    caller's pool peers; the column is compared in the WHERE clause only and never
    joins the response model. With ``paged=False`` the LIMIT/OFFSET placeholders are
    omitted so the same filters can decide the author door through ``SELECT EXISTS``
    without a page: an author past the last row gets an empty 200, an outsider 403.
    """
    params: list[Any] = []
    where = [
        "source = 'wa_mirror'",
        "team_member_phone IS NOT NULL",
        "counterpart_phone IS NOT NULL",
    ]

    if prospect_only:
        where.append("client_id IS NULL")
        where.append("practice_id IS NULL")

    if client_id is not None:
        where.append(f"client_id = {_add_param(params, client_id)}")

    if practice_id is not None:
        where.append(f"practice_id = {_add_param(params, practice_id)}")

    if practice_client_id is not None and client_id is None:
        where.append(f"(client_id IS NULL OR client_id = {_add_param(params, practice_client_id)})")

    if author_peers is not None:
        where.append(f"lower(team_member_email) = ANY({_add_param(params, author_peers)}::text[])")

    page_clause = ""
    if paged:
        limit_placeholder = _add_param(params, limit)
        offset_placeholder = _add_param(params, offset)
        page_clause = f"LIMIT {limit_placeholder} OFFSET {offset_placeholder}"

    return (
        f"""
        SELECT id, client_id, practice_id, direction, team_member_phone,
               counterpart_phone,
               COALESCE(NULLIF(body, ''), message_text, '') AS body,
               message_date,
               COALESCE(NULLIF(media_type, ''), 'text') AS media_type,
               media_mime,
               (ocr_result IS NOT NULL) AS has_ocr,
               source,
               attention_priority,
               attention_reason,
               (attention_resolved_at IS NOT NULL) AS attention_resolved
          FROM whatsapp_message_context
         WHERE {" AND ".join(where)}
         ORDER BY message_date DESC, id DESC
         {page_clause}
        """,
        params,
    )


def _row_get(row: Mapping[str, Any], key: str, default: Any = None) -> Any:
    """Read a value from dict-like asyncpg rows without exposing extras."""
    if hasattr(row, "get"):
        return row.get(key, default)
    try:
        return row[key]
    except (KeyError, TypeError, IndexError):
        return default


def _message_response_from_row(row: Mapping[str, Any]) -> WaMirrorMessageResponse:
    """Create a response-model allowlist from a database row."""
    body = str(_row_get(row, "body", "") or "")
    body_truncated = len(body) > MAX_BODY_CHARS
    if body_truncated:
        body = body[:MAX_BODY_CHARS]

    media_type = str(_row_get(row, "media_type", "text") or "text")
    has_ocr = _row_get(row, "has_ocr")
    if has_ocr is None:
        has_ocr = _row_get(row, "ocr_result") is not None

    attention_priority = _row_get(row, "attention_priority")
    if attention_priority not in (None, "HIGH", "MEDIUM", "LOW"):
        attention_priority = None
    raw_reasons = _row_get(row, "attention_reason")
    if raw_reasons is None:
        attention_reason: list[str] | None = None
    elif isinstance(raw_reasons, list):
        attention_reason = [str(r) for r in raw_reasons if r]
    else:
        attention_reason = None
    attention_resolved = bool(_row_get(row, "attention_resolved", False))

    return WaMirrorMessageResponse(
        id=int(_row_get(row, "id")),
        client_id=_row_get(row, "client_id"),
        practice_id=_row_get(row, "practice_id"),
        direction=str(_row_get(row, "direction", "inbound") or "inbound"),
        team_member_phone=_row_get(row, "team_member_phone"),
        counterpart_phone=_row_get(row, "counterpart_phone"),
        body=body,
        body_truncated=body_truncated,
        message_date=_row_get(row, "message_date"),
        media_type=media_type,
        media_mime=_row_get(row, "media_mime"),
        has_media=media_type != "text",
        has_ocr=bool(has_ocr),
        source=str(_row_get(row, "source", "wa_mirror") or "wa_mirror"),
        attention_priority=attention_priority,
        attention_reason=attention_reason,
        attention_resolved=attention_resolved,
    )


@router.get("/messages", response_model=WaMirrorMessagesResponse)
async def list_wa_mirror_messages(
    client_id: int | None = Query(None, gt=0, description="CRM client id"),
    practice_id: int | None = Query(None, gt=0, description="CRM practice id"),
    prospect_only: bool = Query(
        False,
        description="Return unmatched wa-mirror rows with client_id/practice_id NULL",
    ),
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(0, ge=0),
    current_user: dict[str, Any] = Depends(process_session),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> WaMirrorMessagesResponse:
    """List CRM-safe wa-mirror messages for client/practice timelines.

    Q47: the list follows the client's rule (Q15). Admitted are CRM admins,
    the client's owners and their pool peers, and the row's author (or a pool
    peer of the author, matched on ``team_member_email``); everyone else is
    refused with one fixed text, at any offset. A practice without a client
    admits only an admin or the row's author, as #2570 does for the practice
    history.
    """
    admin = is_crm_admin(current_user)
    if not admin and not is_human_team_member(current_user.get("role")):
        raise HTTPException(status_code=403, detail=ACCESS_REFUSED)

    if prospect_only and (client_id is not None or practice_id is not None):
        raise HTTPException(
            status_code=400,
            detail="prospect_only cannot be combined with client_id or practice_id",
        )

    if not prospect_only and client_id is None and practice_id is None:
        raise HTTPException(
            status_code=400,
            detail="Provide client_id, practice_id, or prospect_only=true",
        )

    if prospect_only and not admin:
        raise HTTPException(status_code=403, detail="CRM admin access required")

    try:
        async with db_pool.acquire() as conn:
            if practice_id is not None:
                await require_visible_process(conn, practice_id, current_user)

            author_peers: list[str] | None = None
            practice_client_id: int | None = None
            if not prospect_only and not admin:
                await ensure_client_pools_validated(conn)
                follows = True
                if client_id is not None:
                    client_row = await conn.fetchrow(
                        "SELECT assigned_to, created_by FROM clients "
                        "WHERE id = $1 AND deleted_at IS NULL",
                        client_id,
                    )
                    follows = bool(client_row) and can_write_client(
                        current_user,
                        client_row["assigned_to"],
                        client_row["created_by"],
                    )
                if practice_id is not None:
                    practice_row = await conn.fetchrow(
                        "SELECT c.assigned_to, c.created_by, p.client_id "
                        "FROM practices p "
                        "LEFT JOIN clients c ON c.id = p.client_id "
                        "AND c.deleted_at IS NULL "
                        "WHERE p.id = $1",
                        practice_id,
                    )
                    practice_client_id = practice_row["client_id"] if practice_row else None
                    follows = (
                        follows
                        and bool(practice_row)
                        and can_write_client(
                            current_user,
                            practice_row["assigned_to"] if practice_row else None,
                            practice_row["created_by"] if practice_row else None,
                        )
                    )
                if not follows:
                    # The author door: the caller keeps only the rows whose
                    # team_member_email is the caller or a pool peer. It is
                    # decided by SELECT EXISTS over the same filters, never by
                    # "the page is empty"; a row with no recognisable author
                    # (NULL or a phone number in the column) admits nobody.
                    peers = sorted(caller_pool_peers(current_user) - {""})
                    if not peers:
                        raise HTTPException(status_code=403, detail=ACCESS_REFUSED)
                    author_peers = peers
                    probe_sql, probe_params = _build_messages_query(
                        client_id=client_id,
                        practice_id=practice_id,
                        prospect_only=False,
                        limit=limit,
                        offset=offset,
                        practice_client_id=practice_client_id,
                        author_peers=author_peers,
                        paged=False,
                    )
                    admitted = await conn.fetchval(f"SELECT EXISTS({probe_sql})", *probe_params)
                    if not admitted:
                        raise HTTPException(status_code=403, detail=ACCESS_REFUSED)

            query, params = _build_messages_query(
                client_id=client_id,
                practice_id=practice_id,
                prospect_only=prospect_only,
                limit=limit,
                offset=offset,
                practice_client_id=practice_client_id,
                author_peers=author_peers,
            )
            rows = await conn.fetch(query, *params)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("wa_mirror.messages.query_failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to load wa-mirror messages") from exc

    return WaMirrorMessagesResponse(
        items=[_message_response_from_row(row) for row in rows],
        limit=limit,
        offset=offset,
    )
