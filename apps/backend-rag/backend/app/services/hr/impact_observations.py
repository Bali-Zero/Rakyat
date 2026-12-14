"""Typed source boundary for independent instruments, never an employee submission API.

Each publication replaces the *observation* window as a unit, retaining prior versions.
The upstream instrument supplies individual observations, never an award, total or score.
Only trusted server code has this entry point. No request handler calls publish().
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, time
from typing import Any

import asyncpg

from backend.app.services.hr import impact, impact_attribution
from backend.app.services.hr.impact import BALI, Viewer, digest
from backend.app.services.hr.impact_cohorts import REFERENCE, Cohort, Window
from backend.app.services.hr.impact_native import LIMIT, TIMEOUT, Sample
from backend.app.services.hr.impact_rules import MAX_CURRENCY

_FIELDS = {
    "time": {"minutes", "overhead", "overlap"},
    "leads": {"control", "handoff"},
    "duplicates": {"duplicate"},
    "overwrites": {"incorrect"},
    "integrity": {"recurrence"},
    "contacts": {"repeat", "answered"},
    "workflows": {"production", "passed"},
    "reporting": {"accurate", "approved"},
    "initiative": {"self_initiated", "used", "benefited"},
    "innovation": {"kind", "idr"},
    "stalls": {"case", "system"},
}


def series(who: Viewer, month: str, key: str) -> str:
    return digest(["private-source-v1", who.plan(month), month, key])


async def elsewhere(conn: asyncpg.Connection, who: Viewer, month: str) -> set[str]:
    """Pending effect codes in other windows. Exclude baseline events and signed periods."""
    streams = []
    for other, studies in who.cohorts.items():
        if other == month:
            continue
        period = impact.bounds(other)[1]
        for key, study in studies.items():
            if key not in _FIELDS:
                continue
            start = max(period, who.launch)
            if study.annual_end:
                end = date.fromisoformat(study.annual_end)
                start = end.replace(year=end.year - 1)
            streams.append(
                (series(who, other, key), period, datetime.combine(start, time.min, tzinfo=BALI))
            )
    if not streams:
        return set()
    rows = await conn.fetch(
        """
        SELECT DISTINCT e->>'ref' AS ref
          FROM unnest($1::bpchar[],$2::date[],$3::timestamptz[]) AS s(stream,period,lo)
          CROSS JOIN LATERAL (SELECT events FROM hr_impact_observations
                              WHERE series=s.stream ORDER BY watermark DESC LIMIT 1) b
          CROSS JOIN LATERAL jsonb_array_elements(b.events) AS e
         WHERE (e->>'at')::timestamptz>=s.lo
           AND NOT EXISTS (SELECT FROM hr_impact_proofs p
                           WHERE p.period=s.period AND p.action='sign')
        """,
        *zip(*streams, strict=True),
        timeout=TIMEOUT,
    )
    return {row["ref"] for row in rows}


def _check(ok: bool) -> None:
    if not ok:
        raise ValueError("Incomplete observation")


def _hash(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _validate(key: str, item: dict[str, Any], water: datetime) -> datetime:
    _check(isinstance(item, dict) and set(item) == {"ref", "at", "data"} and _hash(item["ref"]))
    at = datetime.fromisoformat(item["at"])
    _check(at.tzinfo is not None and at <= water)
    data = item["data"]
    _check(isinstance(data, dict) and set(data) == _FIELDS[key])
    for field, value in data.items():
        if field in {"minutes", "overhead", "overlap"}:
            _check(type(value) is int and int(field == "minutes") <= value <= 1440)
        elif field == "handoff":
            _check(value is None or _hash(value))
        elif field == "case":
            _check(_hash(value))
        elif field == "kind":
            _check(value in ("gross", "delivery", "upkeep"))
        elif field == "idr":
            _check(type(value) is int and 0 <= value <= MAX_CURRENCY)
        else:
            _check(type(value) is bool)
    return at


async def publish(
    conn: asyncpg.Connection,
    who: Viewer,
    month: str,
    key: str,
    watermark: datetime,
    expected: int,
    events: list[dict[str, Any]],
) -> None:
    """For a trusted source connector only. Reject invalid types before persistence.

    Expected is the independent census size including comparison units. An incomplete
    delivery is recorded so it masks the older full window instead of keeping its credit.
    """
    _check(key in who.cohorts.get(month, {}) and key in _FIELDS)
    _check(watermark.tzinfo is not None and watermark <= impact.now_bali())
    _check(type(expected) is int and 0 <= expected <= LIMIT and len(events) <= LIMIT)
    unique = {}
    for raw in events:
        _check(
            set(raw) == {"code", "at", "data"}
            and isinstance(raw["code"], str)
            and re.fullmatch(REFERENCE, raw["code"]) is not None
        )
        ref = digest(raw["code"].upper())
        row = {"ref": ref, "at": raw["at"], "data": raw["data"]}
        _validate(key, row, watermark)
        _check(ref not in unique or row == unique[ref])
        unique[ref] = row
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(hashtext('hr_impact_proofs'))")
        _check(
            not await conn.fetchval(
                """
            SELECT EXISTS(SELECT FROM hr_impact_observations WHERE series=$1 AND watermark>=$2)
                OR EXISTS(SELECT FROM hr_impact_proofs WHERE period=$3 AND action='sign')
            """,
                series(who, month, key),
                watermark,
                impact.bounds(month)[1],
                timeout=TIMEOUT,
            )
        )
        await conn.execute(
            """
            INSERT INTO hr_impact_observations(series,watermark,expected,events)
            VALUES($1,$2,$3,$4::text::jsonb)
        """,
            series(who, month, key),
            watermark,
            expected,
            json.dumps(list(unique.values())),
        )


async def _window(
    conn: asyncpg.Connection, who: Viewer, month: str, key: str, w: Window
) -> tuple[Sample, list[dict[str, Any]]]:
    record = await conn.fetchrow(
        """
        SELECT watermark,expected,events::text AS body FROM hr_impact_observations
        WHERE series=$1 ORDER BY watermark DESC LIMIT 1
    """,
        series(who, month, key),
        timeout=TIMEOUT,
    )
    if not record:
        return Sample(issue="unlinked"), []
    water = record["watermark"]
    _check(water <= w.now)
    events = json.loads(record["body"])
    sample = Sample(
        through=water, counted=len(events), expected=record["expected"], fingerprint=digest(events)
    )
    if len(events) != record["expected"] or len(events) > LIMIT:
        return Sample(
            through=water, expected=record["expected"], counted=len(events), issue="incomplete"
        ), []
    if not events:
        sample.issue = "empty"
        return sample, []
    stamps = [_validate(key, r, water) for r in events]
    _check(len({r["ref"] for r in events}) == len(events))
    sample.latest = max(stamps)
    return sample, events


def _facts(key: str, before: list[dict[str, Any]], after: list[dict[str, Any]]) -> dict[str, int]:
    n = len(after)
    if key == "time":
        _check(all(d["overhead"] == d["overlap"] == 0 for d in before))
        return {
            "n": n,
            "base_n": len(before),
            "before": sum(d["minutes"] for d in before),
            "after": sum(d["minutes"] for d in after),
            "overhead": sum(d["overhead"] for d in after),
            "overlap": sum(d["overlap"] for d in after),
        }
    if key in {"duplicates", "overwrites", "contacts"}:
        flag = {"duplicates": "duplicate", "overwrites": "incorrect", "contacts": "repeat"}[key]
        _check(key != "contacts" or all(d["answered"] for d in before + after))
        return {
            "n": n,
            "base_n": len(before),
            "before": sum(d[flag] for d in before),
            "after": sum(d[flag] for d in after),
        }
    if key == "integrity":
        return {
            "incidents": sum(d["recurrence"] for d in before),
            "n": n,
            "recurrences": sum(d["recurrence"] for d in after),
        }
    if key == "workflows":
        _check(all(d["production"] for d in after))
        return {"n": n, "passed": sum(d["passed"] for d in after)}
    if key == "reporting":
        return {"n": n, "passed": sum(d["accurate"] and d["approved"] for d in after)}
    if key == "initiative":
        _check(all(d["used"] and d["self_initiated"] for d in after))
        return {"n": n, "benefited": sum(d["benefited"] for d in after)}
    _check(key == "innovation" and {d["kind"] for d in after} == {"gross", "delivery", "upkeep"})
    return {
        k: sum(d["idr"] for d in after if d["kind"] == k) for k in ("gross", "delivery", "upkeep")
    }


async def collect(
    conn: asyncpg.Connection, who: Viewer, month: str, key: str, c: Cohort, w: Window
) -> Sample:
    s, events = await _window(conn, who, month, key, w)
    if s.issue:
        return s
    lo, hi = w.start, w.until
    if c.annual_end:
        hi = datetime.combine(date.fromisoformat(c.annual_end), time.min, tzinfo=BALI)
        if w.now < hi or not s.through or s.through < hi:
            return Sample(issue="incomplete")
        lo = hi.replace(year=hi.year - 1)
    before, after = [], []
    for event in events:
        at = datetime.fromisoformat(event["at"])
        if lo <= at < hi:
            after.append(event["data"])
            s.benefits.append(event["ref"])
        elif w.baseline and w.before_end and w.baseline <= at < w.before_end:
            before.append(event["data"])
        else:
            return Sample(issue="incomplete")
    if not after or (w.baseline and not before):
        s.issue = "empty" if not after else "baseline"
        return s
    if key == "leads":
        matched = await impact_attribution.qualified(conn, c, w)
        used = set()
        for event in events:
            link = event["data"]["handoff"]
            if link is None:
                continue
            if (
                link in used
                or link not in matched
                or matched[link] != datetime.fromisoformat(event["at"])
            ):
                return Sample(issue="attribution")
            used.add(link)
        required = {
            link
            for link, touched in matched.items()
            if w.start <= touched < w.until
            or (w.baseline and w.before_end and w.baseline <= touched < w.before_end)
        }
        if used != required:
            return Sample(issue="attribution")
        facts = {}
        for control, prefix in ((True, "control_"), (False, "")):
            for rows, n, hits in ((before, "base_n", "before"), (after, "n", "after")):
                segment = [d for d in rows if d["control"] == control]
                if len(segment) < c.minimum:
                    return Sample(issue="baseline" if rows is before else "incomplete")
                facts[prefix + n] = len(segment)
                facts[prefix + hits] = sum(d["handoff"] is not None for d in segment)
        facts["attributed"] = facts["after"]
        s.facts = facts
    else:
        try:
            s.facts = _facts(key, before, after)
        except ValueError:
            s.issue = "incomplete"
    return s


async def causes(
    conn: asyncpg.Connection,
    who: Viewer,
    month: str,
    w: Window,
    sample: Sample,
) -> Sample:
    unresolved = sample.unresolved
    source, events = await _window(conn, who, month, "stalls", w)
    if source.issue:
        return sample
    by_case = {e["data"]["case"]: e["data"]["system"] for e in events}
    if len(by_case) != len(events) or by_case.keys() != unresolved.keys():
        return sample
    if any(datetime.fromisoformat(e["at"]) < unresolved[e["data"]["case"]] for e in events):
        return sample
    sample.through = source.through
    sample.fingerprint = digest([sample.fingerprint, source.fingerprint])
    sample.benefits.extend(unresolved)
    sample.benefits.extend(e["ref"] for e in events)
    sample.counted += len(events)
    sample.facts = {"n": sample.counted, "late": sum(by_case.values())}
    sample.issue = "" if sample.counted == sample.expected else "incomplete"
    return sample
