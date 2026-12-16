"""Migration 491 on a real Postgres: apply, second apply, an edited field, a missing row, an empty table, rollback.

Everything runs inside ``db_tx``, which rolls back; the rows are put into their stored state first.
"""

from __future__ import annotations

import json

import pytest
import pytest_asyncio

from backend.tests.db.test_visa_types_texts_of_another_visa_sql import (
    FORWARD,
    FORWARD_TEXT,
    ROLLBACK_TEXT,
)

CODES = sorted(FORWARD)
LISTS = ("benefits", "allowed_activities", "restrictions", "requirements")
COLUMNS = (
    "name",
    *LISTS,
    "category",
    "duration",
    "extensions",
    "total_stay",
    "cost_visa",
    "process_steps",
    "metadata",
)
#: every (row, written field): an edit of one field alone must keep the whole row as it is
FIELDS = [(c, f) for c in CODES for f in FORWARD[c]["guard"]]


@pytest_asyncio.fixture
async def seeded(db_tx):
    notices = []
    db_tx.add_log_listener(lambda conn, msg: notices.append(msg.message))
    for code in CODES:
        old = FORWARD[code]["guard"]
        await db_tx.execute("DELETE FROM visa_types WHERE code = $1::varchar", code)
        await db_tx.execute(
            "INSERT INTO visa_types (code, name, benefits, allowed_activities, restrictions, requirements, category,"
            " duration, extensions, total_stay, cost_visa, process_steps, metadata) VALUES ($1::varchar, $2::varchar, $3::text[],"
            " $4::text[], $5::text[], $6::text[], 'marker', 'marker', 'marker', 'marker', 'marker',"
            " ARRAY['marker']::text[], jsonb_build_object('purpose', 'Training Instructor', 'marker', true))",
            code,
            old.get("name", f"{code} - marker"),
            *(old.get(c, ["marker"]) for c in LISTS),
        )
    return db_tx, notices


async def _state(conn):
    rows = await conn.fetch(
        f"SELECT code, {', '.join(COLUMNS)} FROM visa_types WHERE code = ANY($1::text[])", CODES
    )
    state = {r["code"]: dict(r) for r in rows}
    for row in state.values():
        if isinstance(row["metadata"], str):
            row["metadata"] = json.loads(row["metadata"])
    return state


def _skipped(notices):
    return sorted(n.split("row ")[1].split(" ")[0] for n in notices if "skipped" in n)


def _said(notices, mode, n):
    return any(f"491 {mode}: {n} of 26 rows changed" in x for x in notices)


@pytest.mark.asyncio
async def test_apply_twice_and_roll_back(seeded):
    conn, notices = seeded
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    after = await _state(conn)
    assert _said(notices, "forward", 26) and _skipped(notices) == []
    for code in CODES:
        new = {c: v for c, v in FORWARD[code]["set"].items() if c != "last_updated"}
        if code == "C21":
            new["metadata"] = {"purpose": "Court Summons", "marker": True}
        assert after[code] == {**before[code], **new}, code
    notices.clear()
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 0) and _skipped(notices) == CODES
    assert await _state(conn) == after
    notices.clear()
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "rollback", 26) and await _state(conn) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(("code", "column"), FIELDS)
async def test_one_edited_field_keeps_the_whole_row_both_ways(seeded, code, column):
    conn, notices = seeded
    before = await _state(conn)
    value = "'changed by hand'" if column == "name" else "ARRAY['changed by hand']::text[]"
    edit = f"UPDATE visa_types SET {column} = {value} WHERE code = $1::varchar"
    await conn.execute(edit, code)
    edited = (await _state(conn))[code]
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 25) and _skipped(notices) == [code]
    assert (await _state(conn))[code] == edited
    notices.clear()
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "rollback", 25) and _skipped(notices) == [code]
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
async def test_an_edited_purpose_keeps_the_whole_row_of_c21(seeded):
    conn, notices = seeded
    await conn.execute(
        "UPDATE visa_types SET metadata = jsonb_set(metadata, '{purpose}', to_jsonb('by hand'::text)) WHERE code = 'C21'"
    )
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 25) and _skipped(notices) == ["C21"]
    assert (await _state(conn))["C21"] == before["C21"]


@pytest.mark.asyncio
async def test_a_missing_row_and_an_empty_table_pass(seeded):
    conn, notices = seeded
    await conn.execute("DELETE FROM visa_types WHERE code = 'E33E'")
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 25) and _skipped(notices) == ["E33E"]
    await conn.execute("DELETE FROM visa_types")
    notices.clear()
    await conn.execute(FORWARD_TEXT)
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "forward", 0) and _said(notices, "rollback", 0)
