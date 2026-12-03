"""Migration 452: delivery-bonus rates for company_dissolving and visa_c8_journalism (real Postgres).

`db_tx` is a rolled-back transaction on a database where `apply-all` has run, so the first test reads what the
migration left; the others re-run the forward SQL and the rollback inside the same transaction. Synthetic data only.
"""

from __future__ import annotations

from pathlib import Path

import asyncpg
import pytest

from backend.db.migration_base import extract_dependencies, split_migration_sql

pytestmark = pytest.mark.integration

FILE_452 = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "452_bonus_rates_dissolving_c8.sql"
)
FORWARD, ROLLBACK = split_migration_sql(FILE_452.read_text(encoding="utf-8"))
RATES = {"company_dissolving": 350_000, "visa_c8_journalism": 100_000}


async def _rows(conn: asyncpg.Connection) -> dict[str, asyncpg.Record]:
    rows = await conn.fetch(
        "SELECT * FROM hr_bonus_rates WHERE practice_type_code = ANY($1::text[])", list(RATES)
    )
    return {r["practice_type_code"]: r for r in rows}


def test_the_file_declares_a_dependency_and_a_rollback() -> None:
    assert extract_dependencies(FILE_452.read_text(encoding="utf-8")) == [390]
    assert FORWARD.strip() and ROLLBACK.strip()


@pytest.mark.asyncio
async def test_the_two_rates_are_as_ruled(db_tx) -> None:
    rows = await _rows(db_tx)
    assert set(rows) == set(RATES)
    for code, amount in RATES.items():
        row = rows[code]
        assert int(row["amount_idr"]) == amount and row["forfeit_below_idr"] is None
        assert (str(row["effective_from"]), row["effective_to"], row["is_active"]) == (
            "2026-11-01",
            None,
            True,
        )
        assert "owner decision 2026-12-03" in row["notes"]


@pytest.mark.asyncio
async def test_a_second_run_restores_a_hand_edited_row_and_adds_none(db_tx) -> None:
    await db_tx.execute(FORWARD)
    await db_tx.execute(
        "UPDATE hr_bonus_rates SET amount_idr = 1, forfeit_below_idr = 5, is_active = FALSE,"
        " effective_to = '2026-11-30' WHERE practice_type_code = 'company_dissolving'"
    )
    await db_tx.execute(FORWARD)
    rows = await _rows(db_tx)
    assert {c: int(r["amount_idr"]) for c, r in rows.items()} == RATES
    assert all(r["is_active"] and r["effective_to"] is None and r["forfeit_below_idr"] is None for r in rows.values())  # fmt: skip
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM hr_bonus_rates WHERE practice_type_code = ANY($1::text[])",
            list(RATES),
        )
        == 2
    )


@pytest.mark.asyncio
async def test_the_postcondition_refuses_rows_that_do_not_read_as_ruled(db_tx) -> None:
    forward = FORWARD.replace("350000, '2026-11-01'", "350001, '2026-11-01'")
    assert forward != FORWARD
    with pytest.raises(asyncpg.RaiseError, match="migration 452"):
        async with db_tx.transaction():
            await db_tx.execute(forward)


@pytest.mark.asyncio
async def test_the_rollback_removes_the_rates_and_a_second_forward_brings_them_back(db_tx) -> None:
    assert set(await _rows(db_tx)) == set(RATES)
    await db_tx.execute(ROLLBACK)
    assert await _rows(db_tx) == {}
    await db_tx.execute(FORWARD)
    assert {c: int(r["amount_idr"]) for c, r in (await _rows(db_tx)).items()} == RATES


async def _free_of_foreign_keys(conn: asyncpg.Connection) -> None:
    """Inside the rolled-back transaction: drop the foreign keys of the two receipt tables to practices and
    employees, so a synthetic receipt needs no practice or employee row."""
    for r in await conn.fetch(
        "SELECT conrelid::regclass::text AS tbl, conname FROM pg_constraint WHERE contype = 'f'"
        " AND conrelid IN ('hr_delivery_bonus_events'::regclass, 'hr_bonus_ledger'::regclass)"
        " AND confrelid <> 'hr_bonus_rates'::regclass"
    ):
        await conn.execute(f'ALTER TABLE {r["tbl"]} DROP CONSTRAINT "{r["conname"]}"')


@pytest.mark.asyncio
async def test_the_rollback_keeps_a_rate_while_a_receipt_exists_for_its_code(db_tx) -> None:
    await _free_of_foreign_keys(db_tx)
    await db_tx.execute(
        "INSERT INTO hr_delivery_bonus_events(practice_id, service_code, event_kind, earned_at, awarded_at)"
        " VALUES (990001, 'company_dissolving', 'service_delivered', now(), now())"
    )
    await db_tx.execute(ROLLBACK)
    assert set(await _rows(db_tx)) == {"company_dissolving"}


@pytest.mark.asyncio
async def test_the_rollback_keeps_a_rate_while_a_ledger_row_exists_for_its_code(db_tx) -> None:
    await _free_of_foreign_keys(db_tx)
    await db_tx.execute(
        "INSERT INTO hr_bonus_ledger(practice_id, employee_id, practice_type_code, amount_idr, source, reason)"
        " VALUES (NULL, 990002, 'visa_c8_journalism', 100000, 'manual', 'synthetic row for the 452 rollback test')"
    )
    await db_tx.execute(ROLLBACK)
    assert set(await _rows(db_tx)) == {"visa_c8_journalism"}


@pytest.mark.asyncio
async def test_the_rollback_locks_both_receipt_tables_against_writers(db_tx) -> None:
    """A writer committing between the check and the delete would lose its rate reference (ON DELETE SET NULL):
    the rollback holds SHARE ROW EXCLUSIVE on both tables until its transaction ends."""
    await db_tx.execute(ROLLBACK)
    locked = {
        r["relname"]
        for r in await db_tx.fetch(
            "SELECT c.relname FROM pg_locks l JOIN pg_class c ON c.oid = l.relation"
            " WHERE l.pid = pg_backend_pid() AND l.mode = 'ShareRowExclusiveLock'"
        )
    }
    assert {"hr_delivery_bonus_events", "hr_bonus_ledger"} <= locked
