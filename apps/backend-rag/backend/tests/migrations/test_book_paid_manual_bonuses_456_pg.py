"""Migration 456: three manual bonuses paid outside the system move to November and are recorded as paid.

Same real schema and pools as test_hr_bonus_payroll_locks (068 triggers, migrations 354, 357, 383-399, 450, 453). Synthetic
data only: ids, employees and amounts are the production measurement of 2026-12-05, names are fakes.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from pathlib import Path

import asyncpg
import pytest

from backend.db.migration_base import extract_dependencies, split_migration_sql
from backend.tests.migrations.test_close_pre_november_bonuses_400_pg import _hold, _row_held
from backend.tests.migrations.test_hr_bonus_payroll_locks import (  # noqa: F401
    Env,
    env,
)

pytestmark = pytest.mark.integration

PATH = (
    Path(__file__).resolve().parents[2]
    / "db/migrations_v2/456_book_paid_manual_bonuses_november.sql"
)
FORWARD, ROLLBACK = split_migration_sql(PATH.read_text(encoding="utf-8"))
MARKER = (
    "Paid outside the system with the November 2026 bonuses; recorded on the paid November 2026 salary "
    "period by migration 456 (owner 2026-12-05)"
)
ROWS = [(897, 2, 400000), (898, 3, 1750000), (899, 4, 700000)]
IDS = [r[0] for r in ROWS]
OLD = datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc)  # 2026-12-04 12:00 Bali
NEW = datetime(2026, 11, 30, 4, 0, tzinfo=timezone.utc)  # 2026-11-30 12:00 Bali
NOV_DECOY, DEC_DECOY = 700, 900


async def seed(pool: asyncpg.Pool, *, period=(11, 2026, "paid"), rows=None, extra=None) -> None:
    """Employees 2 (the fixture's second), 3 and 4, period 44, the three rows and two decoys."""
    async with pool.acquire() as c:
        assert await c.fetchval("SELECT id FROM hr_employees WHERE team_member_id='tm-b'") == 2
        await c.execute(
            "INSERT INTO team_members (id, full_name, email, role) VALUES "
            "('tm-3','Fake Three','fake.three@example.invalid','staff'),"
            "('tm-4','Fake Four','fake.four@example.invalid','staff')"
        )
        await c.execute(
            "INSERT INTO hr_employees (id, team_member_id, hire_date, base_salary_idr) VALUES "
            "(3,'tm-3','2025-01-01',5000000),(4,'tm-4','2025-01-01',5000000)"
        )
        month, year, status = period
        await c.execute(
            "INSERT INTO hr_payroll_periods (id, payroll_month, payroll_year, period_start, period_end, status)"
            " VALUES (44, $1::int, $2::int, make_date($2::int, $1::int, 1),"
            " (make_date($2::int, $1::int, 1) + interval '1 month - 1 day')::date,"
            " 'calculated')",
            month,
            year,
        )
        await c.execute(
            "INSERT INTO hr_payslips (payroll_period_id, employee_id, base_salary_idr, bonus_total_idr,"
            " net_salary_idr) VALUES (44, 3, 5000000, 200000, 5200000), (44, 4, 5000000, 450000, 5450000)"
        )
        for rid, emp, amount in rows if rows is not None else ROWS:
            await c.execute(
                "INSERT INTO hr_bonus_ledger (id, employee_id, practice_type_code, amount_idr, status,"
                " awarded_at, source, reason, approved_at) VALUES ($1,$2,'manual',$3,'approved',$4,'manual',"
                "'why',$4)",
                rid,
                emp,
                amount,
                OLD,
            )
        await c.execute(
            "INSERT INTO hr_bonus_ledger (id, employee_id, practice_type_code, amount_idr, status, awarded_at,"
            " source, reason) VALUES ($1, 3, 'manual', 100000, 'approved', '2026-11-10 04:00+00', 'manual',"
            " 'why'), ($2, 2, 'manual', 400000, 'approved', $3, 'manual', 'why')",
            NOV_DECOY,
            DEC_DECOY,
            OLD,
        )
        if extra:
            await extra(c)
        if status != "calculated":
            await c.execute("UPDATE hr_payroll_periods SET status = $1 WHERE id = 44", status)


async def rows(pool: asyncpg.Pool, ids=IDS) -> list[dict]:
    return [
        dict(r)
        for r in await pool.fetch(
            "SELECT * FROM hr_bonus_ledger WHERE id = ANY($1::bigint[]) ORDER BY id", list(ids)
        )
    ]


def _without(snap: list[dict], *cols: str) -> list[dict]:
    return [{k: v for k, v in r.items() if k not in cols} for r in snap]


async def forward(pool: asyncpg.Pool, sql: str = FORWARD) -> list[str]:
    notices: list[str] = []

    def listen(_c: object, msg: object) -> None:
        notices.append(msg.message)

    async with pool.acquire() as conn:
        conn.add_log_listener(listen)
        try:
            await conn.execute(sql)
        finally:
            conn.remove_log_listener(listen)
    return notices


async def run_inputs(pool: asyncpg.Pool, month: str, as_of: str) -> list[int]:
    month_d, as_of_d = date.fromisoformat(month), date.fromisoformat(as_of)
    return [
        r["bonus_id"]
        for r in await pool.fetch(
            "SELECT bonus_id FROM hr_bonus_run_inputs($1::date, $2::date) ORDER BY bonus_id",
            month_d,
            as_of_d,
        )
    ]


@pytest.mark.asyncio
async def test_the_three_rows_move_to_november_paid_on_period_44_and_no_run_can_pay_them(env: Env):  # noqa: F811
    await seed(env.pool)
    before = await rows(env.pool)
    decoys = await rows(env.pool, [NOV_DECOY, DEC_DECOY])
    slips = await env.pool.fetch("SELECT * FROM hr_payslips ORDER BY id")
    assert await run_inputs(env.pool, "2026-12-01", "2027-01-06") == [
        *IDS,
        DEC_DECOY,
    ]  # December would pay them
    assert await run_inputs(env.pool, "2026-11-01", "2026-12-06") == [NOV_DECOY]
    notices = await forward(env.pool)
    assert any(
        "3 rows moved to November 2026 and recorded as paid on period 44" in n for n in notices
    ), notices
    after = await rows(env.pool)
    assert [
        (r["id"], r["status"], r["payroll_period_id"], r["awarded_at"], r["notes"]) for r in after
    ] == [(i, "paid", 44, NEW, MARKER) for i in IDS]
    moved = ("status", "payroll_period_id", "awarded_at", "notes", "updated_at")
    assert _without(after, *moved) == _without(
        before, *moved
    )  # employee, amount, source, reason, approval
    assert await rows(env.pool, [NOV_DECOY, DEC_DECOY]) == decoys
    assert await env.pool.fetch("SELECT * FROM hr_payslips ORDER BY id") == slips
    assert await env.pool.fetchval("SELECT status FROM hr_payroll_periods WHERE id = 44") == "paid"
    assert await run_inputs(env.pool, "2026-12-01", "2027-01-06") == [DEC_DECOY]
    assert await run_inputs(env.pool, "2026-11-01", "2026-12-06") == [NOV_DECOY]
    # Bali month: 2026-11-30 12:00 WITA is November
    assert await env.pool.fetchval(
        "SELECT bool_and(date_trunc('month', awarded_at AT TIME ZONE 'Asia/Makassar')::date = '2026-11-01')"
        " FROM hr_bonus_ledger WHERE id = ANY($1::bigint[])",
        IDS,
    )


@pytest.mark.asyncio
async def test_a_second_run_is_a_notice_and_changes_nothing(env: Env):  # noqa: F811
    await seed(env.pool)
    await forward(env.pool)
    done = await rows(env.pool)
    notices = await forward(env.pool)
    assert any("already paid on period 44 in November" in n for n in notices), notices
    assert await rows(env.pool) == done


async def _set(c, sql: str, *a) -> None:
    await c.execute(sql, *a)


CASES = {
    "wrong_amount": lambda c: _set(
        c, "UPDATE hr_bonus_ledger SET amount_idr = 1700000 WHERE id = 898"
    ),
    "wrong_employee": lambda c: _set(
        c, "UPDATE hr_bonus_ledger SET employee_id = 3 WHERE id = 899"
    ),
    "not_approved": lambda c: _set(
        c, "UPDATE hr_bonus_ledger SET status = 'pending' WHERE id = 897"
    ),
    "on_a_period": lambda c: _set(
        c, "UPDATE hr_bonus_ledger SET payroll_period_id = 44 WHERE id = 898"
    ),
    "deferred": lambda c: _set(
        c, "UPDATE hr_bonus_ledger SET deferred_from = '2026-11-01' WHERE id = 899"
    ),
    "with_notes": lambda c: _set(c, "UPDATE hr_bonus_ledger SET notes = 'x' WHERE id = 897"),
    "editorial_source": lambda c: _set(
        c, "UPDATE hr_bonus_ledger SET source = 'editorial' WHERE id = 897"
    ),
    "awarded_another_day": lambda c: _set(
        c, "UPDATE hr_bonus_ledger SET awarded_at = '2026-12-05 04:00+00' WHERE id = 898"
    ),
    "november_closed": lambda c: _set(
        c, "INSERT INTO hr_bonus_runs(bonus_month, status) VALUES ('2026-11-01','approved')"
    ),
    "december_closed": lambda c: _set(
        c, "INSERT INTO hr_bonus_runs(bonus_month, status) VALUES ('2026-12-01','approved')"
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case", [*CASES, "missing_row", "period_not_paid", "period_wrong_month", "period_wrong_year"]
)
async def test_a_differing_fact_is_a_notice_and_changes_nothing(env: Env, case: str):  # noqa: F811
    kw: dict = {}
    if case in CASES:
        kw["extra"] = CASES[case]
    elif case == "missing_row":
        kw["rows"] = ROWS[:2]
    elif case == "period_not_paid":
        kw["period"] = (11, 2026, "approved")
    elif case == "period_wrong_year":
        kw["period"] = (11, 2025, "paid")
    else:
        kw["period"] = (10, 2026, "paid")
    await seed(env.pool, **kw)
    before = await rows(env.pool, [*IDS, NOV_DECOY, DEC_DECOY])
    notices = await forward(env.pool)
    assert any("nothing changed" in n for n in notices), notices
    assert await rows(env.pool, [*IDS, NOV_DECOY, DEC_DECOY]) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "key,exclusive",
    [
        ("hr_bonus_payout_allocation", False),
        ("hr_bonus_month:2026-11", True),
        ("hr_bonus_month:2026-12", True),
        ("hr_payroll_month:2026-11", False),
    ],
)
async def test_a_held_lock_refuses_at_once_and_changes_nothing(env: Env, key: str, exclusive: bool):  # noqa: F811
    await seed(env.pool)
    before = await rows(env.pool)
    async with _hold(env.pool, key, exclusive=exclusive):
        with pytest.raises(asyncpg.exceptions.LockNotAvailableError):
            await asyncio.wait_for(forward(env.pool), 5)
    assert await rows(env.pool) == before


@pytest.mark.asyncio
async def test_a_held_row_refuses_at_once_and_changes_nothing(env: Env):  # noqa: F811
    await seed(env.pool)
    before = await rows(env.pool)
    async with _row_held(env.pool, 898):
        with pytest.raises(asyncpg.exceptions.LockNotAvailableError):
            await asyncio.wait_for(forward(env.pool), 5)
    assert await rows(env.pool) == before


@pytest.mark.asyncio
async def test_rollback_restores_the_rows_exactly_and_refuses_a_closed_december(env: Env):  # noqa: F811
    await seed(env.pool)
    before = await rows(env.pool)
    await env.pool.execute(ROLLBACK)  # nothing applied yet: a no-op
    assert await rows(env.pool) == before
    await forward(env.pool)
    await env.pool.execute(ROLLBACK)
    assert _without(await rows(env.pool), "updated_at") == _without(before, "updated_at")
    await forward(env.pool)
    await env.pool.execute(
        "INSERT INTO hr_bonus_runs(bonus_month, status) VALUES ('2026-12-01','approved')"
    )
    with pytest.raises(asyncpg.exceptions.RaiseError, match="closed December 2026"):
        await env.pool.execute(ROLLBACK)
    assert {r["status"] for r in await rows(env.pool)} == {"paid"}


@pytest.mark.asyncio
async def test_a_held_period_row_refuses_at_once_and_changes_nothing(env: Env):  # noqa: F811
    await seed(env.pool)
    before = await rows(env.pool)
    conn = await env.pool.acquire()
    tx = conn.transaction()
    await tx.start()
    try:
        await conn.fetchval("SELECT id FROM hr_payroll_periods WHERE id = 44 FOR UPDATE")
        with pytest.raises(asyncpg.exceptions.LockNotAvailableError):
            await asyncio.wait_for(forward(env.pool), 5)
    finally:
        await tx.rollback()
        await env.pool.release(conn)
    assert await rows(env.pool) == before


@pytest.mark.asyncio
async def test_writers_adding_to_either_bonus_month_do_not_block_it(env: Env):  # noqa: F811
    """Adders hold the bonus month SHARED: this migration is one of them, so it goes through."""
    await seed(env.pool)
    async with _hold(env.pool, "hr_bonus_month:2026-11", exclusive=False):
        async with _hold(env.pool, "hr_bonus_month:2026-12", exclusive=False):
            notices = await asyncio.wait_for(forward(env.pool), 5)
    assert any("3 rows moved" in n for n in notices), notices


@pytest.mark.asyncio
async def test_rollback_restores_only_rows_still_as_the_forward_left_them(env: Env):  # noqa: F811
    await seed(env.pool)
    await forward(env.pool)
    await env.pool.execute("UPDATE hr_bonus_ledger SET notes = 'an HR note' WHERE id = 898")
    await env.pool.execute(
        "UPDATE hr_bonus_ledger SET awarded_at = '2026-11-29 04:00+00' WHERE id = 899"
    )
    await env.pool.execute(ROLLBACK)
    got = {r["id"]: (r["status"], r["payroll_period_id"]) for r in await rows(env.pool)}
    assert got == {897: ("approved", None), 898: ("paid", 44), 899: ("paid", 44)}


@pytest.mark.asyncio
async def test_a_held_allocation_lock_refuses_the_rollback_at_once(env: Env):  # noqa: F811
    await seed(env.pool)
    await forward(env.pool)
    done = await rows(env.pool)
    async with _hold(env.pool, "hr_bonus_payout_allocation", exclusive=False):
        with pytest.raises(asyncpg.exceptions.LockNotAvailableError):
            await asyncio.wait_for(env.pool.execute(ROLLBACK), 5)
    assert await rows(env.pool) == done


def test_it_runs_after_399():
    assert extract_dependencies(PATH.read_text(encoding="utf-8")) == [399]
