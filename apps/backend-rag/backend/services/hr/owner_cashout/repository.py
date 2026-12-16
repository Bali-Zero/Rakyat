"""Read-side repository for owner cashout API endpoints.

All functions return plain dicts suitable for JSON serialization.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg

from backend.services.accounting.companies import load_companies
from backend.services.invoicing.entities import ENTITIES


async def get_overview(pool: asyncpg.Pool) -> dict[str, Any]:
    async with pool.acquire() as c:
        meta = await c.fetchrow(
            """
            SELECT
                COUNT(*) AS total_weeks,
                MIN(week_start) AS first_week,
                MAX(week_start) AS last_week,
                COALESCE(SUM(total_margin_bz_idr), 0) AS mbz_total,
                COALESCE(SUM(total_margin_bs_idr), 0) AS mbs_total,
                COALESCE(SUM(total_practices), 0) AS practices_total
            FROM owner_weekly_cashout_weeks
            """
        )

        last_week_row = await c.fetchrow(
            """
            SELECT total_margin_bz_idr, total_practices
            FROM owner_weekly_cashout_weeks
            ORDER BY week_start DESC LIMIT 1
            """
        )

        trend_rows = await c.fetch(
            """
            SELECT week_start, total_margin_bz_idr AS margin_bz,
                   total_margin_bs_idr AS margin_bs, total_practices AS practices
            FROM owner_weekly_cashout_weeks
            ORDER BY week_start ASC
            """
        )

    return {
        "total_weeks": meta["total_weeks"],
        "first_week": meta["first_week"],
        "last_week": meta["last_week"],
        "kpi": {
            "margin_bz_total_idr": int(meta["mbz_total"]),
            "margin_bz_last_week_idr": int(last_week_row["total_margin_bz_idr"])
            if last_week_row
            else 0,
            "margin_bs_total_idr": int(meta["mbs_total"]),
            "practices_total": int(meta["practices_total"]),
            "practices_last_week": int(last_week_row["total_practices"]) if last_week_row else 0,
        },
        "trend": [
            {
                "week_start": r["week_start"],
                "margin_bz": int(r["margin_bz"]),
                "margin_bs": int(r["margin_bs"]),
                "practices": int(r["practices"]),
            }
            for r in trend_rows
        ],
    }


async def list_weeks(pool: asyncpg.Pool) -> list[dict[str, Any]]:
    async with pool.acquire() as c:
        rows = await c.fetch(
            """
            SELECT id, week_start, tab_name_bz, tab_name_bs, total_practices,
                   total_income_idr, total_margin_bz_idr, total_margin_bs_idr,
                   last_synced_at
            FROM owner_weekly_cashout_weeks
            ORDER BY week_start DESC
            """
        )
    return [dict(r) for r in rows]


async def get_week_details(pool: asyncpg.Pool, week_id: int) -> dict[str, Any] | None:
    async with pool.acquire() as c:
        week = await c.fetchrow(
            """
            SELECT id, week_start, tab_name_bz, tab_name_bs, total_practices,
                   total_income_idr, total_margin_bz_idr, total_margin_bs_idr,
                   last_synced_at
            FROM owner_weekly_cashout_weeks WHERE id = $1
            """,
            week_id,
        )
        if not week:
            return None

        rows = await c.fetch(
            """
            SELECT entity, row_index, client_name, process, pnbp_idr, urgent_idr,
                   rptka_imta_idr, total_income_idr, margin_bs_idr, margin_bz_idr,
                   final_price_idr, note
            FROM owner_weekly_cashout_rows
            WHERE week_id = $1
            ORDER BY entity, row_index
            """,
            week_id,
        )

        subtotals = await c.fetch(
            """
            SELECT process, COUNT(*) AS count,
                   COALESCE(SUM(margin_bz_idr), 0) AS margin_bz_idr
            FROM owner_weekly_cashout_rows
            WHERE week_id = $1 AND entity = 'BZ' AND process IS NOT NULL
            GROUP BY process
            ORDER BY margin_bz_idr DESC
            """,
            week_id,
        )

    rows_bz = [dict(r) for r in rows if r["entity"] == "BZ"]
    rows_bs = [dict(r) for r in rows if r["entity"] == "BS"]

    return {
        "week": dict(week),
        "rows_bz": rows_bz,
        "rows_bs": rows_bs,
        "subtotals_by_process": [
            {
                "process": s["process"],
                "count": int(s["count"]),
                "margin_bz_idr": int(s["margin_bz_idr"]),
            }
            for s in subtotals
        ],
    }


async def get_visa_types(pool: asyncpg.Pool, *, limit: int = 10) -> dict[str, Any]:
    async with pool.acquire() as c:
        rows = await c.fetch(
            """
            SELECT process,
                   COUNT(*) AS count,
                   COALESCE(SUM(margin_bz_idr), 0) AS margin_bz_total
            FROM owner_weekly_cashout_rows
            WHERE entity = 'BZ' AND process IS NOT NULL
            GROUP BY process
            ORDER BY margin_bz_total DESC
            LIMIT $1
            """,
            limit,
        )
    return {
        "top": [
            {
                "process": r["process"],
                "count": int(r["count"]),
                "margin_bz_total_idr": int(r["margin_bz_total"]),
            }
            for r in rows
        ]
    }


# ── Agent margin ────────────────────────────────────────────────────────────

PNBP_HISTORY_WEEKS = 26
PNBP_MIN_ROWS = 3


def _like_escape(text: str) -> str:
    """The text as a literal inside a LIKE pattern (backslash is the escape character)."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _normalise_process(process: str | None) -> str:
    text = " ".join((process or "").lower().split())
    text = text.replace("years", "year")
    if text.endswith(" - urgent"):
        text = text[: -len(" - urgent")]
    return " ".join(text.split())


def _without_marker(name: str, marker: str) -> str:
    """The name without the marker, once; a bare-name marker takes its parentheses with it."""
    escaped = re.escape(marker)
    pattern = rf"\(\s*{escaped}\s*\)|{escaped}"
    return re.sub(pattern, "", name, count=1, flags=re.IGNORECASE).strip()


def _empty_totals() -> dict[str, int]:
    return {
        "count": 0,
        "total_income_idr": 0,
        "pnbp_idr": 0,
        "urgent_idr": 0,
        "rptka_imta_idr": 0,
        "margin_bs_idr": 0,
        "margin_idr": 0,
    }


def _add(totals: dict[str, int], row: dict[str, Any]) -> None:
    totals["count"] += 1
    for key in (
        "total_income_idr",
        "pnbp_idr",
        "urgent_idr",
        "rptka_imta_idr",
        "margin_bs_idr",
        "margin_idr",
    ):
        totals[key] += row[key]


def _usual_pnbp(history: list[asyncpg.Record]) -> dict[str, int]:
    """Per normalised process with at least PNBP_MIN_ROWS rows: its most frequent PNBP."""
    by_process: dict[str, Counter[int]] = {}
    for r in history:
        key = _normalise_process(r["process"])
        if key:
            by_process.setdefault(key, Counter())[int(r["pnbp_idr"])] += 1
    usual: dict[str, int] = {}
    for key, counter in by_process.items():
        if sum(counter.values()) >= PNBP_MIN_ROWS:
            # most frequent; on a tie the smaller amount, so the answer never depends on order
            usual[key] = min(counter, key=lambda amount: (-counter[amount], amount))
    return usual


WITA = ZoneInfo("Asia/Makassar")

# Credits set aside for the agent, per day. Read-only.
SET_ASIDE_BY_DAY_SQL = """
SELECT bt.txn_date AS day, count(*) AS n, COALESCE(sum(bt.amount_idr), 0) AS total
FROM bank_transactions bt
WHERE bt.reconciled_status = 'set_aside' AND bt.direction = 'credit'
  AND bt.txn_date BETWEEN $1::date AND $2::date
GROUP BY bt.txn_date
"""

# Payments of the invoices of the agent's channel (clients created by or assigned to a team
# email), per WITA day of paid_date. paid_amount_idr is cumulative and paid_date is the date of
# the LAST payment, so an invoice paid in two instalments counts whole on its last day: an
# accepted approximation.
CHANNEL_PAID_BY_DAY_SQL = """
SELECT (i.paid_date AT TIME ZONE 'Asia/Makassar')::date AS day,
       count(*) AS n, COALESCE(sum(COALESCE(i.paid_amount_idr, 0)), 0) AS total
FROM invoices i
JOIN practices p ON p.id = i.practice_id
JOIN clients c ON c.id = p.client_id
WHERE (lower(c.created_by) = ANY($1::text[]) OR lower(c.assigned_to) = ANY($1::text[]))
  AND i.paid_date IS NOT NULL AND COALESCE(i.paid_amount_idr, 0) > 0
  AND (i.paid_date AT TIME ZONE 'Asia/Makassar')::date BETWEEN $2::date AND $3::date
GROUP BY 1
"""


def _in_days(per_day: dict[date, tuple[int, int]], first: date, last: date) -> tuple[int, int]:
    hits = [v for d, v in per_day.items() if first <= d <= last]
    return sum(n for n, _ in hits), sum(t for _, t in hits)


async def get_agent_margin(
    pool: asyncpg.Pool,
    *,
    marker: str,
    label: str | None,
    date_from: date,
    date_to: date,
    team: frozenset[str] = frozenset(),
    today: date | None = None,
) -> dict[str, Any]:
    """The margin on the clients one sales agent brings, from the BZ rows of the weekly cash-out.

    Rows of the agent carry `marker` in client_name. margin = income - PNBP - urgent - RPTKA/IMTA
    - the partner share, the owner's rule; the sheet's own margin is shown beside it.

    Beside the sheet it reads what arrived on the bank, read-only; the margin formula is untouched.
    Per week `received_idr` is the transfers set aside plus the payments of the team's channel
    invoices on the 7 days from week_start. The top-level `received` covers EVERY day from
    date_from to date_to + 6, so money on a day no sheet week covers still counts there (it can
    exceed the sum of the weeks shown). `bank_gaps` lists the company accounts whose statements
    stop before min(date_to + 6, today in WITA), or that have none. `today` is for tests.
    """
    history_from = min(date_from, date_to - timedelta(weeks=PNBP_HISTORY_WEEKS))
    async with pool.acquire() as c:
        rows = await c.fetch(
            """
            SELECT w.week_start, r.row_index, r.client_name, r.process, r.pnbp_idr,
                   r.urgent_idr, r.rptka_imta_idr, r.total_income_idr, r.margin_bs_idr,
                   r.margin_bz_idr
            FROM owner_weekly_cashout_rows r
            JOIN owner_weekly_cashout_weeks w ON w.id = r.week_id
            WHERE r.entity = 'BZ'
              AND w.week_start BETWEEN $1 AND $2
              AND r.client_name ILIKE $3 ESCAPE '\\'
            ORDER BY w.week_start DESC, r.row_index
            """,
            history_from,
            date_to,
            f"%{_like_escape(marker)}%",
        )
        days_from, days_to = date_from, date_to + timedelta(days=6)
        aside_rows = await c.fetch(SET_ASIDE_BY_DAY_SQL, days_from, days_to)
        paid_rows = (
            await c.fetch(CHANNEL_PAID_BY_DAY_SQL, sorted(team), days_from, days_to) if team else []
        )
        companies = await load_companies(c, complete_statements_only=True)
    aside = {r["day"]: (int(r["n"]), int(r["total"])) for r in aside_rows}
    paid = {r["day"]: (int(r["n"]), int(r["total"])) for r in paid_rows}
    reach = min(days_to, today or datetime.now(WITA).date())
    bank_gaps = []
    for company in companies:
        if company["key"] not in ENTITIES:
            continue
        through = company["data_through"]
        if through is None or date.fromisoformat(through) < reach:
            bank_gaps.append({"company_name": company["company_name"], "data_through": through})
    bank_gaps.sort(key=lambda g: g["company_name"])
    usual = _usual_pnbp(
        [r for r in rows if r["week_start"] >= date_to - timedelta(weeks=PNBP_HISTORY_WEEKS)]
    )

    weeks: dict[date, dict[str, Any]] = {}
    totals = _empty_totals()
    for r in rows:
        if r["week_start"] < date_from:
            continue
        margin = (
            int(r["total_income_idr"])
            - int(r["pnbp_idr"])
            - int(r["urgent_idr"])
            - int(r["rptka_imta_idr"])
            - int(r["margin_bs_idr"])
        )
        usual_pnbp = usual.get(_normalise_process(r["process"]))
        row = {
            "client_name": _without_marker(r["client_name"], marker),
            "process": (r["process"] or "").strip(),
            "total_income_idr": int(r["total_income_idr"]),
            "pnbp_idr": int(r["pnbp_idr"]),
            "urgent_idr": int(r["urgent_idr"]),
            "rptka_imta_idr": int(r["rptka_imta_idr"]),
            "margin_bs_idr": int(r["margin_bs_idr"]),
            "margin_idr": margin,
            "sheet_margin_idr": int(r["margin_bz_idr"]),
            "negative_margin": margin < 0,
            "sheet_differs": margin != int(r["margin_bz_idr"]),
            "pnbp_unusual": usual_pnbp is not None and int(r["pnbp_idr"]) != usual_pnbp,
            "usual_pnbp_idr": usual_pnbp,
        }
        week = weeks.setdefault(
            r["week_start"],
            {"week_start": r["week_start"], "rows": [], "totals": _empty_totals()},
        )
        week["rows"].append(row)
        _add(week["totals"], row)
        _add(totals, row)
    for start, week in weeks.items():
        end = start + timedelta(days=6)
        week["received_idr"] = _in_days(aside, start, end)[1] + _in_days(paid, start, end)[1]
    aside_n, aside_idr = _in_days(aside, days_from, days_to)
    paid_n, paid_idr = _in_days(paid, days_from, days_to)
    return {
        "label": label,
        "date_from": date_from,
        "date_to": date_to,
        "weeks": [weeks[k] for k in sorted(weeks, reverse=True)],
        "totals": totals,
        "received": {
            "set_aside_count": aside_n,
            "set_aside_idr": aside_idr,
            "invoices_paid_count": paid_n,
            "invoices_paid_idr": paid_idr,
            "total_idr": aside_idr + paid_idr,
            "days_from": days_from,
            "days_to": days_to,
        },
        "channel_configured": bool(team),
        "bank_gaps": bank_gaps,
    }
