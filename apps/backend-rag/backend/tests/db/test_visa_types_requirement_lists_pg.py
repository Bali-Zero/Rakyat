"""Migration 490 on a real Postgres: apply, second apply, an edited row, a missing row, an empty table, rollback.

Everything runs inside ``db_tx``, which rolls back; the eight rows are put into their stored state first.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

from backend.tests.db.test_visa_types_requirement_lists_sql import (
    CODES,
    FORWARD,
    FORWARD_TEXT,
    PLACEHOLDER,
    ROLLBACK_TEXT,
)

OTHER = "name, category, duration, extensions, total_stay, cost_visa, benefits, restrictions, process_steps"


@pytest_asyncio.fixture
async def seeded(db_tx):
    notices = []
    db_tx.add_log_listener(lambda conn, msg: notices.append(msg.message))
    for code in CODES:
        await db_tx.execute("DELETE FROM visa_types WHERE code = $1::varchar", code)
        await db_tx.execute(
            "INSERT INTO visa_types (code, name, category, duration, extensions, total_stay, cost_visa,"
            " benefits, restrictions, process_steps, requirements) VALUES ($1::varchar, $1::text || ' - marker',"
            " 'marker', 'marker', 'marker', 'marker', 'marker', ARRAY['marker']::text[],"
            " ARRAY['marker']::text[], ARRAY['marker']::text[], $2::text[])",
            code,
            PLACEHOLDER,
        )
    return db_tx, notices


async def _state(conn):
    rows = await conn.fetch(
        f"SELECT code, requirements, {OTHER} FROM visa_types WHERE code = ANY($1::text[])", CODES
    )
    return {r["code"]: dict(r) for r in rows}


def _skipped(notices):
    return sorted(n.split("row ")[1].split(" ")[0] for n in notices if "skipped" in n)


def _said(notices, mode, n):
    return any(f"490 {mode}: {n} of 8 rows changed" in x for x in notices)


@pytest.mark.asyncio
async def test_apply_twice_and_roll_back(seeded):
    conn, notices = seeded
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    after = await _state(conn)
    assert _said(notices, "forward", 8) and _skipped(notices) == []
    for code in CODES:
        wanted = {**before[code], "requirements": FORWARD[code]["set"]["requirements"]}
        assert after[code] == wanted, code
    notices.clear()
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 0) and _skipped(notices) == CODES
    assert await _state(conn) == after
    notices.clear()
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "rollback", 8) and await _state(conn) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("code", CODES)
async def test_a_row_edited_by_somebody_else_is_left_alone_both_ways(seeded, code):
    conn, notices = seeded
    before = await _state(conn)
    edit = "UPDATE visa_types SET requirements = ARRAY['changed by hand']::text[] WHERE code = $1::varchar"
    await conn.execute(edit, code)
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 7) and _skipped(notices) == [code]
    assert (await _state(conn))[code]["requirements"] == ["changed by hand"]
    notices.clear()
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "rollback", 7) and _skipped(notices) == [code]
    after = await _state(conn)
    assert after.pop(code)["requirements"] == ["changed by hand"]
    assert after == {c: v for c, v in before.items() if c != code}


@pytest.mark.asyncio
async def test_a_missing_row_and_an_empty_table_pass(seeded):
    conn, notices = seeded
    await conn.execute("DELETE FROM visa_types WHERE code = 'E35'")
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 7) and _skipped(notices) == ["E35"]
    await conn.execute("DELETE FROM visa_types")
    notices.clear()
    await conn.execute(FORWARD_TEXT)
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "forward", 0) and _said(notices, "rollback", 0)
