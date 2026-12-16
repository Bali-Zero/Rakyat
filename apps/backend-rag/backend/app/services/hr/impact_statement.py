"""Only verified effects contribute to the private estimate."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from backend.app.services.hr import impact_live
from backend.app.services.hr.impact import Viewer, fail
from backend.app.services.hr.impact_live import RETURNED
from backend.app.services.hr.impact_records import REASONS, STATES, current, returnable
from backend.app.services.hr.impact_rules import (
    AREAS,
    EXTRA_MEASURES,
    EXTRA_UNITS,
    MONTHLY_CAP,
    RULES,
    TARGETS,
    extra_reached,
    month_total,
    steps,
)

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


def audit_label(row: dict[str, Any]) -> str:
    if row["action"] == "reject" and row["reason"] == RETURNED:
        return "Month correction allowed" + (
            f" · Refiled in {row['destination']}" if row.get("destination") else ""
        )
    if row["action"] == "submit" and row["reason"].startswith(impact_live.REFILED):
        return str(row["reason"])
    return REASONS.get(row["action"], {}).get(row["reason"], ACTIONS[row["action"]])


def comparison(key: str, facts: dict[str, int]) -> list[str] | None:
    """Display the sample rates separately from exact, unrounded eligibility."""
    if key not in TARGETS | {"duplicates", "overwrites", "leads", "paid"}:
        return None
    return [
        f"{facts['before'] * 100 / facts['base_n']:.2f}%",
        f"{facts['after'] * 100 / facts['n']:.2f}%",
    ]


def apply_reading(
    item: dict[str, Any],
    who: Viewer,
    month: str,
    closed: bool,
    signed: bool,
    record: dict[str, Any] | None,
    reading: dict[str, Any],
) -> None:
    key = item["key"]
    if key == "speed":
        item["evidence"] = (
            "Kita compares preparation times for the same server workflow, engine and step count in production."
        )
        item["example"] = (
            "For four runs taking 100, 200, 300 and 400 ms, three finish within 300 ms. Kita uses 300 ms."
        )
    state = impact_live.review_state(who, month, key, reading, record)
    amount, progress = impact_live.amounts(who, month, key, reading)
    values = (
        reading["values"]
        if reading["status"] not in {"stale", "delayed", "error", "incomplete", "maturing", "cause"}
        else {}
    )
    rate = (
        comparison(key, values)
        if progress is not None or reading["status"] == "small_sample"
        else None
    )
    visible = impact_live.expose(who, month, key, reading)
    if key == "usage":
        minimum = who.cohorts[month][key].minimum
        sample = f"{minimum} eligible client" + ("s" if minimum != 1 else "")
        item["measure"] = (
            "Measure the share of clients who upload a valid document to a new case. "
            f"Each client counts once. Both periods require at least {sample}."
        )
        item["evidence"] = (
            "Check portal access and individual contribution. All portal upload paths count. "
            "Clients without access remain in the total."
        )
        if reading["status"] in {"ready", "small_sample"}:
            if reading["status"] == "small_sample":
                missing = minimum - values["n"]
                noun = "client" if missing == 1 else "clients"
                visible["detail"] = (
                    f"Waiting for {missing} more eligible {noun} before estimating a bonus."
                    + impact_live.drift(who.targets.get(month, {}).get(key), key, values)
                )
            visible["detail"] = (
                f"{values['after']} of {values['n']} uploaded a document. {visible['detail']}"
            )
    item.update(
        reading=visible,
        source=None,
        state=state,
        actions=impact_live.options(who.is_owner, closed, signed, state, reading["status"]),
        amount=amount if state == "verified" else None,
        provisional=amount if state in {"verified", "observed"} and not signed else None,
        observed=progress,
        values=values or None,
        rates=rate,
    )


def _observer_item(item: dict[str, Any]) -> dict[str, Any]:
    """Only rules, status and amounts. No proof references, source values or review notes."""
    public = (
        "key",
        "title",
        "state",
        "measure",
        "evidence",
        "example",
        "unit",
        "steps",
        "target",
        "amount",
        "provisional",
    )
    return {
        **{k: item[k] for k in public},
        "actions": [],
        "fields": {},
        "history": [],
        "source": None,
        "values": None,
        "rates": None,
        "observed": None,
    }


def statement(
    who: Viewer,
    month: str,
    now: date,
    rows: list[dict[str, Any]],
    readings: dict[str, dict[str, Any]] | None = None,
    *,
    enabled_accounts: int | None = None,
) -> dict[str, Any]:
    start, end = who.interval(month, now)
    if who.view_only and (rows or readings):
        raise fail()
    readings = readings or {}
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
        visible = (
            record is not None
            and (not who.is_owner or state == "verified")
            and "snapshot" not in record
        )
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
            "actions": [] if who.view_only else choices(who.is_owner, state, closed, signed),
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
                    "reason": audit_label(h),
                    "revision": h["revision"],
                }
                for h in rows
                if h["metric"] == key
            ],
        }
        prior = record.get("snapshot") if record else None
        reading = prior if signed else readings.get(key)
        if reading is not None:
            apply_reading(items[key], who, month, closed, signed, record, reading)
            if key == "usage" and who.is_owner and not signed and enabled_accounts is not None:
                items[key]["reading"]["detail"] += (
                    f" Portal access is enabled for {enabled_accounts} of {reading['values']['n']} now. "
                    "Check access during the period before approval."
                )
        else:
            if record and not signed and state == "rejected":
                if who.is_owner and returnable(rows, key):
                    items[key]["actions"] = ["release"]
                if record["reason"] == RETURNED:
                    if record.get("destination"):
                        items[key]["moved"] = True
                        items[key]["correction"] = (
                            f"Refiled in {record['destination']}. Review it there."
                        )
                        items[key]["actions"] = [] if who.is_owner else ["submit"]
                    elif record.get("protected"):
                        items[key]["correction"] = (
                            "These codes are now protected by a signed month, verification or assignment. "
                            "They cannot move again."
                        )
                    else:
                        items[key]["can_refile"] = True
                        items[key]["correction"] = (
                            "Wait for the member to refile before signing. A new review is required."
                            if who.is_owner
                            else "Select the correct unsigned month. Add the same source and all benefit "
                            "codes under this measure before signing. A new review is required."
                        )
            items[key]["provisional"] = None if signed else items[key]["amount"]
            items[key]["source_name"] = impact_live.SOURCES[key]
    groups = []
    for name, label in AREAS.items():
        entries = [items[k] for k, r in RULES.items() if r.area == name]
        amounts = [x["amount"] for x in entries if x["amount"] is not None]
        provisional = [x["provisional"] for x in entries if x["provisional"] is not None]
        cap = sum(x["steps"][-1][1] for x in entries)
        groups.append(
            {
                "name": name,
                "title": label,
                "items": entries,
                "cap": cap,
                "amount": min(cap, sum(amounts)) if amounts else None,
                "provisional": min(cap, sum(provisional)) if provisional else None,
            }
        )
    confirmed = [g["amount"] for g in groups if g["amount"] is not None]
    cap = MONTHLY_CAP * who.unit
    amount = (
        month_total(
            {
                k: i["amount"]
                for k, i in items.items()
                if k != "innovation" and i["amount"] is not None
            },
            who.unit,
        )
        if confirmed
        else None
    )
    if signed and rows[-1]["estimate"] != (amount or 0):
        raise fail(409, "Signature does not match the verified estimate.")
    running = [g["provisional"] for g in groups if g["provisional"] is not None]
    # The extra step is computed from the six measures; it has no reading or record of its own.
    extra_units = EXTRA_UNITS * who.unit
    extra_provisional = not signed and extra_reached(
        {k: i["provisional"] for k, i in items.items() if i.get("provisional") is not None},
        who.unit,
    )
    extra = {
        "title": "Extra step",
        "measures": list(EXTRA_MEASURES),
        "cap": extra_units,
        "amount": (
            extra_units
            if extra_reached(
                {k: i["amount"] for k, i in items.items() if i["amount"] is not None}, who.unit
            )
            else 0
        )
        if confirmed
        else None,
        "provisional": extra_units if extra_provisional else None,
    }
    pending = sum(
        it["state"] in {"pending", "disputed", "changed", "observed", "unavailable"}
        for it in items.values()
    )
    result = {
        "month": month,
        "months": who.months(now),
        "owner": who.is_owner,
        **({"view_only": True} if who.view_only else {}),
        "plan": who.plan(month),
        "period": [start.isoformat(), (end - timedelta(days=1)).isoformat()],
        "closed": closed,
        "revision": len(rows),
        "groups": groups,
        "award": items["innovation"],
        "extra": extra,
        "amount": amount,
        "provisional": min(cap, sum(running) + (extra_units if extra_provisional else 0))
        if running
        else None,
        "cap": cap,
        "pending": pending,
        "automatic": sum("reading" in item for key, item in items.items() if key != "innovation"),
        "missing": sum(
            item["state"] == "missing" for key, item in items.items() if key != "innovation"
        ),
        "unconfigured": sum(i["state"] == "unconfigured" for i in items.values()),
        "reasons": REASONS,
        "signed_at": rows[-1]["occurred_at"].isoformat() if signed else None,
        "can_sign": who.is_owner and closed and bool(latest) and not signed and not pending,
    }
    if who.observer:
        result.update(
            observer=True, can_sign=False, plan="", award=_observer_item(items["innovation"])
        )
        for group in groups:
            group["items"] = [_observer_item(entry) for entry in group["items"]]
    return result
