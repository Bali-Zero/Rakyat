"""The measuring system's entry point: automatic observations in, nothing personal out.

Scripts that measure journeys and repeat contacts post complete windows here. The route builds the
configured pilot as the measuring system (never a user, the owner or the member), accepts only
the fields impact_observations.publish validates and writes nothing but hr_impact_observations.
It never reads a statement and never touches hr_impact_proofs. Logs carry counts only.
"""

from __future__ import annotations

import hmac
import logging
import re
from datetime import datetime
from typing import Annotated, Any, Literal

import asyncpg
from fastapi import HTTPException, Request
from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
)

from backend.app.services.hr import impact, impact_observations
from backend.app.services.hr.impact_cohorts import REFERENCE
from backend.app.services.hr.impact_native import LIMIT

logger = logging.getLogger(__name__)

MAX_BODY = 2_097_152
METRICS = ("workflows", "contacts", "replies")
KEY_HEADER = "X-Impact-Feed-Key"


def verify_feed_key(request: Request) -> None:
    """Scoped key, constant-time. Off (503) when no key is configured."""
    from backend.app.core.config import settings

    configured = (getattr(settings, "hr_impact_feed_key", None) or "").strip().encode()
    if not configured:
        raise HTTPException(status_code=503, detail="impact feed disabled")
    provided = (request.headers.get(KEY_HEADER) or "").strip().encode()
    if not provided or not hmac.compare_digest(provided, configured):
        raise HTTPException(status_code=401, detail="invalid or missing key")


_ISO = re.compile(r"^20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9:.]{5,15}(Z|[+-][0-9]{2}:[0-9]{2})$")


def _iso(value: Any) -> Any:
    """Only a written date, time and offset: never a bare number or a naive time."""
    if not isinstance(value, str) or _ISO.fullmatch(value) is None:
        raise ValueError("timestamp")
    return datetime.fromisoformat(value)


Stamp = Annotated[AwareDatetime, BeforeValidator(_iso)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Event(_Strict):
    code: Annotated[str, Field(pattern=REFERENCE)]
    at: Stamp
    data: dict[Annotated[str, Field(max_length=16)], StrictBool] = Field(max_length=4)


class Feed(_Strict):
    month: Annotated[str, Field(pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$")]
    metric: Literal["workflows", "contacts", "replies"]
    watermark: Stamp
    expected: Annotated[int, Field(ge=0, le=LIMIT)]
    events: Annotated[list[_Event], Field(max_length=LIMIT)]
    dry_run: StrictBool = True


async def read_feed(request: Request) -> Feed:
    """Authenticated before this runs. A failure never mirrors the body into a log or reply."""
    if (
        request.headers.get("content-type", "").partition(";")[0].strip().lower()
        != "application/json"
    ):
        raise HTTPException(status_code=415, detail="send JSON")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BODY:
            raise HTTPException(status_code=413, detail="window too large")
        data.extend(chunk)
    try:
        return Feed.model_validate_json(data)
    except ValidationError:
        raise HTTPException(status_code=422, detail="check the window fields") from None


async def publish(pool: asyncpg.Pool, feed: Feed) -> dict[str, Any]:
    async with pool.acquire() as conn:
        async with conn.transaction():
            try:
                who = await impact.measuring_viewer(conn, lock_accounts=True)
            except impact.AccountsUnavailable:
                raise HTTPException(status_code=503, detail="try again later") from None
            if who is None:
                raise HTTPException(status_code=409, detail="pilot not configured")
            try:
                status = await impact_observations.publish(
                    conn,
                    who,
                    feed.month,
                    feed.metric,
                    feed.watermark,
                    feed.expected,
                    [{"code": e.code, "at": e.at.isoformat(), "data": e.data} for e in feed.events],
                    dry_run=feed.dry_run,
                )
            except impact_observations.Superseded:
                raise HTTPException(status_code=409, detail="a later window exists") from None
            except (ValueError, OverflowError):
                raise HTTPException(status_code=422, detail="check the window fields") from None
    logger.info(
        "impact feed %s: month=%s metric=%s events=%d expected=%d dry_run=%s actor=%s",
        status,
        feed.month,
        feed.metric,
        len(feed.events),
        feed.expected,
        feed.dry_run,
        who.actor,
    )
    return {
        "status": status,
        "month": feed.month,
        "metric": feed.metric,
        "events": len(feed.events),
        "actor": who.actor,
    }
