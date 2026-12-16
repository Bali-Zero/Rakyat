"""Visa Check homepage app — 6 endpoints.

POST /api/visa/check/start    → returns which branch the UI should show
POST /api/visa/clock          → persist Clock submission, return hash + timeline
POST /api/visa/clock/email    → hold up to 5 checkpoint reminders + send one confirmation e-mail (double opt-in)
POST /api/visa/match          → persist Match submission, return hash + recommendation
GET  /api/visa/clock/{hash}   → render Clock result
GET  /api/visa/match/{hash}   → render Match result

Nothing here recommends visas by ML — the decision tree is in
`backend.services.visa_check.match_tree`.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

import asyncpg
import jwt
from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, EmailStr, Field, field_validator

from backend.app.core.config import settings
from backend.app.dependencies import get_database_pool
from backend.app.utils.logging_utils import get_logger
from backend.services.lead_capture.source import LeadSource
from backend.services.lead_capture.whatsapp_deeplink import build_whatsapp_url
from backend.services.notifications.funnel_email.liveness import reminders_active
from backend.services.notifications.funnel_email.scheduler import (
    ConfirmationNotSent,
    subscribe_visa_clock,
)
from backend.services.pricing.pricing_service import PricingService
from backend.services.visa_check import (
    VisaCheckRepository,
    clock_timeline,
    estimate_match_cost,
    recommend_visa,
)
from backend.services.visa_check.catalogue import (
    VisaType,
)
from backend.services.visa_check.match_tree import BudgetBand, Purpose, WorkActivity
from backend.services.visa_engine.shadow import maybe_spawn_shadow_match

logger = get_logger(__name__)

_VISA_FUNNEL_JWT_TTL_SECONDS = 3600


def _issue_visa_funnel_jwt(check_hash: str) -> str:
    """Short-lived token that grants chat access for THIS wizard only."""
    now = datetime.now(timezone.utc)
    claims = {
        "sub": check_hash,
        "type": "visa_funnel",
        "iat": now,
        "exp": now + timedelta(seconds=_VISA_FUNNEL_JWT_TTL_SECONDS),
    }
    return jwt.encode(claims, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


router = APIRouter(prefix="/api/visa", tags=["visa-check"])


# Module-level PricingService — loads the JSON once at import time.
# If the load failed, we still respond but `estimated_cost_idr` is null.
_pricing = PricingService()


# ============================================================
# Pydantic models
# ============================================================


class BranchStartRequest(BaseModel):
    in_country_now: bool


class BranchStartResponse(BaseModel):
    branch: str  # "clock" | "match"


class ClockRequest(BaseModel):
    visa_type: VisaType
    entry_date: date
    in_country_now: bool = True
    client_fingerprint: str | None = Field(default=None, max_length=32)

    @field_validator("visa_type", mode="before")
    @classmethod
    def _normalize_legacy_visa_type(cls, v: Any) -> Any:
        # Backwards compatibility for cached clients/bookmarks still submitting
        # the retired pre-2024 "B211A" tourism code (replaced by C1).
        if isinstance(v, str) and v.strip().upper() == "B211A":
            return VisaType.C1.value
        return v

    @field_validator("entry_date")
    @classmethod
    def _entry_date_reasonable(cls, v: date) -> date:
        # Entry can be in the past (user is in country) but not > 6y ago
        # (supports 5-year E33/E33E stay permits), and not > 1 month in the future (form typos).
        today = date.today()
        if (today - v).days > 365 * 6:
            raise ValueError("entry_date too far in the past (>6 years)")
        if (v - today).days > 31:
            raise ValueError("entry_date cannot be more than 1 month in the future")
        return v


class ClockEmailOptInRequest(BaseModel):
    email: EmailStr = Field(..., max_length=320)
    app: Literal["visa_clock", "clock"] = "visa_clock"
    result_hash: str = Field(..., min_length=8, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("payload")
    @classmethod
    def _cap_payload_size(cls, v: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(v, default=str)) > 4096:
            raise ValueError("payload too large (>4KB)")
        return v


class ClockEmailOptInResponse(BaseModel):
    ok: bool = True
    # Reminder rows THIS request newly holds for confirmation. Rows already confirmed,
    # unsubscribed or past are not counted, so every nothing_to_confirm case answers 0.
    scheduled_count: int
    # "confirmation_sent", "confirmation_already_sent" or "nothing_to_confirm".
    confirmation: str = "nothing_to_confirm"


class ClockCheckpointPayload(BaseModel):
    label: str
    at: date
    title: str
    body: str


class ClockResponse(BaseModel):
    hash: str
    visa_type: VisaType
    entry_date: date
    expiry_date: date
    extensions_possible: int
    extension_days: int
    checkpoints: list[ClockCheckpointPayload]
    result_url: str
    session_jwt: str | None = None  # populated by POST, absent on GET
    reminders_active: bool = False  # the page offers e-mail reminders only when true


class MatchRequest(BaseModel):
    nationality: str = Field(..., min_length=2, max_length=3)
    purpose: Purpose
    duration_months: int = Field(..., ge=1, le=60)
    budget_band: BudgetBand
    expected_arrival_date: date | None = None
    client_fingerprint: str | None = Field(default=None, max_length=32)
    # Asked only for work purposes. EN "Is your work semi-independent, in the artistic or
    # sports field?" / ID "Apakah pekerjaan Anda semi-independen di bidang seni atau
    # olahraga?". True -> Impresariat KITAS (E23-FREELANCE) ranked first.
    semi_independent_arts_sports: bool | None = None

    @field_validator("nationality")
    @classmethod
    def _normalise_iso(cls, v: str) -> str:
        # The length bounds above run on the raw text: re-check after the
        # normalisation, or "  " would be stored as "" and offered visas, and a
        # ligature such as "ﬃ" would upper-case past VARCHAR(3) into a 500.
        v = v.strip().upper()
        if not (2 <= len(v) <= 3 and v.isascii() and v.isalpha()):
            raise ValueError("nationality must be a 2- or 3-letter country code")
        return v


class MatchResponse(BaseModel):
    hash: str
    recommended_visa: VisaType | None
    reason: str
    estimated_cost_idr: int | None
    cost_source: str | None
    processing_days: int | None
    pre_arrival_steps: list[str]
    alternatives: list[VisaType]
    referral_mode: bool
    result_url: str
    nationality: str
    purpose: str
    duration_months: int
    budget_band: str
    session_jwt: str | None = None  # populated by POST, absent on GET


# ============================================================
# Helpers
# ============================================================


def _processing_days(visa_type: VisaType) -> int:
    """Rough processing estimate for the result page; we don't persist it."""
    # Airport VOA / e-VOA (B1) and Visa-Free (A1) issue on arrival / within ~1 working day.
    code = visa_type.value if isinstance(visa_type, VisaType) else str(visa_type)
    if code in {"A1", "B1"}:
        return 1
    # Single-entry C-series and short-stay visit visas process in ~10 working days.
    # KITAS / multi-entry / yearly visas process in ~20–30 days.
    if visa_type in {
        VisaType.C1,
        VisaType.C2,
        VisaType.C6,
        VisaType.C7,
        VisaType.C7A,
        VisaType.C7B,
        VisaType.C18,
        VisaType.C22A,
    }:
        return 10
    return 25


# ============================================================
# Endpoints
# ============================================================


@router.post("/check/start", response_model=BranchStartResponse)
async def start_branch(payload: BranchStartRequest) -> BranchStartResponse:
    """Branch selector — dumb routing by the yes/no answer from the hero."""
    branch = "clock" if payload.in_country_now else "match"
    return BranchStartResponse(branch=branch)


@router.post("/clock", response_model=ClockResponse, status_code=201)
async def submit_clock(
    payload: ClockRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> ClockResponse:
    if not payload.in_country_now:
        # The UI should have redirected them to Match; guard anyway.
        raise HTTPException(
            status_code=400,
            detail="Clock is for people already in Indonesia. Use /api/visa/match.",
        )

    timeline = clock_timeline(visa_type=payload.visa_type, entry_date=payload.entry_date)

    repo = VisaCheckRepository(db_pool)
    try:
        saved = await repo.save_clock(
            visa_type=timeline.visa_type,
            entry_date=timeline.entry_date,
            expiry_date=timeline.expiry_date,
            extensions_possible=timeline.extensions_possible,
            extension_days=timeline.extension_days,
            client_fp=payload.client_fingerprint,
        )
    except (asyncpg.PostgresError, asyncpg.InterfaceError):
        logger.exception("visa_clock: DB insert failed")
        raise HTTPException(status_code=500, detail="Could not save timeline")

    return ClockResponse(
        hash=saved.hash,
        visa_type=saved.visa_type,
        entry_date=saved.entry_date,
        expiry_date=saved.expiry_date,
        extensions_possible=saved.extensions_possible,
        extension_days=saved.extension_days,
        checkpoints=[
            ClockCheckpointPayload(label=c.label, at=c.at, title=c.title, body=c.body)
            for c in timeline.checkpoints
        ],
        result_url=f"/visa/clock/{saved.hash}",
        session_jwt=_issue_visa_funnel_jwt(saved.hash),
        reminders_active=await reminders_active(db_pool),
    )


@router.post("/match", response_model=MatchResponse, status_code=201)
async def submit_match(
    payload: MatchRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> MatchResponse:
    result = recommend_visa(
        nationality=payload.nationality,
        purpose=payload.purpose,
        duration_months=payload.duration_months,
        budget_band=payload.budget_band,
        activity=(
            WorkActivity.SEMI_INDEPENDENT_ARTS_SPORTS
            if payload.semi_independent_arts_sports is True
            else None
        ),
    )

    cost: int | None = None
    cost_source: str | None = None
    if result.recommended_visa is not None:
        cost, cost_source = estimate_match_cost(
            visa_type=result.recommended_visa,
            pricing=_pricing,
        )

    repo = VisaCheckRepository(db_pool)
    try:
        saved = await repo.save_match(
            nationality=payload.nationality,
            purpose=payload.purpose.value,
            duration_months=payload.duration_months,
            budget_band=payload.budget_band.value,
            recommended_visa=result.recommended_visa,
            recommendation_reason=result.reason,
            pre_arrival_steps=result.pre_arrival_steps,
            alternatives=[v.value for v in result.alternatives],
            expected_arrival_date=payload.expected_arrival_date,
            estimated_cost_idr=cost,
            client_fp=payload.client_fingerprint,
        )
    except (asyncpg.PostgresError, asyncpg.InterfaceError):
        logger.exception("visa_match: DB insert failed")
        raise HTTPException(status_code=500, detail="Could not save match result")

    # STEP-6c SHADOW wiring: fire-and-forget audit re-evaluation through
    # the real visa_engine. Flag-gated (default OFF), never rendered, never
    # able to raise into this handler. See services/visa_engine/shadow.py.
    maybe_spawn_shadow_match(
        db_pool,
        nationality=payload.nationality,
        purpose=payload.purpose,
        duration_months=payload.duration_months,
        match_hash=saved.hash,
    )

    proc_days = _processing_days(result.recommended_visa) if result.recommended_visa else None

    return MatchResponse(
        hash=saved.hash,
        recommended_visa=saved.recommended_visa,
        reason=saved.recommendation_reason,
        estimated_cost_idr=saved.estimated_cost_idr,
        cost_source=cost_source,
        processing_days=proc_days,
        pre_arrival_steps=saved.pre_arrival_steps,
        alternatives=[VisaType(v) for v in saved.alternatives],
        referral_mode=result.referral_mode,
        result_url=f"/visa/match/{saved.hash}",
        nationality=saved.nationality,
        purpose=saved.purpose,
        duration_months=saved.duration_months,
        budget_band=saved.budget_band,
        session_jwt=_issue_visa_funnel_jwt(saved.hash),
    )


@router.post("/clock/email", response_model=ClockEmailOptInResponse)
async def subscribe_clock_email(
    payload: ClockEmailOptInRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> ClockEmailOptInResponse:
    """Hold up to 5 checkpoint reminders (D-60/30/14/7/1) and send one confirmation e-mail.

    Nothing is sent until the address owner confirms through the signed link (double opt-in).
    """
    repo = VisaCheckRepository(db_pool)
    try:
        saved = await repo.load_clock(payload.result_hash)
    except (asyncpg.PostgresError, asyncpg.InterfaceError):
        logger.exception("visa_clock_email: DB lookup failed")
        raise HTTPException(status_code=500, detail="Could not schedule reminders")

    if not saved:
        raise HTTPException(status_code=404, detail="Visa check not found")

    # Recompute from inclusive Day-1 timeline (matching get_clock) so pre-deploy rows
    # stay consistent with their checkpoints.
    timeline = clock_timeline(visa_type=saved.visa_type, entry_date=saved.entry_date)

    whatsapp_url = build_whatsapp_url(
        source=LeadSource.VISA_CLOCK,
        context_lines=[
            ("Visa", saved.visa_type.value),
            ("Entry date", saved.entry_date.isoformat()),
            ("Expiry date", timeline.expiry_date.isoformat()),
        ],
        result_hash=saved.hash,
        lead_intent_id=f"clock_{saved.hash}",
    )

    try:
        scheduled = await subscribe_visa_clock(
            email=str(payload.email),
            visa_type=saved.visa_type.value,
            entry_date=saved.entry_date,
            expiry_date=timeline.expiry_date,
            result_hash=saved.hash,
            whatsapp_url=whatsapp_url,
            pool=db_pool,
        )
    except ConfirmationNotSent:
        # The reminders stay held and the claim is given back, so the form can retry.
        raise HTTPException(status_code=502, detail="Could not send the confirmation email")
    except (asyncpg.PostgresError, asyncpg.InterfaceError):
        # Law 2: never log email or request payload values.
        logger.exception("visa_clock_email: DB upsert failed")
        raise HTTPException(status_code=500, detail="Could not schedule reminders")

    return ClockEmailOptInResponse(
        ok=True,
        scheduled_count=getattr(scheduled, "held_count", len(scheduled)),
        confirmation=getattr(scheduled, "confirmation", "nothing_to_confirm"),
    )


@router.get("/clock/{hash}", response_model=ClockResponse)
async def get_clock(
    hash: str = Path(..., min_length=8, max_length=20),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> ClockResponse:
    repo = VisaCheckRepository(db_pool)
    saved = await repo.load_clock(hash)
    if not saved:
        raise HTTPException(status_code=404, detail="Visa check not found")
    await repo.bump_view_count(hash)

    timeline = clock_timeline(visa_type=saved.visa_type, entry_date=saved.entry_date)
    return ClockResponse(
        hash=saved.hash,
        visa_type=saved.visa_type,
        entry_date=saved.entry_date,
        # Recompute from inclusive Day-1 timeline so pre-deploy rows stored as
        # entry_date + duration_days stay consistent with their checkpoints.
        expiry_date=timeline.expiry_date,
        extensions_possible=saved.extensions_possible,
        extension_days=saved.extension_days,
        checkpoints=[
            ClockCheckpointPayload(label=c.label, at=c.at, title=c.title, body=c.body)
            for c in timeline.checkpoints
        ],
        result_url=f"/visa/clock/{saved.hash}",
        # Same rationale as get_match: result page loads via GET, needs
        # a JWT to authenticate chat.
        session_jwt=_issue_visa_funnel_jwt(saved.hash),
        reminders_active=await reminders_active(db_pool),
    )


@router.get("/match/{hash}", response_model=MatchResponse)
async def get_match(
    hash: str = Path(..., min_length=8, max_length=20),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> MatchResponse:
    repo = VisaCheckRepository(db_pool)
    saved = await repo.load_match(hash)
    if not saved:
        raise HTTPException(status_code=404, detail="Visa check not found")
    await repo.bump_view_count(hash)

    proc_days = _processing_days(saved.recommended_visa) if saved.recommended_visa else None
    return MatchResponse(
        hash=saved.hash,
        recommended_visa=saved.recommended_visa,
        reason=saved.recommendation_reason,
        estimated_cost_idr=saved.estimated_cost_idr,
        cost_source=None,  # not persisted; rebuildable if needed
        processing_days=proc_days,
        pre_arrival_steps=saved.pre_arrival_steps,
        alternatives=[VisaType(v) for v in saved.alternatives],
        referral_mode=(saved.recommended_visa is None),
        result_url=f"/visa/match/{saved.hash}",
        # Re-issue a fresh JWT so the result page (shareable URL, loaded
        # via GET) can authenticate chat requests. The hash is already
        # the public token to access this row; JWT confirms the caller
        # has the hash within 1h. No additional info leak vs the URL.
        session_jwt=_issue_visa_funnel_jwt(saved.hash),
        nationality=saved.nationality,
        purpose=saved.purpose,
        duration_months=saved.duration_months,
        budget_band=saved.budget_band,
    )
