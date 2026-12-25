"""Migration 501 on a real Postgres: apply, second apply, an edited field, a missing row, an empty table, rollback.

Everything runs inside ``db_tx``, which rolls back; the rows are put into their stored state first.
"""

from __future__ import annotations

import json

import pytest
import pytest_asyncio

from backend.tests.db.test_visa_types_non_commercial_sport_sql import (
    FORWARD,
    FORWARD_TEXT,
    ROLLBACK_TEXT,
)

CODES = sorted(FORWARD)
LISTS = ("benefits", "allowed_activities", "restrictions", "requirements")
#: not compared: the key of the row, and the two dates
UNSEEN = ("id", "created_at", "last_updated")
#: every (row, written field): an edit of one field alone must keep the whole row as it is
FIELDS = [(c, f) for c in CODES for f in FORWARD[c]["guard"]]
#: every (row, column) that the file does NOT write: an edit there must neither block the row nor be touched
UNWRITTEN = [(c, f) for c in CODES for f in LISTS if f not in FORWARD[c]["guard"]]


@pytest_asyncio.fixture
async def seeded(db_tx):
    notices = []
    db_tx.add_log_listener(lambda conn, msg: notices.append(msg.message))
    for code in CODES:
        old = FORWARD[code]["guard"]
        await db_tx.execute("DELETE FROM visa_types WHERE code = $1::varchar", code)
        await db_tx.execute(
            "INSERT INTO visa_types (code, name, benefits, allowed_activities, restrictions, requirements, category,"
            " duration, extensions, total_stay, cost_visa, process_steps, metadata, law_card, source_url, tips,"
            " last_updated) VALUES ($1::varchar, $2::varchar, $3::text[],"
            " $4::text[], $5::text[], $6::text[], 'marker', 'marker', 'marker', 'marker', 'marker',"
            " ARRAY['marker']::text[], jsonb_build_object('purpose', 'marker', 'marker', true),"
            " jsonb_build_object('marker', true), 'marker', ARRAY['marker']::text[], '2020-01-01'::timestamptz)",
            code,
            old.get("name", f"{code} - marker"),
            *(old.get(c, ["marker"]) for c in LISTS),
        )
    return db_tx, notices


async def _state(conn):
    rows = await conn.fetch("SELECT * FROM visa_types WHERE code = ANY($1::text[])", CODES)
    state = {r["code"]: {k: v for k, v in r.items() if k not in UNSEEN} for r in rows}
    for row in state.values():
        if isinstance(row["metadata"], str):
            row["metadata"] = json.loads(row["metadata"])
    return state


async def _touched(conn):
    rows = await conn.fetch(
        "SELECT code FROM visa_types WHERE code = ANY($1::text[]) AND last_updated > '2020-01-01'",
        CODES,
    )
    return sorted(r["code"] for r in rows)


def _skipped(notices):
    return sorted(n.split("row ")[1].split(" ")[0] for n in notices if "skipped" in n)


def _said(notices, mode, n):
    return any(f"501 {mode}: {n} of 2 rows changed" in x for x in notices)


@pytest.mark.asyncio
async def test_apply_twice_and_roll_back(seeded):
    conn, notices = seeded
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    after = await _state(conn)
    assert _said(notices, "forward", 2) and _skipped(notices) == []
    assert await _touched(conn) == CODES
    for code in CODES:
        new = {c: v for c, v in FORWARD[code]["set"].items() if c != "last_updated"}
        assert after[code] == {**before[code], **new}, code
    notices.clear()
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 0) and _skipped(notices) == CODES
    assert await _state(conn) == after
    notices.clear()
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "rollback", 2) and await _state(conn) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(("code", "column"), FIELDS)
async def test_one_edited_field_keeps_the_whole_row_both_ways(seeded, code, column):
    conn, notices = seeded
    before = await _state(conn)
    edit = f"UPDATE visa_types SET {column} = ARRAY['changed by hand']::text[] WHERE code = $1::varchar"
    await conn.execute(edit, code)
    edited = (await _state(conn))[code]
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 1) and _skipped(notices) == [code]
    assert (await _state(conn))[code] == edited
    notices.clear()
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "rollback", 1) and _skipped(notices) == [code]
    assert await _state(conn) == {**before, code: edited}
    # the same edit made after the migration: the rollback leaves that row and restores the others
    await conn.execute(
        "UPDATE visa_types SET " + column + " = $2 WHERE code = $1::varchar",
        code,
        before[code][column],
    )
    await conn.execute(FORWARD_TEXT)
    await conn.execute(edit, code)
    edited = (await _state(conn))[code]
    await conn.execute(ROLLBACK_TEXT)
    assert await _state(conn) == {**before, code: edited}


@pytest.mark.asyncio
@pytest.mark.parametrize("code", CODES)
async def test_a_missing_row_passes_and_the_others_change(seeded, code):
    conn, notices = seeded
    await conn.execute("DELETE FROM visa_types WHERE code = $1::varchar", code)
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 1) and _skipped(notices) == [code]
    assert await _touched(conn) == sorted(c for c in CODES if c != code)


@pytest.mark.asyncio
async def test_an_empty_table_passes(seeded):
    conn, notices = seeded
    await conn.execute("DELETE FROM visa_types")
    await conn.execute(FORWARD_TEXT)
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "forward", 0) and _said(notices, "rollback", 0)
    assert _skipped(notices) == sorted(CODES * 2)


@pytest.mark.asyncio
@pytest.mark.parametrize(("code", "column"), UNWRITTEN)
async def test_the_columns_that_are_not_written_are_never_written_nor_guarded(seeded, code, column):
    conn, notices = seeded
    await conn.execute(
        f"UPDATE visa_types SET {column} = ARRAY['changed by hand']::text[] WHERE code = $1::varchar",
        code,
    )
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 2) and _skipped(notices) == []
    after = await _state(conn)
    assert after[code][column] == ["changed by hand"]
    for c in CODES:
        written = set(FORWARD[c]["guard"])
        assert {k: v for k, v in after[c].items() if k not in written} == {
            k: v for k, v in before[c].items() if k not in written
        }, c
