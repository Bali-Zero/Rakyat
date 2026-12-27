"""The tax dates a portal client is shown, per company (rule 5.12 of the tax block).

The portal shows the law's dates for the client's companies; the desk shows the firm's work. Both share the engine,
the profile and the decisions (``services/crm/duty_reads.py``); only the desk needs a duty to be carried. Nothing
here is staff text: a row never carries a review note, a practice or another client's data.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Any

import asyncpg

from backend.services.compliance.obligations_register import due_dates
from backend.services.crm.duty_reads import (
    _company_inputs,
    _decisions,
    _duties,
    _facts,
    _live_claims,
    _rules,
    company_is_active,
    dates_for_period,
    duty_window,
    period_label,
)
from backend.services.crm.practice_cases import _state
from backend.services.crm.practice_periods import unit_of
from backend.services.crm.practice_subject_company import ACTIVE_LINK_SQL
from backend.services.crm.welcome.log_facts import id_fact

logger = logging.getLogger(__name__)

TAX_CATEGORIES = ("tax", "tax_annual", "tax_monthly", "tax_monthly_bundled", "tax_standalone")
PERSONAL_RULE = "spt_personal"
PERSONAL_LABEL = "Annual SPT (personal)"
_PERSONAL_DEADLINE = (3, 31)  # the owner's rule, as client_attention.SPT_PERSONAL_DEADLINE
_UNCARRIED_HORIZON_DAYS = 5 * 366  # the search past excluded periods stops five years after today

# Client-readable, English like the page: the catalog names are legal citations and do not go to a client.
_LABELS = {
    "pph21_payment": "PPh 21/26 payment",
    "spt_masa_pph21": "SPT Masa PPh 21/26",
    "pph23_26_payment": "PPh 23/26 payment",
    "spt_masa_pph23_26": "SPT Masa PPh Unifikasi",
    "pph25_installment": "PPh 25 instalment",
    "spt_masa_ppn": "PPN (VAT) return and payment",
    "lkpm_quarterly": "LKPM investment report",
    "spt_tahunan_badan": "Annual corporate tax return (SPT Tahunan Badan)",
    PERSONAL_RULE: PERSONAL_LABEL,
}


def urgency_of(days_until: int) -> str:
    return "urgent" if days_until <= 14 else "warning" if days_until <= 30 else "normal"


def _iso(due: date) -> str:
    return datetime(due.year, due.month, due.day, tzinfo=timezone.utc).isoformat()


def date_row(
    *,
    company_id: int | None,
    company_name: str | None,
    rule_id: str,
    rule_name: str,
    condition: dict[str, Any] | None,
    key: str,
    unit: str,
    due: date,
    today: date,
) -> dict[str, Any]:
    """One date as the three callers read it (``type``, ``period``, ``due_date``, ``days_until``, ``urgency``)."""
    label = _LABELS.get(rule_id) or rule_name.split(" (")[0]
    if condition and condition.get("label"):
        label = f"{label} ({condition['label']})"
    days_until = (due - today).days
    return {
        "id": f"deadline-{company_id or 'personal'}-{rule_id}-{key}",
        "type": label,
        "name": f"{company_name} · {label}" if company_name else label,
        "period": period_label(key),
        "unit": unit,
        "due_date": _iso(due),
        "days_until": days_until,
        "urgency": urgency_of(days_until),
        "company_id": company_id,
        "company_name": company_name,
        "rule_id": rule_id,
        "period_key": key,
    }


def personal_date(today: date) -> dict[str, Any]:
    """The personal annual return: 31 March after a calendar tax year, no weekend roll."""
    due = date(today.year, *_PERSONAL_DEADLINE)
    if due < today:
        due = date(today.year + 1, *_PERSONAL_DEADLINE)
    row = date_row(
        company_id=None,
        company_name=None,
        rule_id=PERSONAL_RULE,
        rule_name=PERSONAL_LABEL,
        condition=None,
        key=f"FY{due.year - 1}",
        unit="year",
        due=due,
        today=today,
    )
    row["period"] = str(due.year - 1)
    return row


def _latest_not_needed(decisions: list[Any], unit: str) -> set[str]:
    """The periods whose latest decision, by (decided_at, id), is ``not_needed``; same unit as the duty."""
    latest: dict[str, Any] = {}
    for d in sorted(
        (d for d in decisions if unit_of(d["period_key"]) == unit),
        key=lambda d: (d["decided_at"], d["id"]),
    ):
        latest[d["period_key"]] = d
    return {k for k, d in latest.items() if d["decision"] == "not_needed"}


def _carried_keys(
    rows: list[Any], window: Any, decisions: list[Any], unit: str, client_id: int, visible: set[int]
) -> list[str]:
    """The proposed periods plus this client's own open, visible, claimer practices (5.12)."""
    not_needed = _latest_not_needed(decisions, unit)
    stopped = window.stopped_from
    own = {
        r["period_key"]
        for r in rows
        if r["client_id"] == client_id
        and r["practice_id"] in visible
        and r["claimer"]
        and _state(r["status"]) == "open"
        and r["period_key"] not in not_needed
        and not (stopped is not None and r["period_key"] >= stopped)
    }
    return sorted(own | set(window.proposed))


def _uncarried_key(
    rule_id: str, inputs: Any, window: Any, not_needed: set[str], today: date
) -> str | None:
    """The first date of the rule from today that is not excluded, or None.

    Dates come in due order, so a stop (no later resume) ends the search at once; a period marked not needed
    is skipped and the next one is taken. The search never goes past ``_UNCARRIED_HORIZON_DAYS``; beyond the
    holiday years the engine has loaded it rolls on weekends only, and its review note never reaches a row."""
    rule = _rules().get(rule_id)
    if rule is None:
        return None
    for key, _due in due_dates(rule, inputs.profile, today, _UNCARRIED_HORIZON_DAYS):
        if window.stopped_from is not None and key >= window.stopped_from:
            return None
        if key not in not_needed:
            return key
    return None


async def _active_companies(conn: asyncpg.Connection, client_id: int) -> list[asyncpg.Record]:
    return await conn.fetch(
        f"""
        SELECT DISTINCT ON (c.id) c.id AS company_id, c.company_name, c.company_type, c.status, c.custom_fields
        FROM client_company_links l JOIN companies c ON c.id = l.company_id
        WHERE l.client_id = $1 AND {ACTIVE_LINK_SQL}
        ORDER BY c.id
        """,
        client_id,
    )


async def _visible_practices(
    conn: asyncpg.Connection, client_id: int, claims: list[asyncpg.Record]
) -> set[int]:
    ids = sorted({r["practice_id"] for r in claims if r["client_id"] == client_id})
    if not ids:
        return set()
    rows = await conn.fetch(
        """
        SELECT id FROM practices
        WHERE client_id = $1 AND id = ANY($2::int[]) AND (client_visible IS TRUE OR client_visible IS NULL)
        """,
        client_id,
        ids,
    )
    return {r["id"] for r in rows}


def _rows_for_company(
    company: asyncpg.Record,
    duties: dict[str, dict[str, Any]],
    claims: list[asyncpg.Record],
    decisions: dict[tuple[int, str], list[asyncpg.Record]],
    visible: set[int],
    client_id: int,
    today: date,
    not_read: set[str] | None = None,
) -> list[dict[str, Any]]:
    cid = company["company_id"]
    inputs = _company_inputs(company)
    out: list[dict[str, Any]] = []
    for key_name, duty in duties.items():
        rows = [r for r in claims if r["company_id"] == cid and r["duty_key"] == key_name]
        decided = decisions.get((cid, key_name), [])
        claim_facts, decision_facts = _facts(rows, decided)
        duty_rows: list[dict[str, Any]] = []
        try:
            window = duty_window(
                unit=duty["unit"],
                opens=duty["opens"],
                look_back=duty["look_back"],
                fiscal_year_end=inputs.profile.fiscal_year_end,
                claims=claim_facts,
                decisions=decision_facts,
                today=today,
                active=True,
            )
            pairs: list[tuple[list[str], str]]
            if window.carried:
                keys = _carried_keys(rows, window, decided, duty["unit"], client_id, visible)
                pairs = [(duty["rule_ids"], key) for key in keys]
            else:
                not_needed = _latest_not_needed(decided, duty["unit"])
                pairs = []
                for rule_id in duty["rule_ids"]:
                    key = _uncarried_key(rule_id, inputs, window, not_needed, today)
                    if key is not None:
                        pairs.append(([rule_id], key))
            for rule_ids, key in pairs:
                for d in dates_for_period(rule_ids, inputs, key, today):
                    duty_rows.append(
                        date_row(
                            company_id=cid,
                            company_name=company["company_name"],
                            rule_id=d["rule_id"],
                            rule_name=d["rule_name"],
                            condition=d["condition"],
                            key=key,
                            unit=duty["unit"],
                            due=date.fromisoformat(d["due_date"]),
                            today=today,
                        )
                    )
        except ValueError:
            logger.warning(
                "Tax calendar: a period of company %s duty cannot be dated: the duty is skipped",
                id_fact(cid),
            )
            if not_read is not None:
                not_read.add("taxes")
            continue
        out.extend(duty_rows)
    return out


async def portal_tax_dates(
    conn: asyncpg.Connection, client_id: int, today: date, not_read: set[str] | None = None
) -> list[dict[str, Any]]:
    """The dates a client is shown, soonest first. The caller has already found a tax footprint.

    A duty that cannot be dated is left out and leaves "taxes" in `not_read`."""
    companies = await _active_companies(conn, client_id)
    if not companies:
        return [personal_date(today)]
    active = [c for c in companies if company_is_active(c["status"])]
    if not active:
        return []
    ids = [c["company_id"] for c in active]
    duties = await _duties(conn)
    claims = await _live_claims(conn, ids)
    decisions = await _decisions(conn, ids)
    visible = await _visible_practices(conn, client_id, claims)
    rows: list[dict[str, Any]] = []
    for company in active:
        rows += _rows_for_company(
            company, duties, claims, decisions, visible, client_id, today, not_read
        )
    rows.sort(
        key=lambda r: (
            r["due_date"],
            r["company_name"] or "",
            r["company_id"] or 0,
            r["rule_id"],
            r["period_key"],
        )
    )
    return rows
