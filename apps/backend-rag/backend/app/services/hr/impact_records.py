"""An immutable sequence of claims, independent checks and monthly signatures."""

from __future__ import annotations

import json
from datetime import date
from typing import Annotated, Any, Literal

import asyncpg
from pydantic import BaseModel, ConfigDict, Field

from backend.app.services.hr import impact, impact_bonus, impact_live
from backend.app.services.hr.impact import Viewer, bounds, digest, fail
from backend.app.services.hr.impact_live import RETURNED, move_reference
from backend.app.services.hr.impact_rules import (
    RULES,
    TARGETS,
    VERSION,
    EvidenceError,
    calculate,
    month_total,
)

REASONS = {
    "reject": {
        "insufficient": "More evidence needed",
        "source": "Source does not match",
        "attribution": "Attribution unconfirmed",
        "duplicate": "Benefit already counted",
        "unauthorised": "Action not authorised",
        "reversed": "Outcome reversed",
        "period": "Outside this period",
    },
    "dispute": {
        "omission": "Evidence was missed",
        "calculation": "Check the calculation",
        "correction": "I have a correction",
        "attribution": "Check who contributed",
    },
}
STATES = {
    "submit": "pending",
    "verify": "verified",
    "reject": "rejected",
    "dispute": "disputed",
    "sign": "signed",
}
Code = Annotated[str, Field(pattern=r"^[A-Za-z0-9]{10,32}$")]


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["submit", "verify", "reject", "dispute", "sign", "release"]
    bonus: impact_bonus.Approval | None = None
    revision: int = Field(ge=0, le=2**31 - 2)
    metric: str = Field(default="", max_length=24)
    reason: str = Field(default="", max_length=24)
    source: Code | None = None
    benefits: list[Code] = Field(default_factory=list, max_length=128)
    values: dict[str, int] = Field(default_factory=dict, max_length=16)
    attested: bool = False
    reading: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    plan: str = Field(pattern=r"^[0-9a-f]{64}$")


def proof(body: Submission, who: Viewer, month: str) -> dict[str, Any]:
    """An independent check re-enters the measurements and stable benefit references."""
    key = body.metric
    if not body.source or not body.benefits:
        raise fail(422, "Supply a private source code and benefit codes.")
    source = body.source.upper()
    benefits = sorted(code.upper() for code in body.benefits)
    if len(benefits) != len(set(benefits)):
        raise fail(422, "Use each benefit once.")
    try:
        amount, _ = calculate(key, body.values, who.unit, who.targets.get(month, {}).get(key))
    except EvidenceError as exc:
        raise fail(422, str(exc)) from None
    # Use the same namespace across all months, categories, source aliases and the award.
    hashes = sorted({digest(code) for code in [source, *benefits]})
    return {
        "source_ref": source,
        "facts": body.values,
        "estimate": amount,
        "benefit_hashes": hashes,
        "evidence_hash": digest([month, key, source, benefits, body.values]),
    }


def current(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {r["metric"]: r for r in rows if r["metric"]}


def _evidence_hash(latest: dict[str, dict[str, Any]]) -> str:
    return digest([[r["revision"], r["action"], r["evidence_hash"]] for r in latest.values()])


def pilot(who: Viewer) -> str:
    return digest([VERSION, who.owner, who.member, who.unit, who.launch.isoformat()])


async def history(conn: asyncpg.Connection, who: Viewer, month: str) -> list[dict[str, Any]]:
    if who.view_only:
        if await conn.fetchval("SELECT EXISTS(SELECT 1 FROM hr_impact_proofs)"):
            raise fail(409, "Restore the original pilot settings.")
        return []
    # Do not silently switch the pair, enrollment dates or unit, including between months.
    if await conn.fetchval(
        "SELECT EXISTS(SELECT 1 FROM hr_impact_proofs WHERE pilot<>$1)", pilot(who)
    ):
        raise fail(409, "Pilot settings changed. Restore the original settings.")
    rows = await conn.fetch(
        """SELECT revision,occurred_at,plan,metric,action,reason,source_ref,facts::text AS facts,
                  evidence_hash,benefit_hashes,estimate,actor_id
             FROM hr_impact_proofs
            WHERE member_id=$1 AND owner_id=$2 AND period=$3 ORDER BY revision""",
        who.member,
        who.owner,
        bounds(month)[1],
    )
    records = []
    for idx, row in enumerate(rows, 1):
        r = dict(row)
        if r["plan"] != who.plan(month) or r["revision"] != idx:
            raise fail(409, "Review the original monthly settings and history.")
        r["facts"] = json.loads(r["facts"])
        if r["source_ref"] == impact_live.AUTO:
            impact_live.validate_history(who, month, r)
        elif r["action"] == "sign":
            base = _evidence_hash(current(records))
            signed_hash = digest([base, r["facts"]]) if r["facts"] else base
            if r["evidence_hash"] != signed_hash:
                raise fail(409, "Check the signed bonus confirmation.")
        else:
            key = r["metric"]
            try:
                expected, progress = calculate(
                    key, r["facts"], who.unit, who.targets.get(month, {}).get(key)
                )
            except (EvidenceError, KeyError, TypeError):
                raise fail(409, "Historical evidence needs review.") from None
            if expected != r["estimate"]:
                raise fail(409, "Stored calculation differs. Review required.")
            r["progress"] = progress
        records.append(r)
    # The receiving submission links back to the exact authorization. Keep
    # both histories legible without modifying the originating statement.
    candidates = [
        r
        for r in records
        if r["action"] == "reject"
        and r["actor_id"] == who.owner
        and r["source_ref"] != impact_live.AUTO
        and r["reason"] in {"period", RETURNED}
    ]
    if candidates:
        refs = {code for r in candidates for code in r["benefit_hashes"]}
        # Run the same cross-period guard on display, grant and consumption.
        blocked = {
            digest(study.benefit.upper())
            for studies in who.cohorts.values()
            for study in studies.values()
        }
        blocked.update(
            row["code"]
            for row in await conn.fetch(
                """SELECT DISTINCT unnest(p.benefit_hashes) AS code
                 FROM hr_impact_proofs p WHERE p.benefit_hashes && $1::text[]
                 AND (p.action='verify' OR EXISTS (
                     SELECT FROM hr_impact_proofs s WHERE s.period=p.period AND s.action='sign'
                 ))""",
                sorted(refs),
            )
        )
        for r in candidates:
            r["protected"] = not blocked.isdisjoint(r["benefit_hashes"])
    returns = {
        move_reference(month, r["revision"]): r for r in candidates if r["reason"] == RETURNED
    }
    if returns:
        for filed in await conn.fetch(
            """SELECT reason,period,metric FROM hr_impact_proofs
               WHERE member_id=$1 AND owner_id=$2 AND action='submit' AND reason=ANY($3::text[])""",
            who.member,
            who.owner,
            list(returns),
        ):
            grant = returns[filed["reason"]]
            if grant["metric"] != filed["metric"] or "destination" in grant:
                raise fail(409, "Review the month correction history.")
            grant["destination"] = filed["period"].strftime("%Y-%m")
    return records


def returnable(rows: list[dict[str, Any]], key: str) -> bool:
    """Only an explicit wrong-period rejection of an uncredited manual bundle."""
    last = current(rows).get(key)
    return bool(
        last
        and last["action"] == "reject"
        and last["reason"] == "period"
        and last["source_ref"] != impact_live.AUTO
        and not last.get("protected", True)
    )


def event(
    body: Submission,
    who: Viewer,
    month: str,
    closed: bool,
    rows: list[dict[str, Any]],
    readings: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    action, metric = body.action, body.metric
    if not who.can_write:
        raise fail()
    if who.is_owner != (action in {"verify", "reject", "sign", "release"}):
        raise fail(403, "Action not permitted.")
    readings = readings or {}
    if body.bonus is not None and action != "sign":
        raise fail(422, "Only an owner signature can confirm a bonus.")
    if metric not in readings and body.reading is not None:
        raise fail(422, "Unexpected measurement reference.")
    if not body.attested and not (action == "dispute" and metric in readings):
        raise fail(422, "Confirm the source and eligibility checks.")
    if body.revision != len(rows) or body.plan != who.plan(month):
        raise fail(409, "This statement changed. Reload before deciding.")
    if rows and rows[-1]["action"] == "sign":
        raise fail(409, "This month has been signed.")
    if action in {"verify", "sign"} and not closed:
        raise fail(409, "Review after the period ends.")
    if action in REASONS:
        if body.reason not in REASONS[action]:
            raise fail(422, "Choose a reason.")
    elif body.reason:
        raise fail(422, "Unexpected reason.")
    if action not in {"submit", "verify"} and (body.values or body.source or body.benefits):
        raise fail(422, "Unexpected measurements.")
    latest = current(rows)
    if action == "sign":
        if any(
            k not in latest or latest[k]["evidence_hash"] != impact_live.token(who, month, k, v)
            for k, v in readings.items()
        ):
            raise fail(409, "Review the latest measurements before signing.")
        if (
            metric
            or not latest
            or any(r["action"] not in {"verify", "reject"} for r in latest.values())
        ):
            raise fail(409, "Resolve all submitted evidence before signing.")
        # Bind each decision, including any separate award, without adding it to the month.
        return {
            "source_ref": "",
            "facts": {},
            "estimate": month_total(
                {
                    k: r["estimate"]
                    for k, r in latest.items()
                    if k != "innovation" and r["action"] == "verify"
                },
                who.unit,
            ),
            "benefit_hashes": [],
            "evidence_hash": _evidence_hash(latest),
        }
    if action == "release":
        if metric in readings or not returnable(rows, metric):
            raise fail(409, "Only unused manual evidence rejected for the wrong month can move.")
    elif metric in readings:
        if body.values or body.source or body.benefits or action == "submit":
            raise fail(422, "Automatic measurements only accept a review or a dispute.")
        return impact_live.decision(
            who, month, metric, readings[metric], latest.get(metric), action, body.reading, closed
        )
    if metric not in RULES:
        raise fail(422, "Unknown measure.")
    if metric in TARGETS and metric not in who.targets.get(month, {}):
        raise fail(422, "Agree a baseline and target first.")
    prev = latest.get(metric)
    state = prev["action"] if prev else None
    allowed = {
        "submit": {None, "submit", "reject"},
        "verify": {"submit", "dispute"},
        "reject": {"submit", "dispute", "verify"},
        "dispute": {"reject", "verify"},
        "release": {"reject"},
    }
    if state not in allowed[action]:
        raise fail(409, "This action is no longer available.")
    if action == "submit":
        return proof(body, who, month)
    assert prev is not None
    if action == "verify":
        checked = proof(body, who, month)
        if checked["evidence_hash"] != prev["evidence_hash"]:
            raise fail(409, "The independent check does not match the submitted evidence.")
    return {
        key: prev[key]
        for key in ("source_ref", "facts", "estimate", "benefit_hashes", "evidence_hash")
    }


async def refile(
    conn: asyncpg.Connection,
    who: Viewer,
    body: Submission,
    origin: date,
    refs: set[str],
) -> str:
    """Consume an owner return only inside the globally locked submission."""
    month = origin.strftime("%Y-%m")
    rows = await history(conn, who, month)
    last = current(rows).get(body.metric)
    if (
        not last
        or last["action"] != "reject"
        or last["reason"] != RETURNED
        or last["actor_id"] != who.owner
        or last.get("destination")
        or not returnable(rows[: last["revision"] - 1], body.metric)
        or rows[-1]["action"] == "sign"
        or refs != set(last["benefit_hashes"])
        or body.metric in who.cohorts.get(month, {})
        or last.get("protected", True)
    ):
        return ""
    # Match the original roles of every code, even if the source also appeared
    # as a benefit. Corrected totals still require independent verification.
    original = proof(body.model_copy(update={"values": last["facts"]}), who, month)
    if original["evidence_hash"] != last["evidence_hash"]:
        return ""
    return move_reference(month, last["revision"])


async def append(
    conn: asyncpg.Connection, who: Viewer, month: str, now: date, body: Submission
) -> int:
    """One transaction orders all changes, including competing claims in different months."""
    if not who.can_write:
        raise fail()
    _, stop = who.interval(month, now)
    period = bounds(month)[1]
    async with conn.transaction():
        # This deployment has one private pair. A per-month lock would let an award race a claim.
        await conn.execute("SELECT pg_advisory_xact_lock(hashtext('hr_impact_proofs'))")
        rows = await history(conn, who, month)
        if rows and rows[-1]["action"] == "sign":
            raise fail(409, "This month has been signed.")
        checked = impact.now_bali()
        if who.cohorts.get(month) and checked.date() != now:
            raise fail(409, "The date changed. Reload this statement.")
        readings = await impact_live.measure(conn, who, month, checked)
        value = event(body, who, month, stop <= now, rows, readings)
        if body.action == "sign":
            posting = await impact_bonus.book(
                conn, who, period, stop, now, value["estimate"], body.bonus
            )
            if posting is not None:
                value["facts"] = posting
                value["evidence_hash"] = digest([value["evidence_hash"], posting])
        # Preserve the rejection and append an owner-only authorization. There
        # is no new credit, signature, or window in which another claim can win.
        action, reason = body.action, body.reason
        if action == "release":
            action, reason = "reject", RETURNED
        if body.action in {"submit", "dispute", "verify"} and body.metric not in readings:
            if body.action in {"submit", "verify"} and any(
                reading["status"] == "error" for reading in readings.values()
            ):
                raise fail(409, "Wait for source checks before adding or verifying an exception.")
            held = await impact_live.reserved(conn, who)
            refs = set(value["benefit_hashes"])
            holders = {held[ref] for ref in refs if ref in held}
            fresh = refs.difference(held)
            if holders - {(period, body.metric)}:
                if (
                    action == "submit"
                    and body.metric not in current(rows)
                    and not fresh
                    and len(holders) == 1
                ):
                    origin, key = next(iter(holders))
                    if key == body.metric and origin != period:
                        reason = await refile(conn, who, body, origin, refs)
                if not reason.startswith(impact_live.REFILED):
                    raise fail(
                        409,
                        "A source or benefit is already in use. Check other months and the award.",
                    )
                fresh = refs
            try:
                foreign = await impact_live.elsewhere(conn, who, month, checked) if fresh else set()
            except (
                asyncpg.PostgresError,
                TimeoutError,
                ValueError,
                TypeError,
                OverflowError,
                KeyError,
            ) as e:
                raise fail(409, "Wait for checks in the other months.") from e
            if any(fresh.intersection(v["refs"]) for v in readings.values()) or fresh.intersection(
                foreign
            ):
                raise fail(
                    409, "A source or benefit is already in use. Check other months and the award."
                )
        revision = await conn.fetchval(
            """INSERT INTO hr_impact_proofs
                (member_id,owner_id,period,revision,actor_id,pilot,plan,action,metric,reason,
                 source_ref,evidence_hash,benefit_hashes,facts,estimate)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14::text::jsonb,$15)
                ON CONFLICT DO NOTHING RETURNING revision""",
            who.member,
            who.owner,
            period,
            len(rows) + 1,
            who.actor,
            pilot(who),
            who.plan(month),
            action,
            body.metric,
            reason,
            value["source_ref"],
            value["evidence_hash"],
            value["benefit_hashes"],
            json.dumps(value["facts"]),
            value["estimate"],
        )
        if not revision:
            raise fail(409, "This evidence or decision is already recorded.")
        return int(revision)
