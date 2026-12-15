"""Revenue growth reads money received by bank movement date (real Postgres)."""

import os
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import asyncpg
import pytest

DDL = """
CREATE TEMP TABLE bank_transactions (
  txn_date timestamptz, direction text, reconciled_status text,
  amount_idr numeric, matched_practice_id int);
-- A practice paid last month (its row touched this month), two matched credits
-- this month, and movements that must count nowhere: a debit, an unmatched
-- credit and an ignored credit.
INSERT INTO bank_transactions (txn_date, direction, reconciled_status, amount_idr, matched_practice_id)
VALUES
  (date_trunc('month', CURRENT_DATE) - INTERVAL '10 days', 'credit', 'matched', 200, 501),
  (CURRENT_DATE, 'credit', 'matched', 150, 502),
  (CURRENT_DATE, 'credit', 'manual', 150, 503),
  (CURRENT_DATE, 'debit', 'matched', 1000, 504),
  (CURRENT_DATE, 'credit', 'unmatched', 999, 505),
  (CURRENT_DATE, 'credit', 'ignored', 888, 506);
"""


@pytest.mark.asyncio
async def test_growth_uses_bank_movement_month_and_predicate():
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    db = await asyncpg.connect(dsn)

    class Pool:
        @asynccontextmanager
        async def acquire(self):
            yield db

    try:
        await db.execute(DDL)
        from backend.app.routers.dashboard_summary import _calculate_revenue_growth

        # previous 200, current 300 -> +50%; the debit/unmatched/ignored rows
        # count nowhere.
        assert await _calculate_revenue_growth(Pool()) == 50.0
        # Current month only: previous is zero -> n/d (None), never 100.0.
        await db.execute(
            "DELETE FROM bank_transactions WHERE txn_date < date_trunc('month', CURRENT_DATE)"
        )
        assert await _calculate_revenue_growth(Pool()) is None
        # Both zero -> n/d as well.
        await db.execute("DELETE FROM bank_transactions")
        assert await _calculate_revenue_growth(Pool()) is None
    finally:
        await db.close()
