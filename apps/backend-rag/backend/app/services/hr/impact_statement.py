"""Only verified effects contribute to the private estimate."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from backend.app.services.hr.impact import Viewer, fail
from backend.app.services.hr.impact_records import REASONS, STATES, current
from backend.app.services.hr.impact_rules import AREAS, MONTHLY_CAP, RULES, TARGETS, steps

ACTIONS = {
    "submit": "Evidence submitted",
    "verify": "Independently verified",
    "sign": "Month signed",
    "reject": "Rejected",
    "dispute": "Review requested",
}


def choices(owner: bool, state: str, closed: bool, signed: bool) -> list[str]:
    if signed or state == "unconfigured":
        return []
    if owner:
        if state in {"pending", "disputed"}:
            return ["verify", "reject"] if closed else ["reject"]
        return ["reject"] if state == "verified" else []
    return {
        "missing": ["submit"],
        "pending": ["submit"],
        "verified": ["dispute"],
        "rejected": ["submit", "dispute"],
    }.get(state, [])


def comparison(key: str, facts: dict[str, int]) -> list[str] | None:
    """Display the sample rates separately from exact, unrounded eligibility."""
    if key not in TARGETS | {"duplicates", "overwrites", "leads", "paid"}:
        return None
    return [
        f"{facts['before'] * 100 / facts['base_n']:.2f}%",
        f"{facts['after'] * 100 / facts['n']:.2f}%",
    ]


def statement(who: Viewer, month: str, now: date, rows: list[dict[str, Any]]) -> dict[str, Any]:
    start, end = who.interval(month, now)
    signed = bool(rows and rows[-1]["action"] == "sign")
    closed = end <= now
    latest = current(rows)
    items = {}
    for key, r in RULES.items():
        target = who.targets.get(month, {}).get(key)
        record = latest.get(key)
        state = STATES[record["action"]] if record else "missing"
        if key in TARGETS and target is None:
            state = "unconfigured"
        # The owner must independently reconstruct the figures before seeing the member's values.
        visible = record is not None and (not who.is_owner or state == "verified")
        items[key] = {
            "key": key,
            "title": r.title,
            "fields": r.fields,
            "measure": r.measure,
            "evidence": r.evidence,
            "example": r.example,
            "unit": r.unit,
            "steps": steps(key, who.unit),
            "target": target,
            "state": state,
            "actions": choices(who.is_owner, state, closed, signed),
            "amount": record["estimate"] if record and state == "verified" else None,
            "observed": record["progress"] if record and visible else None,
            "values": record["facts"] if record and visible else None,
            "rates": comparison(key, record["facts"]) if record and visible else None,
            "source": record["source_ref"] if record else None,
            "history": [
                {
                    "state": STATES[h["action"]],
                    "at": h["occurred_at"].isoformat(),
                    "by": "Owner" if h["actor_id"] == who.owner else "Member",
                    "reason": REASONS.get(h["action"], {}).get(h["reason"], ACTIONS[h["action"]]),
                    "revision": h["revision"],
                }
                for h in rows
                if h["metric"] == key
            ],
        }
    groups = []
    for name, label in AREAS.items():
        entries = [items[k] for k, r in RULES.items() if r.area == name]
        amounts = [x["amount"] for x in entries if x["amount"] is not None]
        cap = sum(x["steps"][-1][1] for x in entries)
        groups.append(
            {
                "name": name,
                "title": label,
                "items": entries,
                "cap": cap,
                "amount": min(cap, sum(amounts)) if amounts else None,
            }
        )
    confirmed = [g["amount"] for g in groups if g["amount"] is not None]
    cap = MONTHLY_CAP * who.unit
    amount = min(cap, sum(confirmed)) if confirmed else None
    if signed and rows[-1]["estimate"] != (amount or 0):
        raise fail(409, "Signature does not match the verified estimate.")
    pending = sum(it["state"] in {"pending", "disputed"} for it in items.values())
    return {
        "month": month,
        "months": who.months(now),
        "owner": who.is_owner,
        "plan": who.plan(month),
        "period": [start.isoformat(), (end - timedelta(days=1)).isoformat()],
        "closed": closed,
        "revision": len(rows),
        "groups": groups,
        "award": items["innovation"],
        "amount": amount,
        "cap": cap,
        "pending": pending,
        "missing": sum(
            item["state"] == "missing" for key, item in items.items() if key != "innovation"
        ),
        "unconfigured": sum(i["state"] == "unconfigured" for i in items.values()),
        "reasons": REASONS,
        "signed_at": rows[-1]["occurred_at"].isoformat() if signed else None,
        "can_sign": who.is_owner and closed and bool(latest) and not signed and not pending,
    }
