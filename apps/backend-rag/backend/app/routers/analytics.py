"""
Analytics API Router
Exposes historical analytics endpoints and unified dashboard for founder consumption.

Endpoints:
- POST /api/analytics/funnel-event           - Ingest funnel event (public, allowlisted — parity with funnel-view.ts)
- GET /api/analytics/dashboard               - Unified analytics dashboard (cached)
- GET /api/analytics/completion-rates
- GET /api/analytics/response-times
- GET /api/analytics/sla-compliance
- GET /api/analytics/revenue
- GET /api/analytics/monthly-report/{year}/{month}
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from starlette.requests import ClientDisconnect

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps.database import get_database_pool as get_database_pool_dep
from backend.app.routers.lead_capture import _contains_nul, _LeadRoute, _unstorable_text
from backend.services.analytics.historical_analytics import (
    calculate_completion_rate,
    calculate_response_times,
    calculate_revenue_metrics,
    calculate_sla_compliance,
    generate_monthly_report,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

# ---------------------------------------------------------------------------
# F-19: Funnel event ingest (public — no auth required)
# ---------------------------------------------------------------------------

# Kept in strict parity with packages/core/analytics/funnel-view.ts
# (FUNNEL_EVENTS) and packages/core/analytics/funnel-app.ts (APP_EVENTS) —
# ALLOWED_EVENTS == FUNNEL_EVENTS ∪ APP_EVENTS, enforced bidirectionally by
# tests/app/routers/test_analytics_funnel_parity.py.
# MYTHOS D11: this list used to cover 14 of the 32 emitted events; the other
# 18 were silently dropped with {"ok": False, "reason": "unknown_event"}.
# MYTHOS B1 (IA-8): book_* scaffolding (the /book flow ships in B4) + the
# app_* tool-funnel taxonomy reconciled into the single backend allowlist.
FUNNEL_PAGE_EVENTS: frozenset[str] = frozenset(
    {
        # --- Visa Oracle ---
        "visa_quiz_completed",
        "visa_result_viewed",
        "visa_chat_question",
        "visa_whatsapp_cta",
        "visa_calling_block",
        # --- Home CTAs ---
        "home_whatsapp_cta",
        # --- Cross-funnel lead CTA ---
        # WhatsAppLeadButton (PR #1576); carries source=article|kbli_navigator|...
        # in its payload rather than a per-page event name. Mirrors the
        # FUNNEL_EVENTS entry in packages/core/analytics/funnel-view.ts so the
        # parity gate (test_analytics_funnel_parity) stays green.
        "lead_whatsapp_cta",
        # --- Funnel home-block CTAs ---
        "visa_cta_click",
        "visa_consult_click",
        "visa_search_submit",
        "visa_suggestion_click",
        # --- KBLI Navigator ---
        "kbli_code_viewed",
        "kbli_search",
        "kbli_chat_question",
        "kbli_whatsapp_cta",
        "kbli_cta_click",
        "kbli_consult_click",
        "kbli_search_submit",
        "kbli_suggestion_click",
        # --- Tax Intelligence ---
        "tax_dashboard_viewed",
        "tax_whatsapp_cta",
        "tax_cta_click",
        "tax_consult_click",
        "tax_search_submit",
        "tax_suggestion_click",
        # --- Property Map ---
        # MYTHOS D5: "property_cta_clicked" is the single canonical property
        # CTA-click event; there is deliberately NO "property_cta_click".
        "property_cta_clicked",
        "property_chat_question",
        "property_whatsapp_cta",
        "property_consult_click",
        "property_search_submit",
        "property_suggestion_click",
        # --- Hero Section CTAs ---
        "hero_cta_book_call",
        "hero_cta_read_dispatch",
        # --- Persona doors (MYTHOS B2, IA-1; B2R2 adds tax) ---
        # Homepage "Start where you are." doors;
        # payload: door = visa|company|tax|property.
        "persona_door_click",
        # --- Booked Consultation (MYTHOS IA-3 scaffolding, emission in B4) ---
        "book_viewed",
        "book_form_started",
        "book_form_submitted",
        "book_call_confirmed",
    }
)

FUNNEL_APP_EVENTS: frozenset[str] = frozenset(
    {
        "app_viewed",
        "app_branch_selected",
        "app_form_started",
        "app_form_submitted",
        "app_form_submit_failed",
        "app_wizard_step_completed",
        "app_wizard_abandoned",
        "app_result_viewed",
        "app_cta_clicked",
        "app_whatsapp_handoff",
        "app_share_clicked",
        "app_pdf_downloaded",
        "app_email_subscribed",
    }
)

ALLOWED_EVENTS: frozenset[str] = FUNNEL_PAGE_EVENTS | FUNNEL_APP_EVENTS

# ---------------------------------------------------------------------------
# MYTHOS §6 guardrail: PII scrub on funnel payloads before storage.
# Scrub, don't drop — fail-safe for data, fail-closed for PII.
# ---------------------------------------------------------------------------

# Email shape: a run of `[A-Za-z0-9._%+-]` (the local part), `@`, a run of `[A-Za-z0-9.-]` (the
# domain), then a `.` and two or more letters. It is found by `_scrub_emails`, one forward pass, not by
# a regular expression: tried at every start of a long run with no `@`, the expression read the rest
# of the run each time, so one long string in a public payload held the event loop for seconds.
_PII_EMAIL_LOCAL_RUN_RE = re.compile(r"[A-Za-z0-9._%+-]+")
_PII_EMAIL_DOMAIN_RUN_RE = re.compile(r"[A-Za-z0-9.-]*")
_PII_EMAIL_LETTERS_RE = re.compile(r"[A-Za-z]*")
# Phone-like: optional +, digit, 6+ of digits/spaces/().-, ending on a digit
# (e.g. "+62 812 3456 7890") — anchoring the end on a digit keeps trailing
# whitespace/punctuation out of the redaction.
_PII_PHONE_RE = re.compile(r"\+?\d[\d\s().-]{6,}\d")
_PII_REDACTED = "[redacted]"


def _scrub_emails(value: str) -> str:
    """Replace each address: the text `[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}` would give.

    Every start inside a run of local-part characters reaches the same `@` (or the same absence of
    one), so the run is judged once. The domain is the run after the `@`; the address ends after the
    last `.` in it (not its first character) followed by two letters, and after all the letters that
    follow that `.`. The next search starts where the address ended, as a substitution would.
    """
    if "@" not in value:
        return value
    pieces: list[str] = []
    done = pos = 0
    while (local := _PII_EMAIL_LOCAL_RUN_RE.search(value, pos)) is not None:
        at = local.end()
        if value[at : at + 1] != "@":
            pos = at
            continue
        domain_end = _PII_EMAIL_DOMAIN_RUN_RE.match(value, at + 1).end()  # type: ignore[union-attr]
        end = -1
        dot = value.rfind(".", at + 2, domain_end)
        while dot != -1:
            letters_end = _PII_EMAIL_LETTERS_RE.match(value, dot + 1).end()  # type: ignore[union-attr]
            if letters_end - dot > 2:
                end = letters_end
                break
            dot = value.rfind(".", at + 2, dot)
        if end == -1:
            pos = at + 1
            continue
        pieces.append(value[done : local.start()])
        pieces.append(_PII_REDACTED)
        done = pos = end
    if not pieces:
        return value
    pieces.append(value[done:])
    return "".join(pieces)


def _scrub_pii_string(value: str) -> str:
    """Redact email and phone-like substrings; leave the rest intact."""
    # Email first: an address's digit run could otherwise partially match the
    # phone pattern and leave a recognizable fragment behind.
    value = _scrub_emails(value)
    return _PII_PHONE_RE.sub(_PII_REDACTED, value)


def scrub_pii(value: Any) -> Any:
    """Recursively scrub PII (emails, phone-like numbers) from payload values.

    Strings are scrubbed in place (substring redaction, not dropped);
    dicts/lists are walked; every other type passes through unchanged.
    """
    if isinstance(value, str):
        return _scrub_pii_string(value)
    if isinstance(value, dict):
        return {k: scrub_pii(v) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub_pii(v) for v in value]
    return value


def is_storable_json(value: Any) -> bool:
    """False when PostgreSQL cannot store the value inside a jsonb text parameter.

    Covers what ``json.dumps`` alone misses: NUL and lone UTF-16 surrogates in
    keys or values (recursive, via the lead_capture helpers) make text/jsonb
    parameters untranslatable, while NaN/Infinity serialize but fail the
    server's jsonb parse. A value nested too deep to walk is refused too.
    Shared with the funnel session route.
    """
    try:
        if _contains_nul(value):
            return False
        json.dumps(value, allow_nan=False)
    except (ValueError, RecursionError):
        return False
    return True


def storable_text(value: str | None) -> str | None:
    """Return the text as it is; refuse a NUL or an unpaired surrogate, which PostgreSQL cannot store."""
    if value is not None and _unstorable_text(value):
        raise ValueError("must not contain NUL or unpaired surrogate characters")
    return value


class FunnelEvent(BaseModel):
    session_id: str = Field(min_length=32, max_length=64)
    event: str
    payload: dict[str, Any] = Field(default_factory=dict)
    # MYTHOS D3/D9 foundation: emitting hostname (window.location.hostname),
    # so denominators can be scoped to public hostnames (B2 reads this).
    hostname: str | None = Field(default=None, max_length=253)

    @field_validator("payload")
    @classmethod
    def _payload_must_be_storable(cls, v: dict[str, Any]) -> dict[str, Any]:
        if not is_storable_json(v):
            raise ValueError("payload must be JSON PostgreSQL can store")
        return v

    _text_must_be_storable = field_validator("session_id", "hostname")(storable_text)


# The funnel events are small: every producer (packages/core/analytics, apps/mouth/src/lib/analytics.ts)
# sends a few fixed fields and no free text (a search sends its length, not its words), and the
# largest payload ever stored is 144 bytes. The route is public, so a body above this bound is
# refused before it is read as an event, walked by the scrub or written.
MAX_FUNNEL_EVENT_BODY_BYTES = 4096


class BoundedBodyRoute(_LeadRoute):
    """A route that refuses a body above its ``max_body_bytes`` with 413.

    The check runs before FastAPI parses and validates the body, so an oversized body gets 413
    whatever it holds, and a validation error never carries a large value back to the caller.
    FastAPI reads the cached bytes afterwards, and the documented body schema is unchanged.

    Validation refusals are answered without echoing the input (the _LeadRoute behaviour):
    the rejected payload can hold NaN or lone surrogates, which JSONResponse cannot render.
    """

    max_body_bytes = MAX_FUNNEL_EVENT_BODY_BYTES
    too_large_detail = "funnel_event_too_large"

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def bounded(request: Request) -> Response:
            try:
                body = await request.body()
            except ClientDisconnect:
                # The caller left before the body was complete: FastAPI's own answer to that.
                raise HTTPException(
                    status_code=400, detail="There was an error parsing the body"
                ) from None
            if len(body) > self.max_body_bytes:
                raise HTTPException(status_code=413, detail=self.too_large_detail)
            return await handler(request)

        return bounded


async def ingest_funnel_event(
    req: FunnelEvent,
    pool=Depends(get_database_pool_dep),
) -> dict[str, Any]:
    """
    Ingest a funnel analytics event. Never blocks the UX: unknown events
    return ok=False instead of raising an error. Payload values are
    PII-scrubbed (MYTHOS §6 guardrail) before storage. A body larger than
    MAX_FUNNEL_EVENT_BODY_BYTES is refused with 413 and nothing is stored.
    """
    if req.event not in ALLOWED_EVENTS:
        return {"ok": False, "reason": "unknown_event"}
    scrubbed_payload = scrub_pii(req.payload)
    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE funnel_sessions
            SET step_state = step_state || jsonb_build_object(
                    'last_event', $2::text,
                    'last_event_at', to_jsonb(NOW()),
                    'last_event_payload', $3::text::jsonb,
                    'last_hostname', $4::text
                ),
                last_touched_at = NOW()
            WHERE session_id = $1
            """,
            req.session_id,
            req.event,
            json.dumps(scrubbed_payload),
            req.hostname,
        )
    return {"ok": True}


router.add_api_route(
    "/funnel-event",
    ingest_funnel_event,
    methods=["POST"],
    route_class_override=BoundedBodyRoute,
)


# ---------------------------------------------------------------------------
# Founder-only endpoints
# ---------------------------------------------------------------------------


def verify_founder_access(current_user: Any = Depends(get_current_user)) -> Any:
    """
    Verify that the user has founder or admin level access.
    """
    if current_user.get("role") not in ["Founder", "admin"]:
        raise HTTPException(
            status_code=403,
            detail="Access denied. This dashboard is for founders only.",
        )
    return current_user


@router.get("/dashboard")
async def get_analytics_dashboard(
    period: int = Query(7, ge=1, le=90, description="Lookback period in days"),
    db_pool=Depends(get_database_pool),
    current_user=Depends(verify_founder_access),
) -> dict[str, Any]:
    """
    Unified analytics dashboard combining RAG, CRM, team, and system metrics.

    Returns cached data (Redis TTL 5min) for fast loading.
    """
    from backend.app.core.config import settings

    cache_key = f"zantara:analytics_dashboard:{period}d"

    # Try Redis cache first
    try:
        from redis.asyncio import Redis

        redis = Redis.from_url(settings.redis_url, decode_responses=True)
        try:
            cached = await redis.get(cache_key)
            if cached:
                data = json.loads(cached)
                data["_cached"] = True
                return data
        finally:
            await redis.aclose()
    except Exception as e:
        logger.debug("Dashboard cache miss or Redis unavailable: %s", e)

    start_time = time.time()
    cutoff = datetime.now(tz=timezone.utc) - timedelta(days=period)
    dashboard: dict[str, Any] = {"period_days": period}

    try:
        async with db_pool.acquire() as conn:
            # --- RAG metrics ---
            rag_row = await conn.fetchrow(
                """
                SELECT
                    COUNT(*) as total_queries,
                    COUNT(*) FILTER (WHERE chunks_retrieved_count = 0) as failed_queries,
                    ROUND(AVG(execution_time_ms)::numeric, 0) as avg_latency_ms,
                    COALESCE(SUM(cost_usd), 0) as total_cost_usd,
                    COUNT(*) FILTER (WHERE user_feedback = 'thumbs_up') as thumbs_up,
                    COUNT(*) FILTER (WHERE user_feedback = 'thumbs_down') as thumbs_down,
                    COUNT(*) FILTER (WHERE user_feedback IS NOT NULL) as total_feedback
                FROM query_analytics
                WHERE created_at >= $1
                """,
                cutoff,
            )
            total_fb = rag_row["total_feedback"] or 0
            dashboard["rag"] = {
                "total_queries": rag_row["total_queries"] or 0,
                "failed_queries": rag_row["failed_queries"] or 0,
                "avg_latency_ms": int(rag_row["avg_latency_ms"] or 0),
                "total_cost_usd": round(float(rag_row["total_cost_usd"] or 0), 4),
                "satisfaction_percent": (
                    round((rag_row["thumbs_up"] or 0) / total_fb * 100, 1) if total_fb > 0 else None
                ),
            }

            # Cache hit rate from Prometheus
            try:
                from backend.app.metrics import cache_hits, cache_misses

                hits = cache_hits._value.get()
                misses = cache_misses._value.get()
                total = hits + misses
                dashboard["rag"]["cache_hit_rate"] = round(hits / total, 3) if total > 0 else 0.0
            except Exception:
                dashboard["rag"]["cache_hit_rate"] = None

            # --- CRM metrics ---
            crm_row = await conn.fetchrow(
                """
                SELECT
                    COUNT(*) as total_clients,
                    COUNT(*) FILTER (WHERE created_at >= $1) as new_clients,
                    COUNT(*) FILTER (WHERE status = 'active') as active_clients
                FROM clients
                """,
                cutoff,
            )
            rev_row = await conn.fetchrow(
                """
                SELECT
                    COALESCE(SUM(quoted_price) FILTER (WHERE status IS DISTINCT FROM 'cancelled'), 0) as quoted,
                    COALESCE(SUM(actual_price) FILTER (
                        WHERE payment_status = 'paid' AND status IS DISTINCT FROM 'cancelled'
                    ), 0) as paid,
                    COALESCE(SUM(actual_price - COALESCE(paid_amount, 0)) FILTER (
                        WHERE payment_status IN ('unpaid', 'partial')
                        AND status IS DISTINCT FROM 'cancelled'
                    ), 0) as outstanding,
                    COUNT(*) as total_practices,
                    COUNT(*) FILTER (WHERE status = 'completed') as completed,
                    COUNT(*) FILTER (WHERE status NOT IN ('completed', 'cancelled')) as active
                FROM practices
                """,
            )
            dashboard["crm"] = {
                "total_clients": crm_row["total_clients"] or 0,
                "new_clients_period": crm_row["new_clients"] or 0,
                "active_clients": crm_row["active_clients"] or 0,
                "practices_total": rev_row["total_practices"] or 0,
                "practices_active": rev_row["active"] or 0,
                "practices_completed": rev_row["completed"] or 0,
                "revenue_quoted": float(rev_row["quoted"] or 0),
                "revenue_paid": float(rev_row["paid"] or 0),
                "revenue_outstanding": float(rev_row["outstanding"] or 0),
            }

            # --- Conversations per channel ---
            channel_rows = await conn.fetch(
                """
                SELECT
                    channel,
                    COUNT(*) as count,
                    COUNT(DISTINCT user_id) as unique_users
                FROM conversations
                WHERE created_at >= $1
                GROUP BY channel
                ORDER BY count DESC
                """,
                cutoff,
            )
            dashboard["channels"] = [
                {
                    "channel": r["channel"] or "unknown",
                    "conversations": r["count"],
                    "unique_users": r["unique_users"],
                }
                for r in channel_rows
            ]

            # --- Query volume trend (daily) ---
            volume_rows = await conn.fetch(
                """
                SELECT
                    date_trunc('day', created_at) as day,
                    COUNT(*) as queries
                FROM query_analytics
                WHERE created_at >= $1
                GROUP BY day
                ORDER BY day
                """,
                cutoff,
            )
            dashboard["query_volume_daily"] = [
                {"date": r["day"].isoformat(), "queries": r["queries"]} for r in volume_rows
            ]

    except Exception as e:
        logger.error("Dashboard query error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Dashboard error: {e!s}") from e

    dashboard["generated_at"] = datetime.now(tz=timezone.utc).isoformat()
    dashboard["query_time_ms"] = int((time.time() - start_time) * 1000)
    dashboard["_cached"] = False

    # Cache in Redis (TTL 5min)
    try:
        from redis.asyncio import Redis

        redis = Redis.from_url(settings.redis_url, decode_responses=True)
        try:
            await redis.set(cache_key, json.dumps(dashboard, default=str), ex=300)
        finally:
            await redis.aclose()
    except Exception as e:
        logger.debug("Failed to cache dashboard: %s", e)

    return dashboard


@router.get("/completion-rates")
async def get_completion_rates(
    practice_type: str | None = Query(None),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    db_pool=Depends(get_database_pool),
    current_user=Depends(verify_founder_access),
) -> Any:
    """
    Get practice completion rates.

    - **practice_type**: Filter by practice type code (optional)
    - **start_date**: Start date for analysis period (optional)
    - **end_date**: End date for analysis period (optional)
    """
    try:
        return await calculate_completion_rate(db_pool, practice_type, start_date, end_date)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to calculate completion rates: {e!s}",
        ) from e


@router.get("/response-times")
async def get_response_times(
    practice_type: str | None = Query(None),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    db_pool=Depends(get_database_pool),
    current_user=Depends(verify_founder_access),
) -> Any:
    """
    Get average response times (inquiry to start, start to completion).

    - **practice_type**: Filter by practice type code (optional)
    - **start_date**: Start date for analysis period (optional)
    - **end_date**: End date for analysis period (optional)
    """
    try:
        return await calculate_response_times(db_pool, practice_type, start_date, end_date)
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to calculate response times: {e!s}"
        ) from e


@router.get("/sla-compliance")
async def get_sla_compliance(
    practice_type: str | None = Query(None),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    db_pool=Depends(get_database_pool),
    current_user=Depends(verify_founder_access),
) -> Any:
    """
    Get SLA compliance rates (practices completed within expected duration).

    - **practice_type**: Filter by practice type code (optional)
    - **start_date**: Start date for analysis period (optional)
    - **end_date**: End date for analysis period (optional)
    """
    try:
        return await calculate_sla_compliance(db_pool, practice_type, start_date, end_date)
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to calculate SLA compliance: {e!s}"
        ) from e


@router.get("/revenue")
async def get_revenue_metrics(
    practice_type: str | None = Query(None),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    db_pool=Depends(get_database_pool),
    current_user=Depends(verify_founder_access),
) -> Any:
    """
    Get revenue metrics by practice type.

    - **practice_type**: Filter by practice type code (optional)
    - **start_date**: Start date for analysis period (optional)
    - **end_date**: End date for analysis period (optional)
    """
    try:
        return await calculate_revenue_metrics(db_pool, practice_type, start_date, end_date)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to calculate revenue metrics: {e!s}",
        ) from e


@router.get("/monthly-report/{year}/{month}")
async def get_monthly_report(
    year: int,
    month: int,
    db_pool=Depends(get_database_pool),
    current_user=Depends(verify_founder_access),
) -> Any:
    """
    Generate comprehensive monthly analytics report.

    - **year**: Year (e.g., 2026)
    - **month**: Month (1-12)
    """
    if month < 1 or month > 12:
        raise HTTPException(status_code=400, detail="Month must be between 1 and 12")

    if year < 2020 or year > 2100:
        raise HTTPException(status_code=400, detail="Invalid year")

    try:
        return await generate_monthly_report(db_pool, year, month)
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to generate monthly report: {e!s}"
        ) from e
