"""Service cards, company block follow-up on a real Postgres: migration 416 executed (not parsed) on
top of 396, 405, 406, 408, 409, 411 and 414 in a scratch schema, compared with the reviewed list and,
for everything it does not name, with what the cards held before.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.app.core.config import settings
from backend.services.crm.card_documents import card_documents_for_practice
from backend.services.crm.service_cards import seed_required_documents_from_card

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
FIXTURES = BACKEND / "tests" / "unit" / "services" / "crm" / "fixtures"
MARK = "-- === ROLLBACK ==="
SCHEMA = "zz_cards_followup_416"
M416 = "416_service_cards_company_followup.sql"
EARLIER_MIGRATIONS = (
    "396_service_cards.sql",
    "405_service_cards_held_batch_1.sql",
    "406_service_cards_batch_1_followup.sql",
    "408_service_cards_held_batch_2.sql",
    "409_service_cards_wording.sql",
    "411_service_cards_batch_3.sql",
    "414_service_cards_company.sql",
)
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
# The offers read practices; the scratch practice_types shadows the public one, so practices is
# scratch too.
PRACTICES_DDL = f"""
CREATE TABLE {SCHEMA}.practices (
    id integer PRIMARY KEY, status text, practice_type_id integer
)
"""


def _cards(name: str) -> list[dict]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]


ROWS = json.loads((FIXTURES / "company_cards_followup_416.json").read_text(encoding="utf-8"))[
    "rows"
]
ADDS = [r for r in ROWS if r["kind"] == "add"]
REWORDS = [r for r in ROWS if r["kind"] == "reword"]
SEED = _cards("visa_cards_seed.json")
BATCH3_CODES = [c["code"] for c in _cards("visa_cards_batch3.json")]
BATCH = {c["code"]: c for c in _cards("company_cards_batch4.json")}
HOTEL, VILLA = "company_sls_hotel", "company_sls_villa"
REVISION, AKTA = "company_revision", "company_revision_akta"
RESOLUTION = "shareholders_resolution"
HOTEL_KEY = "food_handler_health_briefing_letter"
ADD_FIELDS = ("label", "client_text", "provider", "condition_text", "reuse", "source", "active")
STATE_FIELDS = ("label", "client_text", "condition_text", "active")


def _halves(name: str) -> tuple[str, str]:
    forward, rollback = (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)
    return forward, rollback


def _forward_parts() -> tuple[str, str]:
    forward = _halves(M416)[0]
    cut = forward.index("UPDATE service_card_documents d\nSET")
    return forward[:cut], forward[cut:]


def _key(row: dict) -> tuple[str, str]:
    return row["code"], row["document_type"]


async def _after_414(conn, *, without: str | None = None) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(
        "CREATE TABLE practice_types (id serial PRIMARY KEY, code varchar UNIQUE, is_active boolean)"
    )
    codes = [c["code"] for c in SEED] + BATCH3_CODES + list(BATCH)
    await conn.executemany(
        f"INSERT INTO {SCHEMA}.practice_types (code, is_active) VALUES ($1, true)",
        [(code,) for code in codes if code != without],
    )
    for name in EARLIER_MIGRATIONS:
        await conn.execute(_halves(name)[0])


async def _docs(conn) -> dict[tuple[str, str], dict]:
    """Every column of every card row, by (code, document_type)."""
    rows = await conn.fetch(
        f"SELECT pt.code, d.* FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id"
    )
    return {_key(dict(r)): dict(r) for r in rows}


async def _cards_snapshot(conn) -> list[tuple]:
    rows = await conn.fetch(f"SELECT * FROM {SCHEMA}.service_cards ORDER BY practice_type_id")
    return [tuple(r.values()) for r in rows]


async def _state(conn) -> tuple[dict, list]:
    return await _docs(conn), await _cards_snapshot(conn)


def _with_rewords(before: dict, rows: list[dict]) -> dict:
    documents = {key: dict(row) for key, row in before.items()}
    for row in rows:
        documents[_key(row)].update(row["new"])
    return documents


async def _edit(conn, code: str, document_type: str, **columns) -> None:
    for column, value in columns.items():
        await conn.execute(
            f"UPDATE {SCHEMA}.service_card_documents d SET {column} = $3 "
            f"FROM {SCHEMA}.practice_types pt WHERE pt.id = d.practice_type_id "
            f"AND pt.code = $1 AND d.document_type = $2",
            code,
            document_type,
            value,
        )


async def _insert_row(
    conn, code: str, document_type: str, values: dict, *, source: str, created_by: str
) -> None:
    await conn.execute(
        f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, label, "
        f"client_text, provider, condition_text, reuse, source, source_request_id, sort_order, "
        f"active, created_by) "
        f"SELECT id, $2, $3, $4, $5, $6, $7, $8, $9, 50, $10, $11 "
        f"FROM {SCHEMA}.practice_types WHERE code = $1",
        code,
        document_type,
        values["label"],
        values["client_text"],
        values["provider"],
        values["condition_text"],
        values["reuse"],
        source,
        7 if source == "request" else None,
        values["active"],
        created_by,
    )


async def _delete_row(conn, code: str, document_type: str) -> None:
    await conn.execute(
        f"DELETE FROM {SCHEMA}.service_card_documents d USING {SCHEMA}.practice_types pt "
        f"WHERE pt.id = d.practice_type_id AND pt.code = $1 AND d.document_type = $2",
        code,
        document_type,
    )


def _held(row: dict, **changes) -> dict:
    """A card row holding the words of an added row of the list, as one a person could write."""
    return {**row["new"], **changes}


# ------------------------------------------------------------------ the migration


@pytest.mark.asyncio
async def test_a_the_four_rows_are_added_the_two_reworded_and_nothing_else_moves(db_tx) -> None:
    await _after_414(db_tx)
    before_docs, before_cards = await _state(db_tx)
    for row in REWORDS:
        current = before_docs[_key(row)]
        assert {k: current[k] for k in STATE_FIELDS} == row["old"], _key(row)
    for row in ADDS:
        assert _key(row) not in before_docs
        assert len([k for k in before_docs if k[0] == row["code"]]) == 8
    await db_tx.execute(_halves(M416)[0])
    after_docs, after_cards = await _state(db_tx)
    assert after_cards == before_cards
    for row in ADDS:
        got = after_docs[_key(row)]
        assert {k: got[k] for k in ADD_FIELDS} == row["new"], _key(row)
        assert got["sort_order"] == row["sort_order"] and got["sort_order"] in (9, 10)
        assert got["created_by"] == "migration_416" and got["source_request_id"] is None
    assert {k: v for k, v in after_docs.items() if k not in {_key(r) for r in ADDS}} == (
        _with_rewords(before_docs, REWORDS)
    )
    for row in REWORDS:
        got = after_docs[_key(row)]
        assert {k: got[k] for k in STATE_FIELDS} == row["new"], _key(row)
        assert got["created_by"] == "migration_414"
    assert len(after_docs) == len(before_docs) + 4


@pytest.mark.asyncio
async def test_b_the_rollback_after_the_forward_half_restores_the_state_before(db_tx) -> None:
    await _after_414(db_tx)
    before = await _state(db_tx)
    forward, rollback = _halves(M416)
    await db_tx.execute(forward)
    assert await _state(db_tx) != before
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_c_the_forward_half_twice_inserts_and_updates_nothing_the_second_time(db_tx) -> None:
    await _after_414(db_tx)
    insert, update = _forward_parts()
    assert await db_tx.execute(insert) == "INSERT 0 4"
    assert await db_tx.execute(update) == "UPDATE 2"
    once = await _state(db_tx)
    assert await db_tx.execute(insert) == "INSERT 0 0"
    assert await db_tx.execute(update) == "UPDATE 0"
    assert await _state(db_tx) == once
    await db_tx.execute(_halves(M416)[1])
    await db_tx.execute(_halves(M416)[0])
    # The four rows come back under new ids: everything else is compared by value.
    again_docs, again_cards = await _state(db_tx)
    assert again_cards == once[1]
    assert {k: {c: v for c, v in r.items() if c != "id"} for k, r in again_docs.items()} == {
        k: {c: v for c, v in r.items() if c != "id"} for k, r in once[0].items()
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "created_by", ["someone", "migration_416"], ids=["other_hand", "same_name"]
)
async def test_d_a_key_already_on_the_card_is_left_as_it_is_both_ways(db_tx, created_by) -> None:
    await _after_414(db_tx)
    target = next(r for r in ADDS if r["document_type"] == HOTEL_KEY and r["code"] == HOTEL)
    other_words = {**target["new"], "label": "Other label", "client_text": "Other words."}
    await _insert_row(db_tx, *_key(target), other_words, source="house", created_by=created_by)
    before = await _state(db_tx)
    forward, rollback = _halves(M416)
    await db_tx.execute(forward)
    after_docs, _ = await _state(db_tx)
    assert after_docs[_key(target)] == before[0][_key(target)]
    others = [r for r in ADDS if r is not target]
    assert len(others) == 3 and all(_key(r) in after_docs for r in others)
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_d_a_row_with_the_inserted_words_written_by_someone_else_survives_the_rollback(
    db_tx,
) -> None:
    await _after_414(db_tx)
    target = next(r for r in ADDS if r["code"] == VILLA)
    await _insert_row(db_tx, *_key(target), _held(target), source="official", created_by="someone")
    before = await _state(db_tx)
    forward, rollback = _halves(M416)
    await db_tx.execute(forward)
    assert (await _docs(db_tx))[_key(target)] == before[0][_key(target)]
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_e_a_reviewer_row_on_an_added_key_and_on_the_resolution_is_never_touched(
    db_tx,
) -> None:
    await _after_414(db_tx)
    added = next(r for r in ADDS if r["code"] == HOTEL)
    resolution = next(r for r in REWORDS if r["code"] == REVISION)
    await _insert_row(
        db_tx,
        *_key(added),
        _held(added, label="Reviewer label", client_text="Reviewer text."),
        source="request",
        created_by="reviewer",
    )
    await _delete_row(db_tx, *_key(resolution))
    await _insert_row(
        db_tx,
        *_key(resolution),
        {**resolution["old"], "provider": "us", "reuse": "fresh"},
        source="request",
        created_by="reviewer",
    )
    before = await _state(db_tx)
    forward, rollback = _halves(M416)
    await db_tx.execute(forward)
    after_docs, _ = await _state(db_tx)
    assert after_docs[_key(added)] == before[0][_key(added)]
    assert after_docs[_key(resolution)] == before[0][_key(resolution)]
    assert after_docs[(AKTA, RESOLUTION)]["label"] == resolution["new"]["label"]
    assert len(after_docs) == len(before[0]) + 3
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_e_a_row_that_becomes_a_reviewer_row_after_the_forward_half_survives_the_rollback(
    db_tx,
) -> None:
    await _after_414(db_tx)
    before_docs, before_cards = await _state(db_tx)
    await db_tx.execute(_halves(M416)[0])
    added = ADDS[0]
    await _edit(db_tx, *_key(added), source="request")
    await _edit(db_tx, AKTA, RESOLUTION, source="request")
    held = await _docs(db_tx)
    await db_tx.execute(_halves(M416)[1])
    after = await _docs(db_tx)
    expected = {k: dict(v) for k, v in before_docs.items()}
    expected[_key(added)] = held[_key(added)]
    expected[(AKTA, RESOLUTION)] = held[(AKTA, RESOLUTION)]
    assert after == expected
    assert await _cards_snapshot(db_tx) == before_cards


EDITS = (
    ("label", "Edited label"),
    ("client_text", "Edited by hand."),
    ("condition_text", "only when edited by hand"),
    ("active", False),
)


@pytest.mark.asyncio
@pytest.mark.parametrize(("column", "value"), EDITS, ids=[e[0] for e in EDITS])
async def test_f_a_resolution_edited_before_the_forward_half_is_left_alone(
    db_tx, column, value
) -> None:
    await _after_414(db_tx)
    await _edit(db_tx, REVISION, RESOLUTION, **{column: value})
    before = await _state(db_tx)
    forward, rollback = _halves(M416)
    await db_tx.execute(forward)
    after_docs, _ = await _state(db_tx)
    assert after_docs[(REVISION, RESOLUTION)] == before[0][(REVISION, RESOLUTION)]
    akta = next(r for r in REWORDS if r["code"] == AKTA)
    assert {k: after_docs[_key(akta)][k] for k in STATE_FIELDS} == akta["new"]
    assert all(_key(r) in after_docs for r in ADDS)
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_f_a_resolution_edited_between_the_forward_half_and_the_rollback_is_left_alone(
    db_tx,
) -> None:
    await _after_414(db_tx)
    before_docs, before_cards = await _state(db_tx)
    await db_tx.execute(_halves(M416)[0])
    await _edit(db_tx, AKTA, RESOLUTION, client_text="Edited by hand.")
    held = await _docs(db_tx)
    await db_tx.execute(_halves(M416)[1])
    after = await _docs(db_tx)
    expected = {k: dict(v) for k, v in before_docs.items()}
    expected[(AKTA, RESOLUTION)] = held[(AKTA, RESOLUTION)]
    assert after == expected
    assert after[(AKTA, RESOLUTION)]["client_text"] == "Edited by hand."
    assert await _cards_snapshot(db_tx) == before_cards


@pytest.mark.asyncio
@pytest.mark.parametrize(("column", "value"), EDITS[:3], ids=[e[0] for e in EDITS[:3]])
async def test_g_an_added_row_edited_between_the_forward_half_and_the_rollback_stays(
    db_tx, column, value
) -> None:
    await _after_414(db_tx)
    before_docs, before_cards = await _state(db_tx)
    await db_tx.execute(_halves(M416)[0])
    edited = ADDS[2]
    await _edit(db_tx, *_key(edited), **{column: value})
    held = await _docs(db_tx)
    await db_tx.execute(_halves(M416)[1])
    after = await _docs(db_tx)
    expected = {k: dict(v) for k, v in before_docs.items()}
    expected[_key(edited)] = held[_key(edited)]
    assert after == expected
    assert after[_key(edited)][column] == value
    assert await _cards_snapshot(db_tx) == before_cards


@pytest.mark.asyncio
async def test_h_a_card_absent_from_the_database_gets_nothing_and_nothing_fails(db_tx) -> None:
    await _after_414(db_tx)
    await db_tx.execute(
        f"DELETE FROM {SCHEMA}.service_cards sc USING {SCHEMA}.practice_types pt "
        f"WHERE pt.id = sc.practice_type_id AND pt.code = $1",
        VILLA,
    )
    before = await _state(db_tx)
    assert not [k for k in before[0] if k[0] == VILLA]
    forward, rollback = _halves(M416)
    await db_tx.execute(forward)
    after_docs, after_cards = await _state(db_tx)
    assert after_cards == before[1]
    assert not [k for k in after_docs if k[0] == VILLA]
    hotel = [r for r in ADDS if r["code"] == HOTEL]
    assert len(hotel) == 2 and all(_key(r) in after_docs for r in hotel)
    assert len(after_docs) == len(before[0]) + 2
    for row in REWORDS:
        assert after_docs[_key(row)]["label"] == row["new"]["label"]
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_h_a_code_absent_from_the_database_gets_nothing_and_nothing_fails(db_tx) -> None:
    await _after_414(db_tx, without=VILLA)
    before = await _state(db_tx)
    forward, rollback = _halves(M416)
    await db_tx.execute(forward)
    after_docs, _ = await _state(db_tx)
    assert len(after_docs) == len(before[0]) + 2
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


# ------------------------------------------------------------------ what the cards then do


async def _types(conn) -> dict[str, int]:
    return {
        r["code"]: r["id"]
        for r in await conn.fetch(f"SELECT id, code FROM {SCHEMA}.practice_types")
    }


@pytest.mark.asyncio
async def test_i_new_practices_open_with_their_slots_and_are_offered_the_conditional_rows(
    db_tx, monkeypatch
) -> None:
    await _after_414(db_tx)
    await db_tx.execute(_halves(M416)[0])
    await db_tx.execute(SLOTS_DDL)
    await db_tx.execute(PRACTICES_DDL)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")
    types = await _types(db_tx)
    training = [
        "food_safety_training_certificate_handlers",
        "accommodation_cleaning_staff_training_certificate",
    ]
    briefing = ["food_handler_health_briefing_letter", "accommodation_cleanliness_briefing_letter"]
    expected_offers = {
        HOTEL: training + briefing,
        VILLA: briefing + training,
        REVISION: [d["document_type"] for d in BATCH[REVISION]["documents"]],
    }
    for practice_id, code in enumerate((VILLA, HOTEL, REVISION), 1):
        await db_tx.execute(
            f"INSERT INTO {SCHEMA}.practices (id, status, practice_type_id) "
            f"VALUES ($1, 'in_progress', $2)",
            practice_id,
            types[code],
        )
        seeded = await seed_required_documents_from_card(db_tx, practice_id, types[code], "staff")
        slots = await db_tx.fetch(
            f"SELECT document_type FROM {SCHEMA}.practice_required_documents "
            f"WHERE practice_id = $1",
            practice_id,
        )
        assert seeded == len(slots) == (0 if code == REVISION else 6), code
        offers = await card_documents_for_practice(db_tx, practice_id)
        assert offers is not None and offers["available"] is True
        offered = [d["document_type"] for d in offers["documents"]]
        assert offered == expected_offers[code], code
        assert len(offered) == 4
        assert not set(offered) & {r["document_type"] for r in slots}
        if code == REVISION:
            resolution = offers["documents"][0]
            row = next(r for r in REWORDS if r["code"] == REVISION)
            assert resolution["document_type"] == RESOLUTION
            assert resolution["label"] == row["new"]["label"]
            assert resolution["condition_text"] == row["new"]["condition_text"]
            assert resolution["client_text"] == row["new"]["client_text"]
        else:
            by_type = {d["document_type"]: d for d in offers["documents"]}
            for row in ADDS:
                if row["code"] == code:
                    assert by_type[row["document_type"]]["label"] == row["new"]["label"]
                    assert (
                        by_type[row["document_type"]]["condition_text"]
                        == (row["new"]["condition_text"])
                    )
