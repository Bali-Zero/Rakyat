"""Migration 459: six practices a manual bonus already paid are settled, and their receipts never book a bonus.

The migration runs on the real schema and pools of test_hr_bonus_payroll_locks (068 triggers, migrations 354, 357,
383-399, 450, 453, 459's table); the desk on the delivery suite's schema. Synthetic data only: practice, bonus and
employee ids and amounts are the production measurement of 2026-12-05, names and emails are fakes.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

import asyncpg
import pytest

from backend.app.services.hr.delivery_bonus import delivery_desk, record_delivery_bonus
from backend.db.migration_base import extract_dependencies, split_migration_sql
from backend.tests.migrations.test_book_paid_manual_bonuses_456_pg import forward
from backend.tests.migrations.test_delivery_bonus_events_pg import db  # noqa: F401
from backend.tests.migrations.test_hr_bonus_payroll_locks import (  # noqa: F401
    Env,
    env,
)

pytestmark = pytest.mark.integration

PATH = (
    Path(__file__).resolve().parents[2] / "db/migrations_v2/459_hr_practice_bonus_settlements.sql"
)
TEXT = PATH.read_text(encoding="utf-8")
FORWARD, ROLLBACK = split_migration_sql(TEXT)
SETTLED = {1032: 899, 1915: 897, 1916: 897, 1917: 899, 1918: 897, 1919: 897}
TYPES = {
    "company_dissolving": [1032, 1917],
    "visa_c2_business": [1915],
    "visa_c1_tourism": [1916],
    "visa_bridging": [1918, 1919],
}
EMP2, EMP4 = "fake.b@example.com", "fake.four@example.invalid"


def reason(bonus_id: int) -> str:
    return (
        f"Paid outside the system by manual bonus {bonus_id} with the November 2026 bonuses; "
        "recorded by migration 459 (owner 2026-12-05)"
    )


async def seed(
    pool: asyncpg.Pool, change: Callable[[asyncpg.Connection], Awaitable[None]] | None = None
) -> None:
    async with pool.acquire() as c:
        assert await c.fetchval("SELECT id FROM hr_employees WHERE team_member_id='tm-b'") == 2
        await c.execute("ALTER TABLE practices ADD COLUMN IF NOT EXISTS assigned_to text")
        await c.execute(
            "INSERT INTO team_members (id, full_name, email, role) VALUES ('tm-4','Fake Four',$1,'staff')",
            EMP4,
        )
        await c.execute(
            "INSERT INTO hr_employees (id, team_member_id, hire_date, base_salary_idr)"
            " VALUES (4,'tm-4','2025-01-01',5000000)"
        )
        for code, ids in TYPES.items():
            type_id = await c.fetchval(
                "INSERT INTO practice_types (code, name) VALUES ($1, $1) RETURNING id", code
            )
            for pid in ids:
                await c.execute(
                    "INSERT INTO practices (id, status, assigned_to, practice_type_id) VALUES ($1,$2,$3,$4)",
                    pid,
                    "completed" if pid == 1032 else "sending_invoice",
                    EMP4 if code == "company_dissolving" else EMP2,
                    type_id,
                )
        for bonus_id, emp, amount in ((897, 2, 400000), (899, 4, 700000)):
            await c.execute(
                "INSERT INTO hr_bonus_ledger (id, employee_id, practice_type_code, amount_idr, status, awarded_at,"
                " source, reason) VALUES ($1,$2,'manual',$3,'paid','2026-10-15 04:00+00','manual','why')",
                bonus_id,
                emp,
                amount,
            )
        if change:
            await change(c)


async def settled(pool: asyncpg.Pool) -> dict[int, int]:
    return {
        r["practice_id"]: r["bonus_id"]
        for r in await pool.fetch("SELECT practice_id, bonus_id FROM hr_practice_bonus_settlements")
    }


@pytest.mark.asyncio
async def test_the_six_practices_are_settled_by_the_bonus_that_paid_them_once(env: Env):  # noqa: F811
    await seed(env.pool)
    notices = await forward(env.pool, FORWARD)
    assert "459: 6 practices settled" in notices
    assert await settled(env.pool) == SETTLED
    rows = await env.pool.fetch("SELECT * FROM hr_practice_bonus_settlements ORDER BY practice_id")
    assert [r["reason"] for r in rows] == [reason(SETTLED[r["practice_id"]]) for r in rows]
    # Idempotent: a second run changes nothing.
    assert "459: 0 practices settled" in await forward(env.pool, FORWARD)
    assert (
        await env.pool.fetch("SELECT * FROM hr_practice_bonus_settlements ORDER BY practice_id")
        == rows
    )
    # Nothing else moved: no receipt, no ledger row for any of the six.
    assert not await env.pool.fetchval(
        "SELECT count(*) FROM hr_delivery_bonus_events WHERE practice_id = ANY($1::int[])",
        list(SETTLED),
    )
    assert not await env.pool.fetchval(
        "SELECT count(*) FROM hr_bonus_ledger WHERE practice_id = ANY($1::int[])", list(SETTLED)
    )


async def _receipt(c: asyncpg.Connection) -> None:
    await c.execute(
        "INSERT INTO hr_delivery_bonus_events (practice_id, employee_id, service_code, event_kind, earned_at,"
        " awarded_at) VALUES (1916, 2, 'visa_c1_tourism', 'electronic_visa_issued', now(), now())"
    )


async def _ledger(c: asyncpg.Connection) -> None:
    await c.execute(
        "INSERT INTO hr_bonus_ledger (practice_id, employee_id, practice_type_code, amount_idr, status, awarded_at)"
        " VALUES (1032, 4, 'company_dissolving', 350000, 'pending', '2026-11-23 04:00+00')"
    )


async def _ambiguous(c: asyncpg.Connection) -> None:
    await c.execute(
        "INSERT INTO team_members (id, full_name, email, role) VALUES ('tm-4b','Fake Four Bis',$1,'staff')",
        EMP4,
    )
    await c.execute(
        "INSERT INTO hr_employees (id, team_member_id, hire_date, base_salary_idr)"
        " VALUES (5,'tm-4b','2025-01-01',5000000)"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("change", "skipped"),
    [
        (
            lambda c: c.execute("UPDATE hr_bonus_ledger SET status='approved' WHERE id=897"),
            [1915, 1916, 1918, 1919],
        ),
        (
            lambda c: c.execute("UPDATE hr_bonus_ledger SET amount_idr=350000 WHERE id=899"),
            [1032, 1917],
        ),
        (
            lambda c: c.execute("UPDATE hr_bonus_ledger SET employee_id=4 WHERE id=897"),
            [1915, 1916, 1918, 1919],
        ),
        (
            lambda c: c.execute("UPDATE hr_bonus_ledger SET source='editorial' WHERE id=899"),
            [1032, 1917],
        ),
        (
            lambda c: c.execute(
                "UPDATE practices SET practice_type_id=(SELECT id FROM practice_types WHERE code='visa_c1_tourism')"
                " WHERE id=1915"
            ),
            [1915],
        ),
        (lambda c: c.execute("UPDATE practices SET assigned_to=$1 WHERE id=1917", EMP2), [1917]),
        (lambda c: c.execute("UPDATE practices SET assigned_to=NULL WHERE id=1918"), [1918]),
        (_ambiguous, [1032, 1917]),
        (_receipt, [1916]),
        (_ledger, [1032]),
    ],
    ids=[
        "bonus-not-paid",
        "bonus-other-amount",
        "bonus-other-employee",
        "bonus-not-manual",
        "practice-other-service",
        "practice-other-assignee",
        "practice-unassigned",
        "assignee-ambiguous",
        "receipt-recorded",
        "practice-bonus-booked",
    ],
)
async def test_a_differing_fact_skips_only_its_practices_with_a_notice(env: Env, change, skipped):  # noqa: F811
    await seed(env.pool, change)
    notices = await forward(env.pool, FORWARD)
    assert await settled(env.pool) == {p: b for p, b in SETTLED.items() if p not in skipped}
    for pid in skipped:
        assert any(n.startswith(f"459 skip {pid}:") for n in notices), notices


@pytest.mark.asyncio
async def test_without_the_six_practices_only_the_table_is_created(env: Env):  # noqa: F811
    notices = await forward(env.pool, FORWARD)
    assert "459: practices 1032 and 1915-1919 do not exist here; table only" in notices
    assert await settled(env.pool) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "hold",
    [
        "SELECT 1 FROM practices WHERE id = 1915 FOR UPDATE",  # a receipt being recorded
        "SELECT 1 FROM hr_bonus_ledger WHERE id = 899 FOR UPDATE",  # the paid bonus being changed
    ],
)
async def test_it_never_waits_on_a_locked_practice_or_bonus(env: Env, hold):  # noqa: F811
    await seed(env.pool)
    async with env.pool.acquire() as holder:
        async with holder.transaction():
            await holder.execute(hold)
            # NOWAIT raises at once; a migration that waited would hang here, so a timeout fails it.
            with pytest.raises(asyncpg.LockNotAvailableError):
                await asyncio.wait_for(forward(env.pool, FORWARD), 10)
    assert await settled(env.pool) == {}


@pytest.mark.asyncio
async def test_rollback_drops_only_its_own_rows_and_refuses_a_foreign_one(env: Env):  # noqa: F811
    await seed(env.pool)
    await forward(env.pool, FORWARD)
    async with env.pool.acquire() as c:
        await c.execute(
            "INSERT INTO practices (id, status) VALUES (77, 'completed');"
            "INSERT INTO hr_practice_bonus_settlements (practice_id, bonus_id, reason) VALUES (77, 897, 'other')"
        )
        with pytest.raises(asyncpg.RaiseError, match="did not write"):
            await c.execute(ROLLBACK)
        assert await c.fetchval("SELECT to_regclass('hr_practice_bonus_settlements') IS NOT NULL")
        await c.execute("DELETE FROM hr_practice_bonus_settlements WHERE practice_id = 77")
        await c.execute(ROLLBACK)
        assert await c.fetchval("SELECT to_regclass('hr_practice_bonus_settlements') IS NULL")
        assert not await c.fetchval(
            "SELECT count(*) FROM pg_trigger WHERE tgname = 'trg_hr_bonus_settled_practice'"
            " AND tgrelid = 'hr_bonus_ledger'::regclass"
        )
        assert await c.fetchval("SELECT to_regproc('hr_refuse_settled_practice_bonus') IS NULL")
        # Practice bonuses book again: no trigger is left reading the dropped table.
        await c.execute(
            "INSERT INTO hr_bonus_ledger (practice_id, employee_id, practice_type_code, amount_idr, status, awarded_at)"
            " VALUES ($1, 4, 'company_dissolving', 350000, 'pending', '2026-11-23 04:00+00')",
            77,
        )
        await c.execute(ROLLBACK)  # a second rollback is a no-op


@pytest.mark.asyncio
async def test_the_ledger_refuses_a_practice_bonus_for_a_settled_practice(env: Env):  # noqa: F811
    """Old code serving during the deploy (or after a rollback) would book the full rate: the ledger refuses it."""
    await seed(env.pool)
    await forward(env.pool, FORWARD)
    async with env.pool.acquire() as c:
        with pytest.raises(asyncpg.RaiseError, match="already paid the bonus of practice 1032"):
            await c.execute(
                "INSERT INTO hr_bonus_ledger (practice_id, employee_id, practice_type_code, amount_idr, status, awarded_at)"
                " VALUES ($1, 4, 'company_dissolving', 350000, 'pending', '2026-11-23 04:00+00')",
                1032,
            )
        # An unsettled practice still books, and cannot be moved onto a settled one.
        await c.execute("INSERT INTO practices (id, status) VALUES (77, 'completed')")
        await c.execute(
            "INSERT INTO hr_bonus_ledger (practice_id, employee_id, practice_type_code, amount_idr, status, awarded_at)"
            " VALUES ($1, 4, 'company_dissolving', 350000, 'pending', '2026-11-23 04:00+00')",
            77,
        )
        with pytest.raises(asyncpg.RaiseError, match="already paid the bonus of practice 1032"):
            await c.execute("UPDATE hr_bonus_ledger SET practice_id = 1032 WHERE practice_id = 77")
    assert (
        await env.pool.fetchval(
            "SELECT count(*) FROM hr_bonus_ledger WHERE practice_id = ANY($1::int[])",
            [*SETTLED, 77],
        )
        == 1
    )


def test_it_depends_on_the_receipts_and_on_the_paid_manual_bonuses():
    assert extract_dependencies(TEXT) == [384, 456]


@pytest.mark.asyncio
async def test_the_desk_names_a_settled_receipt_and_counts_no_money(db):  # noqa: F811
    assert not (await delivery_desk(db, "tm-1"))["next_case"]["settled"]
    await settle_practice_2(db)
    before = (await delivery_desk(db, "tm-1"))["totals"]
    # The next case to deliver promises no bonus for work a manual bonus already paid.
    case = (await delivery_desk(db, "tm-1"))["next_case"]
    assert case["practice_id"] == 2 and case["settled"]
    receipt = await record_delivery_bonus(
        db, 2, "visa_demo", "consultant@example.invalid", "service_delivered"
    )
    assert receipt["status"] == "settled" and receipt["amount_idr"] == 0
    # Keep the receipt inside the desk's current month whatever today's day-28 roll does.
    await db.execute(
        "UPDATE hr_delivery_bonus_events SET awarded_at=now(), earned_at=now() WHERE practice_id=2"
    )
    desk = await delivery_desk(db, "tm-1")
    assert {r["practice_id"]: r["status"] for r in desk["recent"]}[2] == "settled"
    assert desk["totals"]["awaiting_rate"] == 0 and desk["totals"]["payroll_locked"] == 0
    assert desk["totals"]["pending"] == before["pending"]  # the fixture's own rows only
    assert not await db.fetchval("SELECT count(*) FROM hr_bonus_ledger WHERE practice_id = 2")


async def settle_practice_2(db) -> None:
    paid_by = await db.fetchval(
        "INSERT INTO hr_bonus_ledger (employee_id, practice_type_code, amount_idr, status, awarded_at, source,"
        " reason) VALUES (1, 'manual', 125000, 'approved', '2026-10-15 04:00+00', 'manual', 'why') RETURNING id"
    )
    await db.execute(
        "INSERT INTO hr_practice_bonus_settlements (practice_id, bonus_id, reason) VALUES (2, $1, 'paid')",
        paid_by,
    )


@pytest.mark.asyncio
async def test_a_settled_practice_with_an_ineligible_assignee_records_the_ineligible_receipt(db):  # noqa: F811
    # The receipt's own CHECK wants an ineligible receipt without an amount: ineligibility is judged before 0.
    await settle_practice_2(db)
    await db.execute("UPDATE practices SET status='completed' WHERE id=2")
    await db.execute(
        "INSERT INTO team_members(id,email,role,active) VALUES('excluded','excluded@example.invalid','consultant',TRUE)"
    )
    await db.execute(
        """INSERT INTO hr_employees(team_member_id, profile) VALUES('excluded', '{"on_payroll":false}')"""
    )
    receipt = await record_delivery_bonus(
        db, 2, "visa_demo", "excluded@example.invalid", "service_delivered"
    )
    assert receipt["status"] == "settled"
    claim = await db.fetchrow("SELECT * FROM hr_delivery_bonus_events WHERE practice_id=2")
    assert (
        claim["payroll_ineligible"] and claim["amount_idr"] is None and claim["ledger_id"] is None
    )
    assert not await db.fetchval("SELECT count(*) FROM hr_bonus_ledger WHERE practice_id = 2")
