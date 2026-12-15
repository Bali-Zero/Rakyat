"""Cash-control read/query logic over the weekly_cashout + bank_transactions tables.

Data/logic separation: callers pass an asyncpg connection. All money is IDR
(BIGINT). Cash-basis: P&L = paid invoices in − expenses/payroll/etc out.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import asyncpg

from backend.services.accounting.period import month_condition
from backend.services.invoicing.entities import ENTITIES

logger = logging.getLogger(__name__)


async def list_cashout(
    conn: asyncpg.Connection,
    *,
    week_label: str | None = None,
    type_filter: str | None = None,
    limit: int = 200,
    month: date | None = None,
    since: date | None = None,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Return weekly_cashout rows, newest first, optionally filtered.

    ``offset`` (default 0, changes nothing for existing callers) skips that many
    rows of the same stable order, so a caller can page through every row of an unchanged
    population (see ``list_bank_transactions`` for what a write between pages does).

    Mirrors Asya's sheet: each invoice_payment row carries the price
    decomposition (pnbp/urgent/rptka_imta/margin/final_price).
    """
    query_parts = [
        """
        SELECT wc.id, wc.movement_date, wc.week_label, wc.direction, wc.type,
               wc.amount_idr, wc.pnbp_idr, wc.urgent_idr, wc.rptka_imta_idr,
               wc.margin_idr, wc.final_price_idr, wc.original_currency,
               wc.original_amount, wc.fx_rate, wc.fx_date, wc.pph_withheld_idr,
               wc.bank_fee_idr, wc.linked_practice_id, wc.linked_invoice_id,
               wc.category, wc.description, wc.counterparty, wc.payment_method,
               to_jsonb(wc)->>'cash_company_key' AS cash_company_key,
               wc.recorded_by, wc.recorded_at, wc.reversed_by_id,
               c.full_name AS client_name, pt.name AS service_name
        FROM weekly_cashout wc
        LEFT JOIN practices p ON wc.linked_practice_id = p.id
        LEFT JOIN clients c ON p.client_id = c.id
        LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
        WHERE wc.reversed_by_id IS NULL
        """
    ]
    params: list[Any] = []
    idx = 1
    if week_label:
        query_parts.append(f" AND wc.week_label = ${idx}")
        params.append(week_label)
        idx += 1
    if type_filter:
        query_parts.append(f" AND wc.type = ${idx}")
        params.append(type_filter)
        idx += 1
    query_parts.append(month_condition("wc.movement_date", month, params, since))
    query_parts.append(f" ORDER BY wc.movement_date DESC, wc.id DESC LIMIT ${len(params) + 1}")
    params.append(limit)
    if offset:
        query_parts.append(f" OFFSET ${len(params) + 1}")
        params.append(offset)

    rows = await conn.fetch("".join(query_parts), *params)
    result = [dict(r) for r in rows]
    for row in result:
        issuer = ENTITIES.get(row.get("cash_company_key"))
        if issuer:
            row["cash_company_name"] = issuer.company_name
    return result


def _not_an_ignore_note() -> tuple[str, ...]:
    from backend.services.accounting import reconcile_service as rs

    return (
        rs.LINK_NOTE,
        rs.LINK_EMAILS_NOTE,
        rs.REOPEN_NOTE,
        rs.REOPEN_REVERSED_NOTE,
        rs.UNDO_NOTE,
        rs.HISTORICAL_NOTE,
    )


_NOT_AN_IGNORE_NOTE = _not_an_ignore_note()


async def list_bank_transactions(
    conn: asyncpg.Connection,
    *,
    reconciled_status: str | None = None,
    limit: int = 200,
    month: date | None = None,
    since: date | None = None,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Return bank_transactions, newest first, optionally filtered by status.

    ``offset`` (default 0, changes nothing for existing callers) skips that many rows of the
    total order (txn_date DESC, id DESC). While the matching rows do not change, pages are
    disjoint and contiguous. A write between two pages (a row deleted, or one that leaves
    the filter) shifts the rows after it, and a page can then skip a row the caller has not
    seen; a new row can make a page repeat one. A gap-free read under writes needs a cursor
    or a snapshot, which this offset does not give.
    """
    query_parts = [
        """
        WITH page AS (
        SELECT bt.id, bt.statement_id, bt.txn_date, bt.description, bt.amount_idr,
               bt.direction, bt.running_balance_idr, bt.bank_account_id,
               bt.reconciled_status, bt.matched_practice_id, bt.matched_invoice_id,
               bt.created_at
        FROM bank_transactions bt
        WHERE 1=1
        """
    ]
    params: list[Any] = []
    idx = 1
    if reconciled_status:
        query_parts.append(f" AND bt.reconciled_status = ${idx}")
        params.append(reconciled_status)
        idx += 1
    query_parts.append(month_condition("bt.txn_date", month, params, since))
    query_parts.append(f" ORDER BY bt.txn_date DESC, bt.id DESC LIMIT ${len(params) + 1}")
    params.append(limit)
    query_parts.append(f" OFFSET ${len(params) + 1}")
    params.append(offset)
    params.append(list(_NOT_AN_IGNORE_NOTE))
    query_parts.append(
        f"""
        ), newest AS (
            SELECT DISTINCT ON (l.bank_txn_id) l.bank_txn_id, l.note
            FROM reconciliation_log l
            WHERE l.bank_txn_id IN (
                SELECT id FROM page WHERE reconciled_status IN ('ignored', 'set_aside'))
            ORDER BY l.bank_txn_id, l.id DESC
        )
        SELECT page.*,
               CASE WHEN page.reconciled_status IN ('ignored', 'set_aside')
                         AND newest.note IS NOT NULL
                         AND NOT (newest.note = ANY(${len(params)}::text[]))
                    THEN newest.note END AS ignore_note
        FROM page LEFT JOIN newest ON newest.bank_txn_id = page.id
        ORDER BY page.txn_date DESC, page.id DESC
        """
    )

    # One statement: the rows and the reason written at Ignore share one snapshot. The reason is
    # the NEWEST log row of an ignored transfer, and only while that row is not another action's.
    rows = await conn.fetch("".join(query_parts), *params)
    return [dict(r) for r in rows]


async def count_bank_transactions(
    conn: asyncpg.Connection,
    *,
    reconciled_status: str | None = None,
    month: date | None = None,
    since: date | None = None,
) -> int:
    """How many rows ``list_bank_transactions`` can reach with the same filters, all pages."""
    query = "SELECT count(*) FROM bank_transactions bt WHERE 1=1"
    params: list[Any] = []
    if reconciled_status:
        params.append(reconciled_status)
        query += f" AND bt.reconciled_status = ${len(params)}"
    query += month_condition("bt.txn_date", month, params, since)
    return int(await conn.fetchval(query, *params))


async def count_cashout(
    conn: asyncpg.Connection,
    *,
    week_label: str | None = None,
    type_filter: str | None = None,
    month: date | None = None,
    since: date | None = None,
) -> int:
    """How many rows ``list_cashout`` can reach with the same filters, all pages."""
    query = "SELECT count(*) FROM weekly_cashout wc WHERE wc.reversed_by_id IS NULL"
    params: list[Any] = []
    if week_label:
        params.append(week_label)
        query += f" AND wc.week_label = ${len(params)}"
    if type_filter:
        params.append(type_filter)
        query += f" AND wc.type = ${len(params)}"
    query += month_condition("wc.movement_date", month, params, since)
    return int(await conn.fetchval(query, *params))


# A note the system wrote on cash book rows it added itself is not words for the accountant:
# migration 374 added the cash book rows of the transfers linked before PR 553 with this one.
# The stored text stays as it is (it is the only mark of the rows 374 added); the export
# leaves it out, as the Cash book's Note column does since PR 1725.
SYSTEM_NOTES: frozenset[str] = frozenset({"older link, added to the cash-out by migration 374"})


def _export_note(row: dict[str, Any]) -> str:
    note = str(row.get("description") or "")
    return "" if note in SYSTEM_NOTES else note


# The PROCESS cell says what the row is in words, as the Cash book's Process column does on
# screen since PR 1739 (processOf in the accounting page): the category, else the service of
# the linked case, else the stored type in words, never the type itself ("invoice_payment").
# On screen a worksheet row with no category says it with its badge; the sheet has no badge,
# so its cell says "Worksheet".
def _export_process(row: dict[str, Any]) -> str:
    category = str(row.get("category") or "")
    if category:
        return category
    service = str(row.get("service_name") or "")
    if service:
        return service
    kind = str(row.get("type") or "")
    if kind == "cashout_worksheet":
        return "Worksheet"
    words = kind.replace("_", " ")
    return words[:1].upper() + words[1:]


# Header row for the Google Sheets export — mirrors Asya's "Weekly Cashout"
# sheet column order. Kept here (data layer) so the router stays thin.
EXPORT_HEADERS: list[str] = [
    "DATE",
    "WEEK",
    "NAME",
    "PROCESS",
    "PNBP",
    "URGENT",
    "RPTKA-IMTA",
    "MARGIN",
    "FINAL PRICE",
    "NOTE",
]


# A Sheets cell written with USER_ENTERED is parsed as a formula when its text starts
# with one of these; a leading single quote makes it literal text (the quote itself is
# not displayed). Names come partly from the public GARUDA funnel, so every text cell is
# neutralised. The amount columns are numbers and are never passed through this.
_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


def _text_cell(value: str) -> str:
    return "'" + value if value.startswith(_FORMULA_TRIGGERS) else value


def build_export_rows(rows: list[dict[str, Any]]) -> list[list[str]]:
    """Format cashout rows into a 2D string matrix for Google Sheets.

    Returns the header row followed by one row per cashout entry, in Asya's
    column order. All values are strings (Sheets API expects str cells);
    amounts are plain integer rupiah without separators so USER_ENTERED keeps
    them numeric in the sheet. A text cell (DATE, WEEK, NAME, PROCESS, NOTE)
    starting with = + - @ tab or CR gets a leading ' so it is never a formula.
    """
    out: list[list[str]] = [list(EXPORT_HEADERS)]
    for r in rows:
        out.append(
            [
                _text_cell(str(r.get("movement_date") or "")),
                _text_cell(str(r.get("week_label") or "")),
                _text_cell(str(r.get("client_name") or r.get("counterparty") or "")),
                _text_cell(_export_process(r)),
                str(int(r.get("pnbp_idr") or 0)),
                str(int(r.get("urgent_idr") or 0)),
                str(int(r.get("rptka_imta_idr") or 0)),
                str(int(r.get("margin_idr") or 0)),
                str(int(r.get("final_price_idr") or r.get("amount_idr") or 0)),
                _text_cell(_export_note(r)),
            ]
        )
    return out


async def cashbook_summary(
    conn: asyncpg.Connection,
    *,
    period_start: date | None = None,
    period_end: date | None = None,
) -> dict[str, Any]:
    """Cash-basis P&L summary over weekly_cashout.

    income  = sum(amount) where direction='in'
    outgoing = sum(amount) where direction='out'
    net     = income - outgoing
    Plus margin_total (Bali Zero margin) and a breakdown by type.
    Excludes reversed rows.
    """
    where = ["wc.reversed_by_id IS NULL"]
    params: list[Any] = []
    idx = 1
    if period_start:
        where.append(f"wc.movement_date >= ${idx}")
        params.append(period_start)
        idx += 1
    if period_end:
        where.append(f"wc.movement_date <= ${idx}")
        params.append(period_end)
        idx += 1
    where_sql = " AND ".join(where)
    # Worksheet rows (type='cashout_worksheet') are Asya's planning draft, not
    # confirmed cash — exclude them from the headline P&L totals
    # (income/outgoing/net/margin/row_count) but KEEP them in the by_type
    # breakdown so she can see the pending mass waiting to be reconciled into a
    # real invoice_payment. (superscar #3 guard-over-match in reverse: a guard
    # that *includes* draft money in confirmed income would over-state it.)
    totals_where_sql = where_sql + " AND wc.type <> 'cashout_worksheet'"

    totals_row = await conn.fetchrow(
        f"""
        SELECT
            COALESCE(SUM(amount_idr) FILTER (WHERE direction='in'), 0)  AS income_idr,
            COALESCE(SUM(amount_idr) FILTER (WHERE direction='out'), 0) AS outgoing_idr,
            COALESCE(SUM(margin_idr) FILTER (WHERE type='invoice_payment'), 0) AS margin_total_idr,
            COALESCE(SUM(pnbp_idr) FILTER (WHERE type='invoice_payment'), 0)   AS pnbp_total_idr,
            COUNT(*) AS row_count
        FROM weekly_cashout wc
        WHERE {totals_where_sql}
        """,
        *params,
    )
    totals = dict(totals_row) if totals_row else {}
    income = int(totals.get("income_idr", 0) or 0)
    outgoing = int(totals.get("outgoing_idr", 0) or 0)

    by_type_rows = await conn.fetch(
        f"""
        SELECT type, direction,
               COALESCE(SUM(amount_idr), 0) AS total_idr,
               COUNT(*) AS n
        FROM weekly_cashout wc
        WHERE {where_sql}
        GROUP BY type, direction
        ORDER BY total_idr DESC
        """,
        *params,
    )

    return {
        "income_idr": income,
        "outgoing_idr": outgoing,
        "net_idr": income - outgoing,
        "margin_total_idr": int(totals.get("margin_total_idr", 0) or 0),
        "pnbp_total_idr": int(totals.get("pnbp_total_idr", 0) or 0),
        "row_count": int(totals.get("row_count", 0) or 0),
        "by_type": [dict(r) for r in by_type_rows],
    }
