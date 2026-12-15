"""Dashboard revenue figures follow the bank movement date, not the practice's last edit.

The month of a payment is the DATE OF THE BANK MOVEMENT: a credit movement the
staff confirmed as a payment ('matched') or linked to a recorded payment
('manual'), read from bank_transactions.txn_date — the same predicate as
crm_analytics.get_revenue_summary. A practice touched this month but paid by a
bank credit last month counts in LAST month; debits, 'unmatched' and 'ignored'
movements count nowhere. Growth with a zero previous month is n/d (None).
"""

import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest


def _month_start(day: date | None = None) -> date:
    d = day or date.today()
    return d.replace(day=1)


def _prev_month_start(day: date | None = None) -> date:
    return (_month_start(day) - timedelta(days=1)).replace(day=1)


def _next_month_start(day: date | None = None) -> date:
    start = _month_start(day)
    return date(start.year + (start.month == 12), start.month % 12 + 1, 1)


def _bank_row(
    month: str,
    direction: str,
    status: str,
    amount: int,
    practice_id: int | None,
    day: date | None = None,
    txn_id: int | None = None,
) -> dict[str, Any]:
    """A synthetic bank movement; `month` is 'this' or 'prev'."""
    base = _month_start(day)
    txn = base if month == "this" else _prev_month_start(day) + timedelta(days=5)
    return {
        "id": txn_id,
        "txn_date": txn,
        "direction": direction,
        "reconciled_status": status,
        "amount_idr": amount,
        "matched_practice_id": practice_id,
    }


def _standing_log(bank_txn_id: int, practice_id: int | None) -> dict[str, Any]:
    """A standing confirmation: not reversed, names a practice, note is NULL."""
    return {
        "bank_txn_id": bank_txn_id,
        "practice_id": practice_id,
        "reversed": False,
    }


class _FakeBankConnection:
    """Answers the dashboard's bank queries by evaluating the shared
    money-received predicate against synthetic bank rows the way Postgres
    would, so the tests pin the SQL semantics, not just the call wiring."""

    def __init__(
        self,
        bank_rows: list[dict[str, Any]],
        paid_practices: set[int] | None = None,
        recon_logs: list[dict[str, Any]] | None = None,
    ) -> None:
        self.bank_rows = bank_rows
        self.paid_practices = paid_practices if paid_practices is not None else set()
        self.recon_logs = recon_logs or []
        self.bank_queries: list[str] = []

    def _in_window(self, row: dict[str, Any], previous: bool) -> bool:
        start = _prev_month_start() if previous else _month_start()
        end = _month_start() if previous else _next_month_start()
        return start <= row["txn_date"] < end

    def _is_money_received(self, row: dict[str, Any]) -> bool:
        return row["direction"] == "credit" and row["reconciled_status"] in (
            "matched",
            "manual",
        )

    def _answer_paid_count(self, sql: str) -> int:
        previous = "- INTERVAL '1 month'" in sql
        # (practice_id, txn_date) pairs from both sources: the closing part's
        # matched_practice_id, and every standing confirmation part.
        pairs: list[tuple[int, Any]] = []
        for row in self.bank_rows:
            if not self._is_money_received(row):
                continue
            if row["matched_practice_id"] is not None:
                pairs.append((row["matched_practice_id"], row["txn_date"]))
            for log in self.recon_logs:
                if log["bank_txn_id"] == row["id"] and not log["reversed"]:
                    pairs.append((log["practice_id"], row["txn_date"]))
        latest: dict[int, Any] = {}
        for practice_id, txn_date in pairs:
            if practice_id in latest:
                latest[practice_id] = max(latest[practice_id], txn_date)
            else:
                latest[practice_id] = txn_date
        return sum(
            1
            for practice_id, txn_date in latest.items()
            if practice_id in self.paid_practices
            and self._in_window({"txn_date": txn_date}, previous)
        )

    def _answer_bank_query(self, sql: str) -> Any:
        if "WITH credit_parts" in sql:
            return self._answer_paid_count(sql)
        previous = "- INTERVAL '1 month'" in sql
        rows = [
            row
            for row in self.bank_rows
            if self._in_window(row, previous) and self._is_money_received(row)
        ]
        return sum(row["amount_idr"] for row in rows)

    async def fetchval(self, sql: str, *params: Any) -> Any:
        if "FROM bank_transactions bt" in sql:
            self.bank_queries.append(sql)
            return self._answer_bank_query(sql)
        if "FROM practices WHERE status NOT IN" in sql:
            return 1  # active_practices
        if "payment_status = 'unpaid' AND actual_price IS NOT NULL" in sql:
            return 0  # overdue_invoices / overdue_total
        if "expiry_date" in sql:
            return 0  # expiring_soon
        raise AssertionError(f"Unexpected fetchval SQL: {sql}")


def _make_pool(conn: _FakeBankConnection):
    mock_pool = MagicMock()
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=conn)
    ctx.__aexit__ = AsyncMock(return_value=False)
    mock_pool.acquire.return_value = ctx
    return mock_pool


def _assert_shared_predicate(conn: _FakeBankConnection) -> None:
    assert conn.bank_queries, "expected at least one bank_transactions query"
    for sql in conn.bank_queries:
        assert "FROM bank_transactions bt" in sql
        assert "bt.direction = 'credit'" in sql
        assert "bt.reconciled_status IN ('matched', 'manual')" in sql
        assert "bt.txn_date" in sql
        if "WITH credit_parts" in sql:
            # the paid-practices count joins practices to filter payment_status
            continue
        assert " from practices" not in sql.lower()


# ── growth: the month of a payment is the bank movement date ────────────────


class TestRevenueGrowthFollowsBankMovements:
    @pytest.mark.asyncio
    async def test_paid_last_month_counts_in_last_month_even_if_touched_now(self):
        from backend.app.routers.dashboard_summary import _calculate_revenue_growth

        conn = _FakeBankConnection([_bank_row("prev", "credit", "matched", 1000, practice_id=501)])
        result = await _calculate_revenue_growth(_make_pool(conn))
        # current 0 vs previous 1000 -> -100.0, and the credit landed last month
        assert result == -100.0
        assert len(conn.bank_queries) == 2
        _assert_shared_predicate(conn)

    @pytest.mark.asyncio
    async def test_previous_200_current_300_is_50(self):
        from backend.app.routers.dashboard_summary import _calculate_revenue_growth

        conn = _FakeBankConnection(
            [
                _bank_row("prev", "credit", "matched", 200, practice_id=1),
                _bank_row("this", "credit", "manual", 300, practice_id=2),
            ]
        )
        assert await _calculate_revenue_growth(_make_pool(conn)) == 50.0

    @pytest.mark.asyncio
    async def test_debit_unmatched_and_ignored_count_nowhere(self):
        from backend.app.routers.dashboard_summary import _calculate_revenue_growth

        conn = _FakeBankConnection(
            [
                _bank_row("prev", "credit", "matched", 200, practice_id=1),
                _bank_row("this", "debit", "matched", 800, practice_id=2),
                _bank_row("this", "credit", "unmatched", 900, practice_id=3),
                _bank_row("this", "credit", "ignored", 700, practice_id=4),
            ]
        )
        # only the matched credit counts: current 0 vs previous 200
        assert await _calculate_revenue_growth(_make_pool(conn)) == -100.0

    @pytest.mark.asyncio
    async def test_previous_zero_is_none(self):
        from backend.app.routers.dashboard_summary import _calculate_revenue_growth

        conn = _FakeBankConnection([_bank_row("this", "credit", "matched", 500, practice_id=1)])
        assert await _calculate_revenue_growth(_make_pool(conn)) is None

    @pytest.mark.asyncio
    async def test_both_zero_is_none(self):
        from backend.app.routers.dashboard_summary import _calculate_revenue_growth

        conn = _FakeBankConnection([])
        assert await _calculate_revenue_growth(_make_pool(conn)) is None

    @pytest.mark.asyncio
    async def test_exception_is_zero_not_none(self):
        from backend.app.routers.dashboard_summary import _calculate_revenue_growth

        mock_pool = MagicMock()
        mock_pool.acquire.side_effect = Exception("fail")
        assert await _calculate_revenue_growth(mock_pool) == 0.0


# ── revenue_mtd / paid_mtd read the same bank rows ──────────────────────────


class TestRoleMetricsMoneyFollowsBankMovements:
    @pytest.mark.asyncio
    async def test_accounting_metrics_use_bank_rows_this_month(self):
        from backend.app.routers.dashboard_summary import get_role_metrics

        conn = _FakeBankConnection(
            [
                _bank_row("this", "credit", "matched", 500, practice_id=101),
                _bank_row("this", "credit", "manual", 700, practice_id=102),
                _bank_row("this", "credit", "unmatched", 900, practice_id=103),
                _bank_row("this", "credit", "ignored", 400, practice_id=104),
                _bank_row("this", "debit", "matched", 300, practice_id=105),
                _bank_row("prev", "credit", "matched", 200, practice_id=106),
                # one practice paying twice this month still counts once
                _bank_row("this", "credit", "matched", 50, practice_id=101),
            ],
            # the count keeps its unit: only practices whose payment_status is
            # 'paid' (101 and 102), whatever credits landed on them
            paid_practices={101, 102},
        )
        result = await get_role_metrics(
            role="accounting",
            user_id="",
            _current_user={"email": "admin@example.test", "role": "admin"},
            db_pool=_make_pool(conn),
        )
        metrics = result["metrics"]
        assert metrics["ricavi_mtd"] == 1250.0  # 500 + 700 + 50, bank rows only
        assert metrics["fatture_pagate_mtd"] == 2  # distinct paid practices 101, 102
        _assert_shared_predicate(conn)

    @pytest.mark.asyncio
    async def test_paid_count_includes_every_practice_of_a_split_transfer(self):
        from backend.app.routers.dashboard_summary import get_role_metrics

        # one transfer applied in parts to two practices: only the part that
        # closes the transfer carries matched_practice_id, the other part is
        # carried by its standing confirmation in reconciliation_log
        conn = _FakeBankConnection(
            [
                _bank_row("this", "credit", "matched", 1000, practice_id=202, txn_id=7),
                # a 'partial' practice paid by a credit this month still counts nowhere
                _bank_row("this", "credit", "matched", 300, practice_id=203, txn_id=8),
            ],
            paid_practices={201, 202},
            recon_logs=[
                _standing_log(7, 201),
                _standing_log(7, 202),
            ],
        )
        result = await get_role_metrics(
            role="accounting",
            user_id="",
            _current_user={"email": "admin@example.test", "role": "admin"},
            db_pool=_make_pool(conn),
        )
        assert result["metrics"]["fatture_pagate_mtd"] == 2  # 201 via the log, 202 via the match
        _assert_shared_predicate(conn)

    @pytest.mark.asyncio
    async def test_zero_role_revenue_mtd_uses_the_same_bank_rows(self):
        from backend.app.routers.dashboard_summary import get_role_metrics

        conn = _FakeBankConnection(
            [
                _bank_row("this", "credit", "matched", 300, practice_id=1),
                _bank_row("prev", "credit", "matched", 999, practice_id=2),
            ]
        )
        result = await get_role_metrics(
            role="zero",
            user_id="",
            _current_user={"email": "admin@example.test", "role": "admin"},
            db_pool=_make_pool(conn),
        )
        assert result["metrics"]["revenue_mtd"] == 300.0
        _assert_shared_predicate(conn)


# ── parity with crm_analytics.get_revenue_summary ────────────────────────────

CRM_ANALYTICS_PATH = Path(__file__).resolve().parents[3] / "app" / "routers" / "crm_analytics.py"

# Every money-received credit predicate in a source: from `bt.direction = 'credit'`
# to the end of its `reconciled_status IN (...)` clause, however it is wrapped.
_CREDIT_PREDICATE_RE = re.compile(
    r"bt\.direction\s*=\s*'credit'.*?bt\.reconciled_status\s+IN\s*\('matched',\s*'manual'\)",
    re.DOTALL,
)


def credit_predicates(source: str) -> list[str]:
    """Every money-received predicate occurrence in `source`, whitespace-normalised."""
    return [" ".join(m.group(0).split()) for m in _CREDIT_PREDICATE_RE.finditer(source)]


def assert_credit_predicates_match_source(source: str) -> None:
    from backend.app.routers.dashboard_summary import MONEY_RECEIVED_PREDICATE

    predicate = " ".join(MONEY_RECEIVED_PREDICATE.split())
    occurrences = credit_predicates(source)
    assert len(occurrences) >= 2, (
        f"expected at least two money-received credit predicates in "
        f"crm_analytics.py, found {len(occurrences)}"
    )
    for occurrence in occurrences:
        assert occurrence == predicate, (
            "dashboard_summary.MONEY_RECEIVED_PREDICATE diverged from a "
            f"money-received predicate occurrence in crm_analytics.py: {occurrence!r}"
        )


def test_money_received_predicate_matches_crm_analytics():
    assert_credit_predicates_match_source(CRM_ANALYTICS_PATH.read_text())
