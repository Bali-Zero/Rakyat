"""Migration 442 (decisions on links) executed on a real Postgres, in the scratch schema of
``test_service_links_pg.py``: the table, its key, its checks, its foreign keys and their delete
rules, the grant, the rollback half with rows present and a second forward. Invented names only;
nothing public is touched.
"""

from __future__ import annotations

import asyncpg
import pytest

from backend.tests.db.test_service_links_pg import (
    M441,
    M442,
    MARK,
    MIGRATIONS,
    SCHEMA,
    _half,
    build,
    group,
    link,
    type_id,
)

TABLE = "practice_link_decisions"


async def _constraints(conn) -> set[tuple[str, str]]:
    rows = await conn.fetch(
        "SELECT k.contype::text AS kind, pg_get_constraintdef(k.oid) AS definition "
        "FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid "
        "WHERE c.relnamespace = (SELECT oid FROM pg_namespace WHERE nspname = $1) "
        "AND c.relname = $2",
        SCHEMA,
        TABLE,
    )
    return {(r["kind"], r["definition"]) for r in rows}


async def _rows(conn) -> list[tuple]:
    rows = await conn.fetch(
        "SELECT practice_id, link_id, state, reason, decided_by FROM practice_link_decisions "
        "ORDER BY practice_id, link_id"
    )
    return [tuple(r.values()) for r in rows]


async def _seed(conn) -> tuple[int, int]:
    source = await type_id(conn, "zz_from_type")
    await group(conn, "zz_from", source)
    await group(conn, "zz_to", await type_id(conn, "zz_to_type"))
    link_id = await link(conn, "zz_from", "zz_to")
    practice_id = await conn.fetchval(
        "INSERT INTO practices (practice_type_id) VALUES ($1) RETURNING id", source
    )
    return practice_id, link_id


async def _refused(conn, sql: str, *args, error=asyncpg.CheckViolationError) -> None:
    await conn.execute("SAVEPOINT attempt")
    with pytest.raises(error):
        await conn.execute(sql, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT attempt")


INSERT = (
    "INSERT INTO practice_link_decisions (practice_id, link_id, state, reason, decided_by) "
    "VALUES ($1, $2, $3, $4, 'who@example.test')"
)


@pytest.mark.asyncio
async def test_the_table_its_key_and_its_foreign_keys(db_tx) -> None:
    await build(db_tx)
    found = await _constraints(db_tx)
    assert ("p", "PRIMARY KEY (practice_id, link_id)") in found
    foreign = {definition for kind, definition in found if kind == "f"}
    assert any(
        "FOREIGN KEY (practice_id) REFERENCES" in d and "practices(id) ON DELETE CASCADE" in d
        for d in foreign
    )
    link_fk = [d for d in foreign if "FOREIGN KEY (link_id)" in d]
    assert len(link_fk) == 1
    assert "service_links(id)" in link_fk[0] and "ON DELETE" not in link_fk[0]
    columns = {
        r["column_name"]: (r["is_nullable"], r["data_type"])
        for r in await db_tx.fetch(
            "SELECT column_name, is_nullable, data_type FROM information_schema.columns "
            "WHERE table_schema = $1 AND table_name = $2",
            SCHEMA,
            TABLE,
        )
    }
    assert columns == {
        "practice_id": ("NO", "integer"),
        "link_id": ("NO", "bigint"),
        "state": ("NO", "text"),
        "reason": ("YES", "text"),
        "decided_by": ("NO", "text"),
        "decided_at": ("NO", "timestamp with time zone"),
    }


@pytest.mark.asyncio
async def test_each_check_refuses_what_a_decision_cannot_be(db_tx) -> None:
    await build(db_tx)
    practice_id, link_id = await _seed(db_tx)
    await _refused(db_tx, INSERT, practice_id, link_id, "maybe", None)
    await _refused(db_tx, INSERT, practice_id, link_id, "not_needed", None)
    await _refused(db_tx, INSERT, practice_id, link_id, "later", "   ")
    await _refused(db_tx, INSERT, practice_id, link_id, "later", "")
    await _refused(db_tx, INSERT, practice_id, link_id, "later", "x" * 501)
    await _refused(
        db_tx,
        "INSERT INTO practice_link_decisions (practice_id, link_id, state, decided_by) "
        "VALUES ($1, $2, 'later', NULL)",
        practice_id,
        link_id,
        error=asyncpg.NotNullViolationError,
    )
    await db_tx.execute(INSERT, practice_id, link_id, "later", None)
    await _refused(
        db_tx, INSERT, practice_id, link_id, "later", "x", error=asyncpg.UniqueViolationError
    )
    assert await _rows(db_tx) == [(practice_id, link_id, "later", None, "who@example.test")]
    await db_tx.execute("DELETE FROM practice_link_decisions")
    await db_tx.execute(INSERT, practice_id, link_id, "not_needed", "x" * 500)
    await db_tx.execute("DELETE FROM practice_link_decisions")
    await _refused(
        db_tx,
        INSERT,
        practice_id,
        2_000_000_000,
        "later",
        None,
        error=asyncpg.ForeignKeyViolationError,
    )
    await _refused(
        db_tx,
        INSERT,
        2_000_000_000,
        link_id,
        "later",
        None,
        error=asyncpg.ForeignKeyViolationError,
    )


@pytest.mark.asyncio
async def test_the_delete_rules(db_tx) -> None:
    await build(db_tx)
    practice_id, link_id = await _seed(db_tx)
    await db_tx.execute(INSERT, practice_id, link_id, "later", None)
    await _refused(
        db_tx,
        "DELETE FROM service_links WHERE id = $1",
        link_id,
        error=asyncpg.ForeignKeyViolationError,
    )
    assert len(await _rows(db_tx)) == 1
    await db_tx.execute("DELETE FROM practices WHERE id = $1", practice_id)
    assert await _rows(db_tx) == []


@pytest.mark.asyncio
async def test_the_grant_is_given_to_the_read_only_role_when_it_exists(db_tx) -> None:
    exists = await db_tx.fetchval(
        "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly')"
    )
    if not exists:
        try:
            await db_tx.execute("SAVEPOINT role")
            await db_tx.execute("CREATE ROLE nuzantara_readonly")
        except asyncpg.PostgresError:
            await db_tx.execute("ROLLBACK TO SAVEPOINT role")
            pytest.skip("the role does not exist and this connection may not create it")
    await build(db_tx)
    assert await db_tx.fetchval(
        "SELECT has_table_privilege('nuzantara_readonly', $1, 'SELECT')", f"{SCHEMA}.{TABLE}"
    )


@pytest.mark.asyncio
async def test_the_migration_does_not_fail_without_the_read_only_role(db_tx) -> None:
    exists = await db_tx.fetchval(
        "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly')"
    )
    if exists:
        pytest.skip("the role exists here: the guard's other branch is the grant test")
    await build(db_tx)
    assert await db_tx.fetchval("SELECT to_regclass($1) IS NOT NULL", f"{SCHEMA}.{TABLE}")


@pytest.mark.asyncio
async def test_the_rollback_with_rows_present_and_a_second_forward(db_tx) -> None:
    await build(db_tx)
    practice_id, link_id = await _seed(db_tx)
    await db_tx.execute(INSERT, practice_id, link_id, "later", "x")
    # 441's rollback cannot run while the table exists: this is why 442 goes first
    await db_tx.execute("SAVEPOINT early")
    with pytest.raises(asyncpg.PostgresError):
        await db_tx.execute(_half(M441, 1))
    await db_tx.execute("ROLLBACK TO SAVEPOINT early")
    await db_tx.execute(_half(M442, 1))
    assert not await db_tx.fetchval("SELECT to_regclass($1) IS NOT NULL", f"{SCHEMA}.{TABLE}")
    assert await db_tx.fetchval("SELECT count(*) FROM service_links") >= 1
    await db_tx.execute(_half(M442, 0))
    assert await _rows(db_tx) == []
    await db_tx.execute(INSERT, practice_id, link_id, "later", None)
    assert len(await _rows(db_tx)) == 1


def test_the_header_names_441_and_the_file_creates_only_its_table() -> None:
    text = (MIGRATIONS / M442).read_text(encoding="utf-8")
    assert text.splitlines()[0] == "-- depends: 441"
    assert text.count(MARK) == 1
    forward = "\n".join(
        line for line in text.split(MARK)[0].splitlines() if not line.lstrip().startswith("--")
    )
    assert forward.count("CREATE TABLE") == 1 and "CREATE TABLE practice_link_decisions" in forward
    assert "ALTER TABLE" not in forward.upper()
    assert text.split(MARK)[1].strip().splitlines()[-1] == "DROP TABLE practice_link_decisions;"
