"""Read measurements and bind owner decisions to the exact, reproducible server snapshot."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import date, datetime
from fractions import Fraction
from typing import Any

import asyncpg

from backend.app.services.hr import (
    impact,
    impact_delays,
    impact_native,
    impact_observations,
    impact_receipts,
)
from backend.app.services.hr.impact import Viewer, digest, fail
from backend.app.services.hr.impact_cohorts import BASELINE, NATIVE, Cohort, Window
from backend.app.services.hr.impact_native import Sample
from backend.app.services.hr.impact_rules import TARGETS, EvidenceError, calculate

AUTO = "@observed/1"  # Outside the alphabet accepted for manual evidence.
REFILED = "Refiled from "  # Server-only audit marker on a new manual submission.
RETURNED = "month_correction"
SOURCES = {
    "time": "Timed work and extra steps",
    "leads": "Comparable visits and matched enquiries",
    "paid": "Matched enquiries and first settled invoices",
    "duplicates": "Checked CRM intake",
    "overwrites": "Document field checks",
    "stalls": "Payments and verified deliveries",
    "integrity": "Recurring issue checks",
    "usage": "Client uploads to new portal cases",
    "contacts": "Reviewed WhatsApp cases",
    "replies": "WhatsApp client questions and team replies",
    "completion": "First portal invitations and registrations",
    "invitations": "New cases without a portal account and their first invitation",
    "passports": "Uploaded passports, their readings and the client cards",
    "speed": "Production server time (75th percentile)",
    "workflows": "Production journey checks",
    "reporting": "Report checks and approvals",
    "initiative": "Adoption and benefit checks",
    "innovation": "Closed annual accounts",
}
# A calculation contract can exist without any live producer for this cohort.
_MISSING = {
    "time": "comparable task times, extra work and overlap. Attendance alone cannot show time saved",
    "leads": "all visits, including the comparison group. WhatsApp matches alone cannot show extra enquiries",
    "duplicates": "a complete set of new records checked for duplicates in both periods",
    "overwrites": "field checks before and after updates. A document scan cannot confirm accuracy",
    "integrity": "repeat incident checks before and after the change",
    "contacts": "answered cases checked for repeated questions in both periods",
    "replies": "every client question of the period with its first human reply time, in both periods",
    "workflows": "results for every agreed production journey, including failures",
    "reporting": "accuracy checks and independent approval for each required report",
    "initiative": "independent confirmation of the idea, its use and its benefit",
    "innovation": "closed annual results with delivery and upkeep costs",
}
EXPLAIN = {
    "unassigned": "No agreed group yet. Team activity alone does not count.",
    "empty": "No eligible observations in this period yet.",
    "baseline": "A comparable earlier sample is missing.",
    "incomplete": "Coverage is incomplete. No estimate for this measure.",
    "small_sample": "Too few eligible clients to estimate a bonus.",
    "target": "Agree the starting rate and goal before estimating.",
    "delayed": "The source is late. Waiting for an update.",
    "maturing": "Waiting for a full day after payment.",
    "cause": "Payment can change the status automatically. Kita needs a verified delivery or the cause of a delay.",
    "stale": "The last observation is out of date.",
    "error": "Could not check this source. The page will try again.",
    "overlap": "This benefit may already be in use. Check the overlap.",
    "unlinked": "Waiting for an independent record of the effect.",
    "ready": "Measured automatically. The owner decides after the period closes.",
    "uncertain": "The measured sample does not establish the required comparison.",
    "attribution": (
        "The visit records do not match the verified enquiries. "
        "Each enquiry must appear once at its original time."
    ),
    "handoff": (
        "Kita could not verify the WhatsApp enquiry code against the client record. "
        "Timing alone cannot confirm the enquiry."
    ),
}


def assess(
    key: str, study: Cohort, sample: Sample, window: Window, target: tuple[int, ...] | None
) -> str:
    if sample.issue:
        return sample.issue
    if key in TARGETS and target is None:
        return "target"
    if not sample.latest or not sample.counted:
        return "empty"
    if sample.counted != sample.expected:
        return "incomplete"
    # Once a target is agreed the earlier sample was judged then and is not checked again.
    if (
        key in BASELINE
        and key not in TARGETS
        and sample.facts.get("base_n", sample.baseline_count) < study.minimum
    ):
        return "baseline"
    too_few = sample.facts.get("n", sample.counted) < study.minimum
    if too_few and key != "usage":
        return "incomplete"
    through = sample.through or sample.latest
    lag = (min(window.end, window.now) - through).total_seconds()
    if lag > study.max_age_hours * 7200:
        return "stale"
    if lag > study.max_age_hours * 3600:
        return "delayed"
    if sample.through and window.now >= window.end and sample.through < window.end:
        return "incomplete"
    return "small_sample" if too_few else "ready"


def capture(who: Viewer, month: str, key: str, w: Window, s: Sample) -> dict[str, Any]:
    study = who.cohorts[month][key]
    target = who.targets.get(month, {}).get(key)
    status = assess(key, study, s, w, target)
    # A descriptive rate still requires the agreed baseline and valid fractions.
    if status in {"ready", "small_sample"}:
        try:
            calculate(key, s.facts, who.unit, target)
        except EvidenceError:
            status = "uncertain"
    reading = {
        "status": status,
        "values": s.facts,
        "observed_at": s.latest.isoformat() if s.latest else None,
        "through": s.through.isoformat() if s.through else None,
        "comparison": [w.baseline.isoformat(), w.before_end.isoformat()]
        if w.baseline and w.before_end
        else None,
        "period": [w.start.isoformat(), w.end.isoformat()],
        "counted": s.counted,
        "expected": s.expected,
        "fingerprint": s.fingerprint,
        "refs": sorted(set(s.benefits) | {digest(study.benefit.upper())}),
    }
    if s.unsent is not None:
        reading["unsent"] = s.unsent
    return reading


def token(who: Viewer, month: str, key: str, reading: dict[str, Any]) -> str:
    return digest([AUTO, who.plan(month), month, key, reading])


def amounts(
    who: Viewer, month: str, key: str, reading: dict[str, Any]
) -> tuple[int | None, int | float | None]:
    if reading["status"] != "ready":
        return None, None
    return calculate(key, reading["values"], who.unit, who.targets.get(month, {}).get(key))


def drift(target: tuple[int, ...] | None, key: str, values: dict[str, int]) -> str:
    """Both figures when the recount of the earlier period no longer reads the agreed baseline."""
    base_n = values.get("base_n", 0)
    if key not in TARGETS or not target or not base_n or "before" not in values:
        return ""
    now = round(Fraction(values["before"] * 10000, base_n))
    if now == target[0]:
        return ""
    return (
        f" The earlier period now counts {values['before']} of {base_n} ({now / 100:g}%); the agreed "
        f"baseline of {target[0] / 100:g}% stays fixed and the result is compared with the goal only."
    )


def expose(who: Viewer, month: str, key: str, reading: dict[str, Any]) -> dict[str, Any]:
    visible = {
        k: reading[k]
        for k in ("status", "observed_at", "through", "comparison", "period", "counted", "expected")
    }
    visible.update(
        origin=SOURCES[key],
        detail=EXPLAIN[reading["status"]],
        token=token(who, month, key, reading),
    )
    if reading["status"] == "unlinked" and key in _MISSING:
        visible["detail"] = f"No source has supplied {_MISSING[key]}."
    if reading.get("unsent"):
        visible["detail"] += (
            f" {reading['unsent']} invitation(s) of the period have no sent email and do not count."
        )
    if key == "passports" and reading["status"] == "incomplete":
        waiting = reading["expected"] - reading["counted"]
        if waiting > 0:
            visible["detail"] = (
                f"{waiting} client(s) have no passport read correctly yet. A client still without "
                "one when the period closes counts as not read."
            )
    note = drift(who.targets.get(month, {}).get(key), key, reading["values"])
    if note:
        visible["baseline_note"] = note.strip()
    if key == "speed" and reading["status"] == "incomplete":
        visible["detail"] = "Waiting for complete, consistent production timings in both periods."
    return visible


def move_reference(month: str, revision: int) -> str:
    return f"{REFILED}{month}, revision {revision}"


def _recipient(edges: dict[date, date]) -> date:
    """Resolve one custody chain without trusting clock order, even on tied writes."""
    roots = set(edges) - set(edges.values())
    if len(roots) != 1:
        raise fail(409, "Check the month correction history.")
    period = roots.pop()
    seen = set()
    while period in edges and period not in seen:
        seen.add(period)
        period = edges[period]
    if period in seen or len(seen) != len(edges):
        raise fail(409, "Check the month correction history.")
    return period


async def reserved(conn: asyncpg.Connection, who: Viewer) -> dict[str, tuple[date, str]]:
    # A return alone never frees a code. Only the accepted, linked resubmission
    # moves its reservation. Later duplicate decisions cannot take it away.
    # Only a ready reading establishes ownership. A missing, stale or contested
    # observation cannot reserve someone else's events by being disputed first.
    rows = await conn.fetch(
        """
        SELECT period,metric,benefit_hashes,action,reason,actor_id,source_ref,revision,
               CASE WHEN facts->'snapshot'->>'status' = 'ready'
                    THEN facts->'snapshot'->>'refs' END AS extras
          FROM hr_impact_proofs WHERE metric<>'' ORDER BY occurred_at,period,revision
        """,
        timeout=2,
    )
    grants = {
        move_reference(row["period"].strftime("%Y-%m"), row["revision"]): row
        for row in rows
        if row["action"] == "reject"
        and row["reason"] == RETURNED
        and row["actor_id"] == who.owner
        and row["source_ref"] != AUTO
    }
    moves: dict[str, tuple[str, dict[date, date]]] = {}
    result = {}
    for row in rows:
        if row["action"] == "submit" and row["reason"].startswith(REFILED):
            grant = grants.get(row["reason"])
            if (
                grant is None
                or row["actor_id"] != who.member
                or any(row[k] != grant[k] for k in ("metric", "source_ref", "benefit_hashes"))
            ):
                raise fail(409, "Check the month correction history.")
            for ref in row["benefit_hashes"]:
                key, edges = moves.setdefault(ref, (row["metric"], {}))
                if key != row["metric"] or grant["period"] in edges:
                    raise fail(409, "Check the month correction history.")
                edges[grant["period"]] = row["period"]
        for ref in [*row["benefit_hashes"], *json.loads(row["extras"] or "[]")]:
            result.setdefault(ref, (row["period"], row["metric"]))
    for ref, (key, edges) in moves.items():
        result[ref] = (_recipient(edges), key)
    for active, studies in who.cohorts.items():
        for key, study in studies.items():
            result.setdefault(digest(study.benefit.upper()), (impact.bounds(active)[1], key))
    return result


async def elsewhere(conn: asyncpg.Connection, who: Viewer, month: str, now: datetime) -> set[str]:
    """Re-evaluate only open months with published delay findings (at most three)."""
    async with asyncio.timeout(0.7):
        refs = await impact_observations.elsewhere(conn, who, month)
        for other, studies in who.cohorts.items():
            study = studies.get("stalls")
            if not study or other == month:
                continue
            _, period, stop = impact.bounds(other)
            if not await conn.fetchval(
                """SELECT EXISTS (SELECT FROM hr_impact_observations WHERE series=$1)
                   AND NOT EXISTS (SELECT FROM hr_impact_proofs WHERE period=$2 AND action='sign')""",
                impact_observations.series(who, other, "stalls"),
                period,
                timeout=impact_native.TIMEOUT,
            ):
                continue
            w = Window.of(max(period, who.launch), min(stop, who.stop), now, study)
            sample = await impact_delays.stalls(conn, who, other, study, w)
            # Pending findings compete before the sample reaches its minimum.
            # They establish durable ownership only through a ready review.
            if sample.issue in {"", "maturing"}:
                refs.update(sample.benefits)
        return refs


async def measure(
    conn: asyncpg.Connection, who: Viewer, month: str, now: datetime
) -> dict[str, dict[str, Any]]:
    studies = who.cohorts.get(month, {})
    if not studies:
        return {}
    start, end = who.interval(month, now.date())
    registered = await reserved(conn, who)
    try:
        async with conn.transaction():
            foreign = await elsewhere(conn, who, month, now)
    except (asyncpg.PostgresError, TimeoutError, ValueError, TypeError, OverflowError, KeyError):
        foreign = None
    period = impact.bounds(month)[1]
    readings = {}
    for key, study in studies.items():
        window = Window.of(start, end, now, study)
        try:
            # A missing or slow business relation rolls back only this savepoint.
            async with conn.transaction():
                async with asyncio.timeout(0.7):
                    if key == "stalls":
                        sample = await impact_delays.stalls(conn, who, month, study, window)
                    elif key == "paid":
                        sample = await impact_receipts.payments(conn, study, window, who.launch)
                    elif key in NATIVE:
                        sample = await impact_native.compare(conn, key, study, window)
                    else:
                        sample = await impact_observations.collect(
                            conn, who, month, key, study, window
                        )
                    if key in NATIVE:
                        await impact_native.coverage(conn, key, study, window, sample)
        except (
            asyncpg.PostgresError,
            TimeoutError,
            ValueError,
            TypeError,
            OverflowError,
            KeyError,
        ):
            sample = Sample(issue="error")
        readings[key] = capture(who, month, key, window, sample)
    # A new reference has to be unique even when other references on the same
    # measurement were reviewed earlier. Resolve competition per benefit.
    contenders = Counter(ref for row in readings.values() for ref in row["refs"])
    if foreign is not None:
        contenders.update(foreign)
    for key, reading in readings.items():
        if foreign is None and (key not in NATIVE or key == "stalls"):
            reading["status"] = "error"
        clash = any(
            registered[ref] != (period, key) if ref in registered else contenders[ref] > 1
            for ref in reading["refs"]
        )
        if clash and reading["status"] == "ready":
            reading["status"] = "overlap"
    return readings


def review_state(
    who: Viewer, month: str, key: str, reading: dict[str, Any], previous: dict[str, Any] | None
) -> str:
    if not previous:
        return "observed" if reading["status"] == "ready" else "unavailable"
    if previous["action"] == "dispute":
        return "disputed"
    if token(who, month, key, reading) != previous["evidence_hash"]:
        return "changed"
    return "verified" if previous["action"] == "verify" else "rejected"


def options(owner: bool, closed: bool, signed: bool, state: str, status: str) -> list[str]:
    if signed or status == "error":
        return []
    if not owner:
        return [] if state == "disputed" else ["dispute"]
    if not closed or state == "rejected":
        return []
    if state != "verified" and status == "ready":
        return ["verify", "reject"]
    return ["reject"]


def decision(
    who: Viewer,
    month: str,
    key: str,
    reading: dict[str, Any],
    previous: dict[str, Any] | None,
    action: str,
    seen: str | None,
    closed: bool,
) -> dict[str, Any]:
    observed = token(who, month, key, reading)
    if seen != observed:
        raise fail(409, "The measurement changed. Check the current result.")
    state = review_state(who, month, key, reading, previous)
    if action not in options(who.is_owner, closed, False, state, reading["status"]):
        raise fail(409, "This measurement cannot be decided now.")
    amount, _ = amounts(who, month, key, reading)
    return {
        "source_ref": AUTO,
        "facts": {"snapshot": reading},
        "estimate": amount or 0,
        "evidence_hash": observed,
        "benefit_hashes": [digest(who.cohorts[month][key].benefit.upper())],
    }


def validate_history(who: Viewer, month: str, row: dict[str, Any]) -> None:
    key = row["metric"]
    try:
        reading = row["facts"]["snapshot"]
        amount, progress = amounts(who, month, key, reading)
        if (
            row["evidence_hash"] != token(who, month, key, reading)
            or row["estimate"] != (amount or 0)
            or (row["action"] == "verify" and amount is None)
            or key not in who.cohorts.get(month, {})
        ):
            raise ValueError
    except (ValueError, KeyError, TypeError, EvidenceError):
        raise fail(409, "The saved measurement needs review.") from None
    row.update(progress=progress, snapshot=reading, facts=reading["values"])


# Related activity can explain a gap, but no team count belongs in a personal calculation.
_RELATED = {
    "speed": ("workflow_analytics", "timestamp", "Workflow timings"),
    "leads": ("lead_intents", "created_at", "Enquiry handoffs"),
    "paid": ("invoices", "paid_date", "Dated invoices"),
    "stalls": ("practice_status_log", "changed_at", "Case transitions"),
    "usage": ("documents", "created_at", "Document activity"),
    "completion": ("client_invitations", "created_at", "Portal invitations"),
    "overwrites": ("crm_passport_ocr_jobs", "created_at", "Document reads"),
}


async def availability(
    conn: asyncpg.Connection, start: date, end: date, now: datetime, keys: set[str]
) -> dict[str, str]:
    # Independent hints. A missing source must not hide the others.
    lo = datetime.combine(start, datetime.min.time(), tzinfo=impact.BALI)
    hi = min(now, datetime.combine(end, datetime.min.time(), tzinfo=impact.BALI))
    result = {}
    for metric, (table, col, label) in _RELATED.items():
        if metric not in keys:
            continue
        scope = " AND served_in_production AND execution_time_ms>0" if metric == "speed" else ""
        try:
            async with conn.transaction():
                if await conn.fetchval(
                    f"SELECT EXISTS (SELECT FROM {table} WHERE {col}>=$1 AND {col}<$2{scope})",
                    lo,
                    hi,
                    timeout=0.2,
                ):
                    result[metric] = label
        except (asyncpg.PostgresError, TimeoutError):
            continue
    return result
