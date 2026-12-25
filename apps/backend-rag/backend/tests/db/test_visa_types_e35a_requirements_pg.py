"""Migration 502 on a real Postgres: apply, second apply, an edited row, a missing row, rollback.

Everything runs inside ``db_tx``, which rolls back; the rows are put into their stored state first.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

from backend.tests.db.test_visa_types_e35a_requirements_sql import (
    FORWARD_TEXT,
    NEW,
    OLD,
    ROLLBACK_TEXT,
)

#: E35 is the bystander: the same stored list, never written
CODES = ["E35", "E35A"]


@pytest_asyncio.fixture
async def seeded(db_tx):
    notices = []
    db_tx.add_log_listener(lambda conn, msg: notices.append(msg.message))
    for code in CODES:
        await db_tx.execute("DELETE FROM visa_types WHERE code = $1::varchar", code)
        await db_tx.execute(
            "INSERT INTO visa_types (code, name, requirements, restrictions, category, metadata, last_updated)"
            " VALUES ($1::varchar, 'marker', $2::text[], ARRAY['marker']::text[], 'marker',"
            " jsonb_build_object('marker', true), '2020-01-01'::timestamptz)",
            code,
            OLD,
        )
    return db_tx, notices


async def _state(conn):
    """Every column but last_updated, as the text Postgres writes: equal means equal byte for byte."""
    rows = await conn.fetch(
        "SELECT code, (to_jsonb(v) - 'last_updated')::text AS body FROM visa_types v"
        " WHERE code = ANY($1::text[])",
        CODES,
    )
    return {r["code"]: r["body"] for r in rows}


async def _list(conn, code="E35A"):
    return await conn.fetchval("SELECT requirements FROM visa_types WHERE code = $1::varchar", code)


async def _touched(conn):
    rows = await conn.fetch(
        "SELECT code FROM visa_types WHERE code = ANY($1::text[]) AND last_updated > '2020-01-01'",
        CODES,
    )
    return [r["code"] for r in rows]


def _said(notices, mode, n):
    return any(f"502 {mode}: {n} of 1 rows changed" in x for x in notices)


def _skipped(notices):
    return [n for n in notices if "row E35A (id 283 in production) skipped" in n]


@pytest.mark.asyncio
async def test_apply_twice_and_roll_back(seeded):
    conn, notices = seeded
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    after = await _state(conn)
    assert _said(notices, "forward", 1) and not _skipped(notices)
    assert await _list(conn) == NEW and await _list(conn, "E35") == OLD
    assert after["E35"] == before["E35"] and await _touched(conn) == ["E35A"]
    notices.clear()
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 0) and len(_skipped(notices)) == 1
    assert await _state(conn) == after
    notices.clear()
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "rollback", 1) and await _state(conn) == before


@pytest.mark.asyncio
async def test_an_edited_list_is_skipped_both_ways(seeded):
    conn, notices = seeded
    edit = (
        "UPDATE visa_types SET requirements = ARRAY['changed by hand']::text[] WHERE code = 'E35A'"
    )
    await conn.execute(edit)
    edited = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "forward", 0) and _said(notices, "rollback", 0)
    assert len(_skipped(notices)) == 2 and await _state(conn) == edited
    # edited after the migration: the rollback leaves the row as the hand left it
    await conn.execute("UPDATE visa_types SET requirements = $1 WHERE code = 'E35A'", OLD)
    await conn.execute(FORWARD_TEXT)
    await conn.execute(edit)
    await conn.execute(ROLLBACK_TEXT)
    assert await _list(conn) == ["changed by hand"]


@pytest.mark.asyncio
async def test_a_missing_row_and_an_empty_table_pass(seeded):
    conn, notices = seeded
    await conn.execute("DELETE FROM visa_types WHERE code = 'E35A'")
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 0) and len(_skipped(notices)) == 1
    assert await _state(conn) == before and await _touched(conn) == []
    await conn.execute("DELETE FROM visa_types")
    await conn.execute(FORWARD_TEXT)
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "rollback", 0)
