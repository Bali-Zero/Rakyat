"""Service cards, visa round 3, on a real Postgres: migration 425 executed (not parsed) on top of the
earlier card migrations, 413, 415 and 417 in a scratch schema, compared with the reviewed list and,
for everything it does not name, with what the cards, the conditions and the catalogue held before.

Everything the code under test touches lives in a scratch schema first on the search path: the card
and situation tables, and also ``practice_types``, ``practices`` and ``practice_required_documents``,
created there by name. The public tables are never written. Invented names only.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import asyncpg
import pytest

from backend.app.core.config import settings
from backend.app.routers.crm_practices import REQUIRED_DOCUMENTS_SQL
from backend.services.crm.card_documents import card_documents_for_practice, practice_card_state
from backend.services.crm.practice_situation import situation_for_practice
from backend.services.crm.service_cards import seed_required_documents_from_card

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
FIXTURES = BACKEND / "tests" / "unit" / "services" / "crm" / "fixtures"
MARK = "-- === ROLLBACK ==="
SCHEMA = "zz_cards_round3"
TAG = "migration_425"
EARLIER = (
    "396_service_cards.sql",
    "405_service_cards_held_batch_1.sql",
    "406_service_cards_batch_1_followup.sql",
    "408_service_cards_held_batch_2.sql",
    "409_service_cards_wording.sql",
    "411_service_cards_batch_3.sql",
    "413_situation.sql",
    "415_service_cards_round2.sql",
    "417_service_cards_tax.sql",
)
M425 = "425_service_cards_visa_round3.sql"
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
    uploaded_by_client boolean DEFAULT false,
    uploaded_file_id text,
    uploaded_at timestamptz,
    client_notes text,
    team_member_notes text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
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
FIXTURE = json.loads((FIXTURES / "visa_cards_round3.json").read_text(encoding="utf-8"))
ROWS = FIXTURE["rows"]
NEW_CARDS = FIXTURE["cards"]
MAKE = next(r for r in ROWS if r["kind"] == "make_conditional")
REWORD = next(r for r in ROWS if r["kind"] == "reword")
NEW_CODES = [c["code"] for c in NEW_CARDS]
RETIRED = [c["code"] for c in FIXTURE["catalogue"]]
TAX = "tax_annual_company"
CODES = sorted(
    {
        card["code"]
        for name in CARD_FIXTURES
        for card in json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]
    }
    | set(NEW_CODES)
    | set(RETIRED)
    | {TAX}
)
BORN = "kitas_born"
DRIVING, EPASSPORT_5, EPASSPORT_10 = NEW_CODES
PASSPORT_10 = "other_passport_10yr"
CONDITIONS_BEFORE = 105 + 9
FIELDS = ("label", "client_text", "condition_text", "active")
STORED = ("document_type", "label", "client_text", "provider", "condition_text", "reuse", "source")
EDITS = (
    ("label", "Edited label"),
    ("client_text", "Edited by hand."),
    ("condition_text", "only when edited by hand"),
    ("active", False),
)


def _half(name: str, index: int) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)[index]


def _key(row: dict) -> tuple[str, str]:
    return row["code"], row["document_type"]


async def _after_417(conn: asyncpg.Connection, *, without: str | None = None) -> None:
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


async def _arm(conn: asyncpg.Connection, monkeypatch, *, forward: bool = True) -> None:
    await _after_417(conn)
    if forward:
        await conn.execute(_half(M425, 0))
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")


async def _snapshot(conn) -> dict:
    """Every card row, card, condition and catalogue row, and the tables 425 never writes."""
    docs = {}
    for r in await conn.fetch(
        f"SELECT pt.code, d.* FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id"
    ):
        row = dict(r)
        for dropped in ("id", "practice_type_id", "created_at"):
            row.pop(dropped)
        docs[_key(row)] = row
    cards = {
        r["code"]: {k: r[k] for k in ("block", "visa_type_code", "stage", "active", "updated_by")}
        for r in await conn.fetch(
            f"SELECT pt.code, sc.* FROM {SCHEMA}.service_cards sc "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = sc.practice_type_id"
        )
    }
    conditions = [
        tuple(r.values())
        for r in await conn.fetch(
            f"""SELECT pt.code, d.document_type, d.condition_text, c.key, c.answers
                FROM {SCHEMA}.service_card_document_conditions c
                JOIN {SCHEMA}.service_card_documents d ON d.id = c.document_id
                JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id
                ORDER BY pt.code, d.document_type, c.key"""
        )
    ]
    types = {
        r["code"]: r["is_active"]
        for r in await conn.fetch(f"SELECT code, is_active FROM {SCHEMA}.practice_types")
    }
    questions = await conn.fetch(f"SELECT * FROM {SCHEMA}.situation_questions ORDER BY key")
    situation = await conn.fetch(f"SELECT * FROM {SCHEMA}.practice_situation")
    return {
        "docs": docs,
        "cards": cards,
        "conditions": conditions,
        "types": types,
        "untouched": (
            [tuple(r.values()) for r in questions],
            [tuple(r.values()) for r in situation],
        ),
    }


def _marriage_condition() -> tuple:
    (cond,) = MAKE["condition"]
    return (*_key(MAKE), MAKE["new"]["condition_text"], cond["key"], cond["answers"])


def _sorted(conditions: list[tuple]) -> list[tuple]:
    return sorted(conditions, key=lambda t: (t[0], t[1], t[3]))


def _after_forward(
    before: dict,
    *,
    absent: str | None = None,
    left: tuple = (),
    cards_left: tuple = (),
    condition: bool = True,
) -> dict:
    """What the forward half must leave, from the snapshot taken before it."""
    expected = copy.deepcopy(before)
    for row in ROWS:
        if row["code"] != absent and _key(row) not in left:
            expected["docs"][_key(row)].update(row["new"])
    for card in NEW_CARDS:
        if card["code"] == absent or card["code"] in cards_left:
            continue
        expected["cards"][card["code"]] = {
            "block": card["block"],
            "visa_type_code": card["visa_type_code"],
            "stage": card["stage"],
            "active": True,
            "updated_by": TAG,
        }
        for position, d in enumerate(card["documents"], 1):
            expected["docs"][(card["code"], d["document_type"])] = {
                "code": card["code"],
                **{k: d[k] for k in STORED},
                "source_request_id": None,
                "sort_order": position,
                "active": True,
                "created_by": TAG,
            }
    for code in RETIRED:
        if code != absent and before["types"].get(code):
            expected["types"][code] = False
    if condition and absent != BORN and _key(MAKE) not in left:
        expected["conditions"] = _sorted(expected["conditions"] + [_marriage_condition()])
    return expected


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


async def _request_row_on_a_new_card(conn, code: str, created_by: str | None) -> None:
    await conn.execute(
        f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, label, "
        f"client_text, provider, condition_text, reuse, source, source_request_id, sort_order, "
        f"active, created_by) "
        f"SELECT id, 'zz_reviewer_only', 'Reviewer label', 'Reviewer text.', 'client', NULL, "
        f"'fresh', 'request', 7, 100, true, $2 FROM {SCHEMA}.practice_types WHERE code = $1",
        code,
        created_by,
    )
    # What the document-request loop does to the card when a row is added: it stamps the reviewer.
    await conn.execute(
        f"UPDATE {SCHEMA}.service_cards SET updated_by = $2, updated_at = now() "
        f"WHERE practice_type_id = (SELECT id FROM {SCHEMA}.practice_types WHERE code = $1)",
        code,
        created_by or "reviewer_loop",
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


# ------------------------------------------------------------------ A, B: the migration


@pytest.mark.asyncio
async def test_a_the_eight_rows_the_three_cards_and_the_two_services_change_and_nothing_else(
    db_tx,
) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    assert len(before["conditions"]) == CONDITIONS_BEFORE
    for row in ROWS:
        assert {k: before["docs"][_key(row)][k] for k in FIELDS} == row["old"], _key(row)
    assert not set(NEW_CODES) & set(before["cards"])
    assert all(before["types"][code] is True for code in RETIRED)

    await db_tx.execute(_half(M425, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before)

    changed = [
        k for k, r in after["docs"].items() if k in before["docs"] and r != before["docs"][k]
    ]
    assert sorted(changed) == sorted(_key(r) for r in ROWS)
    for row in ROWS:
        assert {k: after["docs"][_key(row)][k] for k in FIELDS} == row["new"], _key(row)
    assert sorted(c for c in after["cards"] if c not in before["cards"]) == sorted(NEW_CODES)
    for card in NEW_CARDS:
        listed = [d for k, d in after["docs"].items() if k[0] == card["code"]]
        assert len(listed) == len(card["documents"])
        assert {d["created_by"] for d in listed} == {TAG}
    switched_off = [c for c, active in after["types"].items() if not active and before["types"][c]]
    assert sorted(switched_off) == sorted(RETIRED)
    assert len(after["conditions"]) == CONDITIONS_BEFORE + 1
    assert _marriage_condition() in after["conditions"]
    assert after["untouched"] == before["untouched"]


@pytest.mark.asyncio
async def test_b_the_rollback_after_the_forward_half_restores_everything(db_tx) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 0))
    assert await _snapshot(db_tx) != before
    await db_tx.execute(_half(M425, 1))
    assert await _snapshot(db_tx) == before


# ------------------------------------------------------------------ C to G for the eight rows

TARGETS = {"make_conditional": MAKE, "reword": REWORD}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", sorted(TARGETS))
@pytest.mark.parametrize(("column", "value"), EDITS, ids=[e[0] for e in EDITS])
async def test_c_a_target_row_edited_before_the_forward_half_is_left_alone_and_gets_no_condition(
    db_tx, kind, column, value
) -> None:
    target = TARGETS[kind]
    await _after_417(db_tx)
    await _edit(db_tx, *_key(target), **{column: value})
    before = await _snapshot(db_tx)
    assert before["docs"][_key(target)][column] == value
    await db_tx.execute(_half(M425, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before, left=(_key(target),))
    assert after["docs"][_key(target)] == before["docs"][_key(target)]
    if kind == "make_conditional":
        assert [t for t in after["conditions"] if (t[0], t[1]) == _key(target)] == []
        assert len(after["conditions"]) == CONDITIONS_BEFORE
    await db_tx.execute(_half(M425, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", sorted(TARGETS))
@pytest.mark.parametrize(("column", "value"), EDITS, ids=[e[0] for e in EDITS])
async def test_c_a_row_holding_the_new_words_but_one_is_left_alone_and_gets_no_condition(
    db_tx, kind, column, value
) -> None:
    target = TARGETS[kind]
    await _after_417(db_tx)
    await _edit(db_tx, *_key(target), **{**target["new"], column: value})
    before = await _snapshot(db_tx)
    assert {k: before["docs"][_key(target)][k] for k in FIELDS} == {**target["new"], column: value}
    await db_tx.execute(_half(M425, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before, left=(_key(target),))
    await db_tx.execute(_half(M425, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_d_a_reviewer_row_on_a_target_key_is_never_touched_and_gets_no_condition(
    db_tx,
) -> None:
    await _after_417(db_tx)
    await _as_request(db_tx, MAKE, MAKE["old"])
    await _as_request(db_tx, REWORD, REWORD["old"])
    before = await _snapshot(db_tx)
    for row in (MAKE, REWORD):
        assert before["docs"][_key(row)]["source"] == "request"
    await db_tx.execute(_half(M425, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before, left=(_key(MAKE), _key(REWORD)))
    assert after["conditions"] == before["conditions"]
    await db_tx.execute(_half(M425, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_d_a_row_that_becomes_a_reviewer_row_after_the_forward_half_is_left_by_the_rollback(
    db_tx,
) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 0))
    await _edit(db_tx, *_key(MAKE), source="request")
    await _edit(db_tx, *_key(REWORD), source="request")
    held = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 1))
    after = await _snapshot(db_tx)
    expected = copy.deepcopy(before)
    for row in (MAKE, REWORD):
        expected["docs"][_key(row)] = held["docs"][_key(row)]
    expected["conditions"] = _sorted(before["conditions"] + [_marriage_condition()])
    assert after == expected


@pytest.mark.asyncio
async def test_e_a_row_edited_between_the_forward_half_and_the_rollback_keeps_text_and_condition(
    db_tx,
) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 0))
    await _edit(db_tx, *_key(MAKE), client_text="Edited by hand.")
    held = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 1))
    after = await _snapshot(db_tx)
    assert after["docs"][_key(MAKE)] == held["docs"][_key(MAKE)]
    assert after["docs"][_key(MAKE)]["client_text"] == "Edited by hand."
    assert after["docs"][_key(MAKE)]["condition_text"] == MAKE["new"]["condition_text"]
    expected = copy.deepcopy(before)
    expected["docs"][_key(MAKE)] = held["docs"][_key(MAKE)]
    expected["conditions"] = _sorted(before["conditions"] + [_marriage_condition()])
    assert after == expected


@pytest.mark.asyncio
async def test_e_a_condition_whose_answers_were_changed_between_the_halves_survives_the_rollback(
    db_tx,
) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 0))
    await db_tx.execute(
        f"UPDATE {SCHEMA}.service_card_document_conditions SET answers = '{{no}}' "
        f"WHERE key = 'parents_married' AND document_id = ("
        f"SELECT d.id FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id "
        f"WHERE pt.code = 'kitas_born' AND d.document_type = 'marriage_certificate')"
    )
    await db_tx.execute(_half(M425, 1))
    after = await _snapshot(db_tx)
    # The text goes back (the row still held the new words); the other consultant's condition stays:
    # the delete tests the answers too. This is the limit the header does not hide.
    expected = copy.deepcopy(before)
    expected["conditions"] = _sorted(
        before["conditions"]
        + [(*_key(MAKE), MAKE["old"]["condition_text"], "parents_married", ["no"])]
    )
    assert after == expected


@pytest.mark.asyncio
async def test_f_forward_twice_and_rollback_twice_leave_the_same_state(db_tx) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    forward, rollback = _half(M425, 0), _half(M425, 1)
    await db_tx.execute(forward)
    once = await _snapshot(db_tx)
    await db_tx.execute(forward)
    assert await _snapshot(db_tx) == once
    await db_tx.execute(rollback)
    await db_tx.execute(rollback)
    assert await _snapshot(db_tx) == before
    await db_tx.execute(forward)
    assert await _snapshot(db_tx) == once


@pytest.mark.asyncio
async def test_f_the_rollback_without_the_forward_half_changes_nothing(db_tx) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 1))
    assert await _snapshot(db_tx) == before
    assert len(before["conditions"]) == CONDITIONS_BEFORE


ABSENT = (BORN, "other_born_report", DRIVING, EPASSPORT_10, PASSPORT_10, "other_passport_5yr")


@pytest.mark.asyncio
@pytest.mark.parametrize("absent", ABSENT)
async def test_g_a_code_absent_from_the_database_changes_nothing_and_does_not_fail(
    db_tx, absent
) -> None:
    await _after_417(db_tx, without=absent)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 0))
    assert await _snapshot(db_tx) == _after_forward(before, absent=absent)
    await db_tx.execute(_half(M425, 1))
    assert await _snapshot(db_tx) == before


# ------------------------------------------------------------------ the batch-4 cases for the new cards


@pytest.mark.asyncio
async def test_a_card_that_existed_before_and_is_active_is_left_as_it_was_in_both_directions(
    db_tx,
) -> None:
    await _after_417(db_tx)
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_cards (practice_type_id, block, active, updated_by) "
        f"SELECT id, 'visa', true, 'someone' FROM {SCHEMA}.practice_types WHERE code = $1",
        EPASSPORT_5,
    )
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, label, "
        f"client_text, provider, reuse, source, sort_order, active, created_by) "
        f"SELECT id, 'house', 'House paper', 'A house paper.', 'client', 'fresh', 'house', "
        f"1, true, 'someone' FROM {SCHEMA}.practice_types WHERE code = $1",
        EPASSPORT_5,
    )
    before = await _snapshot(db_tx)
    assert before["cards"][EPASSPORT_5]["active"] is True
    assert before["cards"][EPASSPORT_5]["updated_by"] == "someone"
    await db_tx.execute(_half(M425, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before, cards_left=(EPASSPORT_5,))
    assert {k for k in after["docs"] if k[0] == EPASSPORT_5} == {(EPASSPORT_5, "house")}
    await db_tx.execute(_half(M425, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("who", ["reviewer", None])
async def test_a_reviewer_row_keeps_its_card_through_the_rollback(db_tx, who) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 0))
    await _request_row_on_a_new_card(db_tx, DRIVING, who)
    assert (await _snapshot(db_tx))["cards"][DRIVING]["updated_by"] != TAG
    await db_tx.execute(_half(M425, 1))
    after = await _snapshot(db_tx)
    assert after["cards"][DRIVING]["active"] is False
    assert [k for k in after["docs"] if k[0] == DRIVING] == [(DRIVING, "zz_reviewer_only")]
    assert after["docs"][(DRIVING, "zz_reviewer_only")]["created_by"] == who
    assert all(k[0] not in (EPASSPORT_5, EPASSPORT_10) for k in after["docs"])
    assert EPASSPORT_5 not in after["cards"] and EPASSPORT_10 not in after["cards"]
    assert after["types"] == before["types"]
    assert after["conditions"] == before["conditions"]
    for key, row in before["docs"].items():
        assert after["docs"][key] == row, key


# ------------------------------------------------------------------ H: seeding


@pytest.mark.asyncio
async def test_h_a_new_practice_is_seeded_as_the_new_cards_say(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    assert "marriage_certificate" in await _seeded(db_tx, BORN)

    await db_tx.execute(_half(M425, 0))
    born = await _seeded(db_tx, BORN)
    assert born and "marriage_certificate" not in born
    driving = await _seeded(db_tx, DRIVING)
    (doc,) = NEW_CARDS[0]["documents"]
    assert driving == {doc["document_type"]: (doc["label"], doc["client_text"])}
    assert await _seeded(db_tx, EPASSPORT_10) == {}
    assert await _seeded(db_tx, EPASSPORT_5) == {}


# ------------------------------------------------------------------ I: the situation read


@pytest.mark.asyncio
async def test_i_the_situation_of_a_newborn_practice_asks_whether_the_parents_are_married(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    situation = await situation_for_practice(db_tx, await _practice(db_tx, BORN))
    assert situation["available"] is True
    by_key = {q["key"]: q for q in situation["questions"]}
    assert set(by_key) == {"parent_has_sponsor", "parents_married"}
    adds = by_key["parents_married"]["adds"]
    assert [a["document_type"] for a in adds["yes"]] == ["marriage_certificate"]
    assert adds["no"] == []
    assert len(by_key["parent_has_sponsor"]["adds"]["yes"]) == 3


@pytest.mark.asyncio
async def test_i_a_question_switched_off_before_the_forward_half_gets_no_condition(db_tx) -> None:
    await _after_417(db_tx)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.situation_questions SET active = false WHERE key = 'parents_married'"
    )
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before, condition=False)
    assert after["conditions"] == before["conditions"]
    assert after["docs"][_key(MAKE)]["condition_text"] == MAKE["new"]["condition_text"]
    await db_tx.execute(_half(M425, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_i_an_answer_that_is_not_in_the_questions_list_gets_no_condition(db_tx) -> None:
    await _after_417(db_tx)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.situation_questions "
        f'SET answers = \'[{{"value": "no", "label": "No"}}, {{"value": "maybe", "label": "?"}}]\' '
        f"WHERE key = 'parents_married'"
    )
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before, condition=False)
    assert after["conditions"] == before["conditions"]


@pytest.mark.asyncio
async def test_i_a_condition_already_on_the_row_and_key_with_other_answers_is_left_as_it_is(
    db_tx,
) -> None:
    await _after_417(db_tx)
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_card_document_conditions (document_id, key, answers) "
        f"SELECT d.id, 'parents_married', '{{no}}' FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id "
        f"WHERE pt.code = 'kitas_born' AND d.document_type = 'marriage_certificate'"
    )
    before = await _snapshot(db_tx)
    assert (*_key(MAKE), None, "parents_married", ["no"]) in before["conditions"]
    await db_tx.execute(_half(M425, 0))
    after = await _snapshot(db_tx)
    assert after["conditions"] == _sorted(
        [t for t in before["conditions"] if (t[0], t[1]) != _key(MAKE)]
        + [(*_key(MAKE), MAKE["new"]["condition_text"], "parents_married", ["no"])]
    )
    assert after["docs"] == _after_forward(before, condition=False)["docs"]


# ------------------------------------------------------------------ J: the one-click offers


@pytest.mark.asyncio
async def test_j_the_fifty_two_rows_of_a_new_passport_practice_are_all_offered(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    for code in (EPASSPORT_5, EPASSPORT_10):
        practice = await _practice(db_tx, code)
        assert await _seeded_empty(db_tx, practice, code)
        offers = await card_documents_for_practice(db_tx, practice)
        assert offers["available"] is True
        wanted = next(c for c in NEW_CARDS if c["code"] == code)["documents"]
        assert [d["document_type"] for d in offers["documents"]] == [
            d["document_type"] for d in wanted
        ]
        assert len(offers["documents"]) == 52
        assert all(d["condition_text"].startswith("only when ") for d in offers["documents"])


async def _seeded_empty(conn, practice: int, code: str) -> bool:
    type_id = await conn.fetchval(f"SELECT id FROM {SCHEMA}.practice_types WHERE code = $1", code)
    assert await seed_required_documents_from_card(conn, practice, type_id, "staff") == 0
    return not await conn.fetchval(
        f"SELECT count(*) FROM {SCHEMA}.practice_required_documents WHERE practice_id = $1",
        practice,
    )


@pytest.mark.asyncio
async def test_j_on_a_newborn_practice_the_marriage_certificate_is_offered(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _practice(db_tx, BORN)
    type_id = await db_tx.fetchval(
        f"SELECT id FROM {SCHEMA}.practice_types WHERE code = 'kitas_born'"
    )
    assert await seed_required_documents_from_card(db_tx, practice, type_id, "staff") is not None
    offers = await card_documents_for_practice(db_tx, practice)
    offered = {d["document_type"]: d for d in offers["documents"]}
    assert offered["marriage_certificate"]["client_text"] == MAKE["new"]["client_text"]
    assert offered["marriage_certificate"]["condition_text"] == MAKE["new"]["condition_text"]


# ------------------------------------------------------------------ K: part 3


@pytest.mark.asyncio
async def test_k_a_service_already_inactive_before_the_forward_half_is_reactivated_by_the_rollback(
    db_tx,
) -> None:
    # The header says so in plain words: nothing records that the service was already inactive.
    await _after_417(db_tx)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.practice_types SET is_active = false WHERE code = 'other_passport_5yr'"
    )
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 0))
    after = await _snapshot(db_tx)
    assert after["types"]["other_passport_5yr"] is False and after["types"][PASSPORT_10] is False
    assert after == _after_forward(before)
    await db_tx.execute(_half(M425, 1))
    rolled = await _snapshot(db_tx)
    assert rolled["types"]["other_passport_5yr"] is True
    assert {**rolled["types"], "other_passport_5yr": False} == before["types"]


@pytest.mark.asyncio
async def test_k_the_rollback_alone_never_reactivates_an_inactive_service(db_tx) -> None:
    await _after_417(db_tx)
    await db_tx.execute(f"UPDATE {SCHEMA}.practice_types SET is_active = false")
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_k_a_service_with_no_flag_is_neither_switched_off_nor_reactivated(db_tx) -> None:
    await _after_417(db_tx)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.practice_types SET is_active = NULL WHERE code = 'other_passport_5yr'"
    )
    before = await _snapshot(db_tx)
    assert before["types"]["other_passport_5yr"] is None
    await db_tx.execute(_half(M425, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before)
    assert after["types"]["other_passport_5yr"] is None and after["types"][PASSPORT_10] is False
    await db_tx.execute(_half(M425, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_k_a_service_reactivated_by_hand_between_the_halves_is_left_as_it_is(db_tx) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 0))
    await db_tx.execute(
        f"UPDATE {SCHEMA}.practice_types SET is_active = true WHERE code = 'other_passport_5yr'"
    )
    await db_tx.execute(_half(M425, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_k_no_service_is_reactivated_where_the_forward_half_wrote_no_row_of_part_two(
    db_tx,
) -> None:
    await _after_417(db_tx)
    for code in NEW_CODES:
        await db_tx.execute(
            f"INSERT INTO {SCHEMA}.service_cards (practice_type_id, block, active, updated_by) "
            f"SELECT id, 'visa', true, 'someone' FROM {SCHEMA}.practice_types WHERE code = $1",
            code,
        )
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M425, 0))
    after = await _snapshot(db_tx)
    assert after["types"] == {**before["types"], **dict.fromkeys(RETIRED, False)}
    await db_tx.execute(_half(M425, 1))
    again = await _snapshot(db_tx)
    assert again["types"] == after["types"]
    assert again["docs"] == before["docs"]


@pytest.mark.asyncio
async def test_k_a_practice_of_a_retired_service_created_before_is_still_read(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    practice = await _practice(db_tx, PASSPORT_10)
    await db_tx.executemany(
        f"INSERT INTO {SCHEMA}.practice_required_documents "
        f"(practice_id, document_type, document_label, description, created_by) "
        f"VALUES ($1, $2, $3, $4, 'staff')",
        [
            (practice, "passport", "Passport", "Your passport."),
            (practice, "photo", "Photo", "A recent photo."),
        ],
    )

    async def reads() -> tuple:
        state, usable = await practice_card_state(db_tx, practice)
        required = await db_tx.fetch(REQUIRED_DOCUMENTS_SQL, practice)
        return (
            (state["code"], state["card_active"], usable),
            await card_documents_for_practice(db_tx, practice),
            [(r["document_type"], r["document_label"], r["description"]) for r in required],
            await situation_for_practice(db_tx, practice),
        )

    before = await reads()
    assert before[0] == (PASSPORT_10, None, False)
    assert before[1] == {"available": False, "documents": []}
    assert [r[0] for r in before[2]] == ["passport", "photo"]

    await db_tx.execute(_half(M425, 0))
    assert (
        await db_tx.fetchval(
            f"SELECT is_active FROM {SCHEMA}.practice_types WHERE code = $1", PASSPORT_10
        )
        is False
    )
    assert await reads() == before
    await db_tx.execute(_half(M425, 1))
    assert await reads() == before
