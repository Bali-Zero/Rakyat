"""Private impact pilot. Aggregate only, Bali civil days, no payroll operations."""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg
from fastapi import HTTPException

from backend.app.deps.owner import OWNER_EMAILS
from backend.app.utils.service_accounts import is_human_team_member

BALI = ZoneInfo("Asia/Makassar")
VERSION = "pilot-1"
# Thresholds and weights. The private conversion rate never goes into source control.
RULES: dict[str, dict[str, Any]] = {
    "time": {
        "label": "Time saved",
        "unit": "minutes per task",
        "goal": "hours",
        "lower": True,
        "steps": [(20, 10), (40, 20), (60, 30)],
    },
    "leads": {
        "label": "Qualified enquiries",
        "unit": "qualified / visitor",
        "goal": "extra leads",
        "steps": [(10, 6), (25, 12)],
    },
    "paid": {
        "label": "First payments",
        "unit": "paid / prospect",
        "goal": "extra customers",
        "steps": [(5, 18)],
    },
    "quality": {
        "label": "Duplicate prevention",
        "unit": "duplicates / entry",
        "goal": "% reduction",
        "lower": True,
        "steps": [(80, 20)],
    },
    "portal": {
        "label": "Self-service",
        "unit": "completed / attempt",
        "goal": "points",
        "steps": [(10, 15)],
    },
    "speed": {
        "label": "Fast client cards",
        "unit": "under 2 s / open",
        "goal": "points",
        "steps": [(15, 15)],
    },
    "margin": {
        "label": "New contribution",
        "unit": "net IDR per case",
        "goal": "IDR",
        "steps": [(5000000, 10)],
    },
}


@dataclass(frozen=True)
class Viewer:
    owner: str
    member: str
    is_owner: bool
    unit: int


async def viewer(user: dict[str, Any], db: asyncpg.Pool) -> Viewer | None:
    ids = os.getenv("KITA_IMPACT_PAIR", "").split(",")
    rate = os.getenv("KITA_IMPACT_UNIT_IDR", "")
    if (
        len(ids) != 2
        or ids[0] == ids[1]
        or not all(re.fullmatch(r"[A-Za-z0-9_-]{1,36}", i) for i in ids)
        or not re.fullmatch(r"[1-9][0-9]{0,6}", rate)
    ):
        return None
    uid = user.get("user_id")
    email = str(user.get("email") or "").strip().lower()
    if (
        uid not in ids
        or not email
        or not is_human_team_member(user.get("role"))
        or user.get("auth_method") not in ("jwt_header", "jwt_cookie")
        or "assistant_boundary" in user
        or "allowed_boundaries" in user
        or (uid == ids[0]) != (email in OWNER_EMAILS)
    ):
        return None
    role = await db.fetchval(
        "SELECT role FROM team_members WHERE id=$1 AND active AND lower(btrim(email))=$2",
        uid,
        email,
    )
    return Viewer(ids[0], ids[1], uid == ids[0], int(rate)) if is_human_team_member(role) else None


def bounds(month: str) -> tuple[date, date, date]:
    try:
        if not re.fullmatch(r"20[0-9]{2}-[0-9]{2}", month):
            raise ValueError
        start = date.fromisoformat(month + "-01")
    except ValueError:
        raise HTTPException(422, "Invalid month") from None
    return (
        (start - timedelta(days=1)).replace(day=1),
        start,
        (start + timedelta(days=32)).replace(day=1),
    )


def score(metric: str, totals: list[int], sizes: list[int]) -> dict[str, Any]:
    """Exposed before/after, control before/after. Compare exact fractions to thresholds."""
    rule = RULES[metric]
    if min(sizes) < 30 or (metric == "quality" and totals[0] < 10):
        return {"weight": None, "lift": None, "observed": None, "control": None}
    a, b, c, d = (Fraction(x, n) for x, n in zip(totals, sizes, strict=True))
    sign = -1 if rule.get("lower") else 1
    observed = sign * (b - a)
    control = sign * (d - c)
    gain = min(observed, observed - control)
    scale = Fraction(sizes[1])
    if metric == "time":
        scale /= 60
    elif metric == "quality":
        scale = 100 / a
    elif metric in ("portal", "speed"):
        scale = Fraction(100)
    lift = gain * scale
    weight = max((w for threshold, w in rule["steps"] if lift >= threshold), default=0)
    return {
        "lift": round(float(lift), 4),
        "observed": round(float(observed * scale), 4),
        "control": round(float(control * scale), 4),
        "weight": weight,
    }


def measure(
    month: str, metric: str, pr: int, rows: str, start_day: int = 1
) -> dict[str, Any]:
    """Validate a six-column extract. Keep counts, sums and two file-level fingerprints."""
    prev, start, end = bounds(month)
    if metric not in RULES or not 0 < pr < 10000000 or len(rows) > 1500000:
        raise HTTPException(422, "Invalid evidence")
    # Match calendar days after a mid-month release. Never include pre-release traffic.
    last_day = min((start - prev).days, (end - start).days)
    if start_day < 1 or (start_day > 1 and last_day - start_day < 6):
        raise HTTPException(422, "Need seven comparable days after launch")
    sizes, totals, seen = [0] * 4, [0] * 4, set()
    lines = rows.removeprefix("\ufeff").strip().splitlines()
    if not lines or lines[0] != "day,metric,pr,group,event_hash,value" or len(lines) > 12001:
        raise HTTPException(422, "Check CSV header and row limit")
    low, high = {"time": (0, 1440), "margin": (-(10**9), 10**9)}.get(metric, (0, 1))
    for line in lines[1:]:
        try:
            day, key, number, group, identity, value = line.split(",")
            stamp = date.fromisoformat(day)
            amount = int(value)
            if (
                stamp.isoformat() != day
                or not prev <= stamp < end
                or (start_day > 1 and not start_day <= stamp.day <= last_day)
                or number != str(pr)
                or key != metric
                or group not in ("exposed", "control")
                or not re.fullmatch("[a-f0-9]{64}", identity)
                or identity in seen
                or not low <= amount <= high
                or str(amount) != value
            ):
                raise ValueError
        except ValueError:
            raise HTTPException(422, "Invalid observation, period or duplicate event") from None
        seen.add(identity)
        i = 2 * int(group == "control") + int(stamp >= start)
        sizes[i] += 1
        totals[i] += amount
    digest = hashlib.sha256("\n".join(sorted(lines[1:])).encode()).hexdigest()
    cohort = hashlib.sha256("\n".join(sorted(seen)).encode()).hexdigest()
    return {
        "sizes": sizes,
        "totals": totals,
        "digest": digest,
        "cohort": cohort,
        **score(metric, totals, sizes),
    }


# Company activity is context only. Never pass these totals to score().
SIGNALS = """
WITH windows AS (
  SELECT * FROM unnest($1::timestamptz[], $2::timestamptz[]) AS w(lo,hi)
)
SELECT
  h.handoffs, h.matched_day,
  (SELECT count(DISTINCT matched_client_id) FROM lead_intents
   WHERE matched_at >= lo AND matched_at < hi) AS matched,
  (SELECT count(DISTINCT client_id) FROM portal_messages
   WHERE direction='client_to_team' AND created_at >= lo AND created_at < hi) AS writers,
  (SELECT count(DISTINCT practice_id) FROM reconciliation_log
   WHERE status_after='paid' AND confirmed_at >= lo AND confirmed_at < hi) AS settled
FROM windows
CROSS JOIN LATERAL (
    SELECT count(*) AS handoffs,
           count(*) FILTER (
             WHERE matched_client_id IS NOT NULL AND matched_at >= created_at
               AND matched_at < created_at + interval '24 hours'
           ) AS matched_day
    FROM lead_intents
    WHERE created_at >= lo AND created_at < hi - $3::int * interval '24 hours'
) h
ORDER BY lo
"""
