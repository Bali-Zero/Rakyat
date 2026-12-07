"""Assistants Control Board — Multi-Engine Heartbeat Substrate (Wave 3A-1).

Provides the engine-agnostic, boundary-isolated operational heartbeat intake
across all 6 canonical security boundaries and 4 engines (DOT OpenAI, Remote
Antigravity, GrokBot, Kimi Claw, plus local workers) under strict Legge 5 and
Builder Contract §4:
- ``POST /api/assistants/heartbeat``: accepts non-PII operational telemetry
  keyed by composite PK ``(security_boundary, engine, assistant_id)``.
  Enforces credential-to-boundary isolation fail-closed across ``admin_key``,
  ``internal_key``, and signed human JWT sessions (header, cookie, and
  Priority-2 fallback). Rejects ``api_key``, portal roles, and malformed or
  cross-boundary claims with HTTP 403.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Literal

import asyncpg
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.utils.error_handlers import handle_database_error
from backend.app.utils.logging_utils import get_logger
from backend.app.utils.service_accounts import is_human_team_member

logger = get_logger(__name__)

router = APIRouter(prefix="/api/assistants", tags=["assistants-control-board"])

AssistantEngine = Literal[
    "dot_openai",
    "remote_antigravity",
    "grokbot",
    "kimi_claw",
    "local_worker",
]
SecurityBoundary = Literal[
    "narsil:eng",
    "naga:ops",
    "vulcano:sre",
    "athena:team",
    "hermes:growth",
    "finance:ops",
]
HeartbeatStatus = Literal["healthy", "idle", "acted", "degraded", "blocked", "offline"]

_ASSISTANT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._:-]{1,63}$")
_HOST_RE = re.compile(r"^[a-zA-Z0-9._:-]{1,64}$")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_LONG_ID_OR_PHONE_RE = re.compile(r"(?:\+\d[\d\s().-]{5,}\d|(?<!\d)\d[\d\s().-]{7,}\d(?!\d))")
_PASSPORT_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{1,2}\d{6,9}(?![A-Za-z0-9])")
_SECRET_TOKEN_RE = re.compile(
    r"(?:sk-[A-Za-z0-9]{10,}|gh[pousr]_[A-Za-z0-9]{10,}|(?i:bearer)\s+\S+|eyJ[A-Za-z0-9_-]{10,}|AIza[A-Za-z0-9_-]{10,})"
)
_SAFE_META_STR_RE = re.compile(r"^[A-Za-z0-9._/:+-]{1,80}$")
_SAFE_SHA_RE = re.compile(r"^[0-9a-f]{7,12}$")
_FORBIDDEN_LINE_SEPS = frozenset("\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029\x00")
_HUMAN_AUTH_METHODS = frozenset({"jwt_header", "jwt_cookie"})
_TRUSTED_FLEET_ADMIN_ROLES = frozenset({"admin", "founder", "board", "superadmin", "owner"})
_SERVICE_IDENTITIES = frozenset({"admin", "admin@internal", "wa-mirror-internal"})
_STALE_HEARTBEAT_MINUTES = 60
_MAX_META_KEYS = 16
_MAX_META_BYTES = 512
_MAX_META_STR_LEN = 80
_MAX_META_INT = 86_400_000
_META_BOOL_KEYS = frozenset({"dry_run"})
_META_INT_KEYS = frozenset(
    {
        "run_ms",
        "duration_ms",
        "exit_code",
        "cadence_sec",
        "queue_pending",
        "queue_reconcile",
        "drafts_created",
        "drafts_deduped",
        "errors_count",
        "warnings_count",
        "skipped_count",
        "processed_count",
        "pr_number",
    }
)
_META_STR_KEYS = frozenset({"worker_version", "model", "sha", "branch"})
_ALLOWED_META_KEYS = _META_BOOL_KEYS | _META_INT_KEYS | _META_STR_KEYS

# Canonical 6-boundary x 4-engine fleet catalog (matches multi-engine blueprint 2026-12-08).
CANONICAL_ASSISTANTS: tuple[dict[str, Any], ...] = (
    {
        "security_boundary": "narsil:eng",
        "code_name": "Narsil",
        "domain": "Engineering & Rakyat PR Gates",
        "primary_engines": ["dot_openai", "remote_antigravity"],
        "default_host": "Pro",
        "legge5_mode": "no_send_no_unapproved_merge",
    },
    {
        "security_boundary": "naga:ops",
        "code_name": "Naga",
        "domain": "Business Ops, Practices & Client Drafts",
        "primary_engines": ["dot_openai", "local_worker"],
        "default_host": "Mini",
        "legge5_mode": "drafts_only_human_approve_send",
    },
    {
        "security_boundary": "vulcano:sre",
        "code_name": "Vulcano",
        "domain": "Fleet SRE, Disk, Launchd & Healers",
        "primary_engines": ["remote_antigravity", "local_worker"],
        "default_host": "Pro/Mini",
        "legge5_mode": "healer_coordination_only",
    },
    {
        "security_boundary": "athena:team",
        "code_name": "Athena",
        "domain": "Team SLA, WA Triage & Leave Coverage",
        "primary_engines": ["kimi_claw", "local_worker"],
        "default_host": "Mini",
        "legge5_mode": "internal_notes_and_drafts_only",
    },
    {
        "security_boundary": "hermes:growth",
        "code_name": "Hermes",
        "domain": "Regulatory Pulse, News Room & SEO/GEO",
        "primary_engines": ["grokbot", "kimi_claw"],
        "default_host": "Cloud/Mini",
        "legge5_mode": "drafted_only_on_command",
    },
    {
        "security_boundary": "finance:ops",
        "code_name": "Finance",
        "domain": "Read-Only Reconciliation & Billing Queue",
        "primary_engines": ["remote_antigravity", "local_worker"],
        "default_host": "Mini",
        "legge5_mode": "read_only_human_accountant_only",
    },
)


def _is_human_staff(current_user: dict[str, Any]) -> bool:
    auth_method = str(current_user.get("auth_method") or "").strip().lower()
    email = str(current_user.get("email") or "").strip().lower()
    raw_uid = str(current_user.get("user_id") or current_user.get("id") or "").strip()
    role = current_user.get("role")
    return (
        auth_method in _HUMAN_AUTH_METHODS
        and is_human_team_member(role)
        and bool(email)
        and email not in _SERVICE_IDENTITIES
        and bool(raw_uid)
        and raw_uid.lower() not in _SERVICE_IDENTITIES
    )


def _require_heartbeat_writer_for_boundary(
    current_user: dict[str, Any],
    *,
    security_boundary: SecurityBoundary,
    state_user: dict[str, Any] | None = None,
) -> None:
    """Enforce credential-to-boundary isolation on POST /api/assistants/heartbeat.

    - Fleet-wide admins (``admin_key`` or human staff with role in
      ``_TRUSTED_FLEET_ADMIN_ROLES``) may write heartbeats across boundaries unless
      explicitly narrowed by ``allowed_boundaries`` / ``assistant_boundary``.
    - Boundary-scoped service tokens (``internal_key``) or non-admin team sessions
      MUST declare an explicit ``allowed_boundaries`` / ``assistant_boundary`` claim
      containing ``security_boundary``; cross-boundary or malformed claims return 403.
    - ``api_key`` and portal roles (``client`` / ``partner``) are always forbidden.
    """
    auth_method = str(current_user.get("auth_method") or "").strip().lower()
    has_allowed_claim = "allowed_boundaries" in current_user or (
        isinstance(state_user, dict) and "allowed_boundaries" in state_user
    )
    raw_allowed = current_user.get("allowed_boundaries")
    if raw_allowed is None and isinstance(state_user, dict):
        raw_allowed = state_user.get("allowed_boundaries")
    has_single_claim = "assistant_boundary" in current_user or (
        isinstance(state_user, dict) and "assistant_boundary" in state_user
    )
    raw_single = current_user.get("assistant_boundary")
    if raw_single is None and isinstance(state_user, dict):
        raw_single = state_user.get("assistant_boundary")

    explicit_boundaries: set[str] | None = None
    if has_allowed_claim:
        if (
            isinstance(raw_allowed, (list, tuple, set, frozenset))
            and len(raw_allowed) > 0
            and all(isinstance(item, str) and item.strip() for item in raw_allowed)
        ):
            explicit_boundaries = {item.strip().lower() for item in raw_allowed}
        else:
            # Fail closed on non-list, empty, or containing any non-string/blank member.
            explicit_boundaries = set()

    if has_single_claim:
        if isinstance(raw_single, str) and raw_single.strip():
            single_set = {raw_single.strip().lower()}
            explicit_boundaries = (
                single_set if explicit_boundaries is None else explicit_boundaries & single_set
            )
        else:
            # Fail closed if assistant_boundary is present but non-string/blank.
            explicit_boundaries = set()

    if auth_method == "admin_key":
        if explicit_boundaries is not None and security_boundary not in explicit_boundaries:
            raise HTTPException(
                status_code=403,
                detail=f"Credential is not authorized for boundary '{security_boundary}'.",
            )
        return

    if _is_human_staff(current_user):
        role = str(current_user.get("role") or "").strip().lower()
        if explicit_boundaries is not None:
            if security_boundary not in explicit_boundaries:
                raise HTTPException(
                    status_code=403,
                    detail=f"Session is not authorized for boundary '{security_boundary}'.",
                )
            return
        if role in _TRUSTED_FLEET_ADMIN_ROLES:
            return
        raise HTTPException(
            status_code=403,
            detail="Only fleet-admin staff or boundary-scoped credentials may write heartbeats.",
        )

    if auth_method == "internal_key":
        if explicit_boundaries is not None and security_boundary in explicit_boundaries:
            return
        raise HTTPException(
            status_code=403,
            detail=(
                f"Boundary-scoped internal key must explicitly authorize '{security_boundary}' "
                "via allowed_boundaries / assistant_boundary."
            ),
        )

    raise HTTPException(
        status_code=403,
        detail="Assistants Control Board heartbeat requires authorized admin or boundary-scoped credential.",
    )


def _clean_single_line(value: Any, *, field_name: str, max_len: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    if any(ch in _FORBIDDEN_LINE_SEPS for ch in value):
        raise ValueError(f"{field_name} must be a single line without control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must be non-empty")
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} exceeds max length {max_len}")
    return cleaned


def _reject_pii_or_secret(value: str, *, field_name: str) -> str:
    """Reject emails, phone/NIK/NPWP/passport-like identifiers, and secret tokens."""
    if _EMAIL_RE.search(value):
        raise ValueError(f"{field_name} must not contain email addresses (non-PII telemetry only)")
    if _SECRET_TOKEN_RE.search(value):
        raise ValueError(f"{field_name} must not contain credentials or bearer tokens")
    if _PASSPORT_RE.search(value):
        raise ValueError(f"{field_name} must not contain passport-like identifiers")
    for match in _LONG_ID_OR_PHONE_RE.finditer(value):
        token = match.group(0)
        digits = sum(ch.isdigit() for ch in token)
        if (token.startswith("+") and digits >= 7) or digits >= 9:
            raise ValueError(
                f"{field_name} must not contain phone, NIK, NPWP, or numeric personal identifiers"
            )
    return value


class AssistantHeartbeatUpsert(BaseModel):
    """Non-PII operational heartbeat payload reported by any engine or local worker."""

    assistant_id: str = Field(..., min_length=2, max_length=64)
    display_name: str = Field(..., min_length=1, max_length=80)
    engine: AssistantEngine
    security_boundary: SecurityBoundary
    host: str = Field(..., min_length=1, max_length=64)
    status: HeartbeatStatus
    last_outcome: str | None = Field(default=None, max_length=160)
    actions_count: int = Field(default=0, ge=0, le=1_000_000)
    queue_depth: int = Field(default=0, ge=0, le=1_000_000)
    meta_json: dict[str, Any] = Field(default_factory=dict)

    @field_validator("assistant_id", mode="before")
    @classmethod
    def _validate_assistant_id(cls, value: Any) -> str:
        cleaned = _clean_single_line(value, field_name="assistant_id", max_len=64).lower()
        if not _ASSISTANT_ID_RE.fullmatch(cleaned):
            raise ValueError("assistant_id must match ^[a-z0-9][a-z0-9._:-]{1,63}$")
        return cleaned

    @field_validator("display_name", mode="before")
    @classmethod
    def _validate_display_name(cls, value: Any) -> str:
        cleaned = _clean_single_line(value, field_name="display_name", max_len=80)
        return _reject_pii_or_secret(cleaned, field_name="display_name")

    @field_validator("host", mode="before")
    @classmethod
    def _validate_host(cls, value: Any) -> str:
        cleaned = _clean_single_line(value, field_name="host", max_len=64)
        if not _HOST_RE.fullmatch(cleaned):
            raise ValueError("host contains invalid characters")
        return cleaned

    @field_validator("last_outcome", mode="before")
    @classmethod
    def _validate_outcome(cls, value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        cleaned = _clean_single_line(value, field_name="last_outcome", max_len=160)
        return _reject_pii_or_secret(cleaned, field_name="last_outcome")

    @field_validator("meta_json")
    @classmethod
    def _validate_meta_json(cls, value: dict[str, Any]) -> dict[str, str | int | bool]:
        if len(value) > _MAX_META_KEYS:
            raise ValueError(f"meta_json supports at most {_MAX_META_KEYS} keys")
        unknown_keys = sorted(k for k in value if k not in _ALLOWED_META_KEYS)
        if unknown_keys:
            raise ValueError(
                f"meta_json contains unsupported telemetry keys: {', '.join(unknown_keys)}"
            )
        sanitized: dict[str, str | int | bool] = {}
        for key, item in value.items():
            if key in _META_BOOL_KEYS:
                if not isinstance(item, bool):
                    raise ValueError(f"meta_json.{key} must be a boolean")
                sanitized[key] = item
            elif key in _META_INT_KEYS:
                if isinstance(item, bool) or not isinstance(item, int):
                    raise ValueError(f"meta_json.{key} must be an integer")
                if key == "exit_code":
                    if not (-128 <= item <= 255):
                        raise ValueError("meta_json.exit_code must be between -128 and 255")
                elif not (0 <= item <= _MAX_META_INT):
                    raise ValueError(f"meta_json.{key} must be between 0 and {_MAX_META_INT}")
                sanitized[key] = item
            else:
                if not isinstance(item, str):
                    raise ValueError(f"meta_json.{key} must be a string")
                cleaned = _clean_single_line(
                    item, field_name=f"meta_json.{key}", max_len=_MAX_META_STR_LEN
                )
                if key == "sha":
                    if (
                        not _SAFE_SHA_RE.fullmatch(cleaned)
                        or sum(ch.isdigit() for ch in cleaned) > 8
                    ):
                        raise ValueError("meta_json.sha must be a 7-12 char lowercase git hex SHA")
                elif not _SAFE_META_STR_RE.fullmatch(cleaned):
                    raise ValueError(f"meta_json.{key} contains invalid characters")
                sanitized[key] = _reject_pii_or_secret(cleaned, field_name=f"meta_json.{key}")
        encoded = json.dumps(sanitized, separators=(",", ":"), ensure_ascii=True)
        if len(encoded.encode("utf-8")) > _MAX_META_BYTES:
            raise ValueError(f"meta_json exceeds {_MAX_META_BYTES} bytes")
        return sanitized


class AssistantHeartbeatOut(BaseModel):
    assistant_id: str
    display_name: str
    engine: AssistantEngine
    security_boundary: SecurityBoundary
    host: str
    status: HeartbeatStatus
    last_run_at: str
    last_outcome: str | None = None
    actions_count: int
    queue_depth: int
    meta_json: dict[str, Any] = Field(default_factory=dict)
    is_stale: bool = False
    updated_at: str


def _iso(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _is_stale(ts: Any, now_utc: datetime) -> bool:
    if not isinstance(ts, datetime):
        return True
    ts_utc = ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)
    return (now_utc - ts_utc).total_seconds() > _STALE_HEARTBEAT_MINUTES * 60


def _serialize_heartbeat(row: Any, now_utc: datetime) -> AssistantHeartbeatOut:
    raw_meta = row["meta_json"]
    if isinstance(raw_meta, str):
        try:
            meta = json.loads(raw_meta)
        except Exception:
            meta = {}
    elif isinstance(raw_meta, dict):
        meta = dict(raw_meta)
    else:
        meta = {}
    return AssistantHeartbeatOut(
        assistant_id=str(row["assistant_id"]),
        display_name=str(row["display_name"]),
        engine=row["engine"],
        security_boundary=row["security_boundary"],
        host=str(row["host"]),
        status=row["status"],
        last_run_at=_iso(row["last_run_at"]) or "",
        last_outcome=row["last_outcome"],
        actions_count=int(row["actions_count"] or 0),
        queue_depth=int(row["queue_depth"] or 0),
        meta_json=meta,
        is_stale=_is_stale(row["last_run_at"], now_utc),
        updated_at=_iso(row["updated_at"]) or "",
    )


@router.post("/heartbeat", response_model=AssistantHeartbeatOut)
async def upsert_assistant_heartbeat(
    request: Request,
    payload: AssistantHeartbeatUpsert = Body(...),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> AssistantHeartbeatOut:
    """Record a non-PII operational heartbeat keyed by (security_boundary, engine, assistant_id)."""
    state_user = getattr(request.state, "user", None)
    _require_heartbeat_writer_for_boundary(
        current_user,
        security_boundary=payload.security_boundary,
        state_user=state_user if isinstance(state_user, dict) else None,
    )
    now_utc = datetime.now(tz=timezone.utc)
    meta_serialized = json.dumps(payload.meta_json, separators=(",", ":"), ensure_ascii=True)
    try:
        async with db_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO assistant_heartbeats (
                    security_boundary, engine, assistant_id, display_name, host,
                    status, last_run_at, last_outcome, actions_count, queue_depth,
                    meta_json, updated_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, NOW(), $7, $8, $9, $10::jsonb, NOW())
                ON CONFLICT (security_boundary, engine, assistant_id) DO UPDATE SET
                    display_name = EXCLUDED.display_name,
                    host = EXCLUDED.host,
                    status = EXCLUDED.status,
                    last_run_at = NOW(),
                    last_outcome = EXCLUDED.last_outcome,
                    actions_count = EXCLUDED.actions_count,
                    queue_depth = EXCLUDED.queue_depth,
                    meta_json = EXCLUDED.meta_json,
                    updated_at = NOW()
                RETURNING *
                """,
                payload.security_boundary,
                payload.engine,
                payload.assistant_id,
                payload.display_name,
                payload.host,
                payload.status,
                payload.last_outcome,
                payload.actions_count,
                payload.queue_depth,
                meta_serialized,
            )
        return _serialize_heartbeat(row, now_utc)
    except HTTPException:
        raise
    except Exception as exc:
        raise handle_database_error(exc) from exc
