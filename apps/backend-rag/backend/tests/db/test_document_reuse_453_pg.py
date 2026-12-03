"""Migration 453 in an isolated schema on PostgreSQL."""

from pathlib import Path

import asyncpg
import pytest

MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "db/migrations_v2/453_practice_document_reuse_decisions.sql"
).read_text(encoding="utf-8")
FORWARD, ROLLBACK = MIGRATION.split("-- === ROLLBACK ===")


async def setup(conn):
    await conn.execute("CREATE SCHEMA zz_reuse_453")
    await conn.execute("SET LOCAL search_path TO zz_reuse_453, public")
    await conn.execute("CREATE TABLE practices (id serial PRIMARY KEY)")
    await conn.execute("CREATE TABLE documents (id serial PRIMARY KEY)")
    await conn.execute(FORWARD)
    await conn.execute("INSERT INTO practices DEFAULT VALUES")
    await conn.execute("INSERT INTO practices DEFAULT VALUES")
    await conn.execute("INSERT INTO documents DEFAULT VALUES")


async def insert(conn, state):
    await conn.execute(
        """INSERT INTO practice_document_reuse_decisions
           (practice_id, document_type, from_practice_id, document_id, state, decided_by)
           VALUES (1, 'passport', 2, 1, $1, 'staff@example.test')""",
        state,
    )


@pytest.mark.asyncio
async def test_forward_and_rollback(db_tx):
    await setup(db_tx)
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0
    await db_tx.execute(ROLLBACK)
    assert (
        await db_tx.fetchval("SELECT to_regclass('zz_reuse_453.practice_document_reuse_decisions')")
        is None
    )


@pytest.mark.asyncio
async def test_state_and_partial_unique_index(db_tx):
    await setup(db_tx)
    await insert(db_tx, "confirmed")
    await insert(db_tx, "confirmed")
    await insert(db_tx, "declined")
    for state, error in (
        ("declined", asyncpg.UniqueViolationError),
        ("other", asyncpg.CheckViolationError),
    ):
        with pytest.raises(error):
            async with db_tx.transaction():
                await insert(db_tx, state)
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 3


@pytest.mark.asyncio
async def test_cascade_and_set_null(db_tx):
    await setup(db_tx)
    await insert(db_tx, "confirmed")
    await db_tx.execute("DELETE FROM documents WHERE id = 1")
    await db_tx.execute("DELETE FROM practices WHERE id = 2")
    row = await db_tx.fetchrow("SELECT * FROM practice_document_reuse_decisions")
    assert row["document_id"] is None
    assert row["from_practice_id"] is None
    await db_tx.execute("DELETE FROM practices WHERE id = 1")
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0
