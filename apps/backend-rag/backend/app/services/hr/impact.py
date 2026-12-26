"""Identity, calendar, agreed settings and non-attributable context for the private pilot."""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg
from fastapi import HTTPException

from backend.app.deps.owner import OWNER_EMAILS
from backend.app.services.hr import impact_cohorts
from backend.app.services.hr.impact_rules import LOWER, TARGETS, TIERED, VERSION
from backend.app.utils.service_accounts import is_human_team_member

BALI = ZoneInfo("Asia/Makassar")
MEASURING_ACTOR = "measuring-system"
PRIVATE = {"Cache-Control": "private, no-store", "Vary": "Authorization, Cookie"}


def fail(status: int = 404, detail: str = "Not found") -> HTTPException:
    return HTTPException(status, detail, headers=PRIVATE)


def now_bali() -> datetime:
    return datetime.now(BALI)


def today() -> date:
    return now_bali().date()


def bounds(month: str) -> tuple[date, date, date]:
    try:
        if not re.fullmatch(r"20[0-9]{2}-[0-9]{2}", month):
            raise ValueError
        start = date.fromisoformat(month + "-01")
    except ValueError:
        raise fail(422, "Invalid month") from None
    return (
        (start - timedelta(days=1)).replace(day=1),
        start,
        (start + timedelta(days=32)).replace(day=1),
    )


def digest(data: Any) -> str:
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


@dataclass(frozen=True)
class Viewer:
    owner: str
    member: str
    is_owner: bool
    unit: int
    launch: date
    targets: dict[str, dict[str, tuple[int, ...]]] = field(default_factory=dict)

    cohorts: dict[str, dict[str, impact_cohorts.Cohort]] = field(default_factory=dict)
    view_only: bool = False
    observer: str | None = None
    # The measuring system is neither the owner nor the member. It can publish measured
    # observations and nothing else: it never reads a statement or decides.
    system: bool = False

    @property
    def can_write(self) -> bool:
        return not self.view_only and self.observer is None and not self.system

    @property
    def stop(self) -> date:
        return self.launch + timedelta(days=90)

    @property
    def actor(self) -> str:
        if self.system:
            return MEASURING_ACTOR
        return self.observer or (self.owner if self.is_owner else self.member)

    def months(self, now: date) -> list[str]:
        d = self.launch
        out = []
        while d <= now and d < self.stop:
            key = d.strftime("%Y-%m")
            out.append(key)
            d = bounds(key)[2]
        return out

    def interval(self, key: str, now: date) -> tuple[date, date]:
        _, start, end = bounds(key)
        if start > now or start >= self.stop or end <= self.launch or now < self.launch:
            raise fail(422, "Choose a month inside the pilot.")
        return max(start, self.launch), min(end, self.stop)

    def plan(self, month: str) -> str:
        return digest(
            [
                VERSION,
                *(["view-only"] if self.view_only else []),
                self.owner,
                self.member,
                self.unit,
                self.launch.isoformat(),
                self.targets.get(month, {}),
                # Preserve the digest of every earlier, manual-only statement.
                *([self.assignments(month)] if month in self.cohorts else []),
            ]
        )

    def assignments(self, month: str) -> dict[str, Any]:
        return {k: v.model_dump() for k, v in self.cohorts.get(month, {}).items()}


def agreements(raw: str) -> dict[str, dict[str, tuple[int, ...]]]:
    settings = json.loads(raw)
    if not isinstance(settings, dict) or len(settings) > 4:
        raise ValueError
    result: dict[str, dict[str, tuple[int, ...]]] = {}
    for month, fields in settings.items():
        bounds(month)
        if not isinstance(fields, dict) or set(fields) - TARGETS:
            raise ValueError
        result[month] = {}
        for key, pair in fields.items():
            if (
                not isinstance(pair, list)
                or len(pair) != (3 if key in TIERED else 2)
                or not all(type(n) is int and 0 <= n <= 10000 for n in pair)
            ):
                raise ValueError
            # Goals only move away from the baseline, and a higher goal is worth the second step.
            if any(
                later >= earlier if key in LOWER else later <= earlier
                for earlier, later in pairwise(pair)
            ):
                raise ValueError
            result[month][key] = tuple(pair)
    return result


async def viewer(
    user: dict[str, Any], db: asyncpg.Pool | asyncpg.Connection, *, lock_accounts: bool = False
) -> Viewer | None:
    # A separate opt-in lets the pair inspect this month's sources and rules.
    # Older releases cannot interpret this setting as permission to write.
    view_only = "KITA_IMPACT_VIEW_PAIR" in os.environ
    if view_only and any(
        f"KITA_IMPACT_{key}" in os.environ
        for key in (
            "PAIR",
            "START",
            "TARGETS",
            "COHORTS",
            "USAGE_CONFIRMATION",
            "COMPLETION_CONFIRMATION",
            "WORKFLOWS_CONFIRMATION",
            "CONTACTS_CONFIRMATION",
            "REPLIES_CONFIRMATION",
            "INVITATIONS_CONFIRMATION",
            "PASSPORTS_CONFIRMATION",
        )
    ):
        return None
    pair = "KITA_IMPACT_VIEW_PAIR" if view_only else "KITA_IMPACT_PAIR"
    ids = os.getenv(pair, "").split(",")
    rate = os.getenv("KITA_IMPACT_UNIT_IDR", "")
    uid = user.get("user_id")
    # A separate grant is valid for this exact active pair only. Never disable the
    # pair if an old grant is malformed, revoked or the observer has left.
    observer = None
    if uid not in ids:
        grant = os.getenv("KITA_IMPACT_OBSERVER", "").split(",")
        if view_only or len(grant) != 3 or grant[:2] != ids or grant[2] != uid or lock_accounts:
            return None
        observer = grant[2]
    participants = [*ids, observer] if observer is not None else ids
    if (
        len(ids) != 2
        or ids[0] == ids[1]
        or not all(re.fullmatch(r"[A-Za-z0-9_-]{1,36}", i) for i in participants)
        or not re.fullmatch(r"[1-9][0-9]{0,6}", rate)
        or user.get("auth_method") not in ("jwt_header", "jwt_cookie")
        or not is_human_team_member(user.get("role"))
        or "assistant_boundary" in user
        or "allowed_boundaries" in user
    ):
        return None
    configured = _configuration(ids, rate, view_only)
    if configured is None:
        return None
    launch, targets, cohorts = configured
    # Check both live identities. The designated approver must also be an actual owner.
    try:
        rows = await db.fetch(
            "SELECT id,lower(btrim(email)) AS email,role FROM team_members "
            "WHERE id=ANY($1::varchar[]) AND active" + (" FOR SHARE" if lock_accounts else ""),
            participants,
            timeout=3,
        )
    except (asyncpg.PostgresError, TimeoutError):
        return None
    accounts = {row["id"]: row for row in rows}
    if (
        set(accounts) != set(participants)
        or any(not r["email"] or not is_human_team_member(r["role"]) for r in rows)
        or accounts[ids[0]]["email"] not in OWNER_EMAILS
        or accounts[ids[1]]["email"] in OWNER_EMAILS
        or (observer is not None and accounts[observer]["email"] in OWNER_EMAILS)
        or (observer is not None and accounts[observer]["email"] == accounts[ids[1]]["email"])
        or str(user.get("email") or "").strip().lower() != accounts[uid]["email"]
    ):
        return None
    return Viewer(
        ids[0],
        ids[1],
        uid == ids[0],
        int(rate),
        launch,
        targets,
        cohorts,
        view_only=view_only,
        observer=observer,
    )


def _configuration(
    ids: list[str], rate: str, view_only: bool
) -> (
    tuple[date, dict[str, dict[str, tuple[int, ...]]], dict[str, dict[str, impact_cohorts.Cohort]]]
    | None
):
    """The pilot's launch, agreed targets and validated cohorts, shared by every reader."""
    try:
        launch = (
            today().replace(day=1)
            if view_only
            else date.fromisoformat(os.getenv("KITA_IMPACT_START", ""))
        )
        if launch > today() or not 2000 <= launch.year <= 2098:
            return None
        targets = agreements(os.getenv("KITA_IMPACT_TARGETS", "{}"))

        def opening(metric: str, name: str) -> Callable[[impact_cohorts.Cohort], bool] | None:
            confirmation = os.getenv(f"KITA_IMPACT_{name}_CONFIRMATION")

            def confirmed(study: impact_cohorts.Cohort) -> bool:
                # A rate measure binds its agreed baseline and target. Workflows have no
                # rate: the agreed number of checks, every one of which has to pass.
                goal = (
                    ["every-check-passes", study.minimum]
                    if metric == "workflows"
                    else targets.get(launch.strftime("%Y-%m"), {}).get(metric)
                )
                if goal is None or today() <= launch:
                    return False
                return confirmation == digest(
                    [
                        f"opening-{name.lower()}-v1",
                        VERSION,
                        ids,
                        int(rate),
                        launch.isoformat(),
                        goal,
                        study.model_dump(),
                    ]
                )

            return confirmed if confirmation is not None else None

        cohorts = impact_cohorts.parse(
            os.getenv("KITA_IMPACT_COHORTS", "{}"),
            launch,
            confirm_usage=opening("usage", "USAGE"),
            confirm_completion=opening("completion", "COMPLETION"),
            confirm_workflows=opening("workflows", "WORKFLOWS"),
            confirm_contacts=opening("contacts", "CONTACTS"),
            confirm_replies=opening("replies", "REPLIES"),
            confirm_invitations=opening("invitations", "INVITATIONS"),
            confirm_passports=opening("passports", "PASSPORTS"),
        )
    except (ValueError, TypeError, OverflowError, HTTPException, RecursionError):
        return None
    return launch, targets, cohorts


class AccountsUnavailable(Exception):
    """The two live accounts could not be read. Not the same as a pilot that is not configured."""


async def measuring_viewer(
    db: asyncpg.Pool | asyncpg.Connection, *, lock_accounts: bool = False
) -> Viewer | None:
    """The configured pilot as seen by the measuring system, never by a user session.

    Same settings, same cohorts and same two live accounts as viewer(), so a publication lands
    on the series the owner's page reads. The result stands for no person: it is neither the
    owner nor the member, cannot write a decision and has no observer. A view-only pilot has
    no measuring system.
    """
    if "KITA_IMPACT_VIEW_PAIR" in os.environ:
        return None
    ids = os.getenv("KITA_IMPACT_PAIR", "").split(",")
    rate = os.getenv("KITA_IMPACT_UNIT_IDR", "")
    if (
        len(ids) != 2
        or ids[0] == ids[1]
        or not all(re.fullmatch(r"[A-Za-z0-9_-]{1,36}", i) for i in ids)
        or not re.fullmatch(r"[1-9][0-9]{0,6}", rate)
    ):
        return None
    configured = _configuration(ids, rate, False)
    if configured is None:
        return None
    launch, targets, cohorts = configured
    try:
        rows = await db.fetch(
            "SELECT id,lower(btrim(email)) AS email,role FROM team_members "
            "WHERE id=ANY($1::varchar[]) AND active" + (" FOR SHARE" if lock_accounts else ""),
            ids,
            timeout=3,
        )
    except (asyncpg.PostgresError, TimeoutError):
        raise AccountsUnavailable from None
    accounts = {row["id"]: row for row in rows}
    if (
        set(accounts) != set(ids)
        or any(not r["email"] or not is_human_team_member(r["role"]) for r in rows)
        or accounts[ids[0]]["email"] not in OWNER_EMAILS
        or accounts[ids[1]]["email"] in OWNER_EMAILS
    ):
        return None
    return Viewer(ids[0], ids[1], False, int(rate), launch, targets, cohorts, system=True)


def windows(start: date, end: date, now: date) -> tuple[list[datetime], list[datetime]]:
    """Compare equal numbers of completed Bali days. No future or pre-launch observations."""
    previous, month, _ = bounds(start.strftime("%Y-%m"))
    first = previous + (start - month)
    days = max(timedelta(), min(min(now, end) - start, month - first))

    def midnight(d: date) -> datetime:
        return datetime.combine(d, time.min, tzinfo=BALI)

    return [midnight(first), midnight(start)], [midnight(first + days), midnight(start + days)]


async def context(db: asyncpg.Pool, start: date, end: date, now: date) -> dict[str, Any] | None:
    lower, upper = windows(start, end, now)
    days = (upper[1].date() - start).days
    lag = int(upper[1].date() == now)
    if days <= lag:
        return None
    try:
        counts = await db.fetch(SIGNALS, lower, upper, lag, timeout=3)
    except (asyncpg.PostgresError, TimeoutError):
        return None
    if len(counts) != 2:
        return None
    return {
        "days": days,
        "handoff_days": days - lag,
        "from": [d.date().isoformat() for d in lower],
        "samples": [dict(row) for row in counts],
    }


# Owner-only counts. These are never inputs to the individual calculator.
SIGNALS = """
WITH windows AS (
  SELECT * FROM unnest($1::timestamptz[], $2::timestamptz[]) AS w(lo,hi)
)
SELECT
  h.handoffs, h.matched_day,
  (SELECT count(*) FROM invoices WHERE paid_date >= lo AND paid_date < hi) AS dated_invoices,
  (SELECT count(DISTINCT matched_client_id) FROM lead_intents
   WHERE matched_at >= lo AND matched_at < hi) AS matched,
  (SELECT count(DISTINCT client_id) FROM portal_messages
   WHERE direction='client_to_team' AND created_at >= lo AND created_at < hi) AS writers,
  (SELECT count(DISTINCT r.practice_id) FROM reconciliation_log r
   WHERE r.status_after='paid' AND r.confirmed_at >= lo AND r.confirmed_at < hi
   AND r.reversal_of_id IS NULL AND NOT EXISTS
     (SELECT 1 FROM reconciliation_log v WHERE v.reversal_of_id=r.id)) AS settled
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
