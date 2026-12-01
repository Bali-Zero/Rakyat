"""Migration 428 (the subject company of a practice, D3c-a) executed, not parsed, in a scratch schema first
on the search path inside the rolled-back transaction: forward, keys, cascades, index, rollback. The file
itself is also read: its header, and what it never names or alters. Invented names only.
"""

from __future__ import annotations

import re
from pathlib import Path

import asyncpg
import pytest

PATH = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "428_practice_subject_company.sql"
)
MIGRATION = PATH.read_text(encoding="utf-8")
FORWARD, ROLLBACK = MIGRATION.split("-- === ROLLBACK ===")
SCHEMA = "zz_subject_428"
TABLE = "practice_subject_company"
WHO = "staff@example.test"


def _code(sql: str) -> str:
    return "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))


async def _forward(conn: asyncpg.Connection) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute("CREATE TABLE practices (id serial PRIMARY KEY, invoice_company_id integer)")
    await conn.execute("CREATE TABLE companies (id serial PRIMARY KEY, company_name text)")
    await conn.execute(FORWARD)


async def _practice(conn: asyncpg.Connection) -> int:
    return await conn.fetchval("INSERT INTO practices DEFAULT VALUES RETURNING id")


async def _company(conn: asyncpg.Connection) -> int:
    return await conn.fetchval(
        "INSERT INTO companies (company_name) VALUES ('Example Co') RETURNING id"
    )


async def _row(conn: asyncpg.Connection, practice: int, company: int) -> None:
    await conn.execute(
        f"INSERT INTO {TABLE} (practice_id, company_id, set_by) VALUES ($1, $2, $3)",
        practice,
        company,
        WHO,
    )


async def _refused(conn: asyncpg.Connection, error: type, sql: str, *args) -> None:
    await conn.execute("SAVEPOINT s")
    with pytest.raises(error):
        await conn.execute(sql, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT s")


async def _has_table(conn: asyncpg.Connection) -> bool:
    return bool(
        await conn.fetchval(
            "SELECT count(*) FROM information_schema.tables WHERE table_schema = $1 AND table_name = $2",
            SCHEMA,
            TABLE,
        )
    )


def test_the_header_says_what_it_is_and_is_not_and_declares_no_dependency() -> None:
    lines = MIGRATION.splitlines()
    assert lines[0].startswith("-- 428: the subject company of a practice")
    assert "NOT the payer" in "\n".join(lines[:5])
    assert re.findall(r"^\s*--\s*depends\s*:", MIGRATION, re.MULTILINE | re.IGNORECASE) == []


def test_the_file_names_invoice_company_id_only_in_comments_and_alters_nothing() -> None:
    assert "invoice_company_id" in MIGRATION
    code = _code(MIGRATION)
    assert "invoice_company_id" not in code
    assert not re.search(r"\bALTER\b", code, re.IGNORECASE)
    assert not re.search(r"\b(UPDATE|INSERT)\b|\bDELETE\s+FROM\b", code, re.IGNORECASE)
    assert _code(ROLLBACK).strip() == "DROP TABLE practice_subject_company;"


@pytest.mark.asyncio
async def test_the_forward_half_lands_one_empty_table_with_its_columns_and_touches_nothing_else(
    db_tx,
) -> None:
    await _forward(db_tx)
    assert await _has_table(db_tx)
    assert await db_tx.fetchval(f"SELECT count(*) FROM {SCHEMA}.{TABLE}") == 0
    columns = await db_tx.fetch(
        "SELECT column_name, data_type, is_nullable, character_maximum_length "
        "FROM information_schema.columns "
        "WHERE table_schema = $1 AND table_name = $2 ORDER BY ordinal_position",
        SCHEMA,
        TABLE,
    )
    assert [(c["column_name"], c["data_type"], c["is_nullable"]) for c in columns] == [
        ("practice_id", "integer", "NO"),
        ("company_id", "integer", "NO"),
        ("set_by", "character varying", "NO"),
        ("set_at", "timestamp with time zone", "NO"),
    ]
    assert {c["column_name"]: c["character_maximum_length"] for c in columns} == {
        "practice_id": None,
        "company_id": None,
        "set_by": 255,
        "set_at": None,
    }
    for table, expected in (
        ("practices", ["id", "invoice_company_id"]),
        ("companies", ["id", "company_name"]),
    ):
        names = await db_tx.fetch(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = $1 AND table_name = $2 ORDER BY ordinal_position",
            SCHEMA,
            table,
        )
        assert [n["column_name"] for n in names] == expected


@pytest.mark.asyncio
async def test_the_two_foreign_keys_cascade_and_the_index_is_on_the_company(db_tx) -> None:
    await _forward(db_tx)
    keys = await db_tx.fetch(
        """
        SELECT a.attname AS col, c.confdeltype::text AS on_delete, c.confrelid::regclass::text AS target
        FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
        WHERE c.contype = 'f' AND c.conrelid = $1::regclass
        ORDER BY a.attname
        """,
        f"{SCHEMA}.{TABLE}",
    )
    assert [(k["col"], k["on_delete"], k["target"].split(".")[-1]) for k in keys] == [
        ("company_id", "c", "companies"),
        ("practice_id", "c", "practices"),
    ]
    index = await db_tx.fetchval(
        "SELECT indexdef FROM pg_indexes WHERE schemaname = $1 AND indexname = $2",
        SCHEMA,
        "practice_subject_company_company_idx",
    )
    assert index is not None and index.endswith("(company_id)")


@pytest.mark.asyncio
async def test_a_practice_has_one_subject_at_most_and_needs_a_real_practice_and_company(
    db_tx,
) -> None:
    await _forward(db_tx)
    practice, first, second = await _practice(db_tx), await _company(db_tx), await _company(db_tx)
    await _row(db_tx, practice, first)
    insert = f"INSERT INTO {TABLE} (practice_id, company_id, set_by) VALUES ($1, $2, $3)"
    await _refused(db_tx, asyncpg.UniqueViolationError, insert, practice, second, WHO)
    other = await _practice(db_tx)
    await _refused(db_tx, asyncpg.ForeignKeyViolationError, insert, other, second + 1000, WHO)
    await _refused(db_tx, asyncpg.ForeignKeyViolationError, insert, other + 1000, second, WHO)
    await _refused(db_tx, asyncpg.NotNullViolationError, insert, other, second, None)
    assert await db_tx.fetchval(f"SELECT count(*) FROM {TABLE}") == 1


@pytest.mark.asyncio
async def test_the_time_of_setting_defaults_to_now(db_tx) -> None:
    await _forward(db_tx)
    await _row(db_tx, await _practice(db_tx), await _company(db_tx))
    assert await db_tx.fetchval(f"SELECT set_at = now() FROM {TABLE}") is True


@pytest.mark.asyncio
async def test_a_deleted_practice_takes_its_row_and_a_deleted_company_takes_its_rows(db_tx) -> None:
    await _forward(db_tx)
    p1, p2, p3 = await _practice(db_tx), await _practice(db_tx), await _practice(db_tx)
    c1, c2 = await _company(db_tx), await _company(db_tx)
    await _row(db_tx, p1, c1)
    await _row(db_tx, p2, c2)
    await _row(db_tx, p3, c2)
    await db_tx.execute("DELETE FROM practices WHERE id = $1", p1)
    assert await db_tx.fetchval(f"SELECT count(*) FROM {TABLE}") == 2
    assert await db_tx.fetchval("SELECT count(*) FROM companies") == 2
    await db_tx.execute("DELETE FROM companies WHERE id = $1", c2)
    assert await db_tx.fetchval(f"SELECT count(*) FROM {TABLE}") == 0
    assert await db_tx.fetchval("SELECT count(*) FROM practices") == 2


@pytest.mark.asyncio
async def test_the_rollback_drops_the_table_and_leaves_practices_and_companies_as_they_were(
    db_tx,
) -> None:
    await _forward(db_tx)
    practice, company = await _practice(db_tx), await _company(db_tx)
    await _row(db_tx, practice, company)
    await db_tx.execute(ROLLBACK)
    assert not await _has_table(db_tx)
    assert await db_tx.fetchval("SELECT count(*) FROM practices") == 1
    assert await db_tx.fetchval("SELECT count(*) FROM companies") == 1


@pytest.mark.asyncio
async def test_forward_rollback_forward_works(db_tx) -> None:
    await _forward(db_tx)
    await db_tx.execute(ROLLBACK)
    await db_tx.execute(FORWARD)
    assert await _has_table(db_tx)
    assert await db_tx.fetchval(f"SELECT count(*) FROM {SCHEMA}.{TABLE}") == 0


@pytest.mark.asyncio
async def test_the_guarded_grant_gives_the_read_only_role_select_and_nothing_else(db_tx) -> None:
    # The grant is decided when the forward half runs, so the role exists first. It is created inside the
    # rolled-back transaction of this test, only when the database has none, and leaves nothing behind.
    await db_tx.execute(
        "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') "
        "THEN CREATE ROLE nuzantara_readonly NOLOGIN; END IF; END $$"
    )
    await _forward(db_tx)
    table = f"{SCHEMA}.{TABLE}"
    for privilege, expected in (
        ("SELECT", True),
        ("INSERT", False),
        ("UPDATE", False),
        ("DELETE", False),
    ):
        assert (
            await db_tx.fetchval(
                "SELECT has_table_privilege('nuzantara_readonly', $1, $2)", table, privilege
            )
            is expected
        ), privilege


@pytest.mark.asyncio
async def test_the_forward_half_runs_once_a_second_run_is_refused(db_tx) -> None:
    await _forward(db_tx)
    await db_tx.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.DuplicateTableError):
        await db_tx.execute(FORWARD)
    await db_tx.execute("ROLLBACK TO SAVEPOINT s")
    assert await _has_table(db_tx)
