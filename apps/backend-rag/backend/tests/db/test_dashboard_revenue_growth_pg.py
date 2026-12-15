"""Revenue growth and the paid count read money received by bank movement date (real Postgres)."""

import os
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import asyncpg
import pytest

DDL = """
CREATE TEMP TABLE bank_transactions (
  txn_date date, direction text, reconciled_status text,
  amount_idr numeric, matched_practice_id int);
-- A practice paid last month (its row touched this month), two matched credits
-- this month, and movements that must count nowhere: a debit, an unmatched
-- credit and an ignored credit.
INSERT INTO bank_transactions (txn_date, direction, reconciled_status, amount_idr, matched_practice_id)
VALUES
  (date_trunc('month', CURRENT_DATE)::date - 10, 'credit', 'matched', 200, 501),
  (CURRENT_DATE, 'credit', 'matched', 150, 502),
  (CURRENT_DATE, 'credit', 'manual', 150, 503),
  (CURRENT_DATE, 'debit', 'matched', 1000, 504),
  (CURRENT_DATE, 'credit', 'unmatched', 999, 505),
  (CURRENT_DATE, 'credit', 'ignored', 888, 506);
"""

# The paid count, on real SQL: only practices whose payment_status is 'paid',
# each counted once in the month of the LATEST credit applied to it. A credit
# applies to a practice via its matched_practice_id (the part that closes the
# transfer) or via a standing confirmation in reconciliation_log (the other
# parts of a split transfer).
PAID_DDL = """
CREATE TEMP TABLE bank_transactions (
  id int, txn_date date, direction text, reconciled_status text,
  amount_idr numeric, matched_practice_id int);
CREATE TEMP TABLE reconciliation_log (
  id int, bank_txn_id int, practice_id int, reversal_of_id int, note text);
CREATE TEMP TABLE practices (id int, payment_status text);

-- (a) one transfer (id=1) split by standing confirmations over two PAID
--     practices, closing on 602: the log row carries 601, the closing part
--     carries 602; (a2) the same shape again over 609/610.
-- (b) a 'partial' practice paid by a credit this month: money is still owed.
-- (c) 604 paid in parts last month and this month.
-- (d) 605 paid but its only credit is 'unmatched'; 606 paid via a DEBIT;
--     607 paid but the credit is 'ignored'; 608 paid but its confirmation was
--     reversed (reversal_of_id set, so it does not stand).
INSERT INTO practices (id, payment_status) VALUES
  (601, 'paid'), (602, 'paid'), (603, 'partial'), (604, 'paid'),
  (605, 'paid'), (606, 'paid'), (607, 'paid'), (608, 'paid'),
  (609, 'paid'), (610, 'paid');

INSERT INTO bank_transactions (id, txn_date, direction, reconciled_status, amount_idr, matched_practice_id)
VALUES
  (1, CURRENT_DATE, 'credit', 'matched', 1000, 602),
  (2, CURRENT_DATE, 'credit', 'matched', 300, 603),
  (3, date_trunc('month', CURRENT_DATE)::date - 10, 'credit', 'matched', 400, 604),
  (4, CURRENT_DATE, 'credit', 'matched', 150, 604),
  (5, CURRENT_DATE, 'credit', 'unmatched', 999, 605),
  (6, CURRENT_DATE, 'debit', 'matched', 800, 606),
  (7, CURRENT_DATE, 'credit', 'ignored', 700, 607),
  (8, CURRENT_DATE, 'credit', 'matched', 500, NULL),
  (9, CURRENT_DATE, 'credit', 'matched', 900, 610);

-- Standing confirmations on the split transfers; the row for 608 is reversed
-- (reversal_of_id set), so only the unreversed ones stand.
INSERT INTO reconciliation_log (id, bank_txn_id, practice_id, reversal_of_id, note)
VALUES
  (1, 1, 601, NULL, NULL),
  (2, 1, 602, NULL, NULL),
  (3, 8, 608, NULL, NULL),
  (4, 8, 608, 3, NULL),
  (5, 9, 609, NULL, NULL),
  (6, 9, 610, NULL, NULL);
"""


async def _connect_or_skip():
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    return await asyncpg.connect(dsn)


class _Pool:
    def __init__(self, db):
        self._db = db

    @asynccontextmanager
    async def acquire(self):
        yield self._db


@pytest.mark.asyncio
async def test_growth_uses_bank_movement_month_and_predicate():
    db = await _connect_or_skip()
    try:
        await db.execute(DDL)
        from backend.app.routers.dashboard_summary import _calculate_revenue_growth

        # previous 200, current 300 -> +50%; the debit/unmatched/ignored rows
        # count nowhere.
        assert await _calculate_revenue_growth(_Pool(db)) == 50.0
        # Current month only: previous is zero -> n/d (None), never 100.0.
        await db.execute(
            "DELETE FROM bank_transactions WHERE txn_date < date_trunc('month', CURRENT_DATE)::date"
        )
        assert await _calculate_revenue_growth(_Pool(db)) is None
        # Both zero -> n/d as well.
        await db.execute("DELETE FROM bank_transactions")
        assert await _calculate_revenue_growth(_Pool(db)) is None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_paid_count_covers_split_transfers_and_only_paid_practices():
    db = await _connect_or_skip()
    try:
        await db.execute(PAID_DDL)
        from backend.app.routers.dashboard_summary import _paid_practices_query

        # (a)+(a2): both practices of each split transfer, (c): 604 dated by
        # its latest credit -> this month. (b) 'partial' and (d) the
        # debit/unmatched/ignored/reversed rows count nowhere: 601, 602, 604,
        # 609, 610.
        assert await db.fetchval(_paid_practices_query()) == 5
        # (c): 604's parts came last month AND this month, so last month has no
        # paid practice whose latest credit landed then.
        assert await db.fetchval(_paid_practices_query(months_ago=1)) == 0
    finally:
        await db.close()
