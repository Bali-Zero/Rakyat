"""Private monthly statements. Registered on the API process only."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any, Literal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.services.hr import impact

router = APIRouter(prefix="/api/hr/impact", tags=["hr-impact"])
PRIVATE = {"Cache-Control": "private, no-store", "Vary": "Authorization, Cookie"}


async def audience(
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> impact.Viewer:
    who = await impact.viewer(user, pool)
    if not who or (
        request.method != "GET"
        and request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
    ):
        raise HTTPException(404, "Not found", headers=PRIVATE)
    return who


def today() -> date:
    return datetime.now(impact.BALI).date()


def windows(month: str, now: date) -> tuple[list[datetime], list[datetime]]:
    prev, start, end = impact.bounds(month)
    if start > now:
        raise HTTPException(422, "Month has not started")
    if end > now:
        days = min(now - start, start - prev)
        last, stop = prev + days, start + days
    else:
        last, stop = start, end

    def midnight(d: date) -> datetime:
        return datetime.combine(d, time.min, tzinfo=impact.BALI)

    return [midnight(prev), midnight(start)], [midnight(last), midnight(stop)]


@router.get("/{month}")
async def statement(
    month: str,
    who: impact.Viewer = Depends(audience),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> JSONResponse:
    now = today()
    lower, upper = windows(month, now)
    _, start, end = impact.bounds(month)
    proofs = await pool.fetch(
        """
        SELECT id,metric,pr,start_day,version,digest,totals,sizes,amount,state,submitted_at,reviewed_at
        FROM hr_impact_proofs WHERE owner_id=$1 AND member_id=$2 AND period=$3 ORDER BY id DESC
        """,
        who.owner,
        who.member,
        start,
    )
    records = []
    for p in proofs:
        if p["version"] != f"{impact.VERSION}/{who.unit}":
            raise HTTPException(409, "Historical rules differ. Check pilot settings.")
        result = impact.score(p["metric"], p["totals"], p["sizes"])
        if result["weight"] is None or result["weight"] * who.unit != p["amount"]:
            raise HTTPException(409, "Stored calculation differs. Review required.")
        records.append(
            {
                **result,
                **dict(p),
                "submitted_at": p["submitted_at"].isoformat(),
                "reviewed_at": p["reviewed_at"].isoformat() if p["reviewed_at"] else None,
            }
        )
    signals = None
    # Drop the last day from both handoff cohorts if the selected day is still maturing.
    lag = int(upper[1].date() == now)
    if lower[1] < upper[1]:
        try:
            activity = await pool.fetch(impact.SIGNALS, lower, upper, lag, timeout=4)
            signals = [dict(r) for r in activity]
        except (asyncpg.PostgresError, TimeoutError):
            signals = None
    rules = {
        key: {**r, "steps": [(n, w * who.unit) for n, w in r["steps"]]}
        for key, r in impact.RULES.items()
    }
    return JSONResponse(
        {
            "month": month,
            "owner": who.is_owner,
            "closed": end <= now,
            "current": now.strftime("%Y-%m"),
            "version": impact.VERSION,
            "rules": rules,
            "records": records,
            "signals": signals,
            "lag": lag,
            "days": [(b - a).days for a, b in zip(lower, upper, strict=True)],
        },
        headers=PRIVATE,
    )


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["submit", "verify", "return"]
    metric: str = Field(max_length=12)
    pr: int = Field(gt=0, lt=10000000)
    start_day: int = Field(default=1, ge=1, le=31)
    rows: str = Field(default="", max_length=1500000)
    record: int | None = Field(default=None, gt=0, le=2**53 - 1)
    attested: bool = False


@router.post("/{month}")
async def decide(
    month: str,
    body: Submission,
    who: impact.Viewer = Depends(audience),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> JSONResponse:
    _, start, end = impact.bounds(month)
    if (body.action == "submit") == who.is_owner:
        raise HTTPException(403, "Action not permitted")
    if end > today() or body.metric not in impact.RULES:
        raise HTTPException(422, "Closed month and known measure required")
    key = (who.owner, who.member, start, body.metric, body.pr)
    version = f"{impact.VERSION}/{who.unit}"
    digest = None
    amount = None
    result: dict[str, Any] = {}
    if body.action != "return":
        if not body.attested:
            raise HTTPException(422, "Source check required")
        result = impact.measure(month, body.metric, body.pr, body.rows, body.start_day)
        if result["weight"] is None:
            raise HTTPException(422, "Insufficient evidence")
        digest = result["digest"]
        amount = result["weight"] * who.unit
    if body.action == "submit":
        record = await pool.fetchval(
            """
            INSERT INTO hr_impact_proofs
               (owner_id,member_id,period,metric,pr,version,digest,sizes,totals,amount,cohort,start_day)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
            ON CONFLICT DO NOTHING RETURNING id
            """,
            *key,
            version,
            digest,
            result["sizes"],
            result["totals"],
            amount,
            result["cohort"],
            body.start_day,
        )
    else:
        state = "verified" if body.action == "verify" else "returned"
        record = await pool.fetchval(
            """
            UPDATE hr_impact_proofs SET state=$7,reviewed_at=now()
             WHERE owner_id=$1 AND member_id=$2 AND period=$3 AND metric=$4 AND pr=$5
               AND id=$6 AND state='pending' AND version=$8 AND start_day=$11
               AND ($7='returned' OR (digest=$9 AND amount=$10))
             RETURNING id
            """,
            *key,
            body.record,
            state,
            version,
            digest,
            amount,
            body.start_day,
        )
    if not record:
        raise HTTPException(409, "Conflicting evidence or decision")
    return JSONResponse({"id": record}, headers=PRIVATE)
