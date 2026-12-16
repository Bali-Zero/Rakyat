"""Private monthly statements and optional owner-approved bonus entries."""

from __future__ import annotations

from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.services.hr import (
    impact,
    impact_bonus,
    impact_feed,
    impact_live,
    impact_native,
    impact_records,
    impact_statement,
)
from backend.app.utils.cookie_auth import validate_csrf
from backend.core.cache import invalidate_cache

router = APIRouter(prefix="/api/hr/impact", tags=["hr-impact"], include_in_schema=False)
MAX_BODY = 12_288


async def audience(
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> impact.Viewer:
    who = await impact.viewer(user, pool)
    if not who or (not who.can_write and request.method != "GET"):
        raise impact.fail()
    if request.method != "GET":
        if request.headers.get("sec-fetch-site", "same-origin") != "same-origin" or (
            user.get("auth_method") == "jwt_cookie" and not validate_csrf(request)
        ):
            raise impact.fail()
    return who


async def read_submission(request: Request) -> impact_records.Submission:
    # Authenticate first. Don't let a validation error mirror private fields into logs or responses.
    if (
        request.headers.get("content-type", "").partition(";")[0].strip().lower()
        != "application/json"
    ):
        raise impact.fail(415, "Send a JSON statement.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BODY:
            raise impact.fail(413, "Reduce the number of benefit codes.")
        data.extend(chunk)
    try:
        return impact_records.Submission.model_validate_json(data)
    except ValidationError:
        raise impact.fail(422, "Check the evidence fields and codes.") from None


@router.post("/feed/publish")
async def publish_feed(
    request: Request,
    _: None = Depends(impact_feed.verify_feed_key),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> JSONResponse:
    """Measuring scripts only: scoped key, no user session, automatic observations in."""
    feed = await impact_feed.read_feed(request)
    try:
        result = await impact_feed.publish(pool, feed)
    except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError):
        # A lost or refused connection names its host and port: answer a fixed text, never the error.
        raise impact.fail(503, "Could not store the window.") from None
    return JSONResponse(result, headers=impact.PRIVATE)


@router.get("/{month}")
async def statement(
    month: str,
    who: impact.Viewer = Depends(audience),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> JSONResponse:
    try:
        async with pool.acquire() as conn:
            async with conn.transaction(isolation="repeatable_read", readonly=True):
                # Establish the snapshot before dating its source observations.
                await conn.fetchval("SELECT 1", timeout=1)
                checked = impact.now_bali()
                now = checked.date()
                if who.view_only and who.launch != now.replace(day=1):
                    raise impact.fail(409, "The month changed. Reload the page.")
                if month == "current":
                    month = who.months(now)[-1]
                begin, end = who.interval(month, now)
                rows = await impact_records.history(conn, who, month)
                signed = bool(rows and rows[-1]["action"] == "sign")
                readings = {} if signed else await impact_live.measure(conn, who, month, checked)
                related = (
                    {}
                    if signed or who.observer
                    else await impact_live.availability(
                        conn, begin, end, checked, set(impact_live.SOURCES) - set(readings)
                    )
                )
                enabled = None
                usage = readings.get("usage")
                if who.is_owner and usage and usage["status"] in {"ready", "small_sample"}:
                    enabled = await impact_native.enabled_accounts(
                        conn, who.cohorts[month]["usage"], begin, end, checked, usage["values"]["n"]
                    )
                data = impact_statement.statement(
                    who, month, now, rows, readings, enabled_accounts=enabled
                )
                await impact_bonus.describe(conn, who, begin.replace(day=1), now, rows, data)
                if (
                    who.is_owner
                    and who.can_write
                    and not rows
                    and not data["closed"]
                    and "usage" not in who.cohorts.get(month, {})
                    and "usage" not in who.targets.get(month, {})
                ):
                    preview = await impact_native.usage_preview(
                        conn, impact_records.pilot(who), begin, end, checked
                    )
                    if preview:
                        data["usage_preview"] = preview
        if not who.observer:
            for group in data["groups"]:
                for item in group["items"]:
                    item["related"] = related.get(item["key"])
        data["checked_at"] = checked.isoformat()
        if who.is_owner and not signed:
            data["context"] = await impact.context(pool, begin, end, now)
    except (asyncpg.PostgresError, TimeoutError):
        raise impact.fail(503, "Statement temporarily unavailable.") from None
    return JSONResponse(data, headers=impact.PRIVATE)


@router.post("/{month}")
async def decide(
    month: str,
    request: Request,
    who: impact.Viewer = Depends(audience),
    pool: asyncpg.Pool = Depends(get_database_pool),
    user: dict[str, Any] = Depends(get_current_user),
) -> JSONResponse:
    body = await read_submission(request)
    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                # The body may have arrived slowly. Recheck both accounts and hold them
                # through the decision so a concurrent deactivation cannot slip past.
                if await impact.viewer(user, conn, lock_accounts=True) != who:
                    raise impact.fail()
                revision = await impact_records.append(conn, who, month, impact.today(), body)
    except (asyncpg.PostgresError, TimeoutError):
        raise impact.fail(503, "Could not confirm this change. Reload the statement.") from None
    if body.action == "sign" and body.bonus is not None:
        await invalidate_cache("zantara:hr_bonuses:*")
    return JSONResponse({"revision": revision}, headers=impact.PRIVATE)
