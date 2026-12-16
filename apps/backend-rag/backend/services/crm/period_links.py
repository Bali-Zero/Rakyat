"""The D5 period links (B3-5): a link that is one per period keeps one practice per period of the company's
duty. The practice read offers the periods with their due dates and their holders; the opening claims the free
ones through ``claim_period``, inside the opening's transaction.

A period is held by a live claim of a practice that is not cancelled. A holder is ``{"practice_id": n}`` when the
viewer may see that practice and ``{"hidden": True}`` otherwise: it is a fact about the period, never dropped.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any

import asyncpg

from backend.services.crm.duty_reads import (
    _company_inputs,
    _first_due,
    company_is_active,
    current_key,
    dates_for_period,
    next_key,
    period_label,
    prev_key,
)
from backend.services.crm.practice_cases import Viewer, _state, _visible_ids
from backend.services.crm.practice_periods import PeriodRefused, claim_period, write_unit_of
from backend.services.crm.practice_subject_company import ACTIVE_LINK_SQL


class LinkPeriodRefused(Exception):
    """The opening is refused; ``extra`` is added to the answer's detail."""

    def __init__(self, code: str, message: str, extra: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra


@dataclass(frozen=True)
class PeriodPlan:
    duty_key: str
    company_id: int
    free: list[str]  # ascending: the claim order
    already: list[dict[str, Any]]  # [{"period_key", "held_by"}], ascending


def _all_held(already: list[dict[str, Any]]) -> LinkPeriodRefused:
    return LinkPeriodRefused(
        "periods_already_claimed",
        "Every period asked for is already held.",
        {"already_claimed": already},
    )


async def duties_of(conn: asyncpg.Connection, to_keys: list[str]) -> dict[str, asyncpg.Record]:
    rows = await conn.fetch(
        "SELECT key, unit, rule_ids FROM duty_kinds WHERE key = ANY($1::text[])", to_keys
    )
    return {row["key"]: row for row in rows}


async def company_of_source(
    conn: asyncpg.Connection, practice_id: int, client_id: int | None
) -> asyncpg.Record | None:
    """The company the source practice is about: its subject, else the company of its latest live claim,
    each only while actively linked to the client."""
    if client_id is None:
        return None
    return await conn.fetchrow(
        f"""
        WITH linked AS (
            SELECT l.company_id FROM client_company_links l
            WHERE l.client_id = $2 AND {ACTIVE_LINK_SQL}
        ), subject AS (
            SELECT company_id FROM practice_subject_company WHERE practice_id = $1
        ), latest AS (
            SELECT company_id FROM practice_periods
            WHERE practice_id = $1 AND released_at IS NULL
            ORDER BY recorded_at DESC, id DESC LIMIT 1
        )
        SELECT c.id, c.company_name, c.company_type, c.custom_fields, c.status
        FROM companies c
        WHERE c.id = coalesce(
            (SELECT company_id FROM subject WHERE company_id IN (SELECT company_id FROM linked)),
            (SELECT company_id FROM latest WHERE company_id IN (SELECT company_id FROM linked))
        )
        """,
        practice_id,
        client_id,
    )


async def company_candidates(
    conn: asyncpg.Connection, client_id: int | None
) -> list[dict[str, Any]]:
    if client_id is None:
        return []
    rows = await conn.fetch(
        f"""
        SELECT c.id, c.company_name, c.status
        FROM client_company_links l
        JOIN companies c ON c.id = l.company_id
        WHERE l.client_id = $1 AND {ACTIVE_LINK_SQL}
        ORDER BY c.company_name, c.id
        """,
        client_id,
    )
    active = {r["id"]: r["company_name"] for r in rows if company_is_active(r["status"])}
    return [{"id": company_id, "name": name} for company_id, name in active.items()]


async def _claims(
    conn: asyncpg.Connection, company_id: int, duty_key: str, keys: list[str] | None
) -> list[asyncpg.Record]:
    """The live claims of one company's duty, of the given keys or of all."""
    return await conn.fetch(
        """
        SELECT pp.period_key, pp.practice_id, p.status
        FROM practice_periods pp JOIN practices p ON p.id = pp.practice_id
        WHERE pp.company_id = $1 AND pp.duty_key = $2 AND pp.released_at IS NULL
          AND ($3::text[] IS NULL OR pp.period_key = ANY($3::text[]))
        ORDER BY pp.period_key
        """,
        company_id,
        duty_key,
        keys,
    )


def _held(claims: Iterable[asyncpg.Record]) -> dict[str, int]:
    return {c["period_key"]: c["practice_id"] for c in claims if _state(c["status"]) != "cancelled"}


async def _shower(
    conn: asyncpg.Connection, ids: Iterable[int], viewer: Viewer | None
) -> Callable[[int], dict[str, Any]]:
    """One visibility query for all the holders of a read."""
    wanted = sorted(set(ids))
    seen = await _visible_ids(conn, wanted, viewer) if wanted and viewer else set()
    return lambda pid: {"practice_id": pid} if pid in seen else {"hidden": True}


def _listed(held: dict[str, int], show: Callable[[int], dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"period_key": key, "held_by": show(pid)} for key, pid in sorted(held.items())]


async def holders_of(
    conn: asyncpg.Connection,
    company_id: int,
    duty_key: str,
    keys: list[str] | None,
    viewer: Viewer | None,
) -> dict[str, dict[str, Any]]:
    held = _held(await _claims(conn, company_id, duty_key, keys))
    show = await _shower(conn, held.values(), viewer)
    return {key: show(pid) for key, pid in held.items()}


def offered_keys(unit: str, today: date, fiscal_year_end: str) -> list[str]:
    """A year duty: the last ended, current and next fiscal year; a quarter duty: the calendar quarters of
    this year and the next. No period link is monthly."""
    if unit == "year":
        current = current_key(today, unit, fiscal_year_end)
        return [prev_key(current), current, next_key(current)]
    if unit == "quarter":
        return [f"{year}-Q{n}" for year in (today.year, today.year + 1) for n in range(1, 5)]
    return []


async def periods_for_links(
    conn: asyncpg.Connection,
    practice_id: int,
    links: list[dict[str, Any]],
    viewer: Viewer | None,
    today: date,
) -> dict[int, dict[str, Any] | None]:
    """``periods`` of each period link of a practice read, by link id; None when its to-group is no duty."""
    period_links = [link for link in links if link["one_per"] == "period"]
    if not period_links:
        return {}
    duties = await duties_of(conn, sorted({link["to"]["key"] for link in period_links}))
    out: dict[int, dict[str, Any] | None] = {link["id"]: None for link in period_links}
    if not duties:
        return out

    client_id = await conn.fetchval("SELECT client_id FROM practices WHERE id = $1", practice_id)
    company = await company_of_source(conn, practice_id, client_id)
    candidates = [] if company else await company_candidates(conn, client_id)
    inputs = _company_inputs(company) if company else None
    year_end = inputs.profile.fiscal_year_end if inputs else "12-31"
    held = (
        {key: _held(await _claims(conn, company["id"], key, None)) for key in duties}
        if company
        else {}
    )
    show = await _shower(conn, (pid for keys in held.values() for pid in keys.values()), viewer)

    for link in period_links:
        duty = duties.get(link["to"]["key"])
        if duty is None:
            continue
        its_held = held.get(duty["key"], {})
        offered = []
        for key in offered_keys(duty["unit"], today, year_end):
            dates = dates_for_period(duty["rule_ids"], inputs, key, today) if inputs else []
            due, overdue = _first_due(dates)
            offered.append(
                {
                    "period_key": key,
                    "period_label": period_label(key),
                    "due_date": due,
                    "overdue": overdue,
                    "dates": dates,
                    "held_by": show(its_held[key]) if key in its_held else None,
                }
            )
        out[link["id"]] = {
            "duty_key": duty["key"],
            "unit": duty["unit"],
            "company": {"id": company["id"], "name": company["company_name"]} if company else None,
            "company_candidates": candidates,
            "offered": offered,
            "covered_periods": _listed(its_held, show),
        }
    return out


async def covered_for_rows(
    conn: asyncpg.Connection, rows: list[dict[str, Any]], viewer: Viewer
) -> None:
    """Set ``covered_periods`` on the period rows of the client read: the held periods of the row's company."""
    if not rows:
        return
    duties = await duties_of(conn, sorted({row["to"]["key"] for row in rows}))
    held = [
        _held(await _claims(conn, row["company"]["id"], row["to"]["key"], None))
        if row["company"] and row["to"]["key"] in duties
        else {}
        for row in rows
    ]
    show = await _shower(conn, (pid for keys in held for pid in keys.values()), viewer)
    for row, its_held in zip(rows, held, strict=True):
        row["covered_periods"] = _listed(its_held, show)


async def plan_opening(
    conn: asyncpg.Connection,
    source_id: int,
    client_id: int,
    to_key: str,
    practice_type_id: int,
    periods: list[str],
    company_id: int | None,
    viewer: Viewer,
) -> PeriodPlan:
    """Everything that can refuse the opening before anything is written; reads only."""
    duty = (await duties_of(conn, [to_key])).get(to_key)
    if duty is None:
        raise LinkPeriodRefused("duty_not_found", "This service has no period duty.")
    for key in periods:
        if write_unit_of(key) != duty["unit"]:
            raise LinkPeriodRefused(
                "period_unit_mismatch",
                f"This duty is kept by the {duty['unit']}: {key!r} is not one.",
            )
    claimer = await conn.fetchval(
        "SELECT 1 FROM duty_claimers WHERE duty_key = $1 AND practice_type_id = $2",
        to_key,
        practice_type_id,
    )
    if claimer is None:
        raise LinkPeriodRefused(
            "type_not_claimer", "A practice of this type cannot hold a period of this duty."
        )

    resolved = await company_of_source(conn, source_id, client_id)
    if resolved is not None:
        if company_id is not None and company_id != resolved["id"]:
            raise LinkPeriodRefused(
                "company_mismatch",
                "This practice is about another company: its period is that company's.",
            )
        company = resolved["id"]
    elif company_id is None:
        raise LinkPeriodRefused("company_required", "Say which company this period is for.")
    else:
        linked = await conn.fetchval(
            f"""
            SELECT 1 FROM client_company_links l
            WHERE l.client_id = $1 AND l.company_id = $2 AND {ACTIVE_LINK_SQL}
            LIMIT 1
            """,
            client_id,
            company_id,
        )
        if linked is None:
            raise LinkPeriodRefused(
                "company_not_linked", "This company is not linked to the client of this practice."
            )
        company = company_id

    holders = await holders_of(conn, company, to_key, periods, viewer)
    free = sorted(key for key in periods if key not in holders)
    already = [{"period_key": key, "held_by": holders[key]} for key in sorted(holders)]
    if not free:
        raise _all_held(already)
    return PeriodPlan(to_key, company, free, already)


async def claim_plan(
    conn: asyncpg.Connection, new_id: int, plan: PeriodPlan, actor: str, viewer: Viewer
) -> tuple[list[str], list[dict[str, Any]]]:
    """Claim the free periods for the new practice, in ascending key order: two openings of one company that
    take the keys in one order cannot wait on each other. A key lost to a race moves to the held ones."""
    claimed: list[str] = []
    already = list(plan.already)
    for key in plan.free:
        try:
            await claim_period(
                conn,
                new_id,
                plan.duty_key,
                key,
                actor,
                company_id=plan.company_id,
                viewer=viewer,
            )
        except PeriodRefused as refused:
            if refused.code != "period_already_claimed":
                raise LinkPeriodRefused(refused.code, refused.message) from refused
            already.append({"period_key": key, "held_by": refused.holder or {"hidden": True}})
        else:
            claimed.append(key)
    already.sort(key=lambda entry: entry["period_key"])
    if not claimed:
        raise _all_held(already)
    return claimed, already


async def replay_periods(
    conn: asyncpg.Connection,
    opened_id: int,
    link_id: int,
    periods: list[str],
    viewer: Viewer,
) -> dict[str, list[Any]]:
    """The two lists of a replayed opening, read again now for the periods this request carries.

    Only a link kept by period has a duty here.
    """
    duty_key = await conn.fetchval(
        """
        SELECT k.key FROM service_links l JOIN duty_kinds k ON k.key = l.to_group
        WHERE l.id = $1 AND l.one_per = 'period'
        """,
        link_id,
    )
    company = await conn.fetchval(
        "SELECT company_id FROM practice_subject_company WHERE practice_id = $1", opened_id
    )
    if duty_key is None or company is None:
        return {"claimed": [], "already_claimed": []}
    claims = await _claims(conn, company, duty_key, periods)
    others = _held(c for c in claims if c["practice_id"] != opened_id)
    show = await _shower(conn, others.values(), viewer)
    return {
        "claimed": sorted(c["period_key"] for c in claims if c["practice_id"] == opened_id),
        "already_claimed": _listed(others, show),
    }
