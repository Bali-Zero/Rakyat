"""The duty reads (B3-3): the desk of what is due and the history of a company's duties.

A duty is a recurring obligation of a company (monthly tax, the LKPM, the annual return) whose periods are
claimed by practices (table practice_periods, B3-2). Nothing here is stored: a proposal is computed when it is
read, from the claims, the decisions (table company_duty_decisions, 469) and the engine's dates
(obligations_register). No function opens a transaction: the route opens one read-only snapshot.

The period arithmetic and duty_window are pure and tested without a database. The day is always a parameter
(today), so every function is testable on a fixed day.
"""

from __future__ import annotations

import functools
import logging
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg

from backend.app.utils.service_accounts import TEAM_ROLES
from backend.services.compliance.obligations_register import (
    ObligationRule,
    ProfileInputs,
    _review_reason,
    due_date_for,
    load_catalog,
    profile_inputs,
)
from backend.services.crm.practice_cases import _state
from backend.services.crm.practice_periods import unit_of
from backend.services.crm.practice_subject_company import ACTIVE_LINK_SQL
from backend.services.crm.welcome.log_facts import id_fact

logger = logging.getLogger(__name__)

WITA = ZoneInfo("Asia/Makassar")
CLOSURE_TYPES = ("company_dissolving", "tax_close_pma_company", "tax_npwp_closing")
_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
_SIZE = {"month": 12, "quarter": 4, "year": 1}
_MAX_KEYS = 1200  # a bound on every key walk: a hundred years of months
_NEXT_DUE_SCAN = 24
_HISTORY = 3
_CONDITION_LABELS = {
    "has_employees": "if the company has employees",
    "pkp": "if PKP",
}


def today_wita() -> date:
    """The WITA date, the day the reads are taken on."""
    return datetime.now(WITA).date()


# -- period arithmetic (5.1) -------------------------------------------------------------------------------------


def _parts(key: str) -> tuple[str, int, int]:
    unit = unit_of(key)
    if unit == "month":
        return unit, int(key[:4]), int(key[5:7])
    if unit == "quarter":
        return unit, int(key[:4]), int(key[6])
    if unit == "year":
        return unit, int(key[2:]), 1
    raise ValueError(f"malformed period key {key!r}")


def _make(unit: str, year: int, n: int) -> str:
    if unit == "month":
        return f"{year:04d}-{n:02d}"
    if unit == "quarter":
        return f"{year:04d}-Q{n}"
    return f"FY{year:04d}"


def next_key(key: str) -> str:
    unit, year, n = _parts(key)
    return _make(unit, year + 1, 1) if n >= _SIZE[unit] else _make(unit, year, n + 1)


def prev_key(key: str) -> str:
    unit, year, n = _parts(key)
    return _make(unit, year - 1, _SIZE[unit]) if n <= 1 else _make(unit, year, n - 1)


def key_le(a: str, b: str) -> bool:
    """Keys of one unit compare as strings (2026-09 < 2026-10, 2026-Q3 < 2026-Q4, FY2026 < FY2027)."""
    if unit_of(a) is None or unit_of(a) != unit_of(b):
        raise ValueError(f"keys of different units: {a!r}, {b!r}")
    return a <= b


def current_key(today: date, unit: str, fiscal_year_end: str = "12-31") -> str:
    """The period of the day: its month, its calendar quarter, or the fiscal year that contains it."""
    if unit == "month":
        return _make(unit, today.year, today.month)
    if unit == "quarter":
        return _make(unit, today.year, (today.month - 1) // 3 + 1)
    after_year_end = (today.month, today.day) > (int(fiscal_year_end[:2]), int(fiscal_year_end[3:]))
    return _make(unit, today.year + int(after_year_end), 0)


def period_label(key: str) -> str:
    unit, year, n = _parts(key)
    return f"{_MONTHS[n - 1]} {year}" if unit == "month" else key


def _keys_from(start: str, stop: str) -> list[str]:
    out: list[str] = []
    key = start
    while key_le(key, stop) and len(out) < _MAX_KEYS:
        out.append(key)
        key = next_key(key)
    return out


# -- the window of 5.2 (pure) ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ClaimFact:
    """One live claim of a (company, duty), as the window reads it."""

    period_key: str
    cancelled: bool  # its practice is cancelled
    claimer: bool  # its practice type is a claimer of the duty
    recorded_at: datetime


@dataclass(frozen=True)
class DecisionFact:
    id: int
    decision: str
    period_key: str
    decided_at: datetime


@dataclass(frozen=True)
class Window:
    carried: bool
    proposed: tuple[str, ...]
    earlier_without_practice: int
    next_due_key: str | None
    stopped_from: str | None
    latest_key: str | None  # the key of the latest counted claim


def company_is_active(status: str | None) -> bool:
    """lower(btrim(coalesce(status, 'active'))) = 'active': the column default is active, NULL is active."""
    return (status if status is not None else "active").strip().lower() == "active"


def duty_window(
    *,
    unit: str,
    opens: str,
    look_back: int,
    fiscal_year_end: str,
    claims: Sequence[ClaimFact],
    decisions: Sequence[DecisionFact],
    today: date,
    active: bool = True,
) -> Window:
    """The periods to propose for one company and one duty, and when the next one falls due."""
    counted = [c for c in claims if not c.cancelled and c.claimer]
    ordered = sorted(
        (d for d in decisions if unit_of(d.period_key) == unit), key=lambda d: (d.decided_at, d.id)
    )
    stop: str | None = None
    resume: str | None = None
    last_move = next((d for d in reversed(ordered) if d.decision != "not_needed"), None)
    if last_move is not None and last_move.decision == "resume":
        resume = last_move.period_key
    elif last_move is not None:
        # A claim made after a stop, at or past its period, carries the duty again: the stop is void.
        voided = any(
            c.recorded_at > last_move.decided_at and c.period_key >= last_move.period_key
            for c in counted
        )
        stop = None if voided else last_move.period_key
    if not counted:
        return Window(False, (), 0, None, stop, None)
    latest = max(c.period_key for c in counted)
    if not active:
        return Window(True, (), 0, None, stop, latest)
    lower = next_key(latest)
    if resume is not None and not key_le(resume, lower):
        lower = resume
    current = current_key(today, unit, fiscal_year_end)
    upper = current if opens == "period_start" else prev_key(current)
    held = {c.period_key for c in claims if not c.cancelled}
    not_needed = {d.period_key: d.decision == "not_needed" for d in ordered}

    def excluded(key: str) -> bool:
        return key in held or not_needed.get(key, False)

    def stopped(key: str) -> bool:
        return stop is not None and key >= stop

    candidates = [k for k in _keys_from(lower, upper) if not stopped(k) and not excluded(k)]
    proposed = tuple(candidates[-look_back:])
    next_due: str | None = proposed[0] if proposed else None
    if next_due is None:
        key = next_key(upper)
        key = key if key_le(lower, key) else lower
        for _ in range(_NEXT_DUE_SCAN):
            if stopped(key):
                break
            if not excluded(key):
                next_due = key
                break
            key = next_key(key)
    return Window(True, proposed, len(candidates) - len(proposed), next_due, stop, latest)


# -- the dates of one period (5.3) -------------------------------------------------------------------------------


@functools.cache
def _rules() -> dict[str, ObligationRule]:
    return {rule.id: rule for rule in load_catalog()}


def _condition(rule: ObligationRule, missing: Iterable[str]) -> dict[str, Any] | None:
    attrs: list[str] = []
    labels: list[str] = []
    for predicate in rule.applies_if:
        if predicate.attr not in missing:
            continue
        attrs.append(predicate.attr)
        if predicate.attr == "company_type":
            values = predicate.value if predicate.op == "in" else (predicate.value,)
            labels.append("if the company type is " + " or ".join(str(v) for v in values))
        else:
            labels.append(
                _CONDITION_LABELS.get(predicate.attr, "if " + predicate.attr.replace("_", " "))
            )
    return {"attrs": attrs, "label": " and ".join(labels)} if attrs else None


def dates_for_period(
    rule_ids: Sequence[str], inputs: ProfileInputs, period_key: str, today: date
) -> list[dict[str, Any]]:
    """Every date of one period of a duty for one company, by due date then rule id.

    A predicate on an attribute the company's record supplies is tested (one false drops the rule); a predicate on
    an attribute it does not supply makes the date conditional instead of dropping it."""
    rules = _rules()
    out: list[dict[str, Any]] = []
    for rule_id in rule_ids:
        rule = rules.get(rule_id)
        if rule is None:
            continue
        known = (p for p in rule.applies_if if p.attr not in inputs.missing_attributes)
        if not all(p.holds(inputs.profile) for p in known):
            continue
        due = due_date_for(rule, period_key, inputs.profile.fiscal_year_end)
        out.append(
            {
                "rule_id": rule.id,
                "rule_name": rule.name,
                "due_date": due.isoformat(),
                "overdue": due < today,
                "verified": rule.verified,
                "condition": _condition(rule, inputs.missing_attributes),
                "needs_review_reason": _review_reason(rule, due),
            }
        )
    return sorted(out, key=lambda d: (d["due_date"], d["rule_id"]))


def _first_due(dates: list[dict[str, Any]]) -> tuple[str | None, bool]:
    return (dates[0]["due_date"], dates[0]["overdue"]) if dates else (None, False)


# -- routing and visibility (5.4) --------------------------------------------------------------------------------


def _norm(value: str | None) -> str | None:
    return value.strip().lower() if isinstance(value, str) and value.strip() else None


def _sees(owners: list[str] | None, assigned_to: str | None) -> bool:
    """The practice-assignment scope of assignment_clause: unrestricted, or the assignee is one of the owners."""
    return owners is None or _norm(assigned_to) in owners


def _ref(owners: list[str] | None, practice_id: int, assigned_to: str | None) -> dict[str, Any]:
    return {"practice_id": practice_id} if _sees(owners, assigned_to) else {"hidden": True}


def _proposal_visible(
    owners: list[str] | None, grant: str, consultant: Mapping[str, Any] | None
) -> bool:
    if owners is None:
        return True
    if consultant is not None:
        return consultant["email"] in owners
    return grant == "tax" and bool(owners)


def review_reasons(row: Mapping[str, Any], unit: str, inputs: ProfileInputs) -> list[str]:
    """Why a live claim goes under To review (5.8), in this order: its practice's type can no longer claim the duty;
    it is an annual claim recorded under another fiscal year end than the company's today. A claim recorded with no
    year end (NULL) is never flagged for the second; a monthly or quarterly key does not depend on the year end."""
    reasons: list[str] = []
    if not row["claimer"]:
        reasons.append("type_not_claimer")
    recorded = row["fiscal_year_end_at_claim"]
    if unit == "year" and recorded is not None and recorded != inputs.profile.fiscal_year_end:
        reasons.append("fiscal_year_end_changed")
    return reasons


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


# -- reads -------------------------------------------------------------------------------------------------------


async def _duties(conn: asyncpg.Connection) -> dict[str, dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT k.key, g.label, k.unit, k.opens, k.look_back, k.rule_ids
        FROM duty_kinds k JOIN service_groups g ON g.key = k.key
        ORDER BY k.key
        """
    )
    claimers = await conn.fetch(
        """
        SELECT dc.duty_key, pt.id, pt.code, pt.name, pt.is_active
        FROM duty_claimers dc JOIN practice_types pt ON pt.id = dc.practice_type_id
        ORDER BY dc.duty_key, pt.code, pt.id
        """
    )
    duties = {
        r["key"]: {
            "key": r["key"],
            "label": r["label"],
            "unit": r["unit"],
            "opens": r["opens"],
            "look_back": r["look_back"],
            "rule_ids": list(r["rule_ids"]),
            "open_types": [],
            "claimer_ids": set(),
        }
        for r in rows
    }
    for c in claimers:
        duty = duties.get(c["duty_key"])
        if duty is None:
            continue
        duty["claimer_ids"].add(c["id"])
        if c["is_active"]:
            duty["open_types"].append(
                {"practice_type_id": c["id"], "code": c["code"], "name": c["name"]}
            )
    return duties


async def _live_claims(
    conn: asyncpg.Connection, company_ids: list[int] | None
) -> list[asyncpg.Record]:
    return await conn.fetch(
        """
        SELECT pp.id AS claim_id, pp.company_id, pp.duty_key, pp.period_key, pp.discharged_on,
               pp.discharge_references, pp.recorded_at, pp.fiscal_year_end_at_claim,
               p.id AS practice_id, p.status, p.client_id, p.assigned_to, p.practice_type_id,
               pt.code AS type_code,
               EXISTS (SELECT 1 FROM duty_claimers dc
                       WHERE dc.duty_key = pp.duty_key AND dc.practice_type_id = p.practice_type_id) AS claimer,
               c.company_name, c.company_type, c.status AS company_status, c.custom_fields
        FROM practice_periods pp
        JOIN practices p ON p.id = pp.practice_id
        LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
        JOIN companies c ON c.id = pp.company_id
        WHERE pp.released_at IS NULL AND ($1::int[] IS NULL OR pp.company_id = ANY($1::int[]))
        ORDER BY pp.company_id, pp.duty_key, pp.period_key, pp.id
        """,
        company_ids,
    )


async def _decisions(
    conn: asyncpg.Connection, company_ids: list[int]
) -> dict[tuple[int, str], list[asyncpg.Record]]:
    rows = await conn.fetch(
        """
        SELECT id, company_id, duty_key, period_key, decision, reason, decided_by, decided_at
        FROM company_duty_decisions
        WHERE company_id = ANY($1::int[])
        ORDER BY company_id, duty_key, decided_at DESC, id DESC
        """,
        company_ids,
    )
    out: dict[tuple[int, str], list[asyncpg.Record]] = defaultdict(list)
    for r in rows:
        out[(r["company_id"], r["duty_key"])].append(r)
    return out


def _facts(
    claims: Iterable[asyncpg.Record], decisions: Iterable[asyncpg.Record]
) -> tuple[list[ClaimFact], list[DecisionFact]]:
    return (
        [
            ClaimFact(
                r["period_key"], _state(r["status"]) == "cancelled", r["claimer"], r["recorded_at"]
            )
            for r in claims
        ],
        [DecisionFact(r["id"], r["decision"], r["period_key"], r["decided_at"]) for r in decisions],
    )


def _company_inputs(row: asyncpg.Record) -> ProfileInputs:
    return profile_inputs(
        None, {"company_type": row["company_type"], "custom_fields": row["custom_fields"]}
    )


async def _links(
    conn: asyncpg.Connection, company_ids: list[int]
) -> dict[int, list[dict[str, Any]]]:
    rows = await conn.fetch(
        f"""
        SELECT l.company_id, l.client_id, cl.full_name
        FROM client_company_links l JOIN clients cl ON cl.id = l.client_id
        WHERE l.company_id = ANY($1::int[]) AND {ACTIVE_LINK_SQL}
        ORDER BY l.company_id, cl.full_name, l.client_id, l.id
        """,
        company_ids,
    )
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if all(c["client_id"] != r["client_id"] for c in out[r["company_id"]]):
            out[r["company_id"]].append(
                {"client_id": r["client_id"], "client_name": r["full_name"]}
            )
    return out


async def _team(conn: asyncpg.Connection) -> dict[str, str | None]:
    rows = await conn.fetch(
        """
        SELECT LOWER(BTRIM(email)) AS email, full_name FROM team_members
        WHERE active AND LOWER(BTRIM(role)) = ANY($1::text[])
        ORDER BY id
        """,
        sorted(TEAM_ROLES),
    )
    return {r["email"]: r["full_name"] for r in rows}


def _consultant(team: Mapping[str, str | None], assigned_to: str | None) -> dict[str, Any] | None:
    email = _norm(assigned_to)
    return {"email": email, "name": team[email]} if email in team else None


async def routed_consultant(
    conn: asyncpg.Connection, company_id: int, duty_key: str
) -> dict[str, Any] | None:
    """The consultant a proposal of this company and duty is routed to (5.7): the assignee of the practice holding the
    latest counted live claim (claimer type, practice not cancelled), when an active team member; None (Unassigned)
    when there is no such claim, no assignee, or the assignee is not an active team member."""
    rows = await conn.fetch(
        """
        SELECT pp.period_key, p.status, p.assigned_to
        FROM practice_periods pp
        JOIN practices p ON p.id = pp.practice_id
        WHERE pp.company_id = $1 AND pp.duty_key = $2 AND pp.released_at IS NULL
          AND EXISTS (SELECT 1 FROM duty_claimers dc
                      WHERE dc.duty_key = pp.duty_key AND dc.practice_type_id = p.practice_type_id)
        ORDER BY pp.period_key DESC, pp.id DESC
        """,
        company_id,
        duty_key,
    )
    latest = next((r for r in rows if _state(r["status"]) != "cancelled"), None)
    if latest is None:
        return None
    return _consultant(await _team(conn), latest["assigned_to"])


async def _unlabelled_practices(conn: asyncpg.Connection) -> list[asyncpg.Record]:
    """Practices of a claimer type holding no live claim, with their company (subject, else invoice company)."""
    return await conn.fetch(
        """
        SELECT p.id, p.status, p.practice_type_id, pt.code, pt.name, p.client_id, cl.full_name AS client_name,
               p.assigned_to, p.created_at, COALESCE(s.company_id, p.invoice_company_id) AS company_id,
               c.company_name
        FROM practices p
        JOIN practice_types pt ON pt.id = p.practice_type_id
        LEFT JOIN clients cl ON cl.id = p.client_id
        LEFT JOIN practice_subject_company s ON s.practice_id = p.id
        LEFT JOIN companies c ON c.id = COALESCE(s.company_id, p.invoice_company_id)
        WHERE EXISTS (SELECT 1 FROM duty_claimers dc WHERE dc.practice_type_id = p.practice_type_id)
          AND NOT EXISTS (SELECT 1 FROM practice_periods pp
                          WHERE pp.practice_id = p.id AND pp.released_at IS NULL)
        ORDER BY p.created_at, p.id
        """
    )


async def _closures(
    conn: asyncpg.Connection, company_ids: list[int]
) -> dict[int, dict[int, str | None]]:
    """Non-cancelled closure practices by company (subject or invoice company): practice id -> assignee."""
    rows = await conn.fetch(
        """
        SELECT p.id, p.status, p.assigned_to, s.company_id AS subject_id, p.invoice_company_id AS invoice_id
        FROM practices p
        JOIN practice_types pt ON pt.id = p.practice_type_id
        LEFT JOIN practice_subject_company s ON s.practice_id = p.id
        WHERE pt.code = ANY($1::text[])
          AND (s.company_id = ANY($2::int[]) OR p.invoice_company_id = ANY($2::int[]))
        ORDER BY p.id
        """,
        list(CLOSURE_TYPES),
        company_ids,
    )
    out: dict[int, dict[int, str | None]] = defaultdict(dict)
    for r in rows:
        if _state(r["status"]) == "cancelled":
            continue
        for company in {r["subject_id"], r["invoice_id"]} & set(company_ids):
            out[company][r["id"]] = r["assigned_to"]
    return out


def _created_month(created_at: datetime | None) -> str | None:
    if created_at is None:
        return None
    aware = created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
    local = aware.astimezone(WITA)
    return _make("month", local.year, local.month)


def _next_due(
    window: Window, duty: Mapping[str, Any], inputs: ProfileInputs, today: date
) -> dict[str, Any] | None:
    key = window.next_due_key
    if key is None:
        return None
    dates = dates_for_period(duty["rule_ids"], inputs, key, today)
    due, overdue = _first_due(dates)
    return {
        "period_key": key,
        "period_label": period_label(key),
        "due_date": due,
        "overdue": overdue,
        "dates": dates,
    }


async def due_desk(
    conn: asyncpg.Connection,
    *,
    owners: list[str] | None,
    grant: str,
    today: date,
    consultant: str | None = None,
    client_id: int | None = None,
    company_id: int | None = None,
) -> dict[str, Any]:
    """What is due: the proposals, and the three lists of practices that need a person (payload 7.1)."""
    duties = await _duties(conn)
    claims = await _live_claims(conn, [company_id] if company_id is not None else None)
    by_pair: dict[tuple[int, str], list[asyncpg.Record]] = defaultdict(list)
    companies: dict[int, asyncpg.Record] = {}
    for r in claims:
        by_pair[(r["company_id"], r["duty_key"])].append(r)
        companies[r["company_id"]] = r
    company_ids = sorted(companies)
    decisions = await _decisions(conn, company_ids) if company_ids else {}
    links = await _links(conn, company_ids) if company_ids else {}
    closures = await _closures(conn, company_ids) if company_ids else {}
    team = await _team(conn)
    unlabelled = await _unlabelled_practices(conn)
    wanted = _norm(consultant)

    def passes(row_client: int | None, assigned_to: str | None, row_company: int | None) -> bool:
        return (
            (wanted is None or _norm(assigned_to) == wanted)
            and (client_id is None or row_client == client_id)
            and (company_id is None or row_company == company_id)
        )

    proposals: list[dict[str, Any]] = []
    for (company, duty_key), rows in by_pair.items():
        duty = duties.get(duty_key)
        if duty is None:
            continue
        info = companies[company]
        inputs = _company_inputs(info)
        claim_facts, decision_facts = _facts(rows, decisions.get((company, duty_key), []))
        try:
            window = duty_window(
                unit=duty["unit"],
                opens=duty["opens"],
                look_back=duty["look_back"],
                fiscal_year_end=inputs.profile.fiscal_year_end,
                claims=claim_facts,
                decisions=decision_facts,
                today=today,
                active=company_is_active(info["company_status"]),
            )
        except ValueError:
            logger.warning(
                "Due desk: a stored period key of company %s duty is not a period key: the group is skipped",
                id_fact(company),
            )
            continue
        if not window.proposed:
            continue
        latest = next(
            r
            for r in rows
            if r["period_key"] == window.latest_key
            and r["claimer"]
            and _state(r["status"]) != "cancelled"
        )
        who = _consultant(team, latest["assigned_to"])
        linked = links.get(company, [])
        if not _proposal_visible(owners, grant, who):
            continue
        if wanted is not None and (who is None or who["email"] != wanted):
            continue
        if client_id is not None and all(c["client_id"] != client_id for c in linked):
            continue
        preselected = (
            latest["client_id"]
            if any(c["client_id"] == latest["client_id"] for c in linked)
            else None
        )
        set_period_of = [
            _ref(owners, r["id"], r["assigned_to"])
            for r in unlabelled
            if r["company_id"] == company
            and _state(r["status"]) == "open"
            and r["practice_type_id"] in duty["claimer_ids"]
        ]
        closure_on_file = [
            _ref(owners, pid, assignee)
            for pid, assignee in sorted(closures.get(company, {}).items())
        ]
        latest_ref = _ref(owners, latest["practice_id"], latest["assigned_to"])
        try:
            keyed = [
                (key, dates_for_period(duty["rule_ids"], inputs, key, today))
                for key in window.proposed
            ]
        except ValueError:
            logger.warning(
                "Due desk: a proposed period of company %s duty has no computable dates: the group is skipped",
                id_fact(company),
            )
            continue
        for key, dates in keyed:
            due, overdue = _first_due(dates)
            can_add = (
                duty["unit"] != "year"
                and _state(latest["status"]) == "open"
                and key[:4] == window.latest_key[:4]
            )
            proposals.append(
                {
                    "company_id": company,
                    "company_name": info["company_name"],
                    "duty_key": duty_key,
                    "duty_label": duty["label"],
                    "unit": duty["unit"],
                    "period_key": key,
                    "period_label": period_label(key),
                    "title": f"{duty['label']} · {period_label(key)}",
                    "due_date": due,
                    "overdue": overdue,
                    "dates": dates,
                    "consultant": who,
                    "latest_claim": {
                        "claim_id": latest["claim_id"],
                        "period_key": latest["period_key"],
                        "practice_type_id": latest["practice_type_id"],
                        "practice_type_code": latest["type_code"],
                        "practice": latest_ref,
                    },
                    "client_id": preselected,
                    "clients": linked,
                    "add_to": latest_ref if can_add else None,
                    "set_period_of": set_period_of,
                    "closure_on_file": closure_on_file,
                    "earlier_without_practice": window.earlier_without_practice,
                }
            )
    proposals.sort(
        key=lambda p: (
            not p["overdue"],
            p["due_date"] is None,
            p["due_date"] or "",
            p["company_name"] or "",
            p["company_id"],
            p["duty_key"],
            p["period_key"],
        )
    )

    duty_keys_of_type: dict[int, list[str]] = defaultdict(list)
    for duty in duties.values():
        for type_id in duty["claimer_ids"]:
            duty_keys_of_type[type_id].append(duty["key"])

    def suggestion(row: asyncpg.Record) -> str | None:
        monthly = any(
            duties[k]["unit"] == "month" for k in duty_keys_of_type[row["practice_type_id"]]
        )
        return _created_month(row["created_at"]) if monthly else None

    without_period = [
        {
            "practice_id": r["id"],
            "status": r["status"],
            "practice_type_id": r["practice_type_id"],
            "practice_type_code": r["code"],
            "practice_type_name": r["name"],
            "client_id": r["client_id"],
            "client_name": r["client_name"],
            "company_id": r["company_id"],
            "company_name": r["company_name"],
            "assigned_to": r["assigned_to"],
            "created_at": _iso(r["created_at"]),
            "duty_keys": sorted(duty_keys_of_type[r["practice_type_id"]]),
            "suggested_period_key": suggestion(r),
        }
        for r in unlabelled
        if _state(r["status"]) == "open"
        and _sees(owners, r["assigned_to"])
        and passes(r["client_id"], r["assigned_to"], r["company_id"])
    ]

    inactive: dict[int, dict[str, Any]] = {}
    to_review: list[dict[str, Any]] = []
    for r in claims:
        state = _state(r["status"])
        if state == "cancelled" or not _sees(owners, r["assigned_to"]):
            continue
        if not passes(r["client_id"], r["assigned_to"], r["company_id"]):
            continue
        if state == "open" and not company_is_active(r["company_status"]):
            row = inactive.setdefault(
                r["practice_id"],
                {
                    "practice_id": r["practice_id"],
                    "status": r["status"],
                    "practice_type_code": r["type_code"],
                    "client_id": r["client_id"],
                    "assigned_to": r["assigned_to"],
                    "company_id": r["company_id"],
                    "company_name": r["company_name"],
                    "claims": [],
                },
            )
            row["claims"].append(
                {
                    "claim_id": r["claim_id"],
                    "duty_key": r["duty_key"],
                    "period_key": r["period_key"],
                }
            )
        duty = duties.get(r["duty_key"])
        if duty is None:
            continue
        inputs = _company_inputs(r)
        reasons = review_reasons(r, duty["unit"], inputs)
        if reasons:
            to_review.append(
                {
                    "claim_id": r["claim_id"],
                    "duty_key": r["duty_key"],
                    "duty_label": duties[r["duty_key"]]["label"],
                    "period_key": r["period_key"],
                    "company_id": r["company_id"],
                    "company_name": r["company_name"],
                    "practice_id": r["practice_id"],
                    "state": state,
                    "status": r["status"],
                    "practice_type_code": r["type_code"],
                    "assigned_to": r["assigned_to"],
                    "reason": reasons[0],
                    "reasons": reasons,
                    "fiscal_year_end_at_claim": r["fiscal_year_end_at_claim"],
                    "fiscal_year_end": inputs.profile.fiscal_year_end,
                }
            )
    return {
        "as_of": today.isoformat(),
        "duties": [
            {
                "key": d["key"],
                "label": d["label"],
                "unit": d["unit"],
                "opens": d["opens"],
                "look_back": d["look_back"],
                "open_types": d["open_types"],
            }
            for d in duties.values()
        ],
        "proposals": proposals,
        "practices_without_period": without_period,
        "inactive_company_open_duty": sorted(
            inactive.values(), key=lambda r: (r["company_name"] or "", r["practice_id"])
        ),
        "to_review": sorted(to_review, key=lambda r: (r["company_name"] or "", r["claim_id"])),
    }


def _claim_view(r: asyncpg.Record, owners: list[str] | None, reasons: list[str]) -> dict[str, Any]:
    visible = _sees(owners, r["assigned_to"])
    return {
        "claim_id": r["claim_id"],
        "period_key": r["period_key"],
        "period_label": period_label(r["period_key"]),
        "discharged_on": r["discharged_on"].isoformat() if r["discharged_on"] else None,
        "discharge_references": (
            list(r["discharge_references"]) if r["discharge_references"] is not None else None
        ),
        "recorded_at": _iso(r["recorded_at"]),
        "fiscal_year_end_at_claim": r["fiscal_year_end_at_claim"],
        "review_reasons": reasons,
        "practice": (
            {
                "practice_id": r["practice_id"],
                "state": _state(r["status"]),
                "status": r["status"],
                "practice_type_code": r["type_code"],
            }
            if visible
            else {"hidden": True}
        ),
    }


def _decision_view(d: asyncpg.Record) -> dict[str, Any]:
    return {
        "id": d["id"],
        "decision": d["decision"],
        "period_key": d["period_key"],
        "reason": d["reason"],
        "decided_by": d["decided_by"],
        "decided_at": _iso(d["decided_at"]),
    }


async def company_duties(
    conn: asyncpg.Connection, client_id: int, *, owners: list[str] | None, today: date
) -> dict[str, Any]:
    """The history of the duties of the companies actively linked to one client (payload 7.2)."""
    linked = await conn.fetch(
        f"""
        SELECT l.company_id, c.company_name, c.company_type, c.status, c.custom_fields
        FROM client_company_links l JOIN companies c ON c.id = l.company_id
        WHERE l.client_id = $1 AND {ACTIVE_LINK_SQL}
        ORDER BY c.company_name, l.company_id, l.id
        """,
        client_id,
    )
    seen: set[int] = set()
    companies = []
    for r in linked:
        if r["company_id"] not in seen:
            seen.add(r["company_id"])
            companies.append(r)
    out: dict[str, Any] = {"client_id": client_id, "as_of": today.isoformat(), "companies": []}
    if not companies:
        return out
    ids = [c["company_id"] for c in companies]
    duties = await _duties(conn)
    claims = await _live_claims(conn, ids)
    decisions = await _decisions(conn, ids)
    by_pair: dict[tuple[int, str], list[asyncpg.Record]] = defaultdict(list)
    for r in claims:
        by_pair[(r["company_id"], r["duty_key"])].append(r)
    for company in companies:
        cid = company["company_id"]
        inputs = _company_inputs(company)
        active = company_is_active(company["status"])
        entries = []
        for duty_key in sorted(duties):
            duty = duties[duty_key]
            rows = by_pair.get((cid, duty_key), [])
            decided = decisions.get((cid, duty_key), [])
            counted = [r for r in rows if r["claimer"] and _state(r["status"]) != "cancelled"]
            if not counted and not decided:
                continue
            claim_facts, decision_facts = _facts(rows, decided)
            try:
                window = duty_window(
                    unit=duty["unit"],
                    opens=duty["opens"],
                    look_back=duty["look_back"],
                    fiscal_year_end=inputs.profile.fiscal_year_end,
                    claims=claim_facts,
                    decisions=decision_facts,
                    today=today,
                    active=active,
                )
                newest = sorted(counted, key=lambda r: r["period_key"], reverse=True)[:_HISTORY]
                entries.append(
                    {
                        "duty_key": duty_key,
                        "duty_label": duty["label"],
                        "unit": duty["unit"],
                        "carried": window.carried,
                        "claims": [
                            _claim_view(r, owners, review_reasons(r, duty["unit"], inputs))
                            for r in newest
                        ],
                        "decisions": [_decision_view(d) for d in decided[:_HISTORY]],
                        "stopped_from": window.stopped_from,
                        "next_due": _next_due(window, duty, inputs, today),
                    }
                )
            except ValueError:
                logger.warning(
                    "Company duties: a period of company %s duty cannot be read: the duty is skipped",
                    id_fact(cid),
                )
                continue
        out["companies"].append(
            {
                "company_id": cid,
                "company_name": company["company_name"],
                "company_type": company["company_type"],
                "active": active,
                "fiscal_year_end": inputs.profile.fiscal_year_end,
                "duties": entries,
            }
        )
    return out
