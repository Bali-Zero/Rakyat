"""Migration 456 rejects the one November bonus that had already been paid (real Postgres).

Same schema as test_hr_bonus_payroll_locks (068's DDL and triggers, 354, 357, 383-399, 450, 453). Synthetic
team members; the row id, practice id, employee id and amount are the production measurement of 2026-12-05
(read-only), because the migration asserts exactly those facts before it changes anything.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timezone
from pathlib import Path

import asyncpg
import pytest

from backend.db import migration_base as mb
from backend.db.migration_base import (
    BaseMigration,
    extract_dependencies,
    split_migration_sql,
)
from backend.db.migration_manager import MigrationManager
from backend.tests.migrations.test_close_pre_november_bonuses_400_pg import _hold, _row_held
from backend.tests.migrations.test_hr_bonus_payroll_locks import (  # noqa: F401
    SCHEMA,
    Env,
    _dsn,
    env,
)
from backend.tests.migrations.test_migration_399_bonus_run_payment_pg import (
    BOUND,
    _no_stray_advisory_locks,
    _refused_by_a_lock_that_does_not_wait,
    _schema_dsn,
    _seed_393_ledger,
)

pytestmark = pytest.mark.integration

MIG_DIR = Path(__file__).resolve().parents[2] / "db" / "migrations_v2"
FILE_456 = MIG_DIR / "456_reject_bonus_already_paid.sql"
MARKER = "Rejected by migration 456: this bonus had already been paid (owner 2026-12-04)"
ROW, SIBLING, PRACTICE, EMPLOYEE, AMOUNT = 669, 670, 1375, 7, 200_000
AWARDED = datetime(2026, 11, 17, 2, 1, tzinfo=timezone.utc)  # Nov 17, 10:01 in Bali
APPROVED = datetime(2026, 12, 2, 2, 2, tzinfo=timezone.utc)
# the month boundary in Bali time: 23:30 on Oct 31 is October, 00:30 on Nov 1 is November (UTC would invert)
LAST_OCT = datetime(2026, 10, 31, 15, 30, tzinfo=timezone.utc)
FIRST_NOV = datetime(2026, 10, 31, 16, 30, tzinfo=timezone.utc)
LAST_NOV = datetime(2026, 11, 30, 15, 30, tzinfo=timezone.utc)  # Nov 30, 23:30 in Bali
FIRST_DEC = datetime(2026, 11, 30, 16, 30, tzinfo=timezone.utc)  # Dec 1, 00:30 in Bali
NOVEMBER = date(2026, 11, 1)
RUN_DAY = date(2026, 12, 6)
ALLOCATION_BUSY = "456: bonus payout allocation is busy"
MONTH_BUSY = "456: the 2026-11 bonus month is busy"


def _parts() -> tuple[str, str]:
    forward, rollback = split_migration_sql(FILE_456.read_text(encoding="utf-8"))
    assert rollback
    return forward, rollback


async def _seed(env: Env, row_id: int = ROW, **over) -> None:
    """Employee 7 and practice 1375 (completed), the measured row, and an approved sibling row 670."""
    await env.pool.execute(
        "INSERT INTO team_members (id, full_name, email, role)"
        " VALUES ('tm-7','Fake Seven','fake.seven@example.com','staff');"
        "INSERT INTO hr_employees (id, team_member_id, hire_date, base_salary_idr)"
        " VALUES (7,'tm-7','2025-01-01',5000000);"
        "INSERT INTO practices (id, status) VALUES (1375,'completed'), (1385,'completed'), (1395,'completed')"
    )
    row = {
        "practice_id": PRACTICE,
        "employee_id": EMPLOYEE,
        "amount_idr": AMOUNT,
        "status": "approved",
        "awarded_at": AWARDED,
        "notes": None,
        "deferred_from": None,
        "payroll_period_id": None,
        "bonus_run_id": None,
        **over,
    }
    insert = (
        "INSERT INTO hr_bonus_ledger (id, practice_id, employee_id, practice_type_code, amount_idr, status,"
        " awarded_at, source, approved_by, approved_at, notes, deferred_from, payroll_period_id, bonus_run_id)"
        " VALUES ($1,$2,$3,'kitas_remote_worker_extend',$4,$5,$6,'practice','tm-admin',$7,$8,$9,$10,$11)"
    )
    await env.pool.execute(
        insert,
        row_id,
        row["practice_id"],
        row["employee_id"],
        row["amount_idr"],
        row["status"],
        row["awarded_at"],
        APPROVED,
        row["notes"],
        row["deferred_from"],
        row["payroll_period_id"],
        row["bonus_run_id"],
    )
    await env.pool.execute(
        insert,
        SIBLING,
        1385,
        EMPLOYEE,
        AMOUNT,
        "approved",
        AWARDED,
        APPROVED,
        None,
        None,
        None,
        None,
    )


async def _snap(env: Env, *, drop: tuple[str, ...] = ()) -> list[dict]:
    """Every ledger row as jsonb, minus the columns named in `drop`: byte-equality of everything else."""
    rows = await env.pool.fetch("SELECT to_jsonb(b) AS r FROM hr_bonus_ledger b ORDER BY id")
    return [{k: v for k, v in json.loads(r["r"]).items() if k not in drop} for r in rows]


async def _row(env: Env, row_id: int = ROW) -> asyncpg.Record:
    return await env.pool.fetchrow("SELECT * FROM hr_bonus_ledger WHERE id=$1", row_id)


async def _run(env: Env, sql: str) -> list[str]:
    """Run one part of 456 on one connection and return its NOTICE messages."""
    notices: list[str] = []

    def listen(_c: object, msg: object) -> None:
        notices.append(msg.message)

    async with env.pool.acquire() as conn:
        conn.add_log_listener(listen)
        try:
            await asyncio.wait_for(conn.execute(sql), BOUND)
        finally:
            conn.remove_log_listener(listen)  # the same callable, or a pooled connection keeps it
    return notices


async def _refused(sql: str, needle: str) -> None:
    """The refusal is a try-lock or NOWAIT (55P03 at once), never a wait: lock_timeout is far above BOUND."""
    conn = await asyncpg.connect(
        _dsn(), server_settings={"search_path": SCHEMA, "lock_timeout": "60s"}
    )
    try:
        with pytest.raises(asyncpg.exceptions.LockNotAvailableError) as busy:
            await asyncio.wait_for(conn.execute(sql), BOUND)
        assert busy.value.sqlstate == "55P03"
        assert needle in str(busy.value), str(busy.value)
    finally:
        conn.terminate()  # immediate: a close() after a wait would sit out the lock_timeout


async def _run_inputs(env: Env) -> list[int]:
    return [
        r["bonus_id"]
        for r in await env.pool.fetch(
            "SELECT bonus_id FROM hr_bonus_run_inputs($1::date, $2::date) ORDER BY bonus_id",
            NOVEMBER,
            RUN_DAY,
        )
    ]


async def _period(env: Env) -> int:
    return await env.pool.fetchval(
        "INSERT INTO hr_payroll_periods (payroll_month, payroll_year, period_start, period_end, status)"
        " VALUES (11, 2026, '2026-11-01', '2026-11-30', 'calculated') RETURNING id"
    )


async def _close_november(env: Env) -> None:
    await env.pool.execute(
        "INSERT INTO hr_bonus_runs(bonus_month, status) VALUES ($1, 'approved')", NOVEMBER
    )


# ─── 1: exactly the measured row ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_1_the_measured_row_is_rejected_and_leaves_the_november_run(env: Env) -> None:
    await _seed(env)
    assert await _run_inputs(env) == [ROW, SIBLING]
    before = await _snap(env, drop=("status", "notes", "updated_at"))
    sibling = (await _snap(env))[1]
    notices = await _run(env, _parts()[0])
    assert any("1 row rejected (669, 200000 IDR)" in n for n in notices), notices
    row = await _row(env)
    assert (row["status"], row["notes"]) == ("rejected", MARKER)
    # nothing but status, notes and updated_at moved; approved_by and approved_at keep the undone approval
    assert await _snap(env, drop=("status", "notes", "updated_at")) == before
    assert (await _snap(env))[1] == sibling
    assert await _run_inputs(env) == [SIBLING]  # the November run can no longer pay it


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "awarded, rejects",
    [(FIRST_NOV, True), (LAST_OCT, False), (LAST_NOV, True), (FIRST_DEC, False)],
)
async def test_1b_november_is_counted_in_bali_time(
    env: Env, awarded: datetime, rejects: bool
) -> None:
    await _seed(env, awarded_at=awarded)
    notices = await _run(env, _parts()[0])
    assert (await _row(env))["status"] == ("rejected" if rejects else "approved"), notices


# ─── 2: a differing fact gives a NOTICE and changes nothing ────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    [
        "wrong_amount",
        "wrong_practice",
        "wrong_employee",
        "pending",
        "has_notes",
        "deferred",
        "on_a_salary_period",
        "on_the_run",
        "missing_row",
    ],
)
async def test_2_each_failed_guard_is_a_notice_and_changes_nothing(env: Env, case: str) -> None:
    over: dict = {}
    row_id = ROW
    if case == "wrong_amount":
        over["amount_idr"] = AMOUNT + 1
    elif case == "wrong_practice":
        over["practice_id"] = 1395
    elif case == "wrong_employee":
        over["employee_id"] = env.emp_id
    elif case == "pending":
        over["status"] = "pending"
    elif case == "has_notes":
        over["notes"] = "hand note"
    elif case == "deferred":
        over["deferred_from"] = date(2026, 10, 1)
    elif case == "on_a_salary_period":
        over["payroll_period_id"] = await _period(env)
    elif case == "on_the_run":
        await _close_november(env)
        over["bonus_run_id"] = NOVEMBER
    elif case == "missing_row":
        row_id = 671
    await _seed(env, row_id, **over)
    before = await _snap(env)
    notices = await _run(env, _parts()[0])
    assert any("is not the measured row" in n and "nothing rejected" in n for n in notices), notices
    assert await _snap(env) == before


@pytest.mark.asyncio
async def test_2b_a_closed_november_run_is_a_notice_and_changes_nothing(env: Env) -> None:
    await _seed(env)
    await _close_november(env)
    before = await _snap(env)
    notices = await _run(env, _parts()[0])
    assert any("bonus run is already closed; nothing rejected" in n for n in notices), notices
    assert await _snap(env) == before


# ─── 3: idempotent, and the practice triggers never fire ───────────────────────────────────────


@pytest.mark.asyncio
async def test_3_a_second_forward_is_a_notice_and_changes_nothing(env: Env) -> None:
    await _seed(env)
    await _run(env, _parts()[0])
    after_first = await _snap(env)
    notices = await _run(env, _parts()[0])
    assert any("row 669 is already rejected; nothing changed" in n for n in notices), notices
    assert await _snap(env) == after_first


@pytest.mark.asyncio
async def test_3b_the_row_is_rejected_even_when_its_practice_is_no_longer_completed(
    env: Env,
) -> None:
    """practice_id and employee_id are not in the SET, so the completed-practice trigger does not fire."""
    await _seed(env)
    await env.pool.execute("UPDATE practices SET status='in_progress' WHERE id=$1", PRACTICE)
    with pytest.raises(
        asyncpg.exceptions.RaiseError
    ):  # the trigger is armed for a practice_id write
        await env.pool.execute(
            "UPDATE hr_bonus_ledger SET practice_id=practice_id WHERE id=$1", ROW
        )
    await _run(env, _parts()[0])
    assert (await _row(env))["status"] == "rejected"


# ─── 4: the rollback ───────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_4a_the_rollback_restores_the_row_exactly(env: Env) -> None:
    await _seed(env)
    original = await _snap(env, drop=("updated_at",))
    forward, rollback = _parts()
    await _run(env, forward)
    await _run(env, rollback)
    assert await _snap(env, drop=("updated_at",)) == original
    assert await _run_inputs(env) == [ROW, SIBLING]


@pytest.mark.asyncio
async def test_4b_the_rollback_leaves_the_row_rejected_once_november_is_closed(env: Env) -> None:
    await _seed(env)
    forward, rollback = _parts()
    await _run(env, forward)
    await _close_november(env)
    notices = await _run(env, rollback)
    assert any("row 669 stays rejected" in n for n in notices), notices
    assert (await _row(env))["status"] == "rejected"


@pytest.mark.asyncio
async def test_4c_the_rollback_touches_no_row_rejected_by_hand(env: Env) -> None:
    await _seed(env, status="rejected", notes="rejected in the app")
    before = await _snap(env)
    notices = await _run(env, _parts()[1])
    assert any("0 row restored to approved" in n for n in notices), notices
    assert await _snap(env) == before


@pytest.mark.asyncio
async def test_4d_forward_rollback_forward_rejects_the_row_again(env: Env) -> None:
    await _seed(env)
    forward, rollback = _parts()
    await _run(env, forward)
    notices = await _run(env, rollback)
    assert any("1 row restored to approved" in n for n in notices), notices
    await _run(env, forward)
    row = await _row(env)
    assert (row["status"], row["notes"]) == ("rejected", MARKER)
    assert await _run_inputs(env) == [SIBLING]


# ─── 5: it never waits ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_5a_the_allocation_lock_held_exclusive_gives_55p03_and_shared_does_not(
    env: Env,
) -> None:
    await _seed(env)
    async with _hold(env.pool, "hr_bonus_payout_allocation", exclusive=True):  # a run approval
        await _refused(_parts()[0], ALLOCATION_BUSY)
    assert (await _row(env))["status"] == "approved"
    async with _hold(
        env.pool, "hr_bonus_payout_allocation", exclusive=False
    ):  # an approve or a reject
        await _run(env, _parts()[0])
    assert (await _row(env))["status"] == "rejected"
    await _no_stray_advisory_locks(env)


@pytest.mark.asyncio
async def test_5b_the_row_locked_elsewhere_gives_55p03_and_changes_nothing(env: Env) -> None:
    await _seed(env)
    async with _row_held(env.pool, ROW):
        await _refused(_parts()[0], '"hr_bonus_ledger"')
    assert (await _row(env))["status"] == "approved"
    await _no_stray_advisory_locks(env)


@pytest.mark.asyncio
async def test_5c_the_november_bonus_month_held_exclusive_gives_55p03_and_shared_does_not(
    env: Env,
) -> None:
    await _seed(env)
    async with _hold(env.pool, "hr_bonus_month:2026-11", exclusive=True):  # the run approval
        await _refused(_parts()[0], MONTH_BUSY)
    assert (await _row(env))["status"] == "approved"
    async with _hold(
        env.pool, "hr_bonus_month:2026-11", exclusive=False
    ):  # a writer adding a bonus
        await _run(env, _parts()[0])
    assert (await _row(env))["status"] == "rejected"
    await _no_stray_advisory_locks(env)


@pytest.mark.asyncio
async def test_5d_the_rollback_never_waits_either(env: Env) -> None:
    await _seed(env)
    forward, rollback = _parts()
    await _run(env, forward)
    async with _hold(env.pool, "hr_bonus_payout_allocation", exclusive=True):
        await _refused(rollback, ALLOCATION_BUSY)
    async with _hold(env.pool, "hr_bonus_month:2026-11", exclusive=True):
        await _refused(rollback, MONTH_BUSY)
    async with _row_held(env.pool, ROW):
        await _refused(rollback, '"hr_bonus_ledger"')
    assert (await _row(env))["status"] == "rejected"
    await _no_stray_advisory_locks(env)


# ─── 6: an empty schema, the file's shape, the real runner ─────────────────────────────────────


@pytest.mark.asyncio
async def test_6_a_schema_with_no_ledger_is_a_notice_not_an_error() -> None:
    conn = await asyncpg.connect(_dsn())
    notices: list[str] = []
    try:
        await conn.execute("DROP SCHEMA IF EXISTS m456_empty CASCADE; CREATE SCHEMA m456_empty")
        await conn.execute("SET search_path TO m456_empty")
        conn.add_log_listener(lambda _c, msg: notices.append(msg.message))
        forward, rollback = _parts()
        await conn.execute(forward)
        await conn.execute(rollback)  # nothing to restore, nothing to fail
        assert any("no bonus ledger or bonus run table here" in n for n in notices), notices
    finally:
        await conn.execute("RESET search_path; DROP SCHEMA IF EXISTS m456_empty CASCADE")
        await conn.close()


def test_6b_the_marker_stands_alone_and_the_forward_holds_none_of_the_rollback() -> None:
    text = FILE_456.read_text(encoding="utf-8")
    forward, rollback = split_migration_sql(text)
    assert rollback, "the rollback marker must be alone on its line"
    assert extract_dependencies(text) == [399], "the depends header must be alone on its line"
    assert [ln for ln in text.splitlines() if ln.strip() == "-- === ROLLBACK ==="] == [
        "-- === ROLLBACK ==="
    ]
    assert "SET status = 'rejected'" in forward and "SET status = 'rejected'" not in rollback
    assert "SET status = 'approved'" in rollback and "SET status = 'approved'" not in forward
    assert forward.count(MARKER) == 1 and rollback.count(MARKER) == 1
    assert "EXCEPTION WHEN" not in text.upper(), "a handler could swallow the 55P03"


def _migration() -> BaseMigration:
    return BaseMigration(
        456,
        FILE_456.name,
        "reject-paid-bonus",
        dependencies=[399],
        rollback_sql=_parts()[1],
        _sql_dir=MIG_DIR,
    )


async def _seed_ledgers(env: Env) -> None:
    """The runner's ledgers in the fixture schema with a 393 and a 399 row (dependency check)."""
    await _seed_393_ledger(env)
    await env.pool.execute(
        "INSERT INTO schema_migrations(migration_name, migration_number, checksum) "
        "VALUES ('399_bonus_run_payment', 399, 'x')"
    )


@pytest.mark.asyncio
async def test_6c_the_real_runner_applies_456_finds_its_rollback_and_rolls_it_back(
    env: Env,
) -> None:
    await _seed(env)
    original = await _snap(env, drop=("updated_at",))
    await _seed_ledgers(env)
    assert await _migration().apply(database_url=_schema_dsn(), dedicated=False) is True
    assert ((await _row(env))["status"], (await _row(env))["notes"]) == ("rejected", MARKER)
    stored = await env.pool.fetchval(
        "SELECT rollback_sql FROM _schema_versions WHERE migration_name='456_reject_bonus_already_paid'"
    )
    assert stored == _parts()[1]
    manager = MigrationManager(_schema_dsn(), dedicated=False)
    try:
        assert (
            await asyncio.wait_for(
                manager.rollback_migration("456_reject_bonus_already_paid"), BOUND * 2
            )
            is True
        )
    finally:
        await manager.close()
    assert await _snap(env, drop=("updated_at",)) == original
    for table in ("_schema_versions", "schema_migrations"):
        assert not await env.pool.fetchval(
            f"SELECT count(*) FROM {table} WHERE migration_number=456"
        )


@pytest.mark.asyncio
async def test_6d_a_busy_run_approval_gives_a_55p03_migration_error_and_nothing_rejected(
    env: Env, monkeypatch
) -> None:
    monkeypatch.setattr(mb, "LOCK_RETRY_MAX_ATTEMPTS", 1)
    monkeypatch.setattr(
        mb, "LOCK_RETRY_LOCK_TIMEOUT", "60s"
    )  # far above BOUND: only a try-lock refuses
    await _seed(env)
    await _seed_ledgers(env)
    async with _hold(env.pool, "hr_bonus_payout_allocation", exclusive=True):
        await _refused_by_a_lock_that_does_not_wait(
            _migration().apply(database_url=_schema_dsn(), dedicated=False), raised=ALLOCATION_BUSY
        )
    assert (await _row(env))["status"] == "approved"
    assert not await env.pool.fetchval(
        "SELECT count(*) FROM _schema_versions WHERE migration_number=456"
    )
    assert (
        await asyncio.wait_for(
            _migration().apply(database_url=_schema_dsn(), dedicated=False), BOUND * 2
        )
        is True
    )
    assert (await _row(env))["status"] == "rejected"
    await _no_stray_advisory_locks(env)
