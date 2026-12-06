"""CRM Client Outbound Drafts Router (Wave 2 — Persistent Assistants Blueprint).

Provides an idempotent queue of outbound client follow-up drafts (WhatsApp,
email, or internal note) with strict Legge 5 enforcement:
- Service keys (X-Debug-Key / X-API-Key / X-Internal-Key) and human staff may
  create ``status='pending_review'`` drafts without touching
  ``clients.last_interaction_date``, ``practices.updated_at``, or client portal
  notifications.
- Editing, dismissing, and approving/sending a draft (``/approve-send``)
  STRICTLY require an authenticated human staff session (``jwt_header`` or
  ``jwt_cookie``); service keys receive HTTP 403.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Literal

import asyncpg
from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field, field_validator, model_validator

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.utils.crm_utils import verify_client_access
from backend.app.utils.error_handlers import handle_database_error
from backend.app.utils.logging_utils import get_logger
from backend.core.cache import invalidate_cache
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.integrations.zoho_email_service import ZohoEmailService

logger = get_logger(__name__)

router = APIRouter(prefix="/api/crm/clients", tags=["crm-client-drafts"])

DraftChannel = Literal["whatsapp", "email", "note"]
DraftLanguage = Literal["en", "it", "id"]
DraftOwnerTeam = Literal["visa", "company", "tax", "accounting", "ops", "client_success"]
DraftStatus = Literal["pending_review", "approved_sending", "sent", "send_failed", "dismissed"]

_FORBIDDEN_LINE_SEPS = frozenset("\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029\x00")
_DEDUP_MARKER_RE = re.compile(r"^\[[a-z0-9._-]+:[a-z0-9._:-]+\]$")
_CREATED_BY_RE = re.compile(r"^[a-z0-9][a-z0-9._:-]{1,63}$")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_HUMAN_AUTH_METHODS = frozenset({"jwt_header", "jwt_cookie"})
_SERVICE_IDENTITIES = frozenset({"admin", "admin@internal", "wa-mirror-internal"})
_CUSTOMER_WA_WINDOW_HOURS = 24


def _normalize_single_line(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    if any(ch in _FORBIDDEN_LINE_SEPS for ch in value):
        raise ValueError(f"{field_name} must be a single line without line separators or NUL")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must be non-empty")
    return cleaned


def _normalize_wa_candidates(*raw_phones: str | None) -> list[str]:
    """Build normalized digit candidates matching meta_inbox_threads.counterpart_phone."""
    seen: list[str] = []
    for raw in raw_phones:
        if not raw:
            continue
        digits = re.sub(r"\D", "", str(raw))
        if len(digits) < 7:
            continue
        candidates = [digits]
        if digits.startswith("0") and len(digits) >= 9:
            candidates.append("62" + digits[1:])
        elif digits.startswith("62") and len(digits) >= 10:
            candidates.append("0" + digits[2:])
        for cand in candidates:
            if cand not in seen:
                seen.append(cand)
    return seen


def _require_human_staff_session(current_user: dict[str, Any]) -> tuple[str, str]:
    """Enforce Legge 5: reject service/debug/API keys; return (human_user_id, actor_token)."""
    auth_method = str(current_user.get("auth_method") or "").strip().lower()
    email = str(current_user.get("email") or "").strip().lower()
    raw_uid = str(current_user.get("user_id") or current_user.get("id") or "").strip()

    if (
        auth_method not in _HUMAN_AUTH_METHODS
        or not email
        or email in _SERVICE_IDENTITIES
        or not raw_uid
        or raw_uid.lower() in _SERVICE_IDENTITIES
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "Legge 5: approving, editing, or dismissing outbound drafts requires "
                "an authenticated human staff session; service keys are forbidden."
            ),
        )
    return raw_uid, redact_identifier_for_log(email)


class ClientDraftCreate(BaseModel):
    """Idempotent creation payload for a pending_review outbound client draft."""

    practice_id: int | None = Field(default=None, gt=0)
    channel: DraftChannel
    language: DraftLanguage = "en"
    subject: str | None = Field(default=None, max_length=200)
    body: str = Field(..., min_length=1, max_length=4000)
    dedup_marker: str | None = Field(default=None, min_length=6, max_length=180)
    owner_team: DraftOwnerTeam | None = None
    assigned_backup_email: str | None = Field(default=None, max_length=254)
    created_by: str | None = Field(default=None, min_length=2, max_length=64)

    @field_validator("subject", mode="before")
    @classmethod
    def _validate_subject(cls, value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return _normalize_single_line(value, field_name="subject")

    @field_validator("body", mode="before")
    @classmethod
    def _validate_body(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("body must be a string")
        if "\x00" in value:
            raise ValueError("body must not contain NUL bytes")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("body must be non-empty")
        return cleaned

    @field_validator("dedup_marker", mode="before")
    @classmethod
    def _validate_marker(cls, value: Any) -> str | None:
        if value is None:
            return None
        cleaned = _normalize_single_line(value, field_name="dedup_marker")
        if not _DEDUP_MARKER_RE.fullmatch(cleaned):
            raise ValueError("dedup_marker must match [<namespace>:<key>] format")
        return cleaned

    @field_validator("assigned_backup_email", mode="before")
    @classmethod
    def _validate_backup_email(cls, value: Any) -> str | None:
        if value is None:
            return None
        cleaned = _normalize_single_line(value, field_name="assigned_backup_email").lower()
        if not _EMAIL_RE.fullmatch(cleaned):
            raise ValueError("assigned_backup_email must be a valid email address")
        return cleaned

    @field_validator("created_by", mode="before")
    @classmethod
    def _validate_created_by(cls, value: Any) -> str | None:
        if value is None:
            return None
        cleaned = _normalize_single_line(value, field_name="created_by").lower()
        if not _CREATED_BY_RE.fullmatch(cleaned):
            raise ValueError("created_by must match ^[a-z0-9][a-z0-9._:-]{1,63}$")
        return cleaned

    @model_validator(mode="after")
    def _validate_email_requires_subject(self) -> ClientDraftCreate:
        if self.channel == "email" and not self.subject:
            raise ValueError("subject is required when channel is 'email'")
        return self


class ClientDraftUpdate(BaseModel):
    """Human staff edit of a pending_review or send_failed draft."""

    language: DraftLanguage | None = None
    subject: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=4000)

    @field_validator("subject", mode="before")
    @classmethod
    def _validate_subject(cls, value: Any) -> str | None:
        if value is None:
            return None
        return _normalize_single_line(value, field_name="subject")

    @field_validator("body", mode="before")
    @classmethod
    def _validate_body(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("body must be a string")
        if "\x00" in value:
            raise ValueError("body must not contain NUL bytes")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("body must be non-empty")
        return cleaned


class ClientDraftApproveSendRequest(BaseModel):
    """Optional human edits / explicit manual WhatsApp confirmation on approve-send."""

    subject: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=4000)
    confirm_manual_whatsapp: bool = False

    @field_validator("subject", mode="before")
    @classmethod
    def _validate_subject(cls, value: Any) -> str | None:
        if value is None:
            return None
        return _normalize_single_line(value, field_name="subject")

    @field_validator("body", mode="before")
    @classmethod
    def _validate_body(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("body must be a string")
        if "\x00" in value:
            raise ValueError("body must not contain NUL bytes")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("body must be non-empty")
        return cleaned


class ClientDraftOut(BaseModel):
    """Serialized outbound client draft row."""

    id: int
    client_id: int
    practice_id: int | None = None
    channel: DraftChannel
    language: DraftLanguage
    subject: str | None = None
    body: str
    dedup_marker: str | None = None
    owner_team: str | None = None
    assigned_backup_email: str | None = None
    status: DraftStatus
    created_by: str
    approved_by: str | None = None
    approved_at: str | None = None
    sent_at: str | None = None
    send_error: str | None = None
    external_message_id: str | None = None
    created_at: str
    updated_at: str
    deduped: bool = False


class ClientDraftListOut(BaseModel):
    """List response for GET /api/crm/clients/{client_id}/drafts."""

    client_id: int
    count: int
    drafts: list[ClientDraftOut]


def _serialize_draft(row: Any, *, deduped: bool = False) -> ClientDraftOut:
    def _iso(val: Any) -> str | None:
        if val is None:
            return None
        if isinstance(val, datetime):
            return val.isoformat()
        return str(val)

    return ClientDraftOut(
        id=int(row["id"]),
        client_id=int(row["client_id"]),
        practice_id=int(row["practice_id"]) if row["practice_id"] is not None else None,
        channel=row["channel"],
        language=row["language"],
        subject=row["subject"],
        body=row["body"],
        dedup_marker=row["dedup_marker"],
        owner_team=row["owner_team"],
        assigned_backup_email=row["assigned_backup_email"],
        status=row["status"],
        created_by=row["created_by"],
        approved_by=row["approved_by"],
        approved_at=_iso(row["approved_at"]),
        sent_at=_iso(row["sent_at"]),
        send_error=row["send_error"],
        external_message_id=row["external_message_id"],
        created_at=_iso(row["created_at"]) or "",
        updated_at=_iso(row["updated_at"]) or "",
        deduped=deduped,
    )


def _get_zoho_email_service(db_pool: asyncpg.Pool) -> ZohoEmailService:
    return ZohoEmailService(db_pool)


@router.get("/{client_id}/drafts", response_model=ClientDraftListOut)
async def list_client_drafts(
    client_id: int = Path(..., gt=0),
    status: str = Query(
        default="pending_review",
        description="Filter by status ('pending_review', 'actionable', 'sent', 'dismissed', 'all')",
    ),
    limit: int = Query(default=25, ge=1, le=100),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ClientDraftListOut:
    """List outbound drafts for a client without touching client interaction timestamps."""
    allowed_filters = {
        "pending_review",
        "actionable",
        "approved_sending",
        "sent",
        "send_failed",
        "dismissed",
        "all",
    }
    if status not in allowed_filters:
        raise HTTPException(status_code=422, detail=f"Invalid status filter: {status}")
    try:
        async with db_pool.acquire() as conn:
            await verify_client_access(
                client_id, current_user, conn, allow_assigned=True, write=False
            )
            if status == "all":
                rows = await conn.fetch(
                    """
                    SELECT *
                    FROM client_outbound_drafts
                    WHERE client_id = $1
                    ORDER BY
                        CASE status
                            WHEN 'pending_review' THEN 1
                            WHEN 'send_failed' THEN 2
                            WHEN 'approved_sending' THEN 3
                            ELSE 4
                        END,
                        created_at DESC
                    LIMIT $2
                    """,
                    client_id,
                    limit,
                )
            elif status == "actionable":
                rows = await conn.fetch(
                    """
                    SELECT *
                    FROM client_outbound_drafts
                    WHERE client_id = $1
                      AND status IN ('pending_review', 'send_failed')
                    ORDER BY created_at DESC
                    LIMIT $2
                    """,
                    client_id,
                    limit,
                )
            else:
                rows = await conn.fetch(
                    """
                    SELECT *
                    FROM client_outbound_drafts
                    WHERE client_id = $1 AND status = $2
                    ORDER BY created_at DESC
                    LIMIT $3
                    """,
                    client_id,
                    status,
                    limit,
                )
        drafts = [_serialize_draft(r) for r in rows]
        return ClientDraftListOut(client_id=client_id, count=len(drafts), drafts=drafts)
    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e) from e


@router.post("/{client_id}/drafts", response_model=ClientDraftOut)
async def create_client_draft(
    payload: ClientDraftCreate = Body(...),
    client_id: int = Path(..., gt=0),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ClientDraftOut:
    """Atomically create an idempotent pending_review outbound draft (Legge 5 safe).

    Service keys (X-Debug-Key) and human staff may queue pending_review drafts.
    Never triggers client portal notifications and never bumps
    ``clients.last_interaction_date`` or ``practices.updated_at``.
    """
    user_email = str(current_user.get("email") or "").strip().lower()
    actor_token = redact_identifier_for_log(user_email)
    created_by = payload.created_by or actor_token

    try:
        async with db_pool.acquire() as conn:
            await verify_client_access(
                client_id, current_user, conn, allow_assigned=True, write=True
            )
            async with conn.transaction():
                client_exists = await conn.fetchval(
                    "SELECT id FROM clients WHERE id = $1 AND deleted_at IS NULL",
                    client_id,
                )
                if client_exists is None:
                    raise HTTPException(status_code=404, detail="Client not found")

                if payload.practice_id is not None:
                    practice_cid = await conn.fetchval(
                        "SELECT client_id FROM practices WHERE id = $1",
                        payload.practice_id,
                    )
                    if practice_cid is None:
                        raise HTTPException(status_code=404, detail="Practice not found")
                    if int(practice_cid) != client_id:
                        raise HTTPException(
                            status_code=422,
                            detail="practice_id does not belong to client_id",
                        )

                if payload.dedup_marker is not None:
                    row = await conn.fetchrow(
                        """
                        INSERT INTO client_outbound_drafts (
                            client_id, practice_id, channel, language, subject, body,
                            dedup_marker, owner_team, assigned_backup_email, status, created_by
                        )
                        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 'pending_review', $10)
                        ON CONFLICT (client_id, dedup_marker)
                            WHERE dedup_marker IS NOT NULL DO NOTHING
                        RETURNING *
                        """,
                        client_id,
                        payload.practice_id,
                        payload.channel,
                        payload.language,
                        payload.subject,
                        payload.body,
                        payload.dedup_marker,
                        payload.owner_team,
                        payload.assigned_backup_email,
                        created_by,
                    )
                    if row is None:
                        existing = await conn.fetchrow(
                            """
                            SELECT *
                            FROM client_outbound_drafts
                            WHERE client_id = $1 AND dedup_marker = $2
                            """,
                            client_id,
                            payload.dedup_marker,
                        )
                        if existing is None:
                            raise HTTPException(status_code=409, detail="draft_dedup_conflict")
                        return _serialize_draft(existing, deduped=True)
                else:
                    row = await conn.fetchrow(
                        """
                        INSERT INTO client_outbound_drafts (
                            client_id, practice_id, channel, language, subject, body,
                            dedup_marker, owner_team, assigned_backup_email, status, created_by
                        )
                        VALUES ($1, $2, $3, $4, $5, $6, NULL, $7, $8, 'pending_review', $9)
                        RETURNING *
                        """,
                        client_id,
                        payload.practice_id,
                        payload.channel,
                        payload.language,
                        payload.subject,
                        payload.body,
                        payload.owner_team,
                        payload.assigned_backup_email,
                        created_by,
                    )

                await conn.execute(
                    """
                    INSERT INTO activity_log (entity_type, entity_id, action, performed_by, description)
                    VALUES ($1, $2, $3, $4, $5)
                    """,
                    "client",
                    client_id,
                    "outbound_draft_created",
                    actor_token,
                    f"Queued pending_review {payload.channel} draft",
                )

            logger.info(
                "Queued client outbound draft client_id=%s draft_id=%s channel=%s",
                client_id,
                row["id"],
                payload.channel,
            )
            return _serialize_draft(row, deduped=False)
    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e) from e


@router.patch("/{client_id}/drafts/{draft_id}", response_model=ClientDraftOut)
async def update_client_draft(
    payload: ClientDraftUpdate = Body(...),
    client_id: int = Path(..., gt=0),
    draft_id: int = Path(..., gt=0),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ClientDraftOut:
    """Edit a pending_review or send_failed draft (human staff session only)."""
    _require_human_staff_session(current_user)
    if payload.language is None and payload.subject is None and payload.body is None:
        raise HTTPException(status_code=422, detail="At least one field to update is required")
    try:
        async with db_pool.acquire() as conn:
            await verify_client_access(
                client_id, current_user, conn, allow_assigned=True, write=True
            )
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    SELECT *
                    FROM client_outbound_drafts
                    WHERE id = $1 AND client_id = $2
                    FOR UPDATE
                    """,
                    draft_id,
                    client_id,
                )
                if row is None:
                    raise HTTPException(status_code=404, detail="Draft not found")
                if row["status"] not in ("pending_review", "send_failed"):
                    raise HTTPException(
                        status_code=409,
                        detail=f"Cannot edit draft in status '{row['status']}'",
                    )
                new_lang = payload.language or row["language"]
                new_subj = payload.subject if payload.subject is not None else row["subject"]
                new_body = payload.body if payload.body is not None else row["body"]
                if row["channel"] == "email" and not new_subj:
                    raise HTTPException(
                        status_code=422, detail="subject is required when channel is 'email'"
                    )
                updated = await conn.fetchrow(
                    """
                    UPDATE client_outbound_drafts
                    SET language = $3,
                        subject = $4,
                        body = $5,
                        updated_at = NOW()
                    WHERE id = $1 AND client_id = $2
                    RETURNING *
                    """,
                    draft_id,
                    client_id,
                    new_lang,
                    new_subj,
                    new_body,
                )
        return _serialize_draft(updated)
    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e) from e


@router.post("/{client_id}/drafts/{draft_id}/dismiss", response_model=ClientDraftOut)
async def dismiss_client_draft(
    client_id: int = Path(..., gt=0),
    draft_id: int = Path(..., gt=0),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ClientDraftOut:
    """Dismiss a pending_review or send_failed draft without contacting the client."""
    _, actor_token = _require_human_staff_session(current_user)
    try:
        async with db_pool.acquire() as conn:
            await verify_client_access(
                client_id, current_user, conn, allow_assigned=True, write=True
            )
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    SELECT *
                    FROM client_outbound_drafts
                    WHERE id = $1 AND client_id = $2
                    FOR UPDATE
                    """,
                    draft_id,
                    client_id,
                )
                if row is None:
                    raise HTTPException(status_code=404, detail="Draft not found")
                if row["status"] == "dismissed":
                    return _serialize_draft(row)
                if row["status"] not in ("pending_review", "send_failed"):
                    raise HTTPException(
                        status_code=409,
                        detail=f"Cannot dismiss draft in status '{row['status']}'",
                    )
                updated = await conn.fetchrow(
                    """
                    UPDATE client_outbound_drafts
                    SET status = 'dismissed',
                        approved_by = $3,
                        updated_at = NOW()
                    WHERE id = $1 AND client_id = $2
                    RETURNING *
                    """,
                    draft_id,
                    client_id,
                    actor_token,
                )
        return _serialize_draft(updated)
    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e) from e


@router.post("/{client_id}/drafts/{draft_id}/approve-send", response_model=ClientDraftOut)
async def approve_and_send_client_draft(
    payload: ClientDraftApproveSendRequest = Body(default_factory=ClientDraftApproveSendRequest),
    client_id: int = Path(..., gt=0),
    draft_id: int = Path(..., gt=0),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ClientDraftOut:
    """Approve and dispatch an outbound client draft under strict Legge 5.

    - FORBIDS service/debug/API keys (HTTP 403).
    - Uses FOR UPDATE + ``approved_sending`` lock state to prevent double sends.
    - ``email``: dispatches via approving staff member's own Zoho Mail OAuth.
    - ``whatsapp``: enqueues via canonical 24h-gated ``meta_inbox_messages`` +
      ``wa_outbox`` (``sender_role='human'``), or records explicit manual send
      when ``confirm_manual_whatsapp=True``; otherwise returns 409
      ``whatsapp_24h_window_closed``.
    - ``note``: atomically appends to ``clients.notes`` (``FOR UPDATE``).
    """
    human_user_id, actor_token = _require_human_staff_session(current_user)

    try:
        async with db_pool.acquire() as conn:
            await verify_client_access(
                client_id, current_user, conn, allow_assigned=True, write=True
            )

            # Phase 1: Atomically lock and claim draft as approved_sending.
            async with conn.transaction():
                draft = await conn.fetchrow(
                    """
                    SELECT *
                    FROM client_outbound_drafts
                    WHERE id = $1 AND client_id = $2
                    FOR UPDATE
                    """,
                    draft_id,
                    client_id,
                )
                if draft is None:
                    raise HTTPException(status_code=404, detail="Draft not found")
                if draft["status"] not in ("pending_review", "send_failed"):
                    raise HTTPException(
                        status_code=409,
                        detail=f"Draft is already in status '{draft['status']}'",
                    )

                client_row = await conn.fetchrow(
                    """
                    SELECT id, email, whatsapp, phone
                    FROM clients
                    WHERE id = $1 AND deleted_at IS NULL
                    """,
                    client_id,
                )
                if client_row is None:
                    raise HTTPException(status_code=404, detail="Client not found")

                final_subject = payload.subject if payload.subject is not None else draft["subject"]
                final_body = payload.body if payload.body is not None else draft["body"]
                channel = str(draft["channel"])

                if channel == "email":
                    if not final_subject:
                        raise HTTPException(
                            status_code=422, detail="subject is required when channel is 'email'"
                        )
                    client_email = str(client_row["email"] or "").strip()
                    if not client_email or not _EMAIL_RE.fullmatch(client_email):
                        raise HTTPException(
                            status_code=422,
                            detail="Client does not have a valid email address on file",
                        )

                await conn.execute(
                    """
                    UPDATE client_outbound_drafts
                    SET status = 'approved_sending',
                        subject = $3,
                        body = $4,
                        approved_by = $5,
                        approved_at = NOW(),
                        send_error = NULL,
                        updated_at = NOW()
                    WHERE id = $1 AND client_id = $2
                    """,
                    draft_id,
                    client_id,
                    final_subject,
                    final_body,
                    actor_token,
                )

            # Phase 2: Channel-specific delivery using human staff session.
            external_msg_id: str | None = None
            bump_last_interaction = True

            if channel == "email":
                client_email = str(client_row["email"]).strip()
                try:
                    email_svc = _get_zoho_email_service(db_pool)
                    send_result = await email_svc.send_email(
                        user_id=human_user_id,
                        to=[client_email],
                        subject=str(final_subject),
                        content=str(final_body),
                        is_html=False,
                    )
                    if isinstance(send_result, dict):
                        external_msg_id = str(
                            send_result.get("message_id")
                            or send_result.get("messageId")
                            or send_result.get("id")
                            or "zoho_sent"
                        )[:120]
                    else:
                        external_msg_id = "zoho_sent"
                except ValueError:
                    await conn.execute(
                        """
                        UPDATE client_outbound_drafts
                        SET status = 'send_failed',
                            send_error = 'zoho_oauth_or_validation_error',
                            updated_at = NOW()
                        WHERE id = $1 AND client_id = $2
                        """,
                        draft_id,
                        client_id,
                    )
                    raise HTTPException(
                        status_code=400,
                        detail="Zoho Mail is not connected for this staff account or rejected the message",
                    ) from None
                except Exception as exc:
                    err_code = f"email_send_failed:{type(exc).__name__}"[:120]
                    await conn.execute(
                        """
                        UPDATE client_outbound_drafts
                        SET status = 'send_failed',
                            send_error = $3,
                            updated_at = NOW()
                        WHERE id = $1 AND client_id = $2
                        """,
                        draft_id,
                        client_id,
                        err_code,
                    )
                    logger.warning(
                        "Email draft send failed client_id=%s draft_id=%s error_type=%s",
                        client_id,
                        draft_id,
                        type(exc).__name__,
                    )
                    raise HTTPException(
                        status_code=502,
                        detail="Failed to dispatch email via Zoho Mail; draft marked send_failed",
                    ) from None

            elif channel == "whatsapp":
                try:
                    candidates = _normalize_wa_candidates(
                        client_row["whatsapp"], client_row["phone"]
                    )
                    thread = None
                    if candidates:
                        thread = await conn.fetchrow(
                            """
                            SELECT thread_id
                            FROM meta_inbox_threads
                            WHERE regexp_replace(counterpart_phone, '\\D', '', 'g') = ANY($1::text[])
                              AND last_customer_at IS NOT NULL
                              AND NOW() - last_customer_at < ($2 * INTERVAL '1 hour')
                            ORDER BY last_customer_at DESC
                            LIMIT 1
                            """,
                            candidates,
                            _CUSTOMER_WA_WINDOW_HOURS,
                        )

                    if thread is not None:
                        thread_id = int(thread["thread_id"])
                        idem_key = f"draft:{draft_id}"
                        async with conn.transaction():
                            ledger = await conn.fetchrow(
                                """
                                INSERT INTO meta_inbox_messages (
                                    thread_id, direction, sender_role, body, status, idempotency_key
                                )
                                VALUES ($1, 'outbound', 'human', $2, 'queued', $3)
                                ON CONFLICT (thread_id, idempotency_key)
                                    WHERE idempotency_key IS NOT NULL DO NOTHING
                                RETURNING id
                                """,
                                thread_id,
                                final_body,
                                idem_key,
                            )
                            if ledger is None:
                                existing_msg = await conn.fetchrow(
                                    """
                                    SELECT id FROM meta_inbox_messages
                                    WHERE thread_id = $1 AND idempotency_key = $2
                                    """,
                                    thread_id,
                                    idem_key,
                                )
                                msg_id = int(existing_msg["id"]) if existing_msg else 0
                            else:
                                msg_id = int(ledger["id"])
                                await conn.execute(
                                    "UPDATE meta_inbox_threads SET human_handling = true WHERE thread_id = $1",
                                    thread_id,
                                )
                                await conn.execute(
                                    """
                                    INSERT INTO wa_outbox (thread_id, message_id, needs_generation, status)
                                    VALUES ($1, $2, false, 'pending')
                                    ON CONFLICT (message_id) DO NOTHING
                                    """,
                                    thread_id,
                                    msg_id,
                                )
                        external_msg_id = f"wa_msg:{msg_id}"
                    elif payload.confirm_manual_whatsapp:
                        external_msg_id = "manual_wa_confirmed"
                    else:
                        await conn.execute(
                            """
                            UPDATE client_outbound_drafts
                            SET status = 'pending_review',
                                approved_by = NULL,
                                approved_at = NULL,
                                updated_at = NOW()
                            WHERE id = $1 AND client_id = $2
                            """,
                            draft_id,
                            client_id,
                        )
                        raise HTTPException(
                            status_code=409,
                            detail="whatsapp_24h_window_closed",
                        )
                except HTTPException:
                    raise
                except Exception as exc:
                    err_code = f"wa_send_failed:{type(exc).__name__}"[:120]
                    await conn.execute(
                        """
                        UPDATE client_outbound_drafts
                        SET status = 'send_failed',
                            send_error = $3,
                            updated_at = NOW()
                        WHERE id = $1 AND client_id = $2
                        """,
                        draft_id,
                        client_id,
                        err_code,
                    )
                    raise HTTPException(
                        status_code=502,
                        detail="Failed to enqueue WhatsApp draft; draft marked send_failed",
                    ) from None

            elif channel == "note":
                bump_last_interaction = False
                date_tag = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")
                compact_body = " ".join(str(final_body).split())
                marker_suffix = f" {draft['dedup_marker']}" if draft["dedup_marker"] else ""
                note_line = (
                    f"[Draft #{draft_id} approved | {date_tag}] {compact_body}{marker_suffix}"
                )
                try:
                    async with conn.transaction():
                        await conn.fetchval(
                            "SELECT id FROM clients WHERE id = $1 AND deleted_at IS NULL FOR UPDATE",
                            client_id,
                        )
                        await conn.execute(
                            """
                            UPDATE clients
                            SET notes = CASE
                                    WHEN NULLIF(BTRIM(COALESCE(notes, '')), '') IS NULL THEN $2
                                    ELSE RTRIM(notes) || E'\n' || $2
                                END,
                                updated_at = NOW()
                            WHERE id = $1 AND deleted_at IS NULL
                            """,
                            client_id,
                            note_line,
                        )
                    external_msg_id = f"client_note:{draft_id}"
                except Exception as exc:
                    err_code = f"note_append_failed:{type(exc).__name__}"[:120]
                    await conn.execute(
                        """
                        UPDATE client_outbound_drafts
                        SET status = 'send_failed',
                            send_error = $3,
                            updated_at = NOW()
                        WHERE id = $1 AND client_id = $2
                        """,
                        draft_id,
                        client_id,
                        err_code,
                    )
                    raise HTTPException(
                        status_code=500,
                        detail="Failed to append note draft; draft marked send_failed",
                    ) from None

            # Phase 3: Persist sent state, activity audit, and last_interaction_date (for real outreach).
            async with conn.transaction():
                sent_row = await conn.fetchrow(
                    """
                    UPDATE client_outbound_drafts
                    SET status = 'sent',
                        sent_at = NOW(),
                        external_message_id = $3,
                        send_error = NULL,
                        updated_at = NOW()
                    WHERE id = $1 AND client_id = $2
                    RETURNING *
                    """,
                    draft_id,
                    client_id,
                    external_msg_id,
                )
                if bump_last_interaction:
                    await conn.execute(
                        """
                        UPDATE clients
                        SET last_interaction_date = NOW(),
                            updated_at = NOW()
                        WHERE id = $1 AND deleted_at IS NULL
                        """,
                        client_id,
                    )
                await conn.execute(
                    """
                    INSERT INTO activity_log (entity_type, entity_id, action, performed_by, description)
                    VALUES ($1, $2, $3, $4, $5)
                    """,
                    "client",
                    client_id,
                    "outbound_draft_approved_sent",
                    actor_token,
                    f"Approved and sent {channel} draft #{draft_id}",
                )

            await invalidate_cache("zantara:crm_clients_stats:*")
            logger.info(
                "Approved and sent client outbound draft client_id=%s draft_id=%s channel=%s",
                client_id,
                draft_id,
                channel,
            )
            return _serialize_draft(sent_row)
    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e) from e
