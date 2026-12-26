"""Migrations 504-509 on a real Postgres: apply, second apply, one edited field, a missing row, an empty table, rollback.

Everything runs inside ``db_tx``, which rolls back, on temporary tables that hide the real ones: only the columns that the files
read or write, one neighbour that must not move, and the stored values of production of 2026-12-25 (the guards of the files).
"""

from __future__ import annotations

import pytest

from backend.tests.db.test_visa_corrections_504_507_sql import FILES, ROWS, sections, updates

_TABLES = """
CREATE TEMP TABLE visa_types (code varchar, duration varchar, benefits text[], process_steps text[], cost_visa varchar,
    last_updated timestamptz DEFAULT '2020-01-01') ON COMMIT DROP;
CREATE TEMP TABLE practice_types (id serial, code varchar, base_price numeric(12, 2), description text,
    updated_at timestamp DEFAULT '2020-01-01') ON COMMIT DROP;
CREATE TEMP TABLE service_card_documents (practice_type_id integer, document_type varchar, active boolean DEFAULT true,
    client_text text) ON COMMIT DROP;
"""
#: every (file, row, guarded column)
FIELDS = [
    (number, code, column)
    for number in sorted(FILES)
    for code, row in updates(sections(number)[0]).items()
    for column in row["guard"]
]


async def _seed(conn, number: int, skip: str | None = None) -> list[str]:
    notices: list[str] = []
    conn.add_log_listener(lambda _conn, message: notices.append(message.message))
    await conn.execute(_TABLES)
    table, codes = ROWS[number]
    rows = updates(sections(number)[0])
    for code in codes:
        if code == skip:
            continue
        columns, values = ", ".join(rows[code]["guard"]), ", ".join(rows[code]["guard"].values())
        if table == "service_card_documents":
            await conn.execute(f"INSERT INTO practice_types (code) VALUES ('{code}')")
            for kind, active in (("passport", True), ("passport", False), ("photo", True)):
                await conn.execute(
                    f"INSERT INTO service_card_documents SELECT max(id), '{kind}', {active}, {values} FROM practice_types"
                )
        else:
            await conn.execute(f"INSERT INTO {table} (code, {columns}) VALUES ('{code}', {values})")
    if table != "service_card_documents":
        any_row = rows[codes[0]]["guard"]
        await conn.execute(
            f"INSERT INTO {table} (code, {', '.join(any_row)}) VALUES ('neighbour', {', '.join(any_row.values())})"
        )
    return notices


async def _state(conn, number: int) -> dict[tuple, dict]:
    """The rows without their stamp; a card row is named by its service, its document and whether it is active."""
    if ROWS[number][0] == "service_card_documents":
        rows = await conn.fetch(
            "SELECT p.code, d.document_type, d.active, d.client_text FROM service_card_documents d"
            " JOIN practice_types p ON p.id = d.practice_type_id"
        )
        return {(r["code"], r["document_type"], r["active"]): {"client_text": r["client_text"]} for r in rows}
    rows = await conn.fetch(f"SELECT * FROM {ROWS[number][0]}")
    return {(r["code"],): {k: v for k, v in r.items() if k not in ("id", "last_updated", "updated_at")} for r in rows}


def _said(notices: list[str], number: int, mode: str, changed: int) -> bool:
    return f"{number} {mode}: {changed} of {len(ROWS[number][1])} rows changed" in notices


@pytest.mark.asyncio
@pytest.mark.parametrize("number", sorted(FILES))
async def test_apply_twice_and_roll_back(db_tx, number: int) -> None:
    notices = await _seed(db_tx, number)
    forward, rollback = sections(number)
    codes, before = ROWS[number][1], await _state(db_tx, number)
    await db_tx.execute(forward)
    after = await _state(db_tx, number)
    moved = {key for key in before if before[key] != after[key]}
    card = ROWS[number][0] == "service_card_documents"
    assert moved == {(code, "passport", True) if card else (code,) for code in codes}
    assert _said(notices, number, "forward", len(codes))
    await db_tx.execute(forward)
    assert _said(notices, number, "forward", 0) and await _state(db_tx, number) == after
    await db_tx.execute(rollback)
    assert _said(notices, number, "rollback", len(codes)) and await _state(db_tx, number) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(("number", "code", "column"), FIELDS)
async def test_one_edited_field_keeps_the_whole_row(db_tx, number: int, code: str, column: str) -> None:
    notices = await _seed(db_tx, number)
    value = {"base_price": "1", "benefits": "ARRAY['by hand']", "process_steps": "ARRAY['by hand']"}.get(column, "'by hand'")
    if ROWS[number][0] == "service_card_documents":
        where = f"practice_type_id = (SELECT id FROM practice_types WHERE code = '{code}')"
    else:
        where = f"code = '{code}'"
    await db_tx.execute(f"UPDATE {ROWS[number][0]} SET {column} = {value} WHERE {where}")
    edited = {k: v for k, v in (await _state(db_tx, number)).items() if k[0] == code}
    await db_tx.execute(sections(number)[0])
    assert {k: v for k, v in (await _state(db_tx, number)).items() if k[0] == code} == edited
    assert _said(notices, number, "forward", len(ROWS[number][1]) - 1)
    assert [n.split("row ")[1].split(" ")[0] for n in notices if "skipped" in n] == [code]


@pytest.mark.asyncio
@pytest.mark.parametrize("number", sorted(FILES))
async def test_a_missing_row_and_an_empty_table_do_not_stop_the_deploy(db_tx, number: int) -> None:
    code = ROWS[number][1][0]
    notices = await _seed(db_tx, number, skip=code)
    await db_tx.execute(sections(number)[0])
    assert _said(notices, number, "forward", len(ROWS[number][1]) - 1)
    await db_tx.execute(f"DELETE FROM {ROWS[number][0]}")
    await db_tx.execute(sections(number)[0])
    assert _said(notices, number, "forward", 0)
