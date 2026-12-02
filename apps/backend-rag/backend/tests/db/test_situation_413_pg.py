"""The situation of a practice on a real Postgres: migration 413 executed (not parsed) on top of
396, 405, 406, 408, 409 and 411 in a scratch schema, and the staff read that uses it.

Everything lives in a scratch schema first on the search path, inside the rolled-back transaction:
the card tables, ``practice_types``, ``practices`` and ``practice_required_documents``. Nothing here
reads or writes the public tables, whatever they hold. In CI the public ``practice_types`` already
holds seeded codes (``ext_b1_voa``, ``visa_b1_voa`` from migration 221), because the test database
is migrated before pytest runs, not because another test left them. Invented names only.
"""

from __future__ import annotations

import json
from pathlib import Path

import asyncpg
import pytest

from backend.app.core.config import settings
from backend.services.crm.practice_situation import situation_for_practice

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
FIXTURES = BACKEND / "tests" / "unit" / "services" / "crm" / "fixtures"
MARK = "-- === ROLLBACK ==="
SCHEMA = "zz_situation_413"
EARLIER = (
    "396_service_cards.sql",
    "405_service_cards_held_batch_1.sql",
    "406_service_cards_batch_1_followup.sql",
    "408_service_cards_held_batch_2.sql",
    "409_service_cards_wording.sql",
    "411_service_cards_batch_3.sql",
)
M413 = "413_situation.sql"
SCRATCH_DDL = (
    f"""
CREATE TABLE {SCHEMA}.practice_types (
    id serial PRIMARY KEY, code varchar UNIQUE, is_active boolean
)
""",
    f"""
CREATE TABLE {SCHEMA}.practices (
    id serial PRIMARY KEY,
    practice_type_id integer REFERENCES {SCHEMA}.practice_types(id),
    status varchar(50) NOT NULL DEFAULT 'in_progress'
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
DATA = json.loads((FIXTURES / "situation_413.json").read_text(encoding="utf-8"))
ROWS = DATA["conditions"]
PAIRS = [
    (r["code"], r["document_type"], c["key"], c["answers"]) for r in ROWS for c in r["conditions"]
]
CODES = sorted(
    {
        card["code"]
        for name in CARD_FIXTURES
        for card in json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]
    }
)
CODE_OTHER = "other_epo"
CODE_INTERN = "visa_c22_internship_60d"
CODE_MERP = "kitap_dependent_merp"
ARMED = ",".join(CODES)
OWN_SENTENCES = {(r["code"], r["document_type"]): r["condition_text"] for r in ROWS}


def _half(name: str, index: int) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)[index]


async def _after_411(conn: asyncpg.Connection, *, without: str | None = None) -> None:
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


async def _arm(conn: asyncpg.Connection, monkeypatch, *, with_413: bool = True) -> None:
    await _after_411(conn)
    if with_413:
        await conn.execute(_half(M413, 0))
    monkeypatch.setattr(settings, "service_cards_seeding_codes", ARMED)


async def _practice(conn: asyncpg.Connection, code: str, status: str = "in_progress") -> int:
    type_id = await conn.fetchval(f"SELECT id FROM {SCHEMA}.practice_types WHERE code = $1", code)
    return await conn.fetchval(
        f"INSERT INTO {SCHEMA}.practices (practice_type_id, status) VALUES ($1, $2) RETURNING id",
        type_id,
        status,
    )


async def _answer(conn, practice: int, key: str, value: str, source: str = "confirmed") -> None:
    await conn.execute(
        "INSERT INTO practice_situation (practice_id, key, value, source) VALUES ($1, $2, $3, $4)",
        practice,
        key,
        value,
        source,
    )


async def _conditions(conn) -> list[tuple]:
    rows = await conn.fetch(
        f"""SELECT pt.code, d.document_type, d.condition_text, c.key, c.answers
            FROM {SCHEMA}.service_card_document_conditions c
            JOIN {SCHEMA}.service_card_documents d ON d.id = c.document_id
            JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id
            ORDER BY pt.code, d.document_type, c.key"""
    )
    return [tuple(r.values()) for r in rows]


async def _card_rows(conn) -> list[tuple]:
    rows = await conn.fetch(f"SELECT * FROM {SCHEMA}.service_card_documents ORDER BY id")
    return [tuple(r.values()) for r in rows]


def _question(situation: dict, key: str) -> dict:
    (found,) = [q for q in situation["questions"] if q["key"] == key]
    return found


def _keys(situation: dict) -> list[str]:
    return [q["key"] for q in situation["questions"]]


def _added(situation: dict, key: str, answer: str) -> list[str]:
    return [a["document_type"] for a in _question(situation, key)["adds"][answer]]


# ------------------------------------------------------------------ the migration


@pytest.mark.asyncio
async def test_the_migration_lands_the_questions_and_every_condition_of_the_list(db_tx) -> None:
    await _after_411(db_tx)
    await db_tx.execute(_half(M413, 0))
    questions = await db_tx.fetch(f"SELECT * FROM {SCHEMA}.situation_questions ORDER BY sort_order")
    assert [q["key"] for q in questions] == [q["key"] for q in DATA["questions"]]
    assert [q["sort_order"] for q in questions] == list(range(1, 14))
    assert all(q["active"] is True for q in questions)
    assert [json.loads(q["answers"]) for q in questions] == [
        q["answers"] for q in DATA["questions"]
    ]
    assert [q["fact_of"] for q in questions] == [q["fact_of"] for q in DATA["questions"]]
    got = await _conditions(db_tx)
    assert len(got) == len(PAIRS) == 105
    want = [
        (code, doc, OWN_SENTENCES[(code, doc)], key, answers) for code, doc, key, answers in PAIRS
    ]
    assert sorted(got) == sorted(want)
    assert await db_tx.fetchval(f"SELECT count(*) FROM {SCHEMA}.practice_situation") == 0


@pytest.mark.asyncio
async def test_a_card_row_whose_sentence_was_edited_gets_no_condition_the_others_do(db_tx) -> None:
    await _after_411(db_tx)
    code, doc = CODE_OTHER, "marriage_certificate"
    await db_tx.execute(
        f"UPDATE {SCHEMA}.service_card_documents d SET condition_text = 'only when somebody edited this' "
        f"FROM {SCHEMA}.practice_types pt WHERE pt.id = d.practice_type_id "
        f"AND pt.code = $1 AND d.document_type = $2",
        code,
        doc,
    )
    await db_tx.execute(_half(M413, 0))
    got = await _conditions(db_tx)
    assert [t for t in got if (t[0], t[1]) == (code, doc)] == []
    assert len(got) == 105 - sum(1 for p in PAIRS if p[:2] == (code, doc))
    assert any(t[0] == code and t[1] == "birth_certificate" for t in got)


@pytest.mark.asyncio
async def test_a_row_added_through_the_request_loop_on_a_listed_key_gets_none(db_tx) -> None:
    await _after_411(db_tx)
    code, doc = CODE_OTHER, "marriage_certificate"
    await db_tx.execute(
        f"UPDATE {SCHEMA}.service_card_documents d SET source = 'request' "
        f"FROM {SCHEMA}.practice_types pt WHERE pt.id = d.practice_type_id "
        f"AND pt.code = $1 AND d.document_type = $2",
        code,
        doc,
    )
    await db_tx.execute(_half(M413, 0))
    got = await _conditions(db_tx)
    assert [t for t in got if (t[0], t[1]) == (code, doc)] == []
    assert len(got) == 105 - sum(1 for p in PAIRS if p[:2] == (code, doc))


@pytest.mark.asyncio
async def test_a_code_absent_from_the_database_changes_nothing_and_does_not_fail(db_tx) -> None:
    await _after_411(db_tx, without=CODE_INTERN)
    await db_tx.execute(_half(M413, 0))
    got = await _conditions(db_tx)
    assert [t for t in got if t[0] == CODE_INTERN] == []
    assert len(got) == 105 - sum(1 for p in PAIRS if p[0] == CODE_INTERN)
    assert await db_tx.fetchval(f"SELECT count(*) FROM {SCHEMA}.situation_questions") == 13


@pytest.mark.asyncio
async def test_replaying_the_insert_statements_of_413_leaves_the_same_state(
    db_tx,
) -> None:
    await _after_411(db_tx)
    await db_tx.execute(_half(M413, 0))
    first = (await _conditions(db_tx), await _card_rows(db_tx))
    questions = await db_tx.fetch(f"SELECT * FROM {SCHEMA}.situation_questions ORDER BY key")
    # The tables exist after the first run: the data statements are what runs again.
    forward = _half(M413, 0)
    data_part = forward[forward.index("-- Questions:") :]
    await db_tx.execute(data_part)
    assert (await _conditions(db_tx), await _card_rows(db_tx)) == first
    again = await db_tx.fetch(f"SELECT * FROM {SCHEMA}.situation_questions ORDER BY key")
    assert [tuple(r.values()) for r in again] == [tuple(r.values()) for r in questions]


@pytest.mark.asyncio
async def test_deleting_a_card_row_deletes_its_conditions(db_tx) -> None:
    await _after_411(db_tx)
    await db_tx.execute(_half(M413, 0))
    before = len(await _conditions(db_tx))
    await db_tx.execute(
        f"DELETE FROM {SCHEMA}.service_card_documents d USING {SCHEMA}.practice_types pt "
        f"WHERE pt.id = d.practice_type_id AND pt.code = $1 AND d.document_type = 'birth_certificate'",
        CODE_OTHER,
    )
    left = await _conditions(db_tx)
    assert before - len(left) == 1
    assert not [t for t in left if t[0] == CODE_OTHER and t[1] == "birth_certificate"]


@pytest.mark.asyncio
async def test_the_rollback_leaves_no_table_of_the_three_and_no_card_row_changed(db_tx) -> None:
    await _after_411(db_tx)
    before = await _card_rows(db_tx)
    await db_tx.execute(_half(M413, 0))
    await db_tx.execute(_half(M413, 1))
    left = await db_tx.fetch(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = $1 "
        "AND table_name IN ('situation_questions', 'service_card_document_conditions', "
        "'practice_situation')",
        SCHEMA,
    )
    assert left == []
    assert await _card_rows(db_tx) == before


@pytest.mark.asyncio
async def test_the_checks_refuse_a_bad_key_an_empty_answers_array_and_a_source(db_tx) -> None:
    await _after_411(db_tx)
    await db_tx.execute(_half(M413, 0))
    practice = await _practice(db_tx, CODE_OTHER)
    refused = (asyncpg.CheckViolationError,)

    async def bad(sql: str, *args) -> None:
        await db_tx.execute("SAVEPOINT s")
        with pytest.raises(refused):
            await db_tx.execute(sql, *args)
        await db_tx.execute("ROLLBACK TO SAVEPOINT s")

    insert = (
        "INSERT INTO situation_questions (key, question, answers, fact_of, sort_order) "
        "VALUES ($1, 'q', $2::jsonb, $3, 99)"
    )
    two = json.dumps([{"value": "a", "label": "A"}, {"value": "b", "label": "B"}])
    await bad(insert, "Bad Key", two, "person")
    await bad(insert, "x", two, "person")
    await bad(insert, "zz_key", "[]", "person")
    await bad(insert, "zz_key", json.dumps([{"value": "a", "label": "A"}]), "person")
    await bad(insert, "zz_key", json.dumps({"value": "a"}), "person")
    await bad(insert, "zz_key", two, "nobody")
    await db_tx.execute(insert, "zz_key", two, "company")

    document = await db_tx.fetchval(f"SELECT id FROM {SCHEMA}.service_card_documents LIMIT 1")
    await bad(
        "INSERT INTO service_card_document_conditions (document_id, key, answers) "
        "VALUES ($1, 'zz_key', ARRAY[]::text[])",
        document,
    )
    await bad(
        "INSERT INTO practice_situation (practice_id, key, value, source) "
        "VALUES ($1, 'zz_key', 'a', 'guessed')",
        practice,
    )
    await _answer(db_tx, practice, "zz_key", "a", "proposed")


def _rows_for(code: str, key: str, answer: str) -> list[str]:
    """The card rows of the fixture that name this key with this answer, in fixture (card) order."""
    return [
        r["document_type"]
        for r in ROWS
        if r["code"] == code
        and any(c["key"] == key and answer in c["answers"] for c in r["conditions"])
    ]


def _adds(situation: dict, key: str, answer: str) -> dict[str, dict]:
    return {a["document_type"]: a for a in _question(situation, key)["adds"][answer]}


# ------------------------------------------------------------------ the staff read


@pytest.mark.asyncio
async def test_a_practice_of_other_epo_gets_one_question_with_eight_answers(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _practice(db_tx, CODE_OTHER)
    situation = await situation_for_practice(db_tx, practice)
    assert situation["available"] is True
    assert _keys(situation) == ["holder_permit_kind"]
    permit = _question(situation, "holder_permit_kind")
    assert permit["value"] is None and permit["source"] is None
    assert permit["fact_of"] == "practice"
    assert [a["value"] for a in permit["answers"]] == [
        "limited_work",
        "permanent_work",
        "investor",
        "family_spouse",
        "family_child",
        "family_other",
        "remote_worker",
        "other",
    ]
    assert list(permit["adds"]) == [a["value"] for a in permit["answers"]]
    for answer in permit["adds"]:
        want = _rows_for(CODE_OTHER, "holder_permit_kind", answer)
        assert _added(situation, "holder_permit_kind", answer) == want, answer
        for entry in permit["adds"][answer]:
            assert set(entry) == {"document_type", "label", "also_needs"}
            assert entry["also_needs"] == []
    assert permit["adds"]["other"] == []
    spouse = _added(situation, "holder_permit_kind", "family_spouse")
    assert _added(situation, "holder_permit_kind", "family_other") == spouse
    child = _added(situation, "holder_permit_kind", "family_child")
    assert len(spouse) >= 3 and set(child) > set(spouse)
    assert [d for d in child if d not in spouse] == ["birth_certificate"]
    for answer in ("limited_work", "investor", "remote_worker"):
        assert _added(situation, "holder_permit_kind", answer)
    assert "condition_text" not in json.dumps(situation) and "only when" not in json.dumps(
        situation
    )


@pytest.mark.asyncio
async def test_the_merp_card_asks_three_questions_and_the_two_key_row_waits_for_the_other_key(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _practice(db_tx, CODE_MERP)
    situation = await situation_for_practice(db_tx, practice)
    assert _keys(situation) == ["family_tie", "applicant_age", "sponsor_id_area"]
    assert _added(situation, "family_tie", "child") == ["birth_certificate"]
    assert _adds(situation, "family_tie", "child")["birth_certificate"]["also_needs"] == [
        "applicant_age"
    ]
    assert _adds(situation, "applicant_age", "unmarried_minor")["birth_certificate"][
        "also_needs"
    ] == ["family_tie"]
    assert _added(situation, "family_tie", "spouse") == []
    assert _added(situation, "applicant_age", "adult") == ["integration_statement"]


@pytest.mark.asyncio
async def test_a_confirmed_answer_satisfies_also_needs_a_proposed_one_does_not(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _practice(db_tx, CODE_MERP)
    await _answer(db_tx, practice, "applicant_age", "unmarried_minor", "proposed")
    situation = await situation_for_practice(db_tx, practice)
    age = _question(situation, "applicant_age")
    assert (age["value"], age["source"]) == ("unmarried_minor", "proposed")
    assert _adds(situation, "family_tie", "child")["birth_certificate"]["also_needs"] == [
        "applicant_age"
    ]

    await db_tx.execute(
        "UPDATE practice_situation SET source = 'confirmed' WHERE practice_id = $1", practice
    )
    situation = await situation_for_practice(db_tx, practice)
    assert _question(situation, "applicant_age")["source"] == "confirmed"
    assert _adds(situation, "family_tie", "child")["birth_certificate"]["also_needs"] == []

    await db_tx.execute(
        "UPDATE practice_situation SET value = 'adult' WHERE practice_id = $1", practice
    )
    situation = await situation_for_practice(db_tx, practice)
    assert _added(situation, "family_tie", "child") == ["birth_certificate"]
    assert _adds(situation, "family_tie", "child")["birth_certificate"]["also_needs"] == [
        "applicant_age"
    ]


@pytest.mark.asyncio
async def test_a_row_already_on_the_practice_as_a_slot_is_not_listed(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _practice(db_tx, CODE_OTHER)
    before = await situation_for_practice(db_tx, practice)
    assert "marriage_certificate" in _added(before, "holder_permit_kind", "family_spouse")
    await db_tx.execute(
        "INSERT INTO practice_required_documents (practice_id, document_type, document_label) "
        "VALUES ($1, 'marriage_certificate', 'Zz label')",
        practice,
    )
    after = await situation_for_practice(db_tx, practice)
    assert _keys(after) == _keys(before)
    for answer in ("family_spouse", "family_child", "family_other"):
        assert "marriage_certificate" not in _added(after, "holder_permit_kind", answer)
        assert _added(after, "holder_permit_kind", answer) == [
            d for d in _added(before, "holder_permit_kind", answer) if d != "marriage_certificate"
        ]


@pytest.mark.asyncio
async def test_an_inactive_card_row_or_an_inactive_question_is_not_used(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _practice(db_tx, CODE_OTHER)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.service_card_documents d SET active = false FROM {SCHEMA}.practice_types pt "
        f"WHERE pt.id = d.practice_type_id AND pt.code = $1 AND d.document_type = 'marriage_certificate'",
        CODE_OTHER,
    )
    situation = await situation_for_practice(db_tx, practice)
    assert "marriage_certificate" not in _added(situation, "holder_permit_kind", "family_spouse")
    assert "birth_certificate" in _added(situation, "holder_permit_kind", "family_child")

    merp = await _practice(db_tx, CODE_MERP)
    both = await situation_for_practice(db_tx, merp)
    assert _added(both, "family_tie", "child") == ["birth_certificate"]
    # In the list this is the only row of the card that names family_tie.
    assert _rows_for(CODE_MERP, "family_tie", "child") == ["birth_certificate"]
    assert _rows_for(CODE_MERP, "family_tie", "spouse") == []
    await db_tx.execute(
        f"UPDATE {SCHEMA}.situation_questions SET active = false WHERE key = 'applicant_age'"
    )
    situation = await situation_for_practice(db_tx, merp)
    # The two-key row names a switched-off question: it is listed under no answer at all.
    assert "applicant_age" not in _keys(situation)
    assert "birth_certificate" not in json.dumps(situation)
    assert "family_tie" not in _keys(situation)
    assert "sponsor_id_area" in _keys(situation)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.situation_questions SET active = true WHERE key = 'applicant_age'"
    )
    assert await situation_for_practice(db_tx, merp) == both

    await db_tx.execute(
        f"UPDATE {SCHEMA}.situation_questions SET active = false WHERE key = 'holder_permit_kind'"
    )
    assert await situation_for_practice(db_tx, practice) == {"available": True, "questions": []}


@pytest.mark.asyncio
async def test_a_card_with_no_structured_row_gets_available_and_no_questions(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, with_413=True)
    await db_tx.execute(f"DELETE FROM {SCHEMA}.service_card_document_conditions")
    practice = await _practice(db_tx, CODE_OTHER)
    assert await situation_for_practice(db_tx, practice) == {"available": True, "questions": []}


@pytest.mark.asyncio
async def test_a_closed_practice_an_inactive_card_and_an_unarmed_code_are_not_available(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    off = {"available": False, "questions": []}
    for status in ("completed", "cancelled"):
        assert (
            await situation_for_practice(db_tx, await _practice(db_tx, CODE_OTHER, status)) == off
        )
    practice = await _practice(db_tx, CODE_OTHER)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.service_cards sc SET active = false FROM {SCHEMA}.practice_types pt "
        f"WHERE pt.id = sc.practice_type_id AND pt.code = $1",
        CODE_OTHER,
    )
    assert await situation_for_practice(db_tx, practice) == off
    await db_tx.execute(
        f"UPDATE {SCHEMA}.service_cards sc SET active = true FROM {SCHEMA}.practice_types pt "
        f"WHERE pt.id = sc.practice_type_id AND pt.code = $1",
        CODE_OTHER,
    )
    assert (await situation_for_practice(db_tx, practice))["available"] is True
    monkeypatch.setattr(settings, "service_cards_seeding_codes", CODE_INTERN)
    assert await situation_for_practice(db_tx, practice) == off
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "")
    assert await situation_for_practice(db_tx, practice) == off


@pytest.mark.asyncio
async def test_a_missing_practice_is_none(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    missing = await db_tx.fetchval("SELECT COALESCE(MAX(id), 0) + 1000 FROM practices")
    assert await situation_for_practice(db_tx, missing) is None


@pytest.mark.asyncio
async def test_the_internship_card_asks_whether_the_host_company_sponsors(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _practice(db_tx, CODE_INTERN)
    situation = await situation_for_practice(db_tx, practice)
    assert _keys(situation) == ["host_company_sponsors"]
    company = _rows_for(CODE_INTERN, "host_company_sponsors", "yes")
    assert len(company) == 8
    assert _added(situation, "host_company_sponsors", "yes") == company
    assert _added(situation, "host_company_sponsors", "no") == []
    for entry in _question(situation, "host_company_sponsors")["adds"]["yes"]:
        assert entry["also_needs"] == []


# Expectations below are written here, not read from the fixture: a fixture and a migration that
# agree on a wrong map must still fail.


@pytest.mark.asyncio
async def test_a_child_under_18_is_one_answer_and_a_married_minor_is_another(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    for age, also in (
        ("unmarried_minor", []),
        ("married_minor", []),
        ("adult", ["applicant_age"]),
    ):
        practice = await _practice(db_tx, CODE_MERP)
        await _answer(db_tx, practice, "family_tie", "child", "confirmed")
        await _answer(db_tx, practice, "applicant_age", age, "confirmed")
        situation = await situation_for_practice(db_tx, practice)
        assert _added(situation, "family_tie", "child") == ["birth_certificate"], age
        assert _adds(situation, "family_tie", "child")["birth_certificate"]["also_needs"] == also, (
            age
        )
    fresh = await situation_for_practice(db_tx, await _practice(db_tx, CODE_MERP))
    assert [a["value"] for a in _question(fresh, "applicant_age")["answers"]] == [
        "adult",
        "married_minor",
        "unmarried_minor",
    ]
    assert _added(fresh, "applicant_age", "adult") == ["integration_statement"]
    assert _added(fresh, "applicant_age", "married_minor") == [
        "integration_statement",
        "birth_certificate",
    ]
    assert _added(fresh, "applicant_age", "unmarried_minor") == ["birth_certificate"]


@pytest.mark.asyncio
@pytest.mark.parametrize("code", ["other_epo", "other_erp"])
async def test_a_limited_work_permit_and_a_permanent_one_do_not_ask_the_same_papers(
    db_tx, monkeypatch, code: str
) -> None:
    await _arm(db_tx, monkeypatch)
    situation = await situation_for_practice(db_tx, await _practice(db_tx, code))
    permit = _question(situation, "holder_permit_kind")
    assert [a["value"] for a in permit["answers"]] == [
        "limited_work",
        "permanent_work",
        "investor",
        "family_spouse",
        "family_child",
        "family_other",
        "remote_worker",
        "other",
    ]
    assert _added(situation, "holder_permit_kind", "limited_work") == [
        "work_permit_rptka",
        "dkptka_payment_proof",
    ]
    assert _added(situation, "holder_permit_kind", "permanent_work") == ["dkptka_payment_proof"]


@pytest.mark.asyncio
async def test_a_practice_type_already_in_the_public_table_does_not_break_the_harness(
    db_tx,
) -> None:
    await db_tx.execute(
        "INSERT INTO public.practice_types (code, name) VALUES ('ext_b1_voa', 'zz leftover') "
        "ON CONFLICT (code) DO NOTHING"
    )
    await _after_411(db_tx)
    await db_tx.execute(_half(M413, 0))
    assert await db_tx.fetchval(f"SELECT count(*) FROM {SCHEMA}.situation_questions") == 13
    assert len(await _conditions(db_tx)) == len(PAIRS) == 105
