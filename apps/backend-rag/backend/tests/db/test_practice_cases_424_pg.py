"""Migration 424 (the case of a practice, D3a) executed, not parsed, in a scratch schema first on the
search path inside the rolled-back transaction: forward, constraints, cascades, rollback.

Nothing here reads or writes the public tables. The forward half is not idempotent on purpose: the
three tables are new, so a second run is refused by the database (the last case below says so).
Invented names only.
"""

from __future__ import annotations

from pathlib import Path

import asyncpg
import pytest

MIGRATION = (
    Path(__file__).resolve().parents[2] / "db" / "migrations_v2" / "424_practice_cases.sql"
).read_text(encoding="utf-8")
FORWARD, ROLLBACK = MIGRATION.split("-- === ROLLBACK ===")
SCHEMA = "zz_cases_424"
TABLES = ("practice_cases", "practice_case_members", "practice_case_declines")
WHO = "staff@example.test"


async def _forward(conn: asyncpg.Connection) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute("CREATE TABLE practices (id serial PRIMARY KEY)")
    await conn.execute(FORWARD)


async def _practice(conn: asyncpg.Connection) -> int:
    return await conn.fetchval("INSERT INTO practices DEFAULT VALUES RETURNING id")


async def _case(conn: asyncpg.Connection, title: str = "Example case") -> int:
    return await conn.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ($1, $2) RETURNING id", title, WHO
    )


async def _member(conn: asyncpg.Connection, case: int, practice: int) -> None:
    await conn.execute(
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        case,
        practice,
        WHO,
    )


async def _refused(conn: asyncpg.Connection, error: type, sql: str, *args) -> None:
    await conn.execute("SAVEPOINT s")
    with pytest.raises(error):
        await conn.execute(sql, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT s")


async def _tables(conn: asyncpg.Connection) -> list[str]:
    rows = await conn.fetch(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = $1 "
        "AND table_name = ANY($2::text[]) ORDER BY table_name",
        SCHEMA,
        list(TABLES),
    )
    return [r["table_name"] for r in rows]


@pytest.mark.asyncio
async def test_the_forward_half_lands_three_empty_tables_and_touches_nothing_else(db_tx) -> None:
    await _forward(db_tx)
    assert await _tables(db_tx) == sorted(TABLES)
    for table in TABLES:
        assert await db_tx.fetchval(f"SELECT count(*) FROM {SCHEMA}.{table}") == 0
    columns = await db_tx.fetch(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = $1 AND table_name = 'practices'",
        SCHEMA,
    )
    assert [c["column_name"] for c in columns] == ["id"]


@pytest.mark.asyncio
async def test_a_practice_is_in_one_case_at_most(db_tx) -> None:
    await _forward(db_tx)
    first, second, practice = await _case(db_tx), await _case(db_tx), await _practice(db_tx)
    await _member(db_tx, first, practice)
    await _refused(
        db_tx,
        asyncpg.UniqueViolationError,
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        second,
        practice,
        WHO,
    )
    await _refused(
        db_tx,
        asyncpg.UniqueViolationError,
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        first,
        practice,
        WHO,
    )
    assert await db_tx.fetchval("SELECT count(*) FROM practice_case_members") == 1


@pytest.mark.asyncio
async def test_the_title_is_between_one_and_120_characters_after_trimming(db_tx) -> None:
    await _forward(db_tx)
    for good in ("a", "x" * 120, "  padded  "):
        await _case(db_tx, good)
    for bad in ("", "   ", "x" * 121):
        await _refused(
            db_tx,
            asyncpg.CheckViolationError,
            "INSERT INTO practice_cases (title, created_by) VALUES ($1, $2)",
            bad,
            WHO,
        )
    assert await db_tx.fetchval("SELECT count(*) FROM practice_cases") == 3


@pytest.mark.asyncio
async def test_the_member_and_the_decline_need_a_real_practice_and_a_real_case(db_tx) -> None:
    await _forward(db_tx)
    case, practice = await _case(db_tx), await _practice(db_tx)
    await _refused(
        db_tx,
        asyncpg.ForeignKeyViolationError,
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        case,
        practice + 1000,
        WHO,
    )
    await _refused(
        db_tx,
        asyncpg.ForeignKeyViolationError,
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        case + 1000,
        practice,
        WHO,
    )
    await _refused(
        db_tx,
        asyncpg.ForeignKeyViolationError,
        "INSERT INTO practice_case_declines (practice_id, declined_by) VALUES ($1, $2)",
        practice + 1000,
        WHO,
    )


@pytest.mark.asyncio
async def test_a_deleted_practice_leaves_its_case_and_its_decline(db_tx) -> None:
    await _forward(db_tx)
    case, leaving, staying = await _case(db_tx), await _practice(db_tx), await _practice(db_tx)
    await _member(db_tx, case, leaving)
    await _member(db_tx, case, staying)
    await db_tx.execute(
        "INSERT INTO practice_case_declines (practice_id, declined_by) VALUES ($1, $2)",
        leaving,
        WHO,
    )
    await db_tx.execute("DELETE FROM practices WHERE id = $1", leaving)
    left = await db_tx.fetch("SELECT practice_id FROM practice_case_members")
    assert [r["practice_id"] for r in left] == [staying]
    assert await db_tx.fetchval("SELECT count(*) FROM practice_case_declines") == 0
    assert await db_tx.fetchval("SELECT count(*) FROM practice_cases") == 1


@pytest.mark.asyncio
async def test_a_deleted_case_leaves_no_member_and_keeps_the_practices(db_tx) -> None:
    await _forward(db_tx)
    case, practice = await _case(db_tx), await _practice(db_tx)
    await _member(db_tx, case, practice)
    await db_tx.execute("DELETE FROM practice_cases WHERE id = $1", case)
    assert await db_tx.fetchval("SELECT count(*) FROM practice_case_members") == 0
    assert await db_tx.fetchval("SELECT count(*) FROM practices") == 1


@pytest.mark.asyncio
async def test_a_decline_is_one_row_per_practice(db_tx) -> None:
    await _forward(db_tx)
    practice = await _practice(db_tx)
    sql = "INSERT INTO practice_case_declines (practice_id, declined_by) VALUES ($1, $2)"
    await db_tx.execute(sql, practice, WHO)
    await _refused(db_tx, asyncpg.UniqueViolationError, sql, practice, WHO)


@pytest.mark.asyncio
async def test_the_rollback_half_drops_the_three_tables_in_reverse_order(db_tx) -> None:
    await _forward(db_tx)
    case, practice = await _case(db_tx), await _practice(db_tx)
    await _member(db_tx, case, practice)
    await db_tx.execute(ROLLBACK)
    assert await _tables(db_tx) == []
    assert await db_tx.fetchval("SELECT count(*) FROM practices") == 1
    order = [line.split()[2].rstrip(";") for line in ROLLBACK.strip().splitlines()]
    assert order == ["practice_case_declines", "practice_case_members", "practice_cases"]


@pytest.mark.asyncio
async def test_the_forward_half_runs_once_a_second_run_is_refused(db_tx) -> None:
    await _forward(db_tx)
    await db_tx.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.DuplicateTableError):
        await db_tx.execute(FORWARD)
    await db_tx.execute("ROLLBACK TO SAVEPOINT s")
    assert await _tables(db_tx) == sorted(TABLES)
