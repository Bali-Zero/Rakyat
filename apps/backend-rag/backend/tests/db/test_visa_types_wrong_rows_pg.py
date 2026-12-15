"""Migration 488 on a real Postgres: apply, second apply, a row changed by someone else, rollback.

Everything runs inside ``db_tx``, which rolls back. The 21 real codes are put into their stored
state (the guarded old values) first, so the test does not depend on what the database held.
Rows are touched by code only; no client data is involved.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

from backend.tests.db.test_visa_types_wrong_rows_sql import (
    FORWARD,
    FORWARD_TEXT,
    ROLLBACK,
    ROLLBACK_TEXT,
)

COLS = ("name", "allowed_activities", "restrictions", "requirements")
CODES = sorted(FORWARD)


async def _seed_old(conn):
    """Each of the 21 rows, in the stored state the migration guards on."""
    for code, entry in FORWARD.items():
        await conn.execute(
            "INSERT INTO visa_types (code, name) VALUES ($1, $2) ON CONFLICT (code) DO NOTHING",
            code,
            f"{code} - seed",
        )
        # Columns the migration does not touch keep their value; the guarded columns get the old one.
        old = {c: entry["guard"].get(c) for c in COLS}
        await conn.execute(
            "UPDATE visa_types SET name = COALESCE($2, name), allowed_activities = $3, "
            "restrictions = $4, requirements = $5 WHERE code = $1",
            code,
            old["name"],
            old["allowed_activities"],
            old["restrictions"],
            old["requirements"],
        )
        # A column the migration leaves alone must stay as it is: record it for the later check.


async def _row(conn, code):
    r = await conn.fetchrow(
        "SELECT name, allowed_activities, restrictions, requirements, duration, metadata "
        "FROM visa_types WHERE code = $1",
        code,
    )
    return dict(r)


async def _state(conn):
    return {c: await _row(conn, c) for c in CODES}


def _expected(section):
    out = {}
    for code, entry in section.items():
        out[code] = {k: v for k, v in entry["set"].items() if k != "last_updated"}
    return out


@pytest_asyncio.fixture
async def seeded(db_tx):
    notices = []
    db_tx.add_log_listener(lambda conn, msg: notices.append(msg.message))
    await _seed_old(db_tx)
    return db_tx, notices


@pytest.mark.asyncio
async def test_apply_changes_21_rows_second_apply_changes_none_rollback_restores(seeded):
    conn, notices = seeded
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    assert any("21 of 21 rows changed" in n for n in notices)
    after = await _state(conn)
    for code, want in _expected(FORWARD).items():
        for col, value in want.items():
            assert after[code][col] == value, (code, col)
        for col in ("duration", "metadata"):
            assert after[code][col] == before[code][col], (code, col)
    # A column the migration does not write is untouched, on every row.
    for code, entry in FORWARD.items():
        for col in set(COLS) - set(entry["set"]):
            assert after[code][col] == before[code][col], (code, col)

    notices.clear()
    await conn.execute(FORWARD_TEXT)
    assert any("0 of 21" in n for n in notices)
    assert await _state(conn) == after

    await conn.execute(ROLLBACK_TEXT)
    assert await _state(conn) == before


@pytest.mark.asyncio
async def test_a_row_changed_by_someone_else_is_left_alone(seeded):
    conn, notices = seeded
    await conn.execute(
        "UPDATE visa_types SET restrictions = ARRAY['changed by hand'] WHERE code = 'E31C'"
    )
    await conn.execute("UPDATE visa_types SET name = 'E33A - renamed by hand' WHERE code = 'E33A'")
    await conn.execute(FORWARD_TEXT)
    assert any("19 of 21" in n for n in notices)
    assert (await _row(conn, "E31C"))["restrictions"] == ["changed by hand"]
    assert (await _row(conn, "E31C"))["name"] == FORWARD["E31C"]["guard"]["name"]
    assert (await _row(conn, "E33A"))["name"] == "E33A - renamed by hand"
    # The other 19 rows moved.
    assert (await _row(conn, "E31B"))["name"] == FORWARD["E31B"]["set"]["name"]


@pytest.mark.asyncio
async def test_rollback_leaves_a_row_that_is_not_in_the_new_state(seeded):
    conn, notices = seeded
    await conn.execute(FORWARD_TEXT)
    await conn.execute(
        "UPDATE visa_types SET restrictions = ARRAY['later edit'] WHERE code = 'C8A'"
    )
    await conn.execute(ROLLBACK_TEXT)
    assert (await _row(conn, "C8A"))["restrictions"] == ["later edit"]
    assert (await _row(conn, "C8B"))["restrictions"] == ROLLBACK["C8B"]["set"]["restrictions"]
