"""Assistants Control Board & Read-Only Finance Queue Router (Wave 3A).

Provides a unified, engine-agnostic control plane across all 6 security
boundaries and 4 engines (DOT OpenAI, Remote Antigravity, GrokBot, Kimi Claw)
under strict Legge 5 and Builder Contract §4:
- ``POST /api/assistants/heartbeat``: accepts non-PII operational telemetry
  from trusted service keys (``admin_key`` / ``internal_key``) or authenticated
  human staff JWT sessions. Rejects ``api_key`` and portal roles with HTTP 403.
- ``GET /api/assistants/control-board``: read-only fleet status across all 6
  canonical boundaries + global ``client_outbound_drafts`` queue summary +
  read-only Finance summary counters.
- ``GET /api/assistants/finance-queue``: STRICTLY READ-ONLY queue of unpaid
  ``sending_invoice`` practices and ``unmatched`` ``bank_transactions``
  (``credit`` / ``debit``). Zero accounting-mutation endpoints exist here;
  human accountants exclusively confirm or justify inside ``/accounting``.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Literal

import asyncpg
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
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
FinanceDirectionFilter = Literal["all", "credit", "debit"]

_ASSISTANT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._:-]{1,63}$")
_HOST_RE = re.compile(r"^[a-zA-Z0-9._:-]{1,64}$")
_FORBIDDEN_LINE_SEPS = frozenset("\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029\x00")
_HUMAN_AUTH_METHODS = frozenset({"jwt_header", "jwt_cookie"})
_TRUSTED_FLEET_ADMIN_ROLES = frozenset({"admin", "founder", "board", "superadmin", "owner"})
_TRUSTED_HEARTBEAT_SERVICE_METHODS = frozenset({"admin_key", "internal_key"})
_SERVICE_IDENTITIES = frozenset({"admin", "admin@internal", "wa-mirror-internal"})
_STALE_HEARTBEAT_MINUTES = 60
_MAX_META_KEYS = 16
_MAX_META_BYTES = 2048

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
      explicitly narrowed by ``allowed_boundaries``.
    - Boundary-scoped service tokens (``internal_key``) or non-admin team sessions
      MUST declare an explicit ``allowed_boundaries`` / ``assistant_boundary`` claim
      containing ``security_boundary``; cross-boundary writes return HTTP 403.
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


def _require_staff_or_trusted_service(
    current_user: dict[str, Any],
) -> None:
    """Allow authenticated human staff JWT or admin_key; forbid api_key, internal_key & portal roles."""
    if _is_human_staff(current_user):
        return
    auth_method = str(current_user.get("auth_method") or "").strip().lower()
    if auth_method == "admin_key":
        return
    raise HTTPException(
        status_code=403,
        detail="Assistants Control Board requires authenticated human staff or trusted admin session.",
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


class AssistantHeartbeatUpsert(BaseModel):
    """Non-PII operational heartbeat payload reported by any engine or local worker."""

    assistant_id: str = Field(..., min_length=2, max_length=64)
    display_name: str = Field(..., min_length=1, max_length=80)
    engine: AssistantEngine
    security_boundary: SecurityBoundary
    host: str = Field(..., min_length=1, max_length=64)
    status: HeartbeatStatus
    last_outcome: str | None = Field(default=None, max_length=240)
    actions_count: int = Field(default=0, ge=0, le=1_000_000)
    queue_depth: int = Field(default=0, ge=0, le=1_000_000)
    meta_json: dict[str, str | int | float | bool | None] = Field(default_factory=dict)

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
        return _clean_single_line(value, field_name="display_name", max_len=80)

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
        return _clean_single_line(value, field_name="last_outcome", max_len=240)

    @field_validator("meta_json")
    @classmethod
    def _validate_meta_json(
        cls, value: dict[str, str | int | float | bool | None]
    ) -> dict[str, str | int | float | bool | None]:
        if len(value) > _MAX_META_KEYS:
            raise ValueError(f"meta_json supports at most {_MAX_META_KEYS} keys")
        encoded = json.dumps(value, separators=(",", ":"), ensure_ascii=True)
        if len(encoded.encode("utf-8")) > _MAX_META_BYTES:
            raise ValueError(f"meta_json exceeds {_MAX_META_BYTES} bytes")
        return value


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


@router.get("/control-board", response_model=AssistantsControlBoardOut)
async def get_assistants_control_board(
    drafts_limit: int = Query(default=20, ge=1, le=50),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> AssistantsControlBoardOut:
    """Unified multi-engine Control Board (6 boundaries x 4 engines, drafts inbox, Finance summary)."""
    _require_staff_or_trusted_service(current_user)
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
    """Strictly read-only Finance pre-match & unpaid-invoice queue (Legge 5)."""
    _require_staff_or_trusted_service(current_user)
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
