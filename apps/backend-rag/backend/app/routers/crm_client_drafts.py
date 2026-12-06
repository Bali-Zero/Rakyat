"""CRM Client Outbound Drafts Router — Wave 2A (Persistent Assistants Blueprint).

Provides an idempotent queue of outbound client follow-up drafts (WhatsApp,
email, or internal note) with strict Legge 5 enforcement:
- Service keys (X-Debug-Key / X-API-Key / X-Internal-Key) and human staff may
  create ``status='pending_review'`` drafts without touching
  ``clients.last_interaction_date``, ``practices.updated_at``, or client portal
  notifications.
- Editing (``PATCH``) and dismissing (``/dismiss``) a draft STRICTLY require an
  authenticated human team-member session (``jwt_header`` or ``jwt_cookie`` +
  ``is_human_team_member(role)``); service keys and portal roles receive HTTP 403.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

import asyncpg
from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field, field_validator, model_validator

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.utils.crm_utils import verify_client_access
from backend.app.utils.error_handlers import handle_database_error
from backend.app.utils.logging_utils import get_logger
from backend.app.utils.service_accounts import is_human_team_member
from backend.security.pii_log_identifier import redact_identifier_for_log

logger = get_logger(__name__)

router = APIRouter(prefix="/api/crm/clients", tags=["crm-client-drafts"])

DraftChannel = Literal["whatsapp", "email", "note"]
DraftLanguage = Literal["en", "it", "id"]
DraftOwnerTeam = Literal["visa", "company", "tax", "accounting", "ops", "client_success"]
DraftStatus = Literal[
    "pending_review",
    "approved_sending",
    "queued",
    "sent",
    "send_failed",
    "needs_reconciliation",
    "dismissed",
]

_FORBIDDEN_LINE_SEPS = frozenset("\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029\x00")
_DEDUP_MARKER_RE = re.compile(r"^\[[a-z0-9._-]+:[a-z0-9._:-]+\]$")
_CREATED_BY_RE = re.compile(r"^[a-z0-9][a-z0-9._:-]{1,63}$")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_HUMAN_AUTH_METHODS = frozenset({"jwt_header", "jwt_cookie"})
_SERVICE_IDENTITIES = frozenset({"admin", "admin@internal", "wa-mirror-internal"})


def _normalize_single_line(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    if any(ch in _FORBIDDEN_LINE_SEPS for ch in value):
        raise ValueError(f"{field_name} must be a single line without line separators or NUL")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must be non-empty")
    return cleaned


def _require_human_staff_session(current_user: dict[str, Any]) -> tuple[str, str]:
    """Enforce Legge 5: require trusted human JWT session + team role; return (user_id, actor_token)."""
    auth_method = str(current_user.get("auth_method") or "").strip().lower()
    email = str(current_user.get("email") or "").strip().lower()
    raw_uid = str(current_user.get("user_id") or current_user.get("id") or "").strip()
    role = current_user.get("role")

    if (
        auth_method not in _HUMAN_AUTH_METHODS
        or not is_human_team_member(role)
        or not email
        or email in _SERVICE_IDENTITIES
        or not raw_uid
        or raw_uid.lower() in _SERVICE_IDENTITIES
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "Legge 5: approving, editing, or dismissing outbound drafts requires "
                "an authenticated human staff session; service keys and non-staff roles are forbidden."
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


@router.get("/{client_id}/drafts", response_model=ClientDraftListOut)
async def list_client_drafts(
    client_id: int = Path(..., gt=0),
    status: str = Query(
        default="pending_review",
        description=(
            "Filter by status ('pending_review', 'actionable', 'queued', "
            "'needs_reconciliation', 'sent', 'send_failed', 'dismissed', 'all')"
        ),
    ),
    limit: int = Query(default=25, ge=1, le=100),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ClientDraftListOut:
    """List outbound drafts for a client."""
    allowed_filters = {
        "pending_review",
        "actionable",
        "approved_sending",
        "queued",
        "sent",
        "send_failed",
        "needs_reconciliation",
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
                            WHEN 'needs_reconciliation' THEN 1
                            WHEN 'pending_review' THEN 2
                            WHEN 'send_failed' THEN 3
                            WHEN 'queued' THEN 4
                            WHEN 'approved_sending' THEN 5
                            ELSE 6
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
                      AND status IN (
                          'pending_review',
                          'send_failed',
                          'needs_reconciliation',
                          'queued',
                          'approved_sending'
                      )
                    ORDER BY
                        CASE status
                            WHEN 'needs_reconciliation' THEN 1
                            WHEN 'pending_review' THEN 2
                            WHEN 'send_failed' THEN 3
                            WHEN 'queued' THEN 4
                            ELSE 5
                        END,
                        created_at DESC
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
    """Dismiss a pending_review, send_failed, or needs_reconciliation draft without contacting the client."""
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
                if row["status"] not in ("pending_review", "send_failed", "needs_reconciliation"):
                    raise HTTPException(
                        status_code=409,
                        detail=f"Cannot dismiss draft in status '{row['status']}'",
                    )
                updated = await conn.fetchrow(
                    """
                    UPDATE client_outbound_drafts
                    SET status = 'dismissed',
                        approved_by = $3,
                        attempt_token = NULL,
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
