"""CRM Client Outbound Drafts Router (Wave 2 — Persistent Assistants Blueprint).

Provides an idempotent queue of outbound client follow-up drafts (WhatsApp,
email, or internal note) with strict Legge 5 enforcement:
- Service keys (X-Debug-Key / X-API-Key / X-Internal-Key) and human staff may
  create ``status='pending_review'`` drafts without touching
  ``clients.last_interaction_date``, ``practices.updated_at``, or client portal
  notifications.
- Editing, dismissing, and approving/sending a draft (``/approve-send``)
  STRICTLY require an authenticated human team-member session (``jwt_header`` or
  ``jwt_cookie`` + ``is_human_team_member(role)``); service keys and portal
  roles receive HTTP 403.
- Delivery claims (``approved_sending``) are reconciled against target evidence
  on timeout/failure/cancellation using fresh pool connections, and WhatsApp
  outbox enqueues remain ``queued`` until ``meta_inbox_messages`` reaches a
  terminal state (``sent`` or ``send_failed``).
"""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import date, datetime, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo

import asyncpg
from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field, field_validator, model_validator

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.utils.crm_utils import verify_client_access
from backend.app.utils.error_handlers import handle_database_error
from backend.app.utils.logging_utils import get_logger
from backend.app.utils.service_accounts import is_human_team_member
from backend.core.cache import invalidate_cache
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.crm.client_messages import (
    has_blank_item,
    is_automatic,
    is_tax_service,
    kind_now,
    lead_of,
    may_send_for,
    message_key,
    read_facts,
    supervisor_of,
)
from backend.services.integrations.zoho_email_service import ZohoEmailService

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
_CUSTOMER_WA_WINDOW_HOURS = 24
_STALE_CLAIM_MINUTES = 5
# One request to Zoho, well inside the time after which its claim is called stale.
_DISPATCH_SECONDS = 120
_WA_TERMINAL_SENT_STATES = frozenset({"sent", "delivered", "read"})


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


class ClientDraftApproveSendRequest(BaseModel):
    """Optional human edits / explicit manual confirmations on approve-send."""

    subject: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=4000)
    confirm_manual_whatsapp: bool = False
    confirm_manual_sent: bool = False
    #: From the lead's message list: send it as an email whatever channel it was drafted for. It
    #: comes with the whole message and the key the list gave; saved words never stand in for them.
    by_email: bool = False
    facts: str | None = Field(default=None, max_length=120)
    force_retry_after_reconciliation: bool = False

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

    @model_validator(mode="after")
    def _whole_message_by_email(self) -> ClientDraftApproveSendRequest:
        if self.by_email and not self.confirm_manual_sent:
            if not (self.subject and self.body and self.facts):
                raise ValueError("by_email needs subject, body and facts")
        return self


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


async def active_staff(conn: asyncpg.Connection) -> dict[str, str]:
    """Name by email of everybody still active."""
    rows = await conn.fetch(
        "SELECT LOWER(email) AS email, COALESCE(NULLIF(full_name, ''), name, '') AS name "
        "FROM team_members WHERE active = TRUE AND email IS NOT NULL"
    )
    return {row["email"]: row["name"] for row in rows}


async def _verify_draft_write(
    conn: asyncpg.Connection, client_id: int, draft_id: int, user: dict[str, Any]
) -> None:
    """Whoever may write to the client, plus the lead of the case and the lead's supervisor."""
    try:
        await verify_client_access(client_id, user, conn, allow_assigned=True, write=True)
        return
    except HTTPException as denied:
        if denied.status_code != 403:
            raise
        facts = next(iter(await read_facts(conn, draft_id)), None)
        if facts is None or int(facts["client_id"]) != client_id:
            raise
        tax = is_tax_service(facts["category"], facts["owner_team"])
        lead = lead_of(
            facts["case_lead"],
            facts["client_lead"],
            tax_service=tax,
            active_staff=frozenset(await active_staff(conn)),
        )
        if not may_send_for(str(user.get("email") or ""), lead, tax_service=tax):
            raise


def bali_today() -> date:
    return datetime.now(ZoneInfo("Asia/Makassar")).date()


async def _reconcile_inflight_draft_in_tx(
    conn: asyncpg.Connection,
    draft: Any,
    *,
    client_id: int,
) -> Any:
    """Reconcile a queued WhatsApp draft or stale approved_sending claim against target evidence.

    Must be called with the draft row already locked ``FOR UPDATE`` inside an open transaction.
    Preserves completed-delivery evidence so recovery never resends blindly.
    """
    draft_id = int(draft["id"])
    status = str(draft["status"])
    channel = str(draft["channel"])

    if status == "queued" and channel == "whatsapp":
        ext_id = str(draft["external_message_id"] or "")
        msg_id: int | None = None
        if ext_id.startswith("wa_msg:") and ext_id[7:].isdigit():
            msg_id = int(ext_id[7:])
        msg_row = None
        if msg_id is not None:
            msg_row = await conn.fetchrow(
                "SELECT id, status, error FROM meta_inbox_messages WHERE id = $1",
                msg_id,
            )
        else:
            msg_row = await conn.fetchrow(
                """
                SELECT id, status, error
                FROM meta_inbox_messages
                WHERE idempotency_key = $1 OR idempotency_key LIKE $2
                ORDER BY id DESC
                LIMIT 1
                """,
                f"draft:{draft_id}",
                f"draft:{draft_id}:r%",
            )
        if msg_row is None:
            return draft
        msg_status = str(msg_row["status"] or "").lower()
        if msg_status in _WA_TERMINAL_SENT_STATES:
            promoted = await conn.fetchrow(
                """
                UPDATE client_outbound_drafts
                SET status = 'sent',
                    sent_at = COALESCE(sent_at, NOW()),
                    external_message_id = COALESCE(external_message_id, $3),
                    send_error = NULL,
                    updated_at = NOW()
                WHERE id = $1 AND client_id = $2
                RETURNING *
                """,
                draft_id,
                client_id,
                f"wa_msg:{msg_row['id']}",
            )
            await conn.execute(
                """
                UPDATE clients
                SET last_interaction_date = NOW(),
                    updated_at = NOW()
                WHERE id = $1 AND deleted_at IS NULL
                """,
                client_id,
            )
            return promoted
        if msg_status == "failed":
            err_reason = str(msg_row["error"] or "wa_outbox_delivery_failed")[:120]
            return await conn.fetchrow(
                """
                UPDATE client_outbound_drafts
                SET status = 'send_failed',
                    send_error = $3,
                    updated_at = NOW()
                WHERE id = $1 AND client_id = $2
                RETURNING *
                """,
                draft_id,
                client_id,
                err_reason,
            )
        return draft

    if status != "approved_sending":
        return draft

    approved_at = draft["approved_at"]
    if not isinstance(approved_at, datetime):
        return draft
    now_utc = datetime.now(tz=timezone.utc)
    approved_utc = (
        approved_at if approved_at.tzinfo is not None else approved_at.replace(tzinfo=timezone.utc)
    )
    if (now_utc - approved_utc).total_seconds() < _STALE_CLAIM_MINUTES * 60:
        return draft

    # Claim is stale (>5 min): reconcile strictly from authoritative target evidence!
    if channel == "whatsapp":
        msg_row = await conn.fetchrow(
            """
            SELECT id, status, error
            FROM meta_inbox_messages
            WHERE idempotency_key = $1 OR idempotency_key LIKE $2
            ORDER BY id DESC
            LIMIT 1
            """,
            f"draft:{draft_id}",
            f"draft:{draft_id}:r%",
        )
        if msg_row is not None:
            msg_status = str(msg_row["status"] or "").lower()
            ext = f"wa_msg:{msg_row['id']}"
            if msg_status in _WA_TERMINAL_SENT_STATES:
                promoted = await conn.fetchrow(
                    """
                    UPDATE client_outbound_drafts
                    SET status = 'sent',
                        sent_at = COALESCE(sent_at, NOW()),
                        external_message_id = $3,
                        send_error = NULL,
                        attempt_token = NULL,
                        updated_at = NOW()
                    WHERE id = $1 AND client_id = $2
                    RETURNING *
                    """,
                    draft_id,
                    client_id,
                    ext,
                )
                await conn.execute(
                    """
                    UPDATE clients
                    SET last_interaction_date = NOW(),
                        updated_at = NOW()
                    WHERE id = $1 AND deleted_at IS NULL
                    """,
                    client_id,
                )
                return promoted
            if msg_status == "failed":
                return await conn.fetchrow(
                    """
                    UPDATE client_outbound_drafts
                    SET status = 'send_failed',
                        external_message_id = $3,
                        send_error = $4,
                        attempt_token = NULL,
                        updated_at = NOW()
                    WHERE id = $1 AND client_id = $2
                    RETURNING *
                    """,
                    draft_id,
                    client_id,
                    ext,
                    str(msg_row["error"] or "wa_outbox_delivery_failed")[:120],
                )
            return await conn.fetchrow(
                """
                UPDATE client_outbound_drafts
                SET status = 'queued',
                    external_message_id = $3,
                    send_error = NULL,
                    attempt_token = NULL,
                    updated_at = NOW()
                WHERE id = $1 AND client_id = $2
                RETURNING *
                """,
                draft_id,
                client_id,
                ext,
            )
        return await conn.fetchrow(
            """
            UPDATE client_outbound_drafts
            SET status = 'send_failed',
                send_error = 'stale_claim_recovered_no_wa_message',
                attempt_token = NULL,
                updated_at = NOW()
            WHERE id = $1 AND client_id = $2
            RETURNING *
            """,
            draft_id,
            client_id,
        )

    if channel == "note":
        notes_text = (
            await conn.fetchval(
                "SELECT COALESCE(notes, '') FROM clients WHERE id = $1 AND deleted_at IS NULL",
                client_id,
            )
            or ""
        )
        if f"[Draft #{draft_id} approved |" in notes_text:
            return await conn.fetchrow(
                """
                UPDATE client_outbound_drafts
                SET status = 'sent',
                    sent_at = COALESCE(sent_at, NOW()),
                    external_message_id = COALESCE(external_message_id, $3),
                    send_error = NULL,
                    attempt_token = NULL,
                    updated_at = NOW()
                WHERE id = $1 AND client_id = $2
                RETURNING *
                """,
                draft_id,
                client_id,
                f"client_note:{draft_id}",
            )
        return await conn.fetchrow(
            """
            UPDATE client_outbound_drafts
            SET status = 'send_failed',
                send_error = 'stale_claim_recovered_note_not_found',
                attempt_token = NULL,
                updated_at = NOW()
            WHERE id = $1 AND client_id = $2
            RETURNING *
            """,
            draft_id,
            client_id,
        )

    # Email: external provider (Zoho) cannot be proved unsent automatically.
    # Fence out any slow in-flight worker (attempt_token = NULL) and transition to
    # non-auto-retryable 'needs_reconciliation' so human staff verifies Zoho Sent first.
    return await conn.fetchrow(
        """
        UPDATE client_outbound_drafts
        SET status = 'needs_reconciliation',
            send_error = 'stale_claim_verify_zoho_sent_before_retry',
            attempt_token = NULL,
            updated_at = NOW()
        WHERE id = $1 AND client_id = $2
        RETURNING *
        """,
        draft_id,
        client_id,
    )


async def _renew_claim(
    db_pool: asyncpg.Pool, *, draft_id: int, client_id: int, attempt_token: str
) -> bool:
    """Whether this worker still holds the draft; if so its time starts again from now.

    The dispatch that follows ends within ``_DISPATCH_SECONDS``, well before the claim can be
    called stale, so nobody is told to look for an email that is still on its way.
    """
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE client_outbound_drafts
            SET approved_at = NOW(),
                updated_at = NOW()
            WHERE id = $1
              AND client_id = $2
              AND status = 'approved_sending'
              AND attempt_token = $3
            RETURNING id
            """,
            draft_id,
            client_id,
            attempt_token,
        )
    return row is not None


async def _update_draft_state_fresh(
    db_pool: asyncpg.Pool,
    *,
    draft_id: int,
    client_id: int,
    expected_attempt_token: str,
    status: DraftStatus,
    send_error: str | None = None,
    external_message_id: str | None = None,
    clear_approval: bool = False,
    mark_sent: bool = False,
    channel: str | None = None,
) -> Any | None:
    """Conditionally persist draft state on a fresh connection, fenced by attempt_token.

    Returns the updated row, or ``None`` if the claim was already fenced/superseded.
    """
    async with db_pool.acquire() as recovery_conn:
        if clear_approval:
            return await recovery_conn.fetchrow(
                """
                UPDATE client_outbound_drafts
                SET status = $3,
                    approved_by = NULL,
                    approved_at = NULL,
                    send_error = $4,
                    attempt_token = NULL,
                    updated_at = NOW()
                WHERE id = $1
                  AND client_id = $2
                  AND status = 'approved_sending'
                  AND attempt_token = $5
                RETURNING *
                """,
                draft_id,
                client_id,
                status,
                send_error,
                expected_attempt_token,
            )
        if mark_sent:
            return await recovery_conn.fetchrow(
                """
                UPDATE client_outbound_drafts
                SET status = 'sent',
                    sent_at = COALESCE(sent_at, NOW()),
                    external_message_id = COALESCE($3, external_message_id),
                    send_error = NULL,
                    attempt_token = NULL,
                    updated_at = NOW()
                WHERE id = $1
                  AND client_id = $2
                  AND status = 'approved_sending'
                  AND attempt_token = $4
                RETURNING *
                """,
                draft_id,
                client_id,
                external_message_id,
                expected_attempt_token,
            )
        return await recovery_conn.fetchrow(
            """
            UPDATE client_outbound_drafts
            SET status = $3,
                external_message_id = COALESCE($4, external_message_id),
                send_error = $5,
                channel = COALESCE($6, channel),
                attempt_token = NULL,
                updated_at = NOW()
            WHERE id = $1
              AND client_id = $2
              AND status = 'approved_sending'
              AND attempt_token = $7
            RETURNING *
            """,
            draft_id,
            client_id,
            status,
            external_message_id,
            send_error,
            channel,
            expected_attempt_token,
        )


@router.get("/{client_id}/drafts", response_model=ClientDraftListOut)
async def list_client_drafts(
    client_id: int = Path(..., gt=0),
    status: str = Query(
        default="pending_review",
        description="Filter by status ('pending_review', 'actionable', 'queued', 'sent', 'dismissed', 'all')",
    ),
    limit: int = Query(default=25, ge=1, le=100),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ClientDraftListOut:
    """List outbound drafts for a client, reconciling queued WA / stale claims first."""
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
            # Reconcile any queued WA or stale approved_sending rows for this client before reading.
            inflight_ids = await conn.fetch(
                """
                SELECT id
                FROM client_outbound_drafts
                WHERE client_id = $1
                  AND status IN ('queued', 'approved_sending')
                ORDER BY id ASC
                LIMIT 25
                """,
                client_id,
            )
            for item in inflight_ids:
                async with conn.transaction():
                    locked = await conn.fetchrow(
                        """
                        SELECT *
                        FROM client_outbound_drafts
                        WHERE id = $1 AND client_id = $2
                        FOR UPDATE
                        """,
                        int(item["id"]),
                        client_id,
                    )
                    if locked is not None:
                        await _reconcile_inflight_draft_in_tx(conn, locked, client_id=client_id)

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
            await _verify_draft_write(conn, client_id, draft_id, current_user)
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
                row = await _reconcile_inflight_draft_in_tx(conn, row, client_id=client_id)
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
            await _verify_draft_write(conn, client_id, draft_id, current_user)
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
                row = await _reconcile_inflight_draft_in_tx(conn, row, client_id=client_id)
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


async def _record_post_delivery_audit(
    db_pool: asyncpg.Pool,
    *,
    client_id: int,
    draft_id: int,
    channel: str,
    target_status: DraftStatus,
    actor_token: str,
    bump_last_interaction: bool,
) -> None:
    """Isolated post-delivery audit & timestamp update (never rolls back a completed delivery)."""
    try:
        async with db_pool.acquire() as post_conn:
            if bump_last_interaction:
                await post_conn.execute(
                    """
                    UPDATE clients
                    SET last_interaction_date = NOW(),
                        updated_at = NOW()
                    WHERE id = $1 AND deleted_at IS NULL
                    """,
                    client_id,
                )
            await post_conn.execute(
                """
                INSERT INTO activity_log (entity_type, entity_id, action, performed_by, description)
                VALUES ($1, $2, $3, $4, $5)
                """,
                "client",
                client_id,
                "outbound_draft_approved_sent"
                if target_status == "sent"
                else "outbound_draft_queued",
                actor_token,
                f"Approved {channel} draft #{draft_id} ({target_status})",
            )
    except Exception as post_exc:
        logger.warning(
            "Post-delivery audit/timestamp update failed client_id=%s draft_id=%s error_type=%s",
            client_id,
            draft_id,
            type(post_exc).__name__,
        )


@router.post("/{client_id}/drafts/{draft_id}/approve-send", response_model=ClientDraftOut)
async def approve_and_send_client_draft(
    payload: ClientDraftApproveSendRequest = Body(default_factory=ClientDraftApproveSendRequest),
    client_id: int = Path(..., gt=0),
    draft_id: int = Path(..., gt=0),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ClientDraftOut:
    """Approve and dispatch an outbound client draft under strict Legge 5.

    - FORBIDS service/debug/API keys and non-staff roles (HTTP 403).
    - ``note`` and ``whatsapp`` execute atomically inside a single ``FOR UPDATE``
      transaction: zero window for stranded claims or lost-ack duplicate retries.
    - ``whatsapp`` honors ``confirm_manual_whatsapp=True`` FIRST; otherwise checks
      the LATEST ``meta_inbox_messages`` attempt before enqueuing a deterministic
      idempotency key (``draft:{id}`` or ``draft:{id}:r{failed_msg_id}``) -> ``queued``.
    - ``email`` claims ``approved_sending`` with a unique fencing ``attempt_token``,
      releases the DB connection during Zoho Mail I/O, and performs retryable
      fenced finalization (``WHERE attempt_token = $expected``). Any uncertain
      outcome transitions to non-auto-retryable ``needs_reconciliation`` rather
      than ``send_failed``, requiring explicit human reconciliation before retry.
    """
    human_user_id, actor_token = _require_human_staff_session(current_user)
    sender = str(current_user.get("email") or "").strip().lower()

    if payload.by_email and not payload.confirm_manual_sent:
        # Before any claim: a message never leaves from somebody else's mailbox, and a mailbox to
        # connect again leaves the draft as it was.
        oauth = _get_zoho_email_service(db_pool).oauth_service
        mailbox = await oauth.own_mailbox_state(human_user_id, sender)
        if mailbox == "ready":
            try:
                await oauth.own_mailbox(human_user_id, sender)
            except Exception as exc:
                logger.warning("Mailbox token refresh failed: %s", type(exc).__name__)
                mailbox = "missing"
        if mailbox != "ready":
            raise HTTPException(status_code=409, detail=f"mailbox_{mailbox}")

    try:
        # Phase 1: Reconcile inflight state under FOR UPDATE.
        # For DB-only channels (note, whatsapp, manual reconciliation), complete atomically
        # in this transaction. For email, claim with a unique attempt_token and release conn
        # before performing Zoho HTTP I/O.
        final_row: Any | None = None
        target_status: DraftStatus = "sent"
        bump_last_interaction = True
        channel = ""
        drafted_channel = ""
        client_email = ""
        copied = ""
        final_subject: str | None = None
        final_body = ""
        attempt_token = ""

        async with db_pool.acquire() as conn:
            await _verify_draft_write(conn, client_id, draft_id, current_user)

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
                draft = await _reconcile_inflight_draft_in_tx(conn, draft, client_id=client_id)

                draft_status = str(draft["status"])
                channel = drafted_channel = str(draft["channel"])
                if payload.by_email and channel == "whatsapp":
                    channel = "email"
                if payload.confirm_manual_whatsapp and channel != "whatsapp":
                    # The caller says "I sent it on WhatsApp" of a draft that is an email now.
                    raise HTTPException(status_code=409, detail="channel_changed")

                if draft_status == "needs_reconciliation":
                    if payload.confirm_manual_sent:
                        final_row = await conn.fetchrow(
                            """
                            UPDATE client_outbound_drafts
                            SET status = 'sent',
                                sent_at = COALESCE(sent_at, NOW()),
                                external_message_id = COALESCE(
                                    external_message_id, 'manual_reconciled_sent'
                                ),
                                send_error = NULL,
                                approved_by = $3,
                                approved_at = COALESCE(approved_at, NOW()),
                                attempt_token = NULL,
                                updated_at = NOW()
                            WHERE id = $1 AND client_id = $2
                            RETURNING *
                            """,
                            draft_id,
                            client_id,
                            actor_token,
                        )
                        target_status = "sent"
                        bump_last_interaction = channel != "note"
                    elif not payload.force_retry_after_reconciliation:
                        raise HTTPException(
                            status_code=409,
                            detail="email_delivery_uncertain_verify_sent_first",
                        )
                elif draft_status not in ("pending_review", "send_failed"):
                    raise HTTPException(
                        status_code=409,
                        detail=f"Draft is already in status '{draft_status}'",
                    )
                elif payload.confirm_manual_sent:
                    raise HTTPException(
                        status_code=409,
                        detail="confirm_manual_sent_requires_needs_reconciliation",
                    )

                if final_row is None:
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

                    final_subject = (
                        payload.subject if payload.subject is not None else draft["subject"]
                    )
                    final_body = payload.body if payload.body is not None else draft["body"]

                    facts = None
                    if payload.by_email or (
                        channel != "note" and not payload.confirm_manual_whatsapp
                    ):
                        # Something is about to leave, a retry included.
                        facts = next(iter(await read_facts(conn, draft_id)), None)
                        copied = supervisor_of(
                            sender,
                            tax_service=facts is not None
                            and is_tax_service(facts["category"], facts["owner_team"]),
                        )
                        if payload.by_email:
                            kind = kind_now(facts, bali_today()) if facts is not None else None
                            if kind is None:
                                raise HTTPException(status_code=409, detail="reason_gone")
                            if payload.facts != message_key(
                                facts, kind, sender=sender, copied=copied
                            ):
                                raise HTTPException(status_code=409, detail="facts_changed")
                        elif is_automatic(draft["dedup_marker"]):
                            # This caller shows saved words; the list writes them from today's facts.
                            raise HTTPException(status_code=409, detail="send_from_messages")

                    if channel == "email":
                        if has_blank_item(final_body):
                            raise HTTPException(status_code=422, detail="message_incomplete")
                        if not final_subject:
                            raise HTTPException(
                                status_code=422,
                                detail="subject is required when channel is 'email'",
                            )
                        # The address the key above was made of, not a second reading of it.
                        client_email = str(
                            (client_row["email"] if facts is None else facts["client_email"]) or ""
                        ).strip()
                        if not client_email or not _EMAIL_RE.fullmatch(client_email):
                            raise HTTPException(
                                status_code=422,
                                detail="Client does not have a valid email address on file",
                            )
                        attempt_token = uuid.uuid4().hex
                        await conn.execute(
                            """
                            UPDATE client_outbound_drafts
                            SET status = 'approved_sending',
                                channel = 'email',
                                attempt_token = $6,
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
                            attempt_token,
                        )

                    elif channel == "whatsapp":
                        if payload.confirm_manual_whatsapp:
                            final_row = await conn.fetchrow(
                                """
                                UPDATE client_outbound_drafts
                                SET status = 'sent',
                                    subject = $3,
                                    body = $4,
                                    approved_by = $5,
                                    approved_at = NOW(),
                                    sent_at = NOW(),
                                    external_message_id = 'manual_wa_confirmed',
                                    send_error = NULL,
                                    attempt_token = NULL,
                                    updated_at = NOW()
                                WHERE id = $1 AND client_id = $2
                                RETURNING *
                                """,
                                draft_id,
                                client_id,
                                final_subject,
                                final_body,
                                actor_token,
                            )
                            target_status = "sent"
                            bump_last_interaction = True
                        else:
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

                            if thread is None:
                                raise HTTPException(
                                    status_code=409,
                                    detail="whatsapp_24h_window_closed",
                                )

                            thread_id = int(thread["thread_id"])
                            # Reconcile LATEST message attempt for this draft before creating any new one.
                            latest_msg = await conn.fetchrow(
                                """
                                SELECT id, status, error, idempotency_key
                                FROM meta_inbox_messages
                                WHERE idempotency_key = $1 OR idempotency_key LIKE $2
                                ORDER BY id DESC
                                LIMIT 1
                                """,
                                f"draft:{draft_id}",
                                f"draft:{draft_id}:r%",
                            )
                            latest_status = (
                                str(latest_msg["status"] or "").lower()
                                if latest_msg is not None
                                else ""
                            )

                            if latest_msg is not None and latest_status in _WA_TERMINAL_SENT_STATES:
                                msg_id = int(latest_msg["id"])
                                target_status = "sent"
                            elif latest_msg is not None and latest_status != "failed":
                                # Already queued/in-flight — never create a duplicate attempt!
                                msg_id = int(latest_msg["id"])
                                target_status = "queued"
                            else:
                                idem_key = (
                                    f"draft:{draft_id}"
                                    if latest_msg is None
                                    else f"draft:{draft_id}:r{int(latest_msg['id'])}"
                                )
                                ledger = await conn.fetchrow(
                                    """
                                    INSERT INTO meta_inbox_messages (
                                        thread_id, direction, sender_role, body, status, idempotency_key
                                    )
                                    VALUES ($1, 'outbound', 'human', $2, 'queued', $3)
                                    ON CONFLICT (thread_id, idempotency_key)
                                        WHERE idempotency_key IS NOT NULL DO NOTHING
                                    RETURNING id, status
                                    """,
                                    thread_id,
                                    final_body,
                                    idem_key,
                                )
                                if ledger is None:
                                    existing_msg = await conn.fetchrow(
                                        """
                                        SELECT id, status FROM meta_inbox_messages
                                        WHERE thread_id = $1 AND idempotency_key = $2
                                        """,
                                        thread_id,
                                        idem_key,
                                    )
                                    msg_id = int(existing_msg["id"]) if existing_msg else 0
                                    existing_status = str(
                                        (existing_msg["status"] if existing_msg else "queued")
                                        or "queued"
                                    ).lower()
                                    target_status = (
                                        "sent"
                                        if existing_status in _WA_TERMINAL_SENT_STATES
                                        else "queued"
                                    )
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
                                    target_status = "queued"

                            ext_msg_id = f"wa_msg:{msg_id}"
                            final_row = await conn.fetchrow(
                                """
                                UPDATE client_outbound_drafts
                                SET status = $3,
                                    subject = $4,
                                    body = $5,
                                    approved_by = $6,
                                    approved_at = NOW(),
                                    sent_at = CASE WHEN $3 = 'sent' THEN COALESCE(sent_at, NOW()) ELSE sent_at END,
                                    external_message_id = $7,
                                    send_error = NULL,
                                    attempt_token = NULL,
                                    updated_at = NOW()
                                WHERE id = $1 AND client_id = $2
                                RETURNING *
                                """,
                                draft_id,
                                client_id,
                                target_status,
                                final_subject,
                                final_body,
                                actor_token,
                                ext_msg_id,
                            )
                            bump_last_interaction = target_status == "sent"

                    elif channel == "note":
                        bump_last_interaction = False
                        date_tag = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")
                        compact_body = " ".join(str(final_body).split())
                        marker_suffix = f" {draft['dedup_marker']}" if draft["dedup_marker"] else ""
                        note_line = (
                            f"[Draft #{draft_id} approved | {date_tag}] "
                            f"{compact_body}{marker_suffix}"
                        )
                        existing_notes = (
                            await conn.fetchval(
                                """
                                SELECT COALESCE(notes, '')
                                FROM clients
                                WHERE id = $1 AND deleted_at IS NULL
                                FOR UPDATE
                                """,
                                client_id,
                            )
                            or ""
                        )
                        if f"[Draft #{draft_id} approved |" not in existing_notes:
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
                        final_row = await conn.fetchrow(
                            """
                            UPDATE client_outbound_drafts
                            SET status = 'sent',
                                subject = $3,
                                body = $4,
                                approved_by = $5,
                                approved_at = NOW(),
                                sent_at = NOW(),
                                external_message_id = $6,
                                send_error = NULL,
                                attempt_token = NULL,
                                updated_at = NOW()
                            WHERE id = $1 AND client_id = $2
                            RETURNING *
                            """,
                            draft_id,
                            client_id,
                            final_subject,
                            final_body,
                            actor_token,
                            f"client_note:{draft_id}",
                        )
                        target_status = "sent"

        # Phase 2 & 3 (Email only): DB connection is released during external Zoho I/O.
        # Every state transition is fenced by expected_attempt_token so a slow/stale worker
        # can NEVER overwrite a newer reconciliation or attempt.
        # Failure classification (strict fail-closed):
        # - Proven pre-dispatch failures (Zoho OAuth disconnected / preflight check failure
        #   BEFORE send_email() is called) -> 'send_failed' (safe to retry).
        # - ANY exception raised by send_email() (ValueError / JSONDecodeError / timeout /
        #   transport / HTTP error) could occur after Zoho accepted the message -> fenced
        #   'needs_reconciliation' (NEVER auto-retryable without human Zoho Sent check).
        if final_row is None and channel == "email":
            external_msg_id: str | None = None
            delivery_completed = False
            try:
                email_svc = _get_zoho_email_service(db_pool)
                oauth_svc = email_svc.oauth_service

                async def not_sent(error: str) -> None:
                    """Nothing left: the draft waits again, on the channel it was drafted for."""
                    updated = await _update_draft_state_fresh(
                        db_pool,
                        draft_id=draft_id,
                        client_id=client_id,
                        expected_attempt_token=attempt_token,
                        status="send_failed",
                        send_error=error[:120],
                        channel=drafted_channel,
                    )
                    if updated is None:
                        logger.warning(
                            "Fenced email preflight client_id=%s draft_id=%s", client_id, draft_id
                        )
                        raise HTTPException(
                            status_code=409, detail="draft_claim_superseded_verify_zoho_sent"
                        ) from None

                try:
                    mailbox = await oauth_svc.own_mailbox_state(human_user_id, sender)
                    own = (
                        await oauth_svc.own_mailbox(human_user_id, sender)
                        if mailbox == "ready"
                        else None
                    )
                except Exception as pre_exc:
                    await not_sent(f"zoho_preflight_failed:{type(pre_exc).__name__}")
                    raise HTTPException(
                        status_code=502,
                        detail="Failed to verify Zoho Mail connection before dispatch; draft marked send_failed",
                    ) from None
                if own is None and mailbox == "other":
                    await not_sent("mailbox_other")
                    raise HTTPException(status_code=409, detail="mailbox_other")
                if own is None:
                    await not_sent("zoho_mail_not_connected")
                    raise HTTPException(
                        status_code=400,
                        detail="Zoho Mail is not connected for this staff account",
                    )

                # The last look before it leaves. A worker that was held up long enough for
                # somebody to settle and resend this draft stops here instead of sending it twice.
                if not await _renew_claim(
                    db_pool, draft_id=draft_id, client_id=client_id, attempt_token=attempt_token
                ):
                    raise HTTPException(
                        status_code=409, detail="draft_claim_superseded_verify_zoho_sent"
                    )

                try:
                    async with asyncio.timeout(_DISPATCH_SECONDS):
                        send_result = await email_svc.send_email(
                            user_id=human_user_id,
                            to=[client_email],
                            subject=str(final_subject),
                            content=str(final_body),
                            cc=[copied] if copied != client_email.lower() else [],
                            is_html=False,
                            mailbox=own,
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
                    delivery_completed = True
                except Exception as exc:
                    err_code = f"email_delivery_uncertain:{type(exc).__name__}"[:120]
                    updated = await _update_draft_state_fresh(
                        db_pool,
                        draft_id=draft_id,
                        client_id=client_id,
                        expected_attempt_token=attempt_token,
                        status="needs_reconciliation",
                        send_error=err_code,
                    )
                    if updated is None:
                        logger.warning(
                            "Fenced email send failure client_id=%s draft_id=%s error_type=%s",
                            client_id,
                            draft_id,
                            type(exc).__name__,
                        )
                        raise HTTPException(
                            status_code=409,
                            detail="draft_claim_superseded_verify_zoho_sent",
                        ) from None
                    logger.warning(
                        "Ambiguous email draft send outcome client_id=%s draft_id=%s error_type=%s; "
                        "marked needs_reconciliation",
                        client_id,
                        draft_id,
                        type(exc).__name__,
                    )
                    raise HTTPException(
                        status_code=502,
                        detail="email_delivery_uncertain_verify_sent_first",
                    ) from None

                # Fenced finalization with bounded retry on fresh connections.
                last_fin_exc: Exception | None = None
                for _attempt in range(2):
                    try:
                        final_row = await _update_draft_state_fresh(
                            db_pool,
                            draft_id=draft_id,
                            client_id=client_id,
                            expected_attempt_token=attempt_token,
                            status="sent",
                            external_message_id=external_msg_id,
                            mark_sent=True,
                        )
                        last_fin_exc = None
                        break
                    except Exception as fin_exc:
                        last_fin_exc = fin_exc
                        logger.warning(
                            "Email finalization retry client_id=%s draft_id=%s error_type=%s",
                            client_id,
                            draft_id,
                            type(fin_exc).__name__,
                        )

                if last_fin_exc is not None:
                    # Zoho succeeded but DB could not finalize after retry: preserve uncertainty!
                    # Attempt to mark needs_reconciliation (never send_failed); if DB is still
                    # down, stale reconciliation will also transition to needs_reconciliation.
                    logger.error(
                        "Email dispatched via Zoho (external_message_id=%s) but DB finalization "
                        "failed client_id=%s draft_id=%s; manual reconciliation required",
                        external_msg_id,
                        client_id,
                        draft_id,
                    )
                    raise HTTPException(
                        status_code=503,
                        detail="email_sent_but_finalization_failed_reconcile_required",
                    ) from last_fin_exc

                if final_row is None:
                    # Fenced out: a newer reconciliation or attempt already superseded our token.
                    logger.warning(
                        "Fenced late email finalizer client_id=%s draft_id=%s external_message_id=%s",
                        client_id,
                        draft_id,
                        external_msg_id,
                    )
                    raise HTTPException(
                        status_code=409,
                        detail="draft_claim_superseded_verify_zoho_sent",
                    )
                target_status = "sent"
                bump_last_interaction = True

            except HTTPException:
                raise
            except BaseException as exc:
                # Cancellation-safe fenced recovery:
                # If Zoho already completed, try to record 'sent'; otherwise mark
                # 'needs_reconciliation' (never auto-retryable 'send_failed' on mid-flight cancel).
                try:
                    if delivery_completed:
                        await _update_draft_state_fresh(
                            db_pool,
                            draft_id=draft_id,
                            client_id=client_id,
                            expected_attempt_token=attempt_token,
                            status="sent",
                            external_message_id=external_msg_id,
                            mark_sent=True,
                        )
                    else:
                        await _update_draft_state_fresh(
                            db_pool,
                            draft_id=draft_id,
                            client_id=client_id,
                            expected_attempt_token=attempt_token,
                            status="needs_reconciliation",
                            send_error=f"delivery_interrupted:{type(exc).__name__}"[:120],
                        )
                except Exception:
                    logger.warning(
                        "Failed fenced recovery client_id=%s draft_id=%s",
                        client_id,
                        draft_id,
                    )
                raise

        await _record_post_delivery_audit(
            db_pool,
            client_id=client_id,
            draft_id=draft_id,
            channel=channel,
            target_status=target_status,
            actor_token=actor_token,
            bump_last_interaction=bump_last_interaction,
        )
        await invalidate_cache("zantara:crm_clients_stats:*")
        logger.info(
            "Approved client outbound draft client_id=%s draft_id=%s channel=%s status=%s",
            client_id,
            draft_id,
            channel,
            target_status,
        )
        return _serialize_draft(final_row)
    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e) from e
