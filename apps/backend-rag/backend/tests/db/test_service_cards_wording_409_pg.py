"""Service cards, wording corrections on a real Postgres: migration 409 executed (not parsed) on top
of 396, 405, 406 and 408 in a scratch schema, compared with the reviewed list and, for everything it
does not name, with what the cards held before.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.app.core.config import settings
from backend.services.crm.service_cards import seed_required_documents_from_card

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
FIXTURES = BACKEND / "tests" / "unit" / "services" / "crm" / "fixtures"
MARK = "-- === ROLLBACK ==="
SCHEMA = "zz_cards_wording_409"
FIELDS = ("label", "client_text", "condition_text")
# The columns the seeder writes, in a table of the scratch schema: the seeder finds it first.
SLOTS_DDL = f"""
CREATE TABLE {SCHEMA}.practice_required_documents (
    id serial PRIMARY KEY,
    practice_id integer NOT NULL,
    document_type varchar(50) NOT NULL,
    document_label varchar(100) NOT NULL,
    description text,
    is_required boolean DEFAULT true,
    status varchar(20) DEFAULT 'pending',
    created_by varchar(255),
    UNIQUE (practice_id, document_type)
)
"""
MIGRATION_409 = "409_service_cards_wording.sql"


def _halves(name: str) -> tuple[str, str]:
    forward, rollback = (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)
    return forward, rollback


SEED = json.loads((FIXTURES / "visa_cards_seed.json").read_text(encoding="utf-8"))["cards"]
ROWS = json.loads((FIXTURES / "visa_cards_wording_409.json").read_text(encoding="utf-8"))["rows"]


async def _after_408(conn, *, without: str | None = None) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(
        "CREATE TABLE practice_types (id serial PRIMARY KEY, code varchar UNIQUE, is_active boolean)"
    )
    await conn.executemany(
        f"INSERT INTO {SCHEMA}.practice_types (code, is_active) VALUES ($1, true)",
        [(c["code"],) for c in SEED if c["code"] != without],
    )
    for name in (
        "396_service_cards.sql",
        "405_service_cards_held_batch_1.sql",
        "406_service_cards_batch_1_followup.sql",
        "408_service_cards_held_batch_2.sql",
    ):
        await conn.execute(_halves(name)[0])


async def _state(conn) -> dict:
    """Every card row and every document row of the scratch schema, every column, by key."""
    cards = {
        r["code"]: dict(r)
        for r in await conn.fetch(
            f"SELECT pt.code, sc.* FROM {SCHEMA}.service_cards sc "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = sc.practice_type_id"
        )
    }
    documents = {
        (r["code"], r["document_type"]): dict(r)
        for r in await conn.fetch(
            f"SELECT pt.code, d.* FROM {SCHEMA}.service_card_documents d "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id"
        )
    }
    return {"cards": cards, "documents": documents}


def _expected(before: dict, rows: list[dict], side: str = "new") -> dict:
    """The documents of a state with the listed rows holding their `side` words."""
    documents = {key: dict(row) for key, row in before["documents"].items()}
    for row in rows:
        documents[(row["code"], row["document_type"])].update(row[side])
    return documents


def _key(row: dict) -> tuple[str, str]:
    return row["code"], row["document_type"]


@pytest.mark.asyncio
async def test_the_listed_rows_change_in_their_words_and_nothing_else_moves(db_tx) -> None:
    await _after_408(db_tx)
    before = await _state(db_tx)
    for row in ROWS:
        assert {k: before["documents"][_key(row)][k] for k in FIELDS} == row["old"], _key(row)
    await db_tx.execute(_halves(MIGRATION_409)[0])
    after = await _state(db_tx)
    assert after["cards"] == before["cards"]
    assert after["documents"] == _expected(before, ROWS)
    assert sum(1 for k, r in after["documents"].items() if r != before["documents"][k]) == 57


@pytest.mark.asyncio
async def test_the_rollback_restores_the_state_before_exactly(db_tx) -> None:
    await _after_408(db_tx)
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_409)
    await db_tx.execute(forward)
    assert await _state(db_tx) != before
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_the_forward_half_is_idempotent_and_survives_a_round_trip(db_tx) -> None:
    await _after_408(db_tx)
    forward, rollback = _halves(MIGRATION_409)
    await db_tx.execute(forward)
    once = await _state(db_tx)
    await db_tx.execute(forward)
    assert await _state(db_tx) == once
    await db_tx.execute(rollback)
    await db_tx.execute(forward)
    assert await _state(db_tx) == once


@pytest.mark.asyncio
async def test_a_row_someone_edited_is_left_alone_in_both_directions(db_tx) -> None:
    await _after_408(db_tx)
    edited = ROWS[0]
    await db_tx.execute(
        f"UPDATE {SCHEMA}.service_card_documents d SET client_text = 'Edited by hand.' "
        f"FROM {SCHEMA}.practice_types pt WHERE pt.id = d.practice_type_id "
        f"AND pt.code = $1 AND d.document_type = $2",
        edited["code"],
        edited["document_type"],
    )
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_409)
    await db_tx.execute(forward)
    after = await _state(db_tx)
    assert after["documents"][_key(edited)] == before["documents"][_key(edited)]
    assert after["documents"] == _expected(before, ROWS[1:])
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_a_reviewer_row_is_never_touched_even_on_a_target_key(db_tx) -> None:
    await _after_408(db_tx)
    # A reviewer's row cannot sit under a key the card already lists, so two cases: a row under
    # another key (the key never matches), and, on a card whose listed row is gone, a row under
    # the target key holding the OLD words, which the guards alone would match.
    target, other = ROWS[0], ROWS[1]
    assert target["code"] != other["code"]
    insert = (
        f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, label, "
        f"client_text, provider, condition_text, reuse, source, source_request_id, sort_order, "
        f"active, created_by) "
        f"SELECT id, $2, $3, $4, 'client', $5, 'fresh', 'request', 7, 100, true, 'reviewer' "
        f"FROM {SCHEMA}.practice_types WHERE code = $1"
    )
    await db_tx.execute(
        f"DELETE FROM {SCHEMA}.service_card_documents d USING {SCHEMA}.practice_types pt "
        f"WHERE pt.id = d.practice_type_id AND pt.code = $1 AND d.document_type = $2",
        target["code"],
        target["document_type"],
    )
    await db_tx.execute(insert, target["code"], target["document_type"], *target["old"].values())
    await db_tx.execute(insert, other["code"], "zz_request_copy", *other["old"].values())
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_409)
    await db_tx.execute(forward)
    after = await _state(db_tx)
    assert after["documents"][_key(target)] == before["documents"][_key(target)]
    assert (
        after["documents"][(other["code"], "zz_request_copy")]
        == (before["documents"][(other["code"], "zz_request_copy")])
    )
    assert after["documents"] == _expected(before, ROWS[1:])
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_a_code_absent_from_the_database_changes_nothing_and_does_not_fail(db_tx) -> None:
    absent = ROWS[0]["code"]
    await _after_408(db_tx, without=absent)
    before = await _state(db_tx)
    listed = [r for r in ROWS if r["code"] != absent]
    assert 0 < len(listed) < len(ROWS)
    forward, rollback = _halves(MIGRATION_409)
    await db_tx.execute(forward)
    after = await _state(db_tx)
    assert after["cards"] == before["cards"]
    assert after["documents"] == _expected(before, listed)
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_a_new_practice_is_seeded_with_the_new_words_of_the_touched_rows(
    db_tx, monkeypatch
) -> None:
    await _after_408(db_tx)
    await db_tx.execute(_halves(MIGRATION_409)[0])
    await db_tx.execute(SLOTS_DDL)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")
    state = await _state(db_tx)
    always = [
        r
        for r in ROWS
        if r["new"]["condition_text"] is None and state["cards"][r["code"]]["active"]
    ]
    codes = list(dict.fromkeys(r["code"] for r in always))[:2]
    assert len(codes) == 2
    types = {
        r["code"]: r["id"]
        for r in await db_tx.fetch(f"SELECT id, code FROM {SCHEMA}.practice_types")
    }
    for practice_id, code in enumerate(codes, 1):
        await seed_required_documents_from_card(db_tx, practice_id, types[code], "staff")
        slots = {
            r["document_type"]: (r["document_label"], r["description"])
            for r in await db_tx.fetch(
                f"SELECT * FROM {SCHEMA}.practice_required_documents WHERE practice_id = $1",
                practice_id,
            )
        }
        touched = [r for r in always if r["code"] == code]
        assert touched
        for row in touched:
            assert slots[row["document_type"]] == (
                row["new"]["label"],
                row["new"]["client_text"],
            ), (code, row["document_type"])
