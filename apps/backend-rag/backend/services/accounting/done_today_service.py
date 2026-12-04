"""Done today: what the accountant handled on one WITA day (today unless a day is asked for). Read-only.

Two SELECTs over reconciliation_log: the transfers, then the cash receipts recorded that day.
A transfer counts once, under its newest log row, and
only while its current status is matched, manual, ignored or set_aside, or unmatched with a standing
confirmation (a partly applied transfer); a reopened transfer is back in the inbox, so it is not "done". A confirmed transfer is placed
(day, time, log id) by its newest STANDING confirmation, never by a reversal row, so undoing the newest
part of a transfer applied in parts leaves the other parts on their own day with their own log id. The reason typed for an ignore is stored but never returned.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg

from backend.services.accounting.companies import company_key_for_account, company_key_for_issuer
from backend.services.accounting.period import month_condition
from backend.services.accounting.reconcile_service import STANDING_CONFIRMATION_SQL
from backend.services.invoicing.entities import ENTITIES

BUSINESS_TZ = ZoneInfo("Asia/Makassar")

# Items returned at most; counts still cover every handled transfer.
CAP = 500

_ACTION_OF_STATUS = {
    "matched": "confirmed",
    "manual": "linked",
    "ignored": "ignored",
    "set_aside": "set_aside",
    "unmatched": "confirmed",  # partly applied: the SQL admits an unmatched row only then
}

# A partly applied transfer is `unmatched` with no ids on the bank row: it is "confirmed", and its
# invoice and client are those of its newest standing confirmation, read from that log row. A
# closed transfer reads the same row; a linked one (no confirmation) falls back to the bank row.
DONE_TODAY_SQL = f"""
SELECT bt.id AS txn_id, bt.txn_date, bt.amount_idr, bt.description,
       bt.reconciled_status, a.at AS confirmed_at, a.id AS log_id,
       bs.account_number, i.id AS invoice_id, i.issuer_entity_key, i.invoice_number, c.full_name AS client_name
FROM reconciliation_log l
JOIN bank_transactions bt ON bt.id = l.bank_txn_id
LEFT JOIN bank_statements bs ON bs.id = bt.statement_id
LEFT JOIN LATERAL (
    SELECT r.id, r.confirmed_at, r.practice_id, r.invoice_ids FROM reconciliation_log r
    WHERE r.bank_txn_id = bt.id AND {STANDING_CONFIRMATION_SQL}
    ORDER BY r.id DESC LIMIT 1
) s ON true
CROSS JOIN LATERAL (
    SELECT CASE WHEN bt.reconciled_status IN ('matched', 'unmatched') AND s.id IS NOT NULL
                THEN s.id ELSE l.id END AS id,
           CASE WHEN bt.reconciled_status IN ('matched', 'unmatched') AND s.id IS NOT NULL
                THEN s.confirmed_at ELSE l.confirmed_at END AS at
) a
LEFT JOIN invoices i ON i.id = COALESCE((s.invoice_ids->>0)::bigint, bt.matched_invoice_id)
LEFT JOIN practices p ON p.id = COALESCE(s.practice_id, bt.matched_practice_id)
LEFT JOIN clients c ON c.id = p.client_id
WHERE a.at >= $1 AND a.at < $2
  AND bt.direction = 'credit'{{period}}
  AND (bt.reconciled_status IN ('matched', 'manual', 'ignored', 'set_aside')
       OR (bt.reconciled_status = 'unmatched' AND s.practice_id IS NOT NULL))
  AND NOT EXISTS (
      SELECT 1 FROM reconciliation_log later
      WHERE later.bank_txn_id = l.bank_txn_id AND later.id > l.id)
ORDER BY a.at DESC, bt.id DESC
"""

# The cash receipts recorded in the window: a standing confirmation with no transfer, whose
# cash-out row is a cash one. Client and invoice are read as the transfers' rows read them.
CASH_RECEIPTS_SQL = f"""
SELECT r.id AS log_id, r.confirmed_at, r.amount_applied_idr, wc.movement_date,
       wc.description AS reference, i.invoice_number, c.full_name AS client_name
FROM reconciliation_log r
JOIN weekly_cashout wc ON wc.id = r.cashout_id AND wc.payment_method = 'cash'
LEFT JOIN invoices i ON i.id = (r.invoice_ids->>0)::bigint
LEFT JOIN practices p ON p.id = r.practice_id
LEFT JOIN clients c ON c.id = p.client_id
WHERE r.bank_txn_id IS NULL AND r.confirmed_at >= $1 AND r.confirmed_at < $2{{period}}
  AND {STANDING_CONFIRMATION_SQL}
ORDER BY r.confirmed_at DESC, r.id DESC
LIMIT {CAP}
"""


def window_bounds(now: datetime, day: date | None = None) -> tuple[datetime, datetime]:
    """[00:00, next 00:00) of the WITA calendar date DAY, else NOW's, as timezone-aware datetimes."""
    if day is None:
        day = now.astimezone(BUSINESS_TZ).date()
    start = datetime.combine(day, time.min, tzinfo=BUSINESS_TZ)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=BUSINESS_TZ)
    return start, end


def _item(row: Any, action: str) -> dict[str, Any]:
    handled = action not in ("ignored", "set_aside")
    other_company = None
    if action == "confirmed" and row["invoice_id"] is not None:
        receiver = company_key_for_account(row["account_number"])
        issuer = company_key_for_issuer(row["issuer_entity_key"])
        if receiver and issuer in ENTITIES and issuer != receiver:
            other_company = {
                "receiver": ENTITIES[receiver].company_name,
                "issuer": ENTITIES[issuer].company_name,
            }
    return {
        "other_company": other_company,
        "log_id": int(row["log_id"]),
        "txn_id": int(row["txn_id"]),
        "action": action,
        "done_at": row["confirmed_at"].astimezone(BUSINESS_TZ).isoformat(timespec="seconds"),
        "txn_date": str(row["txn_date"]),
        "amount_idr": int(row["amount_idr"]),
        "description": row["description"] or "",
        "invoice_number": row["invoice_number"] if handled else None,
        "client_name": row["client_name"] if handled else None,
    }


def _cash_item(row: Any) -> dict[str, Any]:
    return {
        "log_id": int(row["log_id"]),
        "action": "cash_received",
        "done_at": row["confirmed_at"].astimezone(BUSINESS_TZ).isoformat(timespec="seconds"),
        "txn_date": str(row["movement_date"]),
        "amount_idr": int(row["amount_applied_idr"]),
        "description": row["reference"] or "",
        "invoice_number": row["invoice_number"],
        "client_name": row["client_name"],
    }


async def load_done_today(
    conn: asyncpg.Connection,
    now: datetime,
    *,
    month: date | None = None,
    since: date | None = None,
    day: date | None = None,
) -> dict[str, Any]:
    start, end = window_bounds(now, day)
    params = [start, end]
    period = month_condition("bt.txn_date", month, params, since)
    rows = await conn.fetch(DONE_TODAY_SQL.format(period=period), *params)
    cash_params = [start, end]
    cash_period = month_condition("wc.movement_date", month, cash_params, since)
    cash_rows = await conn.fetch(CASH_RECEIPTS_SQL.format(period=cash_period), *cash_params)
    counts = {"confirmed": 0, "linked": 0, "ignored": 0, "set_aside": 0}
    items = []
    for row in rows:
        # the SQL admits only the statuses this map names, so the lookup cannot miss
        action = _ACTION_OF_STATUS[row["reconciled_status"]]
        counts[action] += 1
        if len(items) < CAP:
            items.append(_item(row, action))
    total = sum(counts.values())
    return {
        "day": start.date().isoformat(),
        "timezone": "Asia/Makassar",
        "counts": {**counts, "total": total},
        "items": items,
        "truncated": total > len(items),
        "cash_receipts": [_cash_item(row) for row in cash_rows],
    }
