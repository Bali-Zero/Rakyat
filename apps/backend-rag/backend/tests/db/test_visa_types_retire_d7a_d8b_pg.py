"""Migration 503 on a real Postgres: apply, second apply, an edited field, a missing row, rollback, and the route.

Everything runs inside ``db_tx``, which rolls back; the rows are put into their stored state first.
"""

from __future__ import annotations

import json

import pytest
import pytest_asyncio

from backend.app.routers import knowledge_visa as route
from backend.tests.db.test_visa_types_retire_d7a_d8b_sql import (
    COLUMNS,
    FORWARD_TEXT,
    IDS,
    NEW,
    OLD,
    ROLLBACK_TEXT,
)

CODES = list(IDS)
#: D7 and D8 are the bystanders: seeded like D7A and D8A, never written
ALL = [*CODES, "D7", "D8"]
EDITS = {
    "name": "'changed by hand'",
    "processing_time_normal": "'changed by hand'",
    "duration": "'changed by hand'",
    "cost_visa": "'changed by hand'",
    "metadata": "'{\"changed\": true}'::jsonb",
}


@pytest_asyncio.fixture
async def seeded(db_tx):
    notices = []
    db_tx.add_log_listener(lambda conn, msg: notices.append(msg.message))
    for code in ALL:
        old = OLD.get(code) or OLD[f"{code}A"]
        await db_tx.execute("DELETE FROM visa_types WHERE code = $1::varchar", code)
        await db_tx.execute(
            "INSERT INTO visa_types (code, name, requirements, restrictions, allowed_activities, benefits,"
            " processing_time_normal, duration, cost_visa, metadata, category, last_updated) VALUES"
            " ($1::varchar, $2::varchar, $3::text[], $4::text[], $5::text[], $6::text[], $7::varchar,"
            " $8::varchar, $9::varchar, $10::text::jsonb, 'Multiple Entry', '2020-01-01'::timestamptz)",
            code,
            *(old[c] for c in COLUMNS[:-1]),
            json.dumps(old["metadata"]),
        )
    return db_tx, notices


async def _state(conn):
    """Every column but last_updated, as the text Postgres writes: equal means equal byte for byte."""
    rows = await conn.fetch(
        "SELECT code, (to_jsonb(v) - 'last_updated')::text AS body FROM visa_types v"
        " WHERE code = ANY($1::text[])",
        ALL,
    )
    return {r["code"]: r["body"] for r in rows}


def _said(notices, mode, n):
    return any(f"503 {mode}: {n} of 4 rows changed" in x for x in notices)


def _skipped(notices):
    return sorted(n.split("row ")[1].split(" ")[0] for n in notices if "skipped" in n)


@pytest.mark.asyncio
async def test_apply_twice_roll_back_and_the_route_sees_four_retired_rows(seeded):
    conn, notices = seeded
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    after = await _state(conn)
    assert _said(notices, "forward", 4) and _skipped(notices) == []
    assert {c: after[c] for c in ("D7", "D8")} == {c: before[c] for c in ("D7", "D8")}
    for row in await conn.fetch("SELECT * FROM visa_types WHERE code = ANY($1::text[])", CODES):
        code = row["code"]
        assert route._is_retired(row["metadata"]), code
        new = {c: v for c, v in NEW[code].items() if c != "metadata"}
        assert {c: row[c] for c in new} == new, code
        stored = row["metadata"]
        stored = json.loads(stored) if isinstance(stored, str) else stored
        assert stored == NEW[code]["metadata"], code
        # served by code: no sentence of the decree is appended to a retired row
        served = route._to_response({**dict(row), "metadata": stored}, project_law=True)
        assert served.restrictions == [] and served.name == NEW[code]["name"], code
    notices.clear()
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 0) and _skipped(notices) == CODES
    assert await _state(conn) == after
    notices.clear()
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "rollback", 4) and await _state(conn) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("column", COLUMNS)
async def test_one_edited_field_keeps_the_whole_row_both_ways(seeded, column):
    conn, notices = seeded
    value = EDITS.get(column, "ARRAY['changed by hand']::text[]")
    edit = f"UPDATE visa_types SET {column} = {value} WHERE code = 'D7A'"
    before = await _state(conn)
    await conn.execute(edit)
    edited = (await _state(conn))["D7A"]
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 3) and _skipped(notices) == ["D7A"]
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "rollback", 3)
    assert await _state(conn) == {**before, "D7A": edited}
    # the same edit made after the migration (D8B): the rollback leaves that row and restores the others
    await conn.execute(FORWARD_TEXT)
    await conn.execute(edit.replace("'D7A'", "'D8B'"))
    hand = (await _state(conn))["D8B"]
    await conn.execute(ROLLBACK_TEXT)
    assert await _state(conn) == {**before, "D7A": edited, "D8B": hand}


@pytest.mark.asyncio
async def test_a_missing_row_and_an_empty_table_pass(seeded):
    conn, notices = seeded
    await conn.execute("DELETE FROM visa_types WHERE code = 'D8A'")
    await conn.execute(FORWARD_TEXT)
    assert _said(notices, "forward", 3) and _skipped(notices) == ["D8A"]
    await conn.execute("DELETE FROM visa_types")
    notices.clear()
    await conn.execute(FORWARD_TEXT)
    await conn.execute(ROLLBACK_TEXT)
    assert _said(notices, "forward", 0) and _said(notices, "rollback", 0)
    assert _skipped(notices) == sorted(CODES * 2)
