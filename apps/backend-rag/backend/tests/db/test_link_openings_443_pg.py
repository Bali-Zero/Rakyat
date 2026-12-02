"""Migration 443 (what was opened from a link) executed on a real Postgres, in the scratch schema of
``test_service_links_pg.py``: the table, its keys, its check, its foreign keys and their delete
rules, the grant, the rollback half with rows present and a second forward. Invented names only;
nothing public is touched.
"""

from __future__ import annotations

from uuid import uuid4

import asyncpg
import pytest

from backend.tests.db.test_service_links_pg import (
    M441,
    M443,
    MARK,
    MIGRATIONS,
    SCHEMA,
    _half,
    build,
    group,
    link,
    type_id,
)

TABLE = "practice_link_openings"
INSERT = (
    "INSERT INTO practice_link_openings "
    "(practice_id, link_id, request_id, opened_practice_id, opened_by) "
    "VALUES ($1, $2, $3, $4, 'who@example.test')"
)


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


async def _seed(conn) -> tuple[int, int, int]:
    """A source practice, a practice to open and a link."""
    source = await type_id(conn, "zz_from_type")
    await group(conn, "zz_from", source)
    await group(conn, "zz_to", await type_id(conn, "zz_to_type"))
    link_id = await link(conn, "zz_from", "zz_to")
    ids = [
        await conn.fetchval(
            "INSERT INTO practices (practice_type_id) VALUES ($1) RETURNING id", source
        )
        for _ in range(3)
    ]
    return ids[0], ids[1], link_id


async def _refused(conn, sql: str, *args, error=asyncpg.CheckViolationError) -> None:
    await conn.execute("SAVEPOINT attempt")
    with pytest.raises(error):
        await conn.execute(sql, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT attempt")


async def _count(conn) -> int:
    return await conn.fetchval("SELECT count(*) FROM practice_link_openings")


@pytest.mark.asyncio
async def test_the_columns_the_keys_and_the_index(db_tx) -> None:
    await build(db_tx, openings=True)
    columns = {
        r["column_name"]: (r["is_nullable"], r["data_type"], r["column_default"] or "")
        for r in await db_tx.fetch(
            "SELECT column_name, is_nullable, data_type, column_default FROM information_schema.columns "
            "WHERE table_schema = $1 AND table_name = $2",
            SCHEMA,
            TABLE,
        )
    }
    assert {name: kind[:2] for name, kind in columns.items()} == {
        "id": ("NO", "bigint"),
        "practice_id": ("NO", "integer"),
        "link_id": ("NO", "bigint"),
        "request_id": ("NO", "uuid"),
        "opened_practice_id": ("NO", "integer"),
        "acknowledged_early": ("NO", "boolean"),
        "notify_requested": ("NO", "boolean"),
        "opened_by": ("NO", "text"),
        "opened_at": ("NO", "timestamp with time zone"),
    }
    assert columns["acknowledged_early"][2] == "false" and columns["notify_requested"][2] == "false"
    found = await _constraints(db_tx)
    assert ("p", "PRIMARY KEY (id)") in found
    assert ("u", "UNIQUE (request_id)") in found
    assert ("u", "UNIQUE (opened_practice_id)") in found
    index = await db_tx.fetchval(
        "SELECT indexdef FROM pg_indexes WHERE schemaname = $1 AND indexname = "
        "'practice_link_openings_source'",
        SCHEMA,
    )
    assert index is not None and "(practice_id, link_id)" in index


@pytest.mark.asyncio
async def test_the_two_foreign_keys_on_practices_cascade_and_the_one_on_links_does_not(
    db_tx,
) -> None:
    await build(db_tx, openings=True)
    foreign = {d for kind, d in await _constraints(db_tx) if kind == "f"}
    assert len(foreign) == 3
    for column in ("practice_id", "opened_practice_id"):
        (one,) = [d for d in foreign if f"FOREIGN KEY ({column})" in d]
        assert "practices(id) ON DELETE CASCADE" in one
    (links,) = [d for d in foreign if "FOREIGN KEY (link_id)" in d]
    assert "service_links(id)" in links and "ON DELETE" not in links


@pytest.mark.asyncio
async def test_the_check_and_the_uniqueness_refuse_what_an_opening_cannot_be(db_tx) -> None:
    await build(db_tx, openings=True)
    source, opened, link_id = await _seed(db_tx)
    await _refused(db_tx, INSERT, source, link_id, uuid4(), source)  # opened <> source
    await _refused(
        db_tx,
        INSERT,
        source,
        2_000_000_000,
        uuid4(),
        opened,
        error=asyncpg.ForeignKeyViolationError,
    )
    await _refused(
        db_tx,
        INSERT,
        source,
        link_id,
        uuid4(),
        2_000_000_000,
        error=asyncpg.ForeignKeyViolationError,
    )
    await _refused(
        db_tx,
        INSERT,
        2_000_000_000,
        link_id,
        uuid4(),
        opened,
        error=asyncpg.ForeignKeyViolationError,
    )
    for missing in (
        "(practice_id, link_id, opened_practice_id, opened_by) VALUES ($1, $2, $3, 'w')",
        "(practice_id, link_id, request_id, opened_practice_id) "
        "VALUES ($1, $2, gen_random_uuid(), $3)",
    ):
        await _refused(
            db_tx,
            "INSERT INTO practice_link_openings " + missing,
            source,
            link_id,
            opened,
            error=asyncpg.NotNullViolationError,
        )
    assert await _count(db_tx) == 0
    request = uuid4()
    await db_tx.execute(INSERT, source, link_id, request, opened)
    third = await db_tx.fetchval("SELECT max(id) FROM practices")
    # the same request id, and the same opened practice, cannot be recorded twice
    await _refused(
        db_tx, INSERT, source, link_id, request, third, error=asyncpg.UniqueViolationError
    )
    await _refused(
        db_tx, INSERT, source, link_id, uuid4(), opened, error=asyncpg.UniqueViolationError
    )
    row = await db_tx.fetchrow(
        "SELECT acknowledged_early, notify_requested FROM practice_link_openings"
    )
    assert (row["acknowledged_early"], row["notify_requested"]) == (False, False)
    assert await _count(db_tx) == 1


@pytest.mark.asyncio
async def test_the_delete_rules(db_tx) -> None:
    await build(db_tx, openings=True)
    source, opened, link_id = await _seed(db_tx)
    third = await db_tx.fetchval("SELECT max(id) FROM practices")
    await db_tx.execute(INSERT, source, link_id, uuid4(), opened)
    await _refused(
        db_tx,
        "DELETE FROM service_links WHERE id = $1",
        link_id,
        error=asyncpg.ForeignKeyViolationError,
    )
    # deleting the source deletes its opening rows and leaves the practice it opened
    await db_tx.execute("DELETE FROM practices WHERE id = $1", source)
    assert await _count(db_tx) == 0
    assert await db_tx.fetchval("SELECT count(*) FROM practices WHERE id = $1", opened) == 1
    # deleting the opened practice deletes its opening row and leaves the source
    await db_tx.execute(INSERT, third, link_id, uuid4(), opened)
    await db_tx.execute("DELETE FROM practices WHERE id = $1", opened)
    assert await _count(db_tx) == 0
    assert await db_tx.fetchval("SELECT count(*) FROM practices WHERE id = $1", third) == 1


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
    await build(db_tx, openings=True)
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
    await build(db_tx, openings=True)
    assert await db_tx.fetchval("SELECT to_regclass($1) IS NOT NULL", f"{SCHEMA}.{TABLE}")


@pytest.mark.asyncio
async def test_the_rollback_with_rows_present_and_a_second_forward(db_tx) -> None:
    await build(db_tx, openings=True)
    source, opened, link_id = await _seed(db_tx)
    await db_tx.execute(INSERT, source, link_id, uuid4(), opened)
    # 441's rollback cannot run while this table exists: this half goes first
    await db_tx.execute("SAVEPOINT early")
    with pytest.raises(asyncpg.PostgresError):
        await db_tx.execute(_half(M441, 1))
    await db_tx.execute("ROLLBACK TO SAVEPOINT early")
    await db_tx.execute(_half(M443, 1))
    assert not await db_tx.fetchval("SELECT to_regclass($1) IS NOT NULL", f"{SCHEMA}.{TABLE}")
    assert await db_tx.fetchval("SELECT count(*) FROM practices") == 3
    await db_tx.execute(_half(M443, 0))
    assert await _count(db_tx) == 0
    await db_tx.execute(INSERT, source, link_id, uuid4(), opened)
    assert await _count(db_tx) == 1


def test_the_header_names_442_and_the_file_creates_only_its_table_and_its_index() -> None:
    text = (MIGRATIONS / M443).read_text(encoding="utf-8")
    assert text.splitlines()[0] == "-- depends: 442"
    assert text.count(MARK) == 1
    forward = "\n".join(
        line for line in text.split(MARK)[0].splitlines() if not line.lstrip().startswith("--")
    )
    assert forward.count("CREATE TABLE") == 1 and "CREATE TABLE practice_link_openings" in forward
    assert forward.count("CREATE INDEX") == 1
    assert "ALTER TABLE" not in forward.upper()
    assert text.split(MARK)[1].strip().splitlines()[-1] == "DROP TABLE practice_link_openings;"
