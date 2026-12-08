"""Assistants Control Board & Read-Only Finance Queue Router (Wave 3A-1 + 3A-2).

Provides the engine-agnostic, boundary-isolated operational control plane
across all 6 canonical security boundaries and 4 engines (DOT OpenAI, Remote
Antigravity, GrokBot, Kimi Claw, plus local workers) under strict Legge 5 and
Builder Contract §4:
- ``POST /api/assistants/heartbeat``: accepts non-PII operational telemetry
  keyed by composite PK ``(security_boundary, engine, assistant_id)``.
  Enforces credential-to-boundary isolation fail-closed across ``admin_key``,
  ``internal_key``, and signed human JWT sessions.
- ``GET /api/assistants/control-board``: CRM-admin read-only fleet status
  across all 6 canonical boundaries + global ``client_outbound_drafts`` summary
  + read-only Finance summary counters.
- ``GET /api/assistants/finance-queue``: CRM-admin STRICTLY READ-ONLY queue of
  unpaid ``sending_invoice`` practices and ``unmatched`` ``bank_transactions``
  (``credit`` / ``debit``). Zero accounting-mutation endpoints exist here;
  human accountants exclusively act in ``/accounting``.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, datetime, timezone
from typing import Any, Literal

import asyncpg
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator, model_validator

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.utils.crm_utils import is_crm_admin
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
FinanceDirectionFilter = Literal["all", "credit", "debit"]
DuxCardTier = Literal["critical", "discretionary", "advisory"]
DuxTargetBoundary = Literal[
    "narsil:eng",
    "naga:ops",
    "vulcano:sre",
    "athena:team",
    "hermes:growth",
    "finance:ops",
    "all",
]
DuxFeedbackValue = Literal["useful", "noise"]
DuxFeedbackFilter = Literal["all", "unrated", "useful", "noise"]

_DUX_CARD_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._:-]{2,95}$")
_DUX_CARD_DATE_PREFIX_RE = re.compile(
    r"^dux-(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])-(.+)$"
)
_DUX_HASH_RE = re.compile(r"^[a-f0-9]{64}$")
_DUX_EMAIL_RE = re.compile(
    r'(?:"(?:\\.|[^"\\\r\n]){1,64}"|[A-Za-z0-9._%+-]+)@(?:[A-Za-z0-9.-]+\.[A-Za-z]{2,}|\[[0-9a-fA-F:.]+\])'
)
_DUX_SECRET_TOKEN_RE = re.compile(
    r"(?:(?<![A-Za-z0-9])(?i:sk-)[A-Za-z0-9_-]{10,}|(?<![A-Za-z0-9])(?i:gh[pousr]_)[A-Za-z0-9_-]{10,}|(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_-]{10,}|(?<![A-Za-z0-9])AKIA[0-9A-Z]{16}|(?i:bearer)\s+\S+|eyJ[A-Za-z0-9_-]{10,}|AIza[A-Za-z0-9_-]{10,}|(?<![A-Za-z0-9])(?i:xox[baprs]-)[A-Za-z0-9-]{10,})"
)
_DUX_PASSPORT_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{1,32}[-\s_.]?\d{6,12}(?![A-Za-z0-9])")
_DUX_LONG_ID_OR_PHONE_RE = re.compile(
    r"(?:\+[\s(\[]*\d[\d\s()\[\]{}/._-]{5,}\d|(?<!\d)\d[\d\s()\[\]{}/._-]{7,}\d(?!\d))"
)
_DUX_EXACT_DATE_HOUR_RE = re.compile(
    r"^(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01]) (?:[01]\d|2[0-3])$"
)
_DUX_EXACT_TS_MIN_SUFFIX_RE = re.compile(
    r"^:[0-5]\d(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?(?![\d.\-(+\[{_/])"
)
_DUX_MIN_SHADOW_DAYS = 7
_DUX_MIN_RATED_CARDS = 10
_DUX_USEFUL_THRESHOLD = 0.70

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
_STALE_GRACE_SECONDS = 300
_MAX_STALE_WINDOW_SECONDS = 172_800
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


def _require_control_board_admin(current_user: dict[str, Any]) -> None:
    """Gate cross-client control board and finance queue to CRM admins or trusted admin_key.

    Matches ``accounting.py:_require_accounting_access`` (``is_crm_admin``) so non-admin
    team roles, portal sessions, ``api_key``, and ``internal_key`` fail closed with 403.
    """
    auth_method = str(current_user.get("auth_method") or "").strip().lower()
    if auth_method == "admin_key":
        return
    if _is_human_staff(current_user) and is_crm_admin(current_user):
        return
    raise HTTPException(
        status_code=403,
        detail="Assistants Control Board access denied — CRM admin role required.",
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


def _is_stale(ts: Any, now_utc: datetime, meta: dict[str, Any] | None = None) -> bool:
    if not isinstance(ts, datetime):
        return True
    ts_utc = ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)
    threshold_s = _STALE_HEARTBEAT_MINUTES * 60
    if isinstance(meta, dict):
        cadence = meta.get("cadence_sec")
        if isinstance(cadence, int) and not isinstance(cadence, bool) and cadence > 0:
            threshold_s = min(
                _MAX_STALE_WINDOW_SECONDS,
                max(_STALE_HEARTBEAT_MINUTES * 60, cadence * 2 + _STALE_GRACE_SECONDS),
            )
    return (now_utc - ts_utc).total_seconds() > threshold_s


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
        is_stale=_is_stale(row["last_run_at"], now_utc, meta),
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


class BoundaryBoardEntry(BaseModel):
    security_boundary: SecurityBoundary
    code_name: str
    domain: str
    primary_engines: list[AssistantEngine]
    default_host: str
    legge5_mode: str
    live_status: str
    is_stale: bool
    workers: list[AssistantHeartbeatOut] = Field(default_factory=list)


class DraftBoardItem(BaseModel):
    id: int
    client_id: int
    client_name: str | None = None
    practice_id: int | None = None
    channel: str
    language: str
    owner_team: str | None = None
    status: str
    created_by: str
    created_at: str


class DraftsQueueSummary(BaseModel):
    total_actionable: int
    by_status: dict[str, int]
    by_team: dict[str, int]
    recent_actionable: list[DraftBoardItem]


class FinanceReadOnlySummary(BaseModel):
    read_only: bool = True
    unpaid_practices_count: int
    unmatched_credit_count: int
    unmatched_credit_idr: int
    unmatched_debit_count: int
    unmatched_debit_idr: int


class AssistantsControlBoardOut(BaseModel):
    generated_at: str
    engines_supported: list[AssistantEngine]
    boundaries: list[BoundaryBoardEntry]
    drafts_summary: DraftsQueueSummary
    finance_summary: FinanceReadOnlySummary
    legge5_notice: str


class FinancePracticeItem(BaseModel):
    practice_id: int
    client_id: int
    client_name: str | None = None
    practice_type: str | None = None
    status: str
    payment_status: str | None = None
    quoted_price_idr: float | None = None
    paid_amount_idr: float | None = None
    assigned_to: str | None = None
    has_active_draft: bool = False
    updated_at: str | None = None


class FinanceBankTxnItem(BaseModel):
    id: int
    txn_date: str | None = None
    direction: str
    amount_idr: int
    bank_account_id: str | None = None
    description: str | None = None
    reconciled_status: str


class FinanceReadOnlyQueueOut(BaseModel):
    generated_at: str
    read_only: bool = True
    legge5_notice: str
    summary: FinanceReadOnlySummary
    unpaid_practices: list[FinancePracticeItem]
    unmatched_transactions: list[FinanceBankTxnItem]


async def _fetch_finance_summary(conn: asyncpg.Connection) -> FinanceReadOnlySummary:
    unpaid_count = await conn.fetchval(
        """
        SELECT COUNT(*)
        FROM practices p
        JOIN clients c ON c.id = p.client_id AND c.deleted_at IS NULL
        WHERE p.status = 'sending_invoice'
          AND COALESCE(p.payment_status, 'unpaid') != 'paid'
        """
    )
    bank_rows = await conn.fetch(
        """
        SELECT direction,
               COUNT(*) AS cnt,
               COALESCE(SUM(amount_idr), 0) AS total_idr
        FROM bank_transactions
        WHERE reconciled_status = 'unmatched'
        GROUP BY direction
        """
    )
    credit_cnt = 0
    credit_idr = 0
    debit_cnt = 0
    debit_idr = 0
    for row in bank_rows:
        direction = str(row["direction"] or "").lower()
        if direction == "credit":
            credit_cnt = int(row["cnt"] or 0)
            credit_idr = int(row["total_idr"] or 0)
        elif direction == "debit":
            debit_cnt = int(row["cnt"] or 0)
            debit_idr = int(row["total_idr"] or 0)
    return FinanceReadOnlySummary(
        read_only=True,
        unpaid_practices_count=int(unpaid_count or 0),
        unmatched_credit_count=credit_cnt,
        unmatched_credit_idr=credit_idr,
        unmatched_debit_count=debit_cnt,
        unmatched_debit_idr=debit_idr,
    )


@router.get("/control-board", response_model=AssistantsControlBoardOut)
async def get_assistants_control_board(
    drafts_limit: int = Query(default=20, ge=1, le=50),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> AssistantsControlBoardOut:
    """CRM-admin unified multi-engine Control Board (6 boundaries x 4 engines, drafts, Finance)."""
    _require_control_board_admin(current_user)
    now_utc = datetime.now(tz=timezone.utc)
    try:
        async with db_pool.acquire() as conn:
            hb_rows = await conn.fetch(
                """
                SELECT *
                FROM assistant_heartbeats
                ORDER BY security_boundary ASC, last_run_at DESC
                """
            )
            by_boundary: dict[str, list[AssistantHeartbeatOut]] = {}
            for hb_row in hb_rows:
                hb = _serialize_heartbeat(hb_row, now_utc)
                by_boundary.setdefault(hb.security_boundary, []).append(hb)

            boundaries: list[BoundaryBoardEntry] = []
            for spec in CANONICAL_ASSISTANTS:
                boundary_key = spec["security_boundary"]
                workers = by_boundary.get(boundary_key, [])
                if not workers:
                    live_status = "planned"
                    stale = False
                elif any(w.status == "degraded" for w in workers):
                    live_status = "degraded"
                    stale = all(w.is_stale for w in workers)
                elif any(w.status == "blocked" for w in workers):
                    live_status = "blocked"
                    stale = all(w.is_stale for w in workers)
                elif all(w.is_stale for w in workers):
                    live_status = "stale"
                    stale = True
                else:
                    live_status = workers[0].status
                    stale = False
                boundaries.append(
                    BoundaryBoardEntry(
                        security_boundary=boundary_key,
                        code_name=spec["code_name"],
                        domain=spec["domain"],
                        primary_engines=list(spec["primary_engines"]),
                        default_host=spec["default_host"],
                        legge5_mode=spec["legge5_mode"],
                        live_status=live_status,
                        is_stale=stale,
                        workers=workers,
                    )
                )

            draft_status_rows = await conn.fetch(
                """
                SELECT status, COUNT(*) AS cnt
                FROM client_outbound_drafts
                WHERE status IN (
                    'pending_review',
                    'send_failed',
                    'needs_reconciliation',
                    'queued',
                    'approved_sending'
                )
                GROUP BY status
                """
            )
            by_status: dict[str, int] = {
                "pending_review": 0,
                "needs_reconciliation": 0,
                "send_failed": 0,
                "queued": 0,
                "approved_sending": 0,
            }
            for row in draft_status_rows:
                st = str(row["status"])
                by_status[st] = int(row["cnt"] or 0)

            draft_team_rows = await conn.fetch(
                """
                SELECT COALESCE(owner_team, 'unassigned') AS team_key, COUNT(*) AS cnt
                FROM client_outbound_drafts
                WHERE status IN (
                    'pending_review',
                    'send_failed',
                    'needs_reconciliation',
                    'queued',
                    'approved_sending'
                )
                GROUP BY COALESCE(owner_team, 'unassigned')
                """
            )
            by_team = {str(r["team_key"]): int(r["cnt"] or 0) for r in draft_team_rows}

            recent_rows = await conn.fetch(
                """
                SELECT d.id, d.client_id, c.full_name AS client_name, d.practice_id,
                       d.channel, d.language, d.owner_team, d.status, d.created_by, d.created_at
                FROM client_outbound_drafts d
                LEFT JOIN clients c ON c.id = d.client_id AND c.deleted_at IS NULL
                WHERE d.status IN (
                    'pending_review',
                    'send_failed',
                    'needs_reconciliation',
                    'queued',
                    'approved_sending'
                )
                ORDER BY
                    CASE d.status
                        WHEN 'needs_reconciliation' THEN 1
                        WHEN 'pending_review' THEN 2
                        WHEN 'send_failed' THEN 3
                        WHEN 'queued' THEN 4
                        ELSE 5
                    END,
                    d.created_at DESC
                LIMIT $1
                """,
                drafts_limit,
            )
            recent_items = [
                DraftBoardItem(
                    id=int(r["id"]),
                    client_id=int(r["client_id"]),
                    client_name=r["client_name"],
                    practice_id=int(r["practice_id"]) if r["practice_id"] is not None else None,
                    channel=str(r["channel"]),
                    language=str(r["language"]),
                    owner_team=r["owner_team"],
                    status=str(r["status"]),
                    created_by=str(r["created_by"]),
                    created_at=_iso(r["created_at"]) or "",
                )
                for r in recent_rows
            ]

            finance_summary = await _fetch_finance_summary(conn)

        return AssistantsControlBoardOut(
            generated_at=now_utc.isoformat(),
            engines_supported=[
                "dot_openai",
                "remote_antigravity",
                "grokbot",
                "kimi_claw",
                "local_worker",
            ],
            boundaries=boundaries,
            drafts_summary=DraftsQueueSummary(
                total_actionable=sum(by_status.values()),
                by_status=by_status,
                by_team=by_team,
                recent_actionable=recent_items,
            ),
            finance_summary=finance_summary,
            legge5_notice=(
                "Legge 5 active: assistants never send external client messages or confirm "
                "accounting movements. Human staff approves drafts in /clients/{id} and "
                "reconciles transactions in /accounting."
            ),
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise handle_database_error(exc) from exc


@router.get("/finance-queue", response_model=FinanceReadOnlyQueueOut)
async def get_finance_readonly_queue(
    direction: FinanceDirectionFilter = Query(default="all"),
    limit: int = Query(default=25, ge=1, le=50),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> FinanceReadOnlyQueueOut:
    """Strictly read-only CRM-admin Finance pre-match & unpaid-invoice queue (Legge 5)."""
    _require_control_board_admin(current_user)
    now_utc = datetime.now(tz=timezone.utc)
    try:
        async with db_pool.acquire() as conn:
            summary = await _fetch_finance_summary(conn)

            practice_rows = await conn.fetch(
                """
                SELECT p.id AS practice_id,
                       p.client_id,
                       c.full_name AS client_name,
                       pt.name AS practice_type,
                       p.status,
                       p.payment_status,
                       COALESCE(p.actual_price, p.quoted_price) AS quoted_price_idr,
                       p.paid_amount AS paid_amount_idr,
                       p.assigned_to,
                       p.updated_at,
                       EXISTS (
                           SELECT 1
                           FROM client_outbound_drafts d
                           WHERE d.practice_id = p.id
                             AND d.status IN ('pending_review', 'queued', 'needs_reconciliation')
                       ) AS has_active_draft
                FROM practices p
                JOIN clients c ON c.id = p.client_id AND c.deleted_at IS NULL
                LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
                WHERE p.status = 'sending_invoice'
                  AND COALESCE(p.payment_status, 'unpaid') != 'paid'
                ORDER BY p.updated_at ASC NULLS FIRST
                LIMIT $1
                """,
                limit,
            )

            if direction == "all":
                txn_rows = await conn.fetch(
                    """
                    SELECT id, txn_date, direction, amount_idr, bank_account_id,
                           description, reconciled_status
                    FROM bank_transactions
                    WHERE reconciled_status = 'unmatched'
                    ORDER BY txn_date DESC NULLS LAST, id DESC
                    LIMIT $1
                    """,
                    limit,
                )
            else:
                txn_rows = await conn.fetch(
                    """
                    SELECT id, txn_date, direction, amount_idr, bank_account_id,
                           description, reconciled_status
                    FROM bank_transactions
                    WHERE reconciled_status = 'unmatched'
                      AND direction = $1
                    ORDER BY txn_date DESC NULLS LAST, id DESC
                    LIMIT $2
                    """,
                    direction,
                    limit,
                )

        unpaid_practices = [
            FinancePracticeItem(
                practice_id=int(r["practice_id"]),
                client_id=int(r["client_id"]),
                client_name=r["client_name"],
                practice_type=r["practice_type"],
                status=str(r["status"]),
                payment_status=r["payment_status"],
                quoted_price_idr=float(r["quoted_price_idr"])
                if r["quoted_price_idr"] is not None
                else None,
                paid_amount_idr=float(r["paid_amount_idr"])
                if r["paid_amount_idr"] is not None
                else None,
                assigned_to=r["assigned_to"],
                has_active_draft=bool(r["has_active_draft"]),
                updated_at=_iso(r["updated_at"]),
            )
            for r in practice_rows
        ]
        unmatched_txns = [
            FinanceBankTxnItem(
                id=int(r["id"]),
                txn_date=_iso(r["txn_date"]),
                direction=str(r["direction"] or ""),
                amount_idr=int(r["amount_idr"] or 0),
                bank_account_id=r["bank_account_id"],
                description=r["description"],
                reconciled_status=str(r["reconciled_status"] or ""),
            )
            for r in txn_rows
        ]
        return FinanceReadOnlyQueueOut(
            generated_at=now_utc.isoformat(),
            read_only=True,
            legge5_notice=(
                "Read-only Finance queue (Legge 5): no confirmation, justification, or "
                "outbound billing action is executed here. Human accountants act in /accounting "
                "or approve client drafts in /clients/{id}."
            ),
            summary=summary,
            unpaid_practices=unpaid_practices,
            unmatched_transactions=unmatched_txns,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise handle_database_error(exc) from exc


# ---------------------------------------------------------------------------
# Dux Shadow Meta-Orchestrator Command Deck (Fase 2)
# ---------------------------------------------------------------------------


def _reject_dux_pii_or_secret(value: str, *, field_name: str) -> str:
    """Reject emails (incl. quoted local-part), secrets, passports, and phone/NIK/NPWP runs without masking.

    Only exempts a greedy `_DUX_LONG_ID_OR_PHONE_RE` match when the ENTIRE matched
    token is an exact standalone `YYYY-MM-DD HH` immediately followed by `:MM`
    (optional `:SS(.frac)` and timezone) and not preceded by `+` or `-`.
    Any adjacent digit, `+`, `(`, `[`, or phone prefix is swallowed into `token` by
    the greedy regex, failing `_DUX_EXACT_DATE_HOUR_RE.fullmatch(token)`.
    """
    if _DUX_EMAIL_RE.search(value):
        raise ValueError(f"{field_name} must not contain email addresses (non-PII telemetry only)")
    if _DUX_SECRET_TOKEN_RE.search(value):
        raise ValueError(f"{field_name} must not contain credentials or bearer tokens")
    if _DUX_PASSPORT_RE.search(value):
        raise ValueError(f"{field_name} must not contain passport-like identifiers")
    for match in _DUX_LONG_ID_OR_PHONE_RE.finditer(value):
        token = match.group(0)
        digits = sum(ch.isdigit() for ch in token)
        if (token.startswith("+") and digits >= 7) or digits >= 9:
            if (
                _DUX_EXACT_DATE_HOUR_RE.fullmatch(token) is not None
                and _DUX_EXACT_TS_MIN_SUFFIX_RE.match(value[match.end() :]) is not None
                and (match.start() == 0 or value[match.start() - 1] not in "+-")
            ):
                continue
            raise ValueError(
                f"{field_name} must not contain phone, NIK, NPWP, or numeric personal identifiers"
            )
    return value


def _compute_dux_payload_hash(
    *,
    signal_key: str,
    tier: str,
    target_boundary: str,
    title: str,
    recommended_action: str,
    evidence_keys: list[str],
    tainted: bool,
) -> str:
    canonical = {
        "signal_key": str(signal_key),
        "tier": str(tier),
        "target_boundary": str(target_boundary),
        "title": str(title),
        "recommended_action": str(recommended_action),
        "evidence_keys": sorted(str(x) for x in evidence_keys),
        "tainted": bool(tainted),
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _parse_iso_day(value: str, *, field_name: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be an ISO YYYY-MM-DD date string")
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValueError(f"{field_name} must be YYYY-MM-DD") from exc


def _parse_iso_timestamp(value: str, *, field_name: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be an ISO timestamp string")
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO-8601 timestamp") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class DuxDecisionCardSyncIn(BaseModel):
    card_id: str
    utc_day: str
    created_at: str
    signal_key: str
    tier: DuxCardTier
    target_boundary: DuxTargetBoundary
    title: str
    recommended_action: str
    reason: str
    evidence_keys: list[str] = Field(default_factory=list, max_length=16)
    tainted: bool = False
    payload_hash: str
    brain_family: str
    shadow_only: Literal[True] = True
    touched_by_general: Literal[False] = False
    write_calls: Literal[0] = 0

    @field_validator("card_id")
    @classmethod
    def _validate_card_id(cls, value: str) -> str:
        cleaned = _clean_single_line(value, field_name="card_id", max_len=95)
        if not _DUX_CARD_ID_RE.fullmatch(cleaned):
            raise ValueError("card_id must match ^[a-z0-9][a-z0-9._:-]{2,95}$")
        date_match = _DUX_CARD_DATE_PREFIX_RE.fullmatch(cleaned)
        if date_match is not None:
            suffix = date_match.group(1)
            _reject_dux_pii_or_secret(suffix, field_name="card_id")
            return cleaned
        return _reject_dux_pii_or_secret(cleaned, field_name="card_id")

    @field_validator("utc_day")
    @classmethod
    def _validate_utc_day(cls, value: str) -> str:
        return _parse_iso_day(value, field_name="utc_day").isoformat()

    @field_validator("created_at")
    @classmethod
    def _validate_created_at(cls, value: str) -> str:
        return _parse_iso_timestamp(value, field_name="created_at").isoformat()

    @field_validator("signal_key")
    @classmethod
    def _validate_signal_key(cls, value: str) -> str:
        cleaned = _clean_single_line(value, field_name="signal_key", max_len=80)
        return _reject_dux_pii_or_secret(cleaned, field_name="signal_key")

    @field_validator("title")
    @classmethod
    def _validate_title(cls, value: str) -> str:
        cleaned = _clean_single_line(value, field_name="title", max_len=160)
        return _reject_dux_pii_or_secret(cleaned, field_name="title")

    @field_validator("recommended_action")
    @classmethod
    def _validate_recommended_action(cls, value: str) -> str:
        cleaned = _clean_single_line(value, field_name="recommended_action", max_len=240)
        return _reject_dux_pii_or_secret(cleaned, field_name="recommended_action")

    @field_validator("reason")
    @classmethod
    def _validate_reason(cls, value: str) -> str:
        cleaned = _clean_single_line(value, field_name="reason", max_len=280)
        return _reject_dux_pii_or_secret(cleaned, field_name="reason")

    @field_validator("brain_family")
    @classmethod
    def _validate_brain_family(cls, value: str) -> str:
        cleaned = _clean_single_line(value, field_name="brain_family", max_len=64)
        return _reject_dux_pii_or_secret(cleaned, field_name="brain_family")

    @field_validator("evidence_keys")
    @classmethod
    def _validate_evidence_keys(cls, values: list[str]) -> list[str]:
        out: list[str] = []
        for idx, item in enumerate(values):
            cleaned = _clean_single_line(item, field_name=f"evidence_keys[{idx}]", max_len=120)
            out.append(_reject_dux_pii_or_secret(cleaned, field_name=f"evidence_keys[{idx}]"))
        return out

    @field_validator("payload_hash")
    @classmethod
    def _validate_payload_hash(cls, value: str) -> str:
        cleaned = _clean_single_line(value, field_name="payload_hash", max_len=64).lower()
        if not _DUX_HASH_RE.fullmatch(cleaned):
            raise ValueError("payload_hash must be a 64-char lowercase hex SHA-256")
        return cleaned

    @model_validator(mode="after")
    def _verify_immutable_payload_hash(self) -> DuxDecisionCardSyncIn:
        expected = _compute_dux_payload_hash(
            signal_key=self.signal_key,
            tier=self.tier,
            target_boundary=self.target_boundary,
            title=self.title,
            recommended_action=self.recommended_action,
            evidence_keys=self.evidence_keys,
            tainted=self.tainted,
        )
        if self.payload_hash != expected:
            raise ValueError("payload_hash does not match canonical card fields")
        return self


class DuxDailyBriefSyncIn(BaseModel):
    wita_day: str
    generated_at: str
    brain_family: str
    status: HeartbeatStatus = "idle"
    pro_ok: bool | None = None
    pro_disk_free_gib: float | None = None
    pro_load_1m: float | None = None
    summary_markdown: str
    write_calls: Literal[0] = 0

    @field_validator("wita_day")
    @classmethod
    def _validate_wita_day(cls, value: str) -> str:
        return _parse_iso_day(value, field_name="wita_day").isoformat()

    @field_validator("generated_at")
    @classmethod
    def _validate_generated_at(cls, value: str) -> str:
        return _parse_iso_timestamp(value, field_name="generated_at").isoformat()

    @field_validator("brain_family")
    @classmethod
    def _validate_brief_brain(cls, value: str) -> str:
        cleaned = _clean_single_line(value, field_name="brain_family", max_len=64)
        return _reject_dux_pii_or_secret(cleaned, field_name="brain_family")

    @field_validator("pro_disk_free_gib", "pro_load_1m")
    @classmethod
    def _validate_nonneg_float(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if not math.isfinite(value) or value < 0:
            raise ValueError("numeric Pro telemetry must be finite and >= 0")
        return float(value)

    @field_validator("summary_markdown")
    @classmethod
    def _validate_summary_markdown(cls, value: str) -> str:
        if not isinstance(value, str) or "\x00" in value:
            raise ValueError("summary_markdown must be a UTF-8 string without NUL bytes")
        cleaned = value.strip()
        if not cleaned or len(cleaned) > 6000:
            raise ValueError("summary_markdown must be 1..6000 characters")
        return _reject_dux_pii_or_secret(cleaned, field_name="summary_markdown")


class DuxSyncIn(BaseModel):
    cards: list[DuxDecisionCardSyncIn] = Field(default_factory=list, max_length=50)
    daily_brief: DuxDailyBriefSyncIn | None = None


class DuxSyncOut(BaseModel):
    cards_synced: int
    brief_synced: bool
    ratings: dict[str, DuxFeedbackValue] = Field(default_factory=dict)


class DuxCardFeedbackIn(BaseModel):
    feedback: DuxFeedbackValue | None = None
    note: str | None = None

    @field_validator("note")
    @classmethod
    def _validate_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if any(ch in _FORBIDDEN_LINE_SEPS for ch in cleaned):
            raise ValueError("note must be a single line without control characters")
        if len(cleaned) > 240:
            raise ValueError("note exceeds max length 240")
        return _reject_dux_pii_or_secret(cleaned, field_name="note")


class DuxDecisionCardOut(BaseModel):
    card_id: str
    utc_day: str
    created_at: str
    signal_key: str
    tier: DuxCardTier
    target_boundary: DuxTargetBoundary
    title: str
    recommended_action: str
    reason: str
    evidence_keys: list[str]
    tainted: bool
    payload_hash: str
    brain_family: str
    shadow_only: bool
    touched_by_general: bool
    write_calls: int
    owner_feedback: DuxFeedbackValue | None = None
    owner_feedback_note: str | None = None
    rated_by: str | None = None
    rated_at: str | None = None
    updated_at: str


class DuxDailyBriefOut(BaseModel):
    wita_day: str
    generated_at: str
    brain_family: str
    status: str
    pro_ok: bool | None = None
    pro_disk_free_gib: float | None = None
    pro_load_1m: float | None = None
    summary_markdown: str
    write_calls: int
    updated_at: str


class DuxScorecardOut(BaseModel):
    total_cards: int
    rated_cards: int
    useful_cards: int
    noise_cards: int
    unrated_cards: int
    useful_ratio: float
    threshold: float = _DUX_USEFUL_THRESHOLD
    observed_days: int
    min_days: int = _DUX_MIN_SHADOW_DAYS
    min_rated_cards: int = _DUX_MIN_RATED_CARDS
    threshold_met: bool


class DuxCommandDeckOut(BaseModel):
    generated_at: str
    latest_brief: DuxDailyBriefOut | None = None
    cards: list[DuxDecisionCardOut]
    scorecard: DuxScorecardOut
    legge5_notice: str


def _serialize_dux_card(row: Any) -> DuxDecisionCardOut:
    raw_ev = row["evidence_keys"]
    if isinstance(raw_ev, str):
        try:
            parsed_ev = json.loads(raw_ev)
        except json.JSONDecodeError:
            parsed_ev = []
    elif isinstance(raw_ev, list):
        parsed_ev = raw_ev
    else:
        parsed_ev = []
    utc_day_raw = row["utc_day"]
    utc_day_str = utc_day_raw.isoformat() if hasattr(utc_day_raw, "isoformat") else str(utc_day_raw)
    return DuxDecisionCardOut(
        card_id=str(row["card_id"]),
        utc_day=utc_day_str,
        created_at=_iso(row["created_at"]) or "",
        signal_key=str(row["signal_key"]),
        tier=row["tier"],
        target_boundary=row["target_boundary"],
        title=str(row["title"]),
        recommended_action=str(row["recommended_action"]),
        reason=str(row["reason"]),
        evidence_keys=[str(x) for x in parsed_ev],
        tainted=bool(row["tainted"]),
        payload_hash=str(row["payload_hash"]),
        brain_family=str(row["brain_family"]),
        shadow_only=bool(row["shadow_only"]),
        touched_by_general=bool(row["touched_by_general"]),
        write_calls=int(row["write_calls"] or 0),
        owner_feedback=row["owner_feedback"],
        owner_feedback_note=row["owner_feedback_note"],
        rated_by=row["rated_by"],
        rated_at=_iso(row["rated_at"]),
        updated_at=_iso(row["updated_at"]) or "",
    )


def _serialize_dux_brief(row: Any) -> DuxDailyBriefOut:
    wita_day_raw = row["wita_day"]
    wita_day_str = (
        wita_day_raw.isoformat() if hasattr(wita_day_raw, "isoformat") else str(wita_day_raw)
    )
    return DuxDailyBriefOut(
        wita_day=wita_day_str,
        generated_at=_iso(row["generated_at"]) or "",
        brain_family=str(row["brain_family"]),
        status=str(row["status"]),
        pro_ok=row["pro_ok"],
        pro_disk_free_gib=float(row["pro_disk_free_gib"])
        if row["pro_disk_free_gib"] is not None
        else None,
        pro_load_1m=float(row["pro_load_1m"]) if row["pro_load_1m"] is not None else None,
        summary_markdown=str(row["summary_markdown"]),
        write_calls=int(row["write_calls"] or 0),
        updated_at=_iso(row["updated_at"]) or "",
    )


@router.post("/dux/sync", response_model=DuxSyncOut)
async def sync_dux_command_deck(
    payload: DuxSyncIn = Body(...),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> DuxSyncOut:
    """Sync read-only Mini Dux cards and daily brief to Rakyat DB while preserving admin ratings."""
    _require_control_board_admin(current_user)
    try:
        async with db_pool.acquire() as conn:
            for card in payload.cards:
                await conn.execute(
                    """
                    INSERT INTO dux_decision_cards (
                        card_id, utc_day, created_at, signal_key, tier, target_boundary,
                        title, recommended_action, reason, evidence_keys, tainted,
                        payload_hash, brain_family, shadow_only, touched_by_general,
                        write_calls, updated_at
                    )
                    VALUES (
                        $1, $2, $3, $4, $5, $6,
                        $7, $8, $9, $10::jsonb, $11,
                        $12, $13, TRUE, FALSE, 0, NOW()
                    )
                    ON CONFLICT (card_id) DO UPDATE SET
                        utc_day = EXCLUDED.utc_day,
                        created_at = EXCLUDED.created_at,
                        signal_key = EXCLUDED.signal_key,
                        tier = EXCLUDED.tier,
                        target_boundary = EXCLUDED.target_boundary,
                        title = EXCLUDED.title,
                        recommended_action = EXCLUDED.recommended_action,
                        reason = EXCLUDED.reason,
                        evidence_keys = EXCLUDED.evidence_keys,
                        tainted = EXCLUDED.tainted,
                        payload_hash = EXCLUDED.payload_hash,
                        brain_family = EXCLUDED.brain_family,
                        owner_feedback = CASE
                            WHEN dux_decision_cards.payload_hash = EXCLUDED.payload_hash
                            THEN dux_decision_cards.owner_feedback
                            ELSE NULL
                        END,
                        owner_feedback_note = CASE
                            WHEN dux_decision_cards.payload_hash = EXCLUDED.payload_hash
                            THEN dux_decision_cards.owner_feedback_note
                            ELSE NULL
                        END,
                        rated_by = CASE
                            WHEN dux_decision_cards.payload_hash = EXCLUDED.payload_hash
                            THEN dux_decision_cards.rated_by
                            ELSE NULL
                        END,
                        rated_at = CASE
                            WHEN dux_decision_cards.payload_hash = EXCLUDED.payload_hash
                            THEN dux_decision_cards.rated_at
                            ELSE NULL
                        END,
                        updated_at = NOW()
                    """,
                    card.card_id,
                    date.fromisoformat(card.utc_day),
                    _parse_iso_timestamp(card.created_at, field_name="created_at"),
                    card.signal_key,
                    card.tier,
                    card.target_boundary,
                    card.title,
                    card.recommended_action,
                    card.reason,
                    json.dumps(card.evidence_keys, ensure_ascii=True),
                    bool(card.tainted),
                    card.payload_hash,
                    card.brain_family,
                )

            brief_synced = False
            if payload.daily_brief is not None:
                brief = payload.daily_brief
                await conn.execute(
                    """
                    INSERT INTO dux_daily_briefs (
                        wita_day, generated_at, brain_family, status,
                        pro_ok, pro_disk_free_gib, pro_load_1m,
                        summary_markdown, write_calls, updated_at
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 0, NOW())
                    ON CONFLICT (wita_day) DO UPDATE SET
                        generated_at = EXCLUDED.generated_at,
                        brain_family = EXCLUDED.brain_family,
                        status = EXCLUDED.status,
                        pro_ok = EXCLUDED.pro_ok,
                        pro_disk_free_gib = EXCLUDED.pro_disk_free_gib,
                        pro_load_1m = EXCLUDED.pro_load_1m,
                        summary_markdown = EXCLUDED.summary_markdown,
                        updated_at = NOW()
                    """,
                    date.fromisoformat(brief.wita_day),
                    _parse_iso_timestamp(brief.generated_at, field_name="generated_at"),
                    brief.brain_family,
                    brief.status,
                    brief.pro_ok,
                    brief.pro_disk_free_gib,
                    brief.pro_load_1m,
                    brief.summary_markdown,
                )
                brief_synced = True

            rating_rows = await conn.fetch(
                """
                SELECT card_id, owner_feedback
                FROM dux_decision_cards
                WHERE owner_feedback IN ('useful', 'noise')
                ORDER BY updated_at DESC
                """
            )
            ratings: dict[str, DuxFeedbackValue] = {
                str(r["card_id"]): r["owner_feedback"]
                for r in rating_rows
                if r["owner_feedback"] in ("useful", "noise")
            }

        return DuxSyncOut(
            cards_synced=len(payload.cards),
            brief_synced=brief_synced,
            ratings=ratings,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise handle_database_error(exc) from exc


@router.get("/dux/deck", response_model=DuxCommandDeckOut)
async def get_dux_command_deck(
    feedback: DuxFeedbackFilter = Query(default="all"),
    limit: int = Query(default=50, ge=1, le=100),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> DuxCommandDeckOut:
    """CRM-admin read-only view of Dux Decision Cards, 7-day Risk Brief, and 70% scorecard."""
    _require_control_board_admin(current_user)
    now_utc = datetime.now(tz=timezone.utc)
    try:
        async with db_pool.acquire() as conn:
            brief_row = await conn.fetchrow(
                """
                SELECT *
                FROM dux_daily_briefs
                ORDER BY wita_day DESC
                LIMIT 1
                """
            )
            agg_row = await conn.fetchrow(
                """
                SELECT
                    COUNT(*) AS total_cards,
                    COUNT(*) FILTER (WHERE owner_feedback = 'useful') AS useful_cards,
                    COUNT(*) FILTER (WHERE owner_feedback = 'noise') AS noise_cards,
                    COUNT(DISTINCT utc_day) AS observed_days
                FROM dux_decision_cards
                """
            )
            if feedback == "all":
                card_rows = await conn.fetch(
                    """
                    SELECT *
                    FROM dux_decision_cards
                    ORDER BY created_at DESC, card_id ASC
                    LIMIT $1
                    """,
                    limit,
                )
            elif feedback == "unrated":
                card_rows = await conn.fetch(
                    """
                    SELECT *
                    FROM dux_decision_cards
                    WHERE owner_feedback IS NULL
                    ORDER BY created_at DESC, card_id ASC
                    LIMIT $1
                    """,
                    limit,
                )
            else:
                card_rows = await conn.fetch(
                    """
                    SELECT *
                    FROM dux_decision_cards
                    WHERE owner_feedback = $1
                    ORDER BY created_at DESC, card_id ASC
                    LIMIT $2
                    """,
                    feedback,
                    limit,
                )

        total_cards = int((agg_row or {}).get("total_cards") or 0)
        useful_cards = int((agg_row or {}).get("useful_cards") or 0)
        noise_cards = int((agg_row or {}).get("noise_cards") or 0)
        rated_cards = useful_cards + noise_cards
        unrated_cards = max(0, total_cards - rated_cards)
        observed_days = int((agg_row or {}).get("observed_days") or 0)
        useful_ratio = round(useful_cards / rated_cards, 4) if rated_cards > 0 else 0.0
        threshold_met = (
            observed_days >= _DUX_MIN_SHADOW_DAYS
            and rated_cards >= _DUX_MIN_RATED_CARDS
            and useful_ratio >= _DUX_USEFUL_THRESHOLD
        )

        return DuxCommandDeckOut(
            generated_at=now_utc.isoformat(),
            latest_brief=_serialize_dux_brief(brief_row) if brief_row is not None else None,
            cards=[_serialize_dux_card(r) for r in card_rows],
            scorecard=DuxScorecardOut(
                total_cards=total_cards,
                rated_cards=rated_cards,
                useful_cards=useful_cards,
                noise_cards=noise_cards,
                unrated_cards=unrated_cards,
                useful_ratio=useful_ratio,
                threshold=_DUX_USEFUL_THRESHOLD,
                observed_days=observed_days,
                min_days=_DUX_MIN_SHADOW_DAYS,
                min_rated_cards=_DUX_MIN_RATED_CARDS,
                threshold_met=threshold_met,
            ),
            legge5_notice=(
                "Dux v1 Shadow Advisor (Legge 5): cards are strictly advisory (write_calls=0, "
                "touched_by_general=false). Human admin feedback (useful/noise) calibrates the "
                "70% readiness gate before any operational authority is granted."
            ),
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise handle_database_error(exc) from exc


@router.post("/dux/cards/{card_id}/feedback", response_model=DuxDecisionCardOut)
async def rate_dux_decision_card(
    card_id: str,
    payload: DuxCardFeedbackIn = Body(...),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> DuxDecisionCardOut:
    """Record CRM-admin useful/noise rating on one Dux Shadow Decision Card."""
    _require_control_board_admin(current_user)
    try:
        cleaned_id = DuxDecisionCardSyncIn._validate_card_id(card_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    rated_by = (
        str(current_user.get("email") or current_user.get("user_id") or "admin").strip()
        if payload.feedback is not None
        else None
    )
    try:
        async with db_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                UPDATE dux_decision_cards
                SET owner_feedback = $2,
                    owner_feedback_note = $3,
                    rated_by = $4,
                    rated_at = CASE WHEN $2::text IS NOT NULL THEN NOW() ELSE NULL END,
                    updated_at = NOW()
                WHERE card_id = $1
                RETURNING *
                """,
                cleaned_id,
                payload.feedback,
                payload.note,
                rated_by,
            )
        if row is None:
            raise HTTPException(status_code=404, detail="Dux decision card not found.")
        return _serialize_dux_card(row)
    except HTTPException:
        raise
    except Exception as exc:
        raise handle_database_error(exc) from exc
