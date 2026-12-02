"""Service cards, second round of corrections on a real Postgres: migration 415 executed (not parsed)
on top of 396, 405, 406, 408, 409, 411 and 413 in a scratch schema, compared with the reviewed list
and, for everything it does not name, with what the cards held before.

Everything the code under test touches lives in a scratch schema first on the search path: the card
and situation tables, and also ``practice_types``, ``practices`` and ``practice_required_documents``,
created there by name. The public tables are never written: on hosted CI the test database is
migrated before the tests, so the public ``practice_types`` already holds seeded catalogue codes,
and one test pins that the harness does not depend on it. Invented names only.
"""

from __future__ import annotations

import json
from pathlib import Path

import asyncpg
import pytest

from backend.app.core.config import settings
from backend.services.crm.card_documents import card_documents_for_practice
from backend.services.crm.practice_situation import situation_for_practice
from backend.services.crm.service_cards import seed_required_documents_from_card

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
FIXTURES = BACKEND / "tests" / "unit" / "services" / "crm" / "fixtures"
MARK = "-- === ROLLBACK ==="
SCHEMA = "zz_cards_round2"
EARLIER = (
    "396_service_cards.sql",
    "405_service_cards_held_batch_1.sql",
    "406_service_cards_batch_1_followup.sql",
    "408_service_cards_held_batch_2.sql",
    "409_service_cards_wording.sql",
    "411_service_cards_batch_3.sql",
    "413_situation.sql",
)
M415 = "415_service_cards_round2.sql"
# The three tables the code under test reads and writes, in the scratch schema and by name: the
# real ones are never touched: on hosted CI they already hold seeded catalogue codes.
SCRATCH_DDL = (
    f"""
CREATE TABLE {SCHEMA}.practice_types (
    id serial PRIMARY KEY, code varchar UNIQUE, is_active boolean
)
""",
    f"""
CREATE TABLE {SCHEMA}.practices (
    id serial PRIMARY KEY,
    status text,
    practice_type_id integer REFERENCES {SCHEMA}.practice_types(id),
    client_notification_sent boolean NOT NULL DEFAULT false,
    updated_at timestamptz NOT NULL DEFAULT now()
)
""",
    f"""
CREATE TABLE {SCHEMA}.practice_required_documents (
    id serial PRIMARY KEY,
    practice_id integer NOT NULL REFERENCES {SCHEMA}.practices(id) ON DELETE CASCADE,
    document_type varchar(50) NOT NULL,
    document_label varchar(100) NOT NULL,
    description text,
    is_required boolean DEFAULT true,
    status varchar(20) DEFAULT 'pending',
    created_by varchar(255),
    UNIQUE (practice_id, document_type)
)
""",
)
CARD_FIXTURES = (
    "visa_cards_seed.json",
    "visa_cards_batch1.json",
    "visa_cards_batch1_followup.json",
    "visa_cards_batch2.json",
    "visa_cards_batch3.json",
)
ROWS = json.loads((FIXTURES / "visa_cards_round2.json").read_text(encoding="utf-8"))["rows"]
MAKE = [r for r in ROWS if r["kind"] == "make_conditional"]
CODES = sorted(
    {
        card["code"]
        for name in CARD_FIXTURES
        for card in json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]
    }
)
ARMED = ",".join(CODES)
REMOTE = "kitas_remote_worker_onshore"
BORN = "kitas_born"
DEPENDENT = "kitas_dependent_1yr_onshore"
WORKING = "kitas_working_onshore"
CONDITIONS_OF_413 = 105
FIELDS = ("label", "client_text", "condition_text", "active")


def _half(name: str, index: int) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)[index]


def _key(row: dict) -> tuple[str, str]:
    return row["code"], row["document_type"]


async def _after_413(conn: asyncpg.Connection, *, without: str | None = None) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    for ddl in SCRATCH_DDL:
        await conn.execute(ddl)
    await conn.executemany(
        f"INSERT INTO {SCHEMA}.practice_types (code, is_active) VALUES ($1, true)",
        [(code,) for code in CODES if code != without],
    )
    for name in EARLIER:
        await conn.execute(_half(name, 0))


async def _arm(conn: asyncpg.Connection, monkeypatch, *, with_415: bool = True) -> None:
    await _after_413(conn)
    if with_415:
        await conn.execute(_half(M415, 0))
    monkeypatch.setattr(settings, "service_cards_seeding_codes", ARMED)


async def _docs(conn) -> dict[tuple[str, str], dict]:
    """Every column of every card row, by (code, document_type)."""
    rows = await conn.fetch(
        f"SELECT pt.code, d.* FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id"
    )
    return {_key(dict(r)): dict(r) for r in rows}


async def _conditions(conn) -> list[tuple]:
    rows = await conn.fetch(
        f"""SELECT pt.code, d.document_type, d.condition_text, c.key, c.answers
            FROM {SCHEMA}.service_card_document_conditions c
            JOIN {SCHEMA}.service_card_documents d ON d.id = c.document_id
            JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id
            ORDER BY pt.code, d.document_type, c.key"""
    )
    return [tuple(r.values()) for r in rows]


async def _untouched_tables(conn) -> tuple:
    """The tables 415 never writes."""
    cards = await conn.fetch(f"SELECT * FROM {SCHEMA}.service_cards ORDER BY practice_type_id")
    questions = await conn.fetch(f"SELECT * FROM {SCHEMA}.situation_questions ORDER BY key")
    situation = await conn.fetch(f"SELECT * FROM {SCHEMA}.practice_situation")
    return (
        [tuple(r.values()) for r in cards],
        [tuple(r.values()) for r in questions],
        [tuple(r.values()) for r in situation],
    )


def _expected_docs(before: dict, rows: list[dict], side: str = "new") -> dict:
    documents = {key: dict(row) for key, row in before.items()}
    for row in rows:
        documents[_key(row)].update(row[side])
    return documents


def _expected_conditions(before: list[tuple], rows: list[dict]) -> list[tuple]:
    added = [
        (row["code"], row["document_type"], row["new"]["condition_text"], c["key"], c["answers"])
        for row in rows
        if row["condition"]
        for c in row["condition"]
    ]
    return sorted(before + added, key=lambda t: (t[0], t[1], t[3]))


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


async def _as_request(conn, row: dict, values: dict) -> None:
    """Replace a card row by a reviewer's row (source = 'request') on the same key."""
    await conn.execute(
        f"DELETE FROM {SCHEMA}.service_card_documents d USING {SCHEMA}.practice_types pt "
        f"WHERE pt.id = d.practice_type_id AND pt.code = $1 AND d.document_type = $2",
        row["code"],
        row["document_type"],
    )
    await conn.execute(
        f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, label, "
        f"client_text, provider, condition_text, reuse, source, source_request_id, sort_order, "
        f"active, created_by) "
        f"SELECT id, $2, $3, $4, 'sponsor', $5, 'fresh', 'request', 7, 100, $6, 'reviewer' "
        f"FROM {SCHEMA}.practice_types WHERE code = $1",
        row["code"],
        row["document_type"],
        values["label"],
        values["client_text"],
        values["condition_text"],
        values["active"],
    )


async def _practice(conn: asyncpg.Connection, code: str) -> int:
    type_id = await conn.fetchval(f"SELECT id FROM {SCHEMA}.practice_types WHERE code = $1", code)
    return await conn.fetchval(
        f"INSERT INTO {SCHEMA}.practices (practice_type_id, status) VALUES ($1, 'in_progress') "
        f"RETURNING id",
        type_id,
    )


async def _seeded(conn, code: str) -> dict[str, tuple[str, str]]:
    practice = await _practice(conn, code)
    type_id = await conn.fetchval(f"SELECT id FROM {SCHEMA}.practice_types WHERE code = $1", code)
    assert await seed_required_documents_from_card(conn, practice, type_id, "staff") is not None
    rows = await conn.fetch(
        f"SELECT document_type, document_label, description "
        f"FROM {SCHEMA}.practice_required_documents WHERE practice_id = $1",
        practice,
    )
    return {r["document_type"]: (r["document_label"], r["description"]) for r in rows}


# ------------------------------------------------------------------ the migration


@pytest.mark.asyncio
async def test_a_the_nineteen_rows_change_and_nothing_else_moves(db_tx) -> None:
    await _after_413(db_tx)
    before = await _docs(db_tx)
    before_conditions = await _conditions(db_tx)
    assert len(before_conditions) == CONDITIONS_OF_413
    untouched = await _untouched_tables(db_tx)
    for row in ROWS:
        current = before[_key(row)]
        assert {k: current[k] for k in FIELDS} == row["old"], _key(row)
    await db_tx.execute(_half(M415, 0))
    after = await _docs(db_tx)
    assert after == _expected_docs(before, ROWS)
    assert sum(1 for k, r in after.items() if r != before[k]) == 19
    for row in ROWS:
        assert {k: after[_key(row)][k] for k in FIELDS} == row["new"], _key(row)
    conditions = await _conditions(db_tx)
    assert len(conditions) == CONDITIONS_OF_413 + 9
    assert conditions == _expected_conditions(before_conditions, ROWS)
    added = [t for t in conditions if t not in before_conditions]
    assert len(added) == 9
    for row in MAKE:
        (cond,) = row["condition"]
        assert (
            row["code"],
            row["document_type"],
            row["new"]["condition_text"],
            cond["key"],
            cond["answers"],
        ) in added
    assert await _untouched_tables(db_tx) == untouched


@pytest.mark.asyncio
async def test_a_catalogue_code_already_in_the_public_table_does_not_stop_the_harness(
    db_tx,
) -> None:
    # Hosted CI migrates first, so the public table already holds seeded catalogue codes.
    await db_tx.execute(
        "INSERT INTO public.practice_types (code, name) VALUES ('ext_b1_voa', 'zz leftover') "
        "ON CONFLICT (code) DO NOTHING"
    )
    await _after_413(db_tx)
    before = await _docs(db_tx)
    before_conditions = await _conditions(db_tx)
    assert len(before_conditions) == CONDITIONS_OF_413
    await db_tx.execute(_half(M415, 0))
    after = await _docs(db_tx)
    assert sum(1 for k, r in after.items() if r != before[k]) == 19
    assert len(await _conditions(db_tx)) == CONDITIONS_OF_413 + 9


@pytest.mark.asyncio
async def test_b_the_rollback_after_the_forward_half_restores_every_row_and_condition(
    db_tx,
) -> None:
    await _after_413(db_tx)
    before = await _docs(db_tx)
    before_conditions = await _conditions(db_tx)
    untouched = await _untouched_tables(db_tx)
    await db_tx.execute(_half(M415, 0))
    assert await _docs(db_tx) != before
    await db_tx.execute(_half(M415, 1))
    assert await _docs(db_tx) == before
    assert await _conditions(db_tx) == before_conditions
    assert await _untouched_tables(db_tx) == untouched


EDITS = (
    ("label", "Edited label"),
    ("client_text", "Edited by hand."),
    ("condition_text", "only when edited by hand"),
    ("active", False),
)


@pytest.mark.asyncio
@pytest.mark.parametrize(("column", "value"), EDITS, ids=[e[0] for e in EDITS])
async def test_c_a_target_row_edited_before_the_forward_half_is_left_alone_and_gets_no_condition(
    db_tx, column, value
) -> None:
    await _after_413(db_tx)
    target = next(r for r in MAKE if _key(r) == (REMOTE, "sponsor_id"))
    await _edit(db_tx, *_key(target), **{column: value})
    before = await _docs(db_tx)
    before_conditions = await _conditions(db_tx)
    assert before[_key(target)][column] == value
    await db_tx.execute(_half(M415, 0))
    after = await _docs(db_tx)
    assert after[_key(target)] == before[_key(target)]
    others = [r for r in ROWS if _key(r) != _key(target)]
    assert after == _expected_docs(before, others)
    conditions = await _conditions(db_tx)
    assert [t for t in conditions if (t[0], t[1]) == _key(target)] == []
    assert conditions == _expected_conditions(before_conditions, others)
    assert len(conditions) == CONDITIONS_OF_413 + 8
    await db_tx.execute(_half(M415, 1))
    assert await _docs(db_tx) == before
    assert await _conditions(db_tx) == before_conditions


@pytest.mark.asyncio
@pytest.mark.parametrize(("column", "value"), EDITS, ids=[e[0] for e in EDITS])
async def test_c_a_row_holding_the_new_words_but_one_gets_no_condition(
    db_tx, column, value
) -> None:
    await _after_413(db_tx)
    target = next(r for r in MAKE if _key(r) == (REMOTE, "sponsor_id"))
    await _edit(db_tx, *_key(target), **{**target["new"], column: value})
    before = await _docs(db_tx)
    before_conditions = await _conditions(db_tx)
    assert {k: before[_key(target)][k] for k in FIELDS} == {**target["new"], column: value}
    await db_tx.execute(_half(M415, 0))
    after = await _docs(db_tx)
    assert after[_key(target)] == before[_key(target)]
    others = [r for r in ROWS if _key(r) != _key(target)]
    assert after == _expected_docs(before, others)
    assert await _conditions(db_tx) == _expected_conditions(before_conditions, others)
    await db_tx.execute(_half(M415, 1))
    assert await _docs(db_tx) == before
    assert await _conditions(db_tx) == before_conditions


@pytest.mark.asyncio
async def test_d_a_reviewer_row_on_a_target_key_is_never_touched_and_gets_no_condition(
    db_tx,
) -> None:
    await _after_413(db_tx)
    old_row = next(r for r in MAKE if _key(r) == (REMOTE, "application_letter"))
    new_row = next(r for r in MAKE if _key(r) == (BORN, "sponsor_letter"))
    reword_row = next(r for r in ROWS if r["kind"] == "reword")
    await _as_request(db_tx, old_row, old_row["old"])
    await _as_request(db_tx, new_row, new_row["new"])
    await _as_request(db_tx, reword_row, reword_row["old"])
    before = await _docs(db_tx)
    before_conditions = await _conditions(db_tx)
    for row in (old_row, new_row, reword_row):
        assert before[_key(row)]["source"] == "request"
    await db_tx.execute(_half(M415, 0))
    after = await _docs(db_tx)
    left = (old_row, new_row, reword_row)
    for row in left:
        assert after[_key(row)] == before[_key(row)], _key(row)
    others = [r for r in ROWS if r not in left]
    assert after == _expected_docs(before, others)
    assert await _conditions(db_tx) == _expected_conditions(before_conditions, others)
    await db_tx.execute(_half(M415, 1))
    assert await _docs(db_tx) == before
    assert await _conditions(db_tx) == before_conditions


@pytest.mark.asyncio
async def test_d_a_row_that_becomes_a_reviewer_row_after_the_forward_half_is_left_alone_by_the_rollback(
    db_tx,
) -> None:
    await _after_413(db_tx)
    before = await _docs(db_tx)
    before_conditions = await _conditions(db_tx)
    await db_tx.execute(_half(M415, 0))
    marked = next(r for r in MAKE if _key(r) == (BORN, "sponsor_id"))
    reword_row = next(r for r in ROWS if r["kind"] == "reword")
    await _edit(db_tx, *_key(marked), source="request")
    await _edit(db_tx, *_key(reword_row), source="request")
    held = await _docs(db_tx)
    held_conditions = await _conditions(db_tx)
    await db_tx.execute(_half(M415, 1))
    after = await _docs(db_tx)
    assert after[_key(marked)] == held[_key(marked)]
    assert after[_key(reword_row)] == held[_key(reword_row)]
    left = (marked, reword_row)
    expected = _expected_docs(before, [r for r in ROWS if r not in left], "old")
    for row in left:
        expected[_key(row)] = dict(held[_key(row)])
    assert after == expected
    kept = [t for t in held_conditions if (t[0], t[1]) == _key(marked)]
    assert len(kept) == 1
    assert await _conditions(db_tx) == sorted(
        before_conditions + kept, key=lambda t: (t[0], t[1], t[3])
    )


@pytest.mark.asyncio
async def test_e_a_row_edited_between_the_forward_half_and_the_rollback_keeps_text_and_condition(
    db_tx,
) -> None:
    await _after_413(db_tx)
    before = await _docs(db_tx)
    before_conditions = await _conditions(db_tx)
    await db_tx.execute(_half(M415, 0))
    edited = next(r for r in MAKE if _key(r) == (REMOTE, "sponsor_letter"))
    await _edit(db_tx, *_key(edited), client_text="Edited by hand.")
    held = await _docs(db_tx)
    await db_tx.execute(_half(M415, 1))
    after = await _docs(db_tx)
    assert after[_key(edited)] == held[_key(edited)]
    assert after[_key(edited)]["client_text"] == "Edited by hand."
    assert after[_key(edited)]["condition_text"] == edited["new"]["condition_text"]
    others = [r for r in ROWS if r is not edited]
    expected = _expected_docs(before, others, "old")
    expected[_key(edited)] = dict(held[_key(edited)])
    assert after == expected
    kept = [
        (
            edited["code"],
            edited["document_type"],
            edited["new"]["condition_text"],
            edited["condition"][0]["key"],
            edited["condition"][0]["answers"],
        )
    ]
    assert await _conditions(db_tx) == sorted(
        before_conditions + kept, key=lambda t: (t[0], t[1], t[3])
    )


@pytest.mark.asyncio
async def test_f_forward_twice_and_rollback_twice_leave_the_same_state(db_tx) -> None:
    await _after_413(db_tx)
    before = await _docs(db_tx)
    before_conditions = await _conditions(db_tx)
    forward, rollback = _half(M415, 0), _half(M415, 1)
    await db_tx.execute(forward)
    once = (await _docs(db_tx), await _conditions(db_tx))
    await db_tx.execute(forward)
    assert (await _docs(db_tx), await _conditions(db_tx)) == once
    await db_tx.execute(rollback)
    await db_tx.execute(rollback)
    assert await _docs(db_tx) == before
    assert await _conditions(db_tx) == before_conditions
    await db_tx.execute(forward)
    assert (await _docs(db_tx), await _conditions(db_tx)) == once


@pytest.mark.asyncio
async def test_f_the_rollback_without_the_forward_half_changes_nothing(db_tx) -> None:
    await _after_413(db_tx)
    before = await _docs(db_tx)
    before_conditions = await _conditions(db_tx)
    await db_tx.execute(_half(M415, 1))
    assert await _docs(db_tx) == before
    conditions = await _conditions(db_tx)
    assert conditions == before_conditions
    assert len(conditions) == CONDITIONS_OF_413


@pytest.mark.asyncio
async def test_g_a_code_absent_from_the_database_changes_nothing_and_does_not_fail(db_tx) -> None:
    await _after_413(db_tx, without=REMOTE)
    before = await _docs(db_tx)
    before_conditions = await _conditions(db_tx)
    listed = [r for r in ROWS if r["code"] != REMOTE]
    assert len(listed) == 19 - 3
    await db_tx.execute(_half(M415, 0))
    assert await _docs(db_tx) == _expected_docs(before, listed)
    assert await _conditions(db_tx) == _expected_conditions(before_conditions, listed)
    await db_tx.execute(_half(M415, 1))
    assert await _docs(db_tx) == before
    assert await _conditions(db_tx) == before_conditions


# ------------------------------------------------------------------ what the cards then do


@pytest.mark.asyncio
async def test_h_a_new_practice_is_seeded_without_the_sponsor_papers_it_no_longer_always_asks(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    sponsor = {"application_letter", "sponsor_letter", "sponsor_id"}
    for code in (REMOTE, BORN):
        slots = await _seeded(db_tx, code)
        assert slots, code
        assert not sponsor & set(slots), code
    dependent = await _seeded(db_tx, DEPENDENT)
    assert "sponsor_id" not in dependent
    assert {"family_member_passport", "family_member_permit"} <= set(dependent)
    working = await _seeded(db_tx, WORKING)
    row = next(r for r in ROWS if _key(r) == (WORKING, "sponsor_id"))
    assert working["sponsor_id"] == (row["new"]["label"], row["new"]["client_text"])
    assert "an Indonesian representative of the sponsoring company" in working["sponsor_id"][1]


@pytest.mark.asyncio
async def test_i_the_situation_of_the_newborn_and_the_remote_worker_lists_the_new_rows(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    born = await situation_for_practice(db_tx, await _practice(db_tx, BORN))
    assert born["available"] is True
    assert [q["key"] for q in born["questions"]] == ["parent_has_sponsor"]
    (question,) = born["questions"]
    assert [a["document_type"] for a in question["adds"]["yes"]] == [
        r["document_type"] for r in MAKE if r["code"] == BORN
    ]
    assert len(question["adds"]["yes"]) == 3
    assert question["adds"]["no"] == []

    remote = await situation_for_practice(db_tx, await _practice(db_tx, REMOTE))
    assert [q["key"] for q in remote["questions"]] == ["filed_by_company_sponsor"]
    (question,) = remote["questions"]
    listed = [a["document_type"] for a in question["adds"]["yes"]]
    assert len(listed) == 7
    here = {r["document_type"] for r in MAKE if r["code"] == REMOTE}
    assert here <= set(listed) and len(here) == 3
    assert set(listed) - here == {
        "company_deed",
        "company_npwp",
        "company_nib",
        "establishment_decree",
    }
    assert question["adds"]["no"] == []


@pytest.mark.asyncio
async def test_j_the_switched_off_sponsor_card_is_not_offered_on_a_dependent_practice(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, with_415=False)
    practice = await _practice(db_tx, DEPENDENT)
    offers = await card_documents_for_practice(db_tx, practice)
    assert offers is not None and offers["available"] is True
    assert "sponsor_id" in {d["document_type"] for d in offers["documents"]}

    await db_tx.execute(_half(M415, 0))
    offers = await card_documents_for_practice(db_tx, practice)
    assert offers is not None and offers["available"] is True
    offered = {d["document_type"] for d in offers["documents"]}
    assert "sponsor_id" not in offered
    assert "birth_certificate" in offered
