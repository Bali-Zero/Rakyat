"""My HR bonuses keep last year's unpaid months (real Postgres, schema of test_hr_bonus_payroll_locks).

Synthetic ids and amounts only. The rule: the current WITA year, plus every WITA month of the previous
year that still holds a pending or approved row for the employee (whole month, all statuses).
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from backend.app.services.hr import hr_overview_logic, hr_service
from backend.tests.migrations.test_hr_bonus_payroll_locks import Env, env  # noqa: F401

pytestmark = pytest.mark.integration


async def _add(env: Env, emp: int, status: str, at: datetime, amount: int) -> int:
    return await env.pool.fetchval(
        "INSERT INTO hr_bonus_ledger (employee_id, practice_type_code, amount_idr, status, awarded_at, "
        "source, reason) VALUES ($1,'manual',$2,$3,$4,'manual','fixture') RETURNING id",
        emp,
        amount,
        status,
        at,
    )


def _at(y: int, m: int, d: int = 10) -> datetime:
    return datetime(y, m, d, 4, 0, tzinfo=timezone.utc)


async def _seed(env: Env) -> dict[str, int]:
    other = await env.pool.fetchval("SELECT id FROM hr_employees WHERE team_member_id='tm-b'")
    return {
        "nov_paid": await _add(env, env.emp_id, "paid", _at(2025, 11), 100),
        "dec_approved": await _add(env, env.emp_id, "approved", _at(2025, 12), 200),
        "dec_paid": await _add(env, env.emp_id, "paid", _at(2025, 12, 5), 300),
        "other_dec_pending": await _add(env, other, "pending", _at(2025, 12), 400),
        "old_dec_pending": await _add(env, env.emp_id, "pending", _at(2024, 12), 500),
        "jan": await _add(env, env.emp_id, "approved", _at(2026, 1, 2), 600),
        "jan_rejected": await _add(env, env.emp_id, "rejected", _at(2026, 1, 3), 700),
    }


async def _mine(env: Env, monkeypatch: pytest.MonkeyPatch, today: date) -> list[dict]:
    monkeypatch.setattr(hr_service, "business_today", lambda: today)
    rows = await env.svc.get_my_overview_rows(env.emp_id, "tm-a")
    return rows["bonuses"]


@pytest.mark.asyncio
async def test_january_keeps_last_decembers_unpaid_month_whole(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = await _seed(env)
    got = await _mine(env, monkeypatch, date(2026, 1, 3))
    assert {r["id"] for r in got} == {
        ids["dec_approved"],
        ids["dec_paid"],
        ids["jan"],
        ids["jan_rejected"],
    }
    stamps = [r["awarded_at"] for r in got]
    assert stamps == sorted(stamps, reverse=True)


@pytest.mark.asyncio
async def test_mid_year_still_lists_a_previous_year_month_with_an_approved_row(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = await _seed(env)
    got = await _mine(env, monkeypatch, date(2026, 6, 15))
    assert {r["id"] for r in got} == {
        ids["dec_approved"],
        ids["dec_paid"],
        ids["jan"],
        ids["jan_rejected"],
    }


@pytest.mark.asyncio
async def test_a_fully_settled_previous_month_drops_and_totals_stay_current_only(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = await _seed(env)
    await env.pool.execute(
        "UPDATE hr_bonus_ledger SET status='paid' WHERE id=$1", ids["dec_approved"]
    )
    got = await _mine(env, monkeypatch, date(2026, 1, 3))
    assert {r["id"] for r in got} == {ids["jan"], ids["jan_rejected"]}
    # a Dec 31 WITA row at 16:00 UTC is already 1 Jan WITA: the current year, not the previous one
    edge = await _add(
        env, env.emp_id, "paid", datetime(2025, 12, 31, 16, 0, tzinfo=timezone.utc), 5
    )
    got = await _mine(env, monkeypatch, date(2026, 1, 3))
    assert edge in {r["id"] for r in got}


@pytest.mark.asyncio
async def test_bonus_totals_ignore_the_previous_year_rows_in_january(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed(env)
    got = await _mine(env, monkeypatch, date(2026, 1, 3))
    now = datetime(2026, 1, 3, 4, 0, tzinfo=timezone.utc)
    assert hr_overview_logic.bonus_totals(got, now) == {
        "month_total_idr": 600,
        "month_count": 1,
        "year_total_idr": 600,
    }


def test_the_sql_keeps_one_statement_with_the_two_parameters() -> None:
    sql = hr_service.HRService._MY_BONUSES_SQL
    assert sql.count(";") == 0
    assert "$1" in sql and "$2" in sql and "$3" not in sql
    assert "$2 - 1" in sql and "'pending', 'approved'" in sql
    assert sql.rstrip().endswith("ORDER BY awarded_at DESC")
