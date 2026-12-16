"""Migration 489 on a real Postgres: apply, second apply, a row changed by someone else, a missing row, rollback.

Everything runs inside ``db_tx``, which rolls back. The 15 rows are put into their stored state (the guarded old
values) first, so the test does not depend on what the database held. Columns the migration does not write carry
marker values and must come out untouched. No client data is involved.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

from backend.tests.db.test_visa_types_proved_fields_sql import (
    FORWARD,
    FORWARD_TEXT,
    MULTI,
    ROLLBACK_TEXT,
)

TEXT_COLS = ("name", "benefits", "allowed_activities", "restrictions", "requirements")
OTHER = (
    "category",
    "duration",
    "extensions",
    "total_stay",
    "cost_visa",
    "cost_extension",
    "processing_time_normal",
    "processing_time_express",
    "process_steps",
    "tips",
    "metadata",
)
CODES = sorted(FORWARD)


async def _seed_old(conn):
    for code, entry in FORWARD.items():
        await conn.execute("DELETE FROM visa_types WHERE code = $1::varchar", code)
        old = {c: entry["guard"].get(c) for c in TEXT_COLS}
        await conn.execute(
            "INSERT INTO visa_types (code, name, benefits, allowed_activities, restrictions, requirements,"
            " category, duration, extensions, total_stay, cost_visa, cost_extension, processing_time_normal,"
            " processing_time_express, process_steps, tips, metadata)"
            " VALUES ($1::varchar, COALESCE($2::varchar, $1::text || ' - marker'),"
            " COALESCE($3, ARRAY['marker benefit']::text[]),"
            " COALESCE($4, ARRAY['marker activity']::text[]), COALESCE($5, ARRAY['marker restriction']::text[]),"
            " COALESCE($6, ARRAY['marker requirement']::text[]),"
            " 'marker category', 'marker duration', 'marker extensions', 'marker stay', 'marker cost',"
            " 'marker extension cost', 'marker normal', 'marker express', ARRAY['marker step']::text[],"
            " ARRAY['marker tip']::text[], '{\"marker\": true}'::jsonb)",
            code,
            old["name"],
            old["benefits"],
            old["allowed_activities"],
            old["restrictions"],
            old["requirements"],
        )


async def _row(conn, code):
    cols = ", ".join(TEXT_COLS + OTHER)
    return dict(await conn.fetchrow(f"SELECT {cols} FROM visa_types WHERE code = $1", code))


async def _state(conn, codes=CODES):
    return {c: await _row(conn, c) for c in codes}


@pytest_asyncio.fixture
async def seeded(db_tx):
    notices = []
    db_tx.add_log_listener(lambda conn, msg: notices.append(msg.message))
    await _seed_old(db_tx)
    return db_tx, notices


def _skipped(notices):
    return sorted(n.split("row ")[1].split(" ")[0] for n in notices if "skipped" in n)


@pytest.mark.asyncio
async def test_apply_changes_15_rows_second_apply_changes_none_rollback_restores(seeded):
    conn, notices = seeded
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    assert any("489 forward: 15 of 15 rows changed" in n for n in notices)
    assert _skipped(notices) == []
    after = await _state(conn)
    for code, entry in FORWARD.items():
        for col, value in entry["set"].items():
            if col != "last_updated":
                assert after[code][col] == value, (code, col)
        # Everything else in the row is untouched: the other text columns and every marker column.
        for col in (set(TEXT_COLS) - set(entry["set"])) | set(OTHER):
            assert after[code][col] == before[code][col], (code, col)
    notices.clear()
    await conn.execute(FORWARD_TEXT)
    assert any("489 forward: 0 of 15 rows changed" in n for n in notices)
    assert _skipped(notices) == CODES
    assert await _state(conn) == after
    notices.clear()
    await conn.execute(ROLLBACK_TEXT)
    assert any("489 rollback: 15 of 15 rows changed" in n for n in notices)
    assert await _state(conn) == before


@pytest.mark.asyncio
async def test_a_row_edited_by_somebody_else_is_left_alone_and_the_other_14_change(seeded):
    conn, notices = seeded
    await conn.execute(
        "UPDATE visa_types SET benefits = ARRAY['changed by hand']::text[] WHERE code = 'E26'"
    )
    await conn.execute(FORWARD_TEXT)
    assert any("489 forward: 14 of 15 rows changed" in n for n in notices)
    assert _skipped(notices) == ["E26"]
    assert (await _row(conn, "E26"))["benefits"] == ["changed by hand"]
    assert (await _row(conn, "E29"))["benefits"] == FORWARD["E29"]["set"]["benefits"]


@pytest.mark.asyncio
async def test_a_missing_row_is_skipped(seeded):
    conn, notices = seeded
    await conn.execute("DELETE FROM visa_types WHERE code = 'C7C'")
    await conn.execute(FORWARD_TEXT)
    assert any("489 forward: 14 of 15 rows changed" in n for n in notices)
    assert _skipped(notices) == ["C7C"]
    assert (await _row(conn, "C11"))["restrictions"] == FORWARD["C11"]["set"]["restrictions"]


@pytest.mark.asyncio
async def test_an_empty_visa_types_table_passes(seeded):
    conn, notices = seeded
    await conn.execute("DELETE FROM visa_types")
    await conn.execute(FORWARD_TEXT)
    await conn.execute(ROLLBACK_TEXT)
    assert any("489 forward: 0 of 15 rows changed" in n for n in notices)
    assert any("489 rollback: 0 of 15 rows changed" in n for n in notices)
    assert await conn.fetchval("SELECT count(*) FROM visa_types") == 0


@pytest.mark.asyncio
async def test_rollback_restores_the_changed_rows_and_leaves_an_edited_one(seeded):
    conn, notices = seeded
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    await conn.execute(
        "UPDATE visa_types SET restrictions = ARRAY['later edit']::text[] WHERE code = 'C11'"
    )
    notices.clear()
    await conn.execute(ROLLBACK_TEXT)
    assert any("489 rollback: 14 of 15 rows changed" in n for n in notices)
    assert _skipped(notices) == ["C11"]
    assert (await _row(conn, "C11"))["restrictions"] == ["later edit"]
    after = await _state(conn)
    for code in CODES:
        if code != "C11":
            assert after[code] == before[code], code


def _other_hands(col):
    """A value that is neither the stored one nor the new one: somebody else changed this field only."""
    return "changed by hand" if col == "name" else ["changed by hand"]


async def _edit(conn, code, col):
    if col == "name":
        await conn.execute(
            "UPDATE visa_types SET name = 'changed by hand' WHERE code = $1::varchar", code
        )
    else:
        await conn.execute(
            f"UPDATE visa_types SET {col} = ARRAY['changed by hand']::text[] WHERE code = $1::varchar",
            code,
        )


FIELDS = [(code, col) for code, cols in sorted(MULTI.items()) for col in cols]


@pytest.mark.asyncio
@pytest.mark.parametrize(("code", "col"), FIELDS)
async def test_one_field_changed_by_somebody_else_leaves_the_whole_row_alone_forward(
    seeded, code, col
):
    """Each guarded field of a row with several holds the row on its own: a guard that lets the row pass when
    only one of its fields is still the stored one would overwrite the edit of the other hand."""
    conn, notices = seeded
    await _edit(conn, code, col)
    edited = await _row(conn, code)
    assert edited[col] == _other_hands(col)
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    assert any("489 forward: 14 of 15 rows changed" in n for n in notices)
    assert _skipped(notices) == [code]
    assert await _row(conn, code) == edited
    after = await _state(conn)
    for other in CODES:
        if other != code:
            for c, v in FORWARD[other]["set"].items():
                if c != "last_updated":
                    assert after[other][c] == v, (other, c)
        else:
            assert after[other] == before[other]


@pytest.mark.asyncio
@pytest.mark.parametrize(("code", "col"), FIELDS)
async def test_one_field_changed_by_somebody_else_leaves_the_whole_row_alone_in_the_rollback(
    seeded, code, col
):
    conn, notices = seeded
    before = await _state(conn)
    await conn.execute(FORWARD_TEXT)
    await _edit(conn, code, col)
    edited = await _row(conn, code)
    assert edited[col] == _other_hands(col)
    assert edited != before[code]
    notices.clear()
    await conn.execute(ROLLBACK_TEXT)
    assert any("489 rollback: 14 of 15 rows changed" in n for n in notices)
    assert _skipped(notices) == [code]
    assert await _row(conn, code) == edited
    after = await _state(conn)
    for other in CODES:
        if other != code:
            assert after[other] == before[other], other
