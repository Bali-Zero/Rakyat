"""The agent's channel: its clients, their invoices and the transfers set aside. Read-only.

A client belongs to the channel when it was opened by (created_by) or is assigned to
(assigned_to) one of the agent's team. Payments are still confirmed on the invoice in the
inbox as usual; this module only reads. Business dates are WITA, like the rest of accounting.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import asyncpg

from backend.services.accounting.invoice_balance import PAID_IDR_SQL, finite_int
from backend.services.accounting.period import month_bounds, month_condition

# Invoices listed at most: the answer holds the newest CAP rows, `truncated` says when more
# matched, and the totals and `invoices_count` always cover EVERY invoice of the window (the
# query has no LIMIT; the list is cut in Python so the totals are exactly the sums of the
# uncapped list, each amount read through finite_int as below).
CAP = 500

_WITA_DATE = "(%s AT TIME ZONE 'Asia/Makassar')::date"

CHANNEL_CLIENTS_SQL = """
SELECT count(*) FROM clients c
WHERE lower(c.created_by) = ANY($1::text[]) OR lower(c.assigned_to) = ANY($1::text[])
"""

CHANNEL_INVOICES_SQL = f"""
SELECT i.id AS invoice_id, i.invoice_number, i.practice_id, p.client_id, c.full_name AS client_name,
       {_WITA_DATE % "i.generated_at"} AS issued_on,
       COALESCE(i.amount_idr, 0) AS amount_idr,
       {PAID_IDR_SQL} AS paid_amount_idr,
       {_WITA_DATE % "i.paid_date"} AS paid_date,
       p.payment_status AS recorded_status
FROM invoices i
JOIN practices p ON p.id = i.practice_id
JOIN clients c ON c.id = p.client_id
WHERE (lower(c.created_by) = ANY($1::text[]) OR lower(c.assigned_to) = ANY($1::text[])){{window}}
ORDER BY issued_on DESC, i.id DESC
"""

SET_ASIDE_SQL = """
SELECT count(*) AS n, COALESCE(sum(bt.amount_idr), 0) AS total
FROM bank_transactions bt
WHERE bt.reconciled_status = 'set_aside' AND bt.direction = 'credit'{period}
"""


def parse_team_emails(raw: str | None) -> frozenset[str]:
    """Split on commas and whitespace, strip, lowercase, drop empties."""
    if not raw:
        return frozenset()
    return frozenset(part.lower() for part in re.split(r"[,\s]+", raw) if part.strip())


def payment_status(amount_idr: int, paid_amount_idr: int, recorded: str | None = None) -> str:
    if amount_idr > 0 and paid_amount_idr >= amount_idr:
        return "paid"
    if 0 < paid_amount_idr < amount_idr:
        # Less than the invoice was received and the accountant recorded the case as paid (an
        # exchange-rate, bank-charge or agreed difference): it is settled, not partly paid.
        return "paid" if recorded == "paid" else "partial"
    return "unpaid"


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


async def load_agent_channel(
    conn: asyncpg.Connection, *, team: frozenset[str], month: date | None, since: date | None = None
) -> dict[str, Any]:
    emails = sorted(team)
    window = ""
    if since is not None:
        issued = _WITA_DATE % "i.generated_at"
        paid = _WITA_DATE % "i.paid_date"
        window = f" AND ({issued} >= $2::date OR {paid} >= $2::date)"
        invoice_rows = await conn.fetch(CHANNEL_INVOICES_SQL.format(window=window), emails, since)
    elif month is not None:
        first, last = month_bounds(month)
        issued = _WITA_DATE % "i.generated_at"
        paid = _WITA_DATE % "i.paid_date"
        window = (
            f" AND ({issued} BETWEEN $2::date AND $3::date OR {paid} BETWEEN $2::date AND $3::date)"
        )
        invoice_rows = await conn.fetch(
            CHANNEL_INVOICES_SQL.format(window=window), emails, first, last
        )
    else:
        invoice_rows = await conn.fetch(CHANNEL_INVOICES_SQL.format(window=window), emails)
    clients_count = await conn.fetchval(CHANNEL_CLIENTS_SQL, emails)

    params: list[Any] = []
    period = month_condition("bt.txn_date", month, params, since)
    aside = await conn.fetchrow(SET_ASIDE_SQL.format(period=period), *params)

    truncated = len(invoice_rows) > CAP
    invoices = []
    invoiced_idr = 0
    paid_idr = 0
    for row in invoice_rows:
        # A NULL, NaN or Infinity stored amount reads 0, as in the rest of accounting.
        amount = finite_int(row["amount_idr"])
        paid_amount = finite_int(row["paid_amount_idr"])
        # The totals cover every invoice of the window, also those the CAP cut from the list.
        invoiced_idr += amount
        paid_idr += paid_amount
        if len(invoices) >= CAP:
            continue
        invoices.append(
            {
                "invoice_id": int(row["invoice_id"]),
                "invoice_number": row["invoice_number"],
                "practice_id": int(row["practice_id"]),
                "client_id": int(row["client_id"]),
                "client_name": row["client_name"],
                "issued_on": _iso(row["issued_on"]),
                "amount_idr": amount,
                "paid_amount_idr": paid_amount,
                "paid_date": _iso(row["paid_date"]),
                "status": payment_status(amount, paid_amount, row["recorded_status"]),
            }
        )
    return {
        "clients_count": int(clients_count or 0),
        "invoices_count": len(invoice_rows),
        "invoices": invoices,
        "truncated": truncated,
        "totals": {
            "invoiced_idr": invoiced_idr,
            "paid_idr": paid_idr,
            "set_aside_count": int(aside["n"]),
            "set_aside_idr": int(aside["total"]),
        },
    }
