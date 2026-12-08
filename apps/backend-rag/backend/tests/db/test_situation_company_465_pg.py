"""Company questions on the live company cards, on a real Postgres: migration 465 executed (not parsed)
on top of the card migrations (396 to 417), 426 and 441 in a scratch schema, compared with the reviewed
list of 11 questions and 34 condition records and, for everything it does not name, with what the cards,
the conditions, the catalogue, the practices and their slots held before. The behaviour half drives
answer_situation and situation_for_practice with seeding armed, one practice per company code.

Everything the code under test touches lives in a scratch schema first on the search path: the card
and situation tables, and also practice_types, practices and practice_required_documents,
created there by name. The public tables are never written. Invented names only.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import asyncpg
import pytest

from backend.app.core.config import settings
from backend.services.crm.card_documents import CardDocumentRefused, add_card_document
from backend.services.crm.practice_situation import answer_situation, situation_for_practice
from backend.services.crm.service_cards import seed_required_documents_from_card

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
FIXTURES = BACKEND / "tests" / "unit" / "services" / "crm" / "fixtures"
MARK = "-- === ROLLBACK ==="
SCHEMA = "zz_situation_company_465"
EARLIER = (
    "396_service_cards.sql",
    "405_service_cards_held_batch_1.sql",
    "406_service_cards_batch_1_followup.sql",
    "408_service_cards_held_batch_2.sql",
    "409_service_cards_wording.sql",
    "411_service_cards_batch_3.sql",
    "413_situation.sql",
    "414_service_cards_company.sql",
    "415_service_cards_round2.sql",
    "416_service_cards_company_followup.sql",
    "417_service_cards_tax.sql",
    "426_service_cards_company_round3.sql",
    "441_service_links.sql",  # the write asks the links (D5a): their tables must exist
)
M465 = "465_situation_company_questions.sql"
USER = "staff@example.test"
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


def _codes(name: str) -> list[str]:
    data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return [card["code"] for card in data["cards"]]


RETIRED = [
    c["code"]
    for c in json.loads((FIXTURES / "company_cards_round3.json").read_text(encoding="utf-8"))[
        "catalogue"
    ]
]
CODES = sorted(
    {
        code
        for name in (
            "visa_cards_seed.json",
            "visa_cards_batch1.json",
            "visa_cards_batch1_followup.json",
            "visa_cards_batch2.json",
            "visa_cards_batch3.json",
            "company_cards_batch4.json",
            "tax_cards_batch5.json",
        )
        for code in _codes(name)
    }
    | set(RETIRED)
)
PT_PMA, REVISION, DISSOLVING = "company_pt_pma", "company_revision", "company_dissolving"
SLHS, VILLA, HOTEL, ALCOHOL = (
    "company_slhs",
    "company_sls_villa",
    "company_sls_hotel",
    "company_alcohol_bc",
)
AKTA = "company_revision_akta"
SEVEN = (PT_PMA, REVISION, DISSOLVING, SLHS, VILLA, HOTEL, ALCOHOL)

# The 11 questions, written out: key, question, fact_of, sort order, answer values in order.
QUESTIONS = (
    (
        "alcohol_filing",
        "Is this a first filing of the direct-seller permit (SKPL) for this premises, or a renewal of it?",
        "practice",
        20,
        ("first_filing", "renewal"),
    ),
    (
        "nppbkc_status",
        "For these premises, does the company need a new NPPBKC, or does it already hold a valid one?",
        "practice",
        21,
        ("needs_new_nppbkc", "has_valid_nppbkc"),
    ),
    (
        "inspection_report_recent",
        "Is a customs location-inspection report issued within the last 3 months available for these premises?",
        "practice",
        22,
        ("yes", "no"),
    ),
    (
        "drinking_water_depot",
        "Is the food premises a drinking-water depot?",
        "practice",
        23,
        ("yes", "no"),
    ),
    (
        "holds_standard_certificate",
        "Does the business hold a Standard Certificate or a licence for the food activity at this premises?",
        "practice",
        24,
        ("yes", "no"),
    ),
    (
        "outlet_tier",
        "Which level does the property's own food outlet fall under?",
        "practice",
        25,
        ("slhs_level", "label_hsp_level", "other_management_own_slhs", "no_own_outlet"),
    ),
    (
        "has_pool_or_bathing",
        "Does the property have a pool, a spa or a public bathing facility?",
        "practice",
        26,
        ("yes", "no"),
    ),
    (
        "officers_without_shares",
        "Does the company have a director or a commissioner who holds no shares?",
        "company",
        27,
        ("none", "director", "commissioner", "both"),
    ),
    (
        "revision_needs_resolution",
        "Does the revision amend the articles, change directors or commissioners, or record the RUPST?",
        "practice",
        28,
        ("yes", "no"),
    ),
    (
        "revision_concerns_villa_premises",
        "Does the revision concern a villa premises of the company?",
        "practice",
        29,
        ("yes", "no"),
    ),
    (
        "director_absent",
        "Is a director unable to sign in person?",
        "practice",
        30,
        ("yes", "no"),
    ),
)
KEYS = [q[0] for q in QUESTIONS]
# The 34 condition records, written out: (code, document_type, key, answers). Two lines on a row
# mean BOTH hold.
RECORDS = (
    (
        "company_pt_pma",
        "director_passport",
        "officers_without_shares",
        (
            "director",
            "both",
        ),
    ),
    (
        "company_pt_pma",
        "commissioner_passport",
        "officers_without_shares",
        (
            "commissioner",
            "both",
        ),
    ),
    ("company_revision", "shareholders_resolution", "revision_needs_resolution", ("yes",)),
    ("company_revision", "premises_location_map", "revision_concerns_villa_premises", ("yes",)),
    ("company_revision", "premises_lease_agreement", "revision_concerns_villa_premises", ("yes",)),
    ("company_revision", "premises_land_certificate", "revision_concerns_villa_premises", ("yes",)),
    (
        "company_revision",
        "director_passport",
        "officers_without_shares",
        (
            "director",
            "both",
        ),
    ),
    (
        "company_revision",
        "commissioner_passport",
        "officers_without_shares",
        (
            "commissioner",
            "both",
        ),
    ),
    ("company_dissolving", "notarial_power_of_attorney", "director_absent", ("yes",)),
    ("company_slhs", "food_safety_training_certificate_handlers", "drinking_water_depot", ("no",)),
    ("company_slhs", "dam_hygiene_training_certificate", "drinking_water_depot", ("yes",)),
    ("company_slhs", "sertifikat_standar", "holds_standard_certificate", ("yes",)),
    ("company_slhs", "depot_water_lab_results", "drinking_water_depot", ("yes",)),
    (
        "company_sls_villa",
        "food_handler_health_briefing_letter",
        "outlet_tier",
        ("label_hsp_level",),
    ),
    (
        "company_sls_villa",
        "food_safety_training_certificate_handlers",
        "outlet_tier",
        ("slhs_level",),
    ),
    ("company_sls_villa", "pool_water_lab_results", "has_pool_or_bathing", ("yes",)),
    (
        "company_sls_hotel",
        "food_handler_health_briefing_letter",
        "outlet_tier",
        ("label_hsp_level",),
    ),
    (
        "company_sls_hotel",
        "food_safety_training_certificate_handlers",
        "outlet_tier",
        ("slhs_level",),
    ),
    ("company_sls_hotel", "pool_water_lab_results", "has_pool_or_bathing", ("yes",)),
    ("company_alcohol_bc", "nppbkc_certificate", "alcohol_filing", ("renewal",)),
    ("company_alcohol_bc", "slhs_certificate", "alcohol_filing", ("renewal",)),
    ("company_alcohol_bc", "building_permit_or_slf", "alcohol_filing", ("renewal",)),
    ("company_alcohol_bc", "nppbkc_application_letter", "nppbkc_status", ("needs_new_nppbkc",)),
    (
        "company_alcohol_bc",
        "nppbkc_presentation_readiness_letter",
        "nppbkc_status",
        ("needs_new_nppbkc",),
    ),
    ("company_alcohol_bc", "nitku_registration_proof", "nppbkc_status", ("needs_new_nppbkc",)),
    ("company_alcohol_bc", "nppbkc_sworn_statement", "nppbkc_status", ("needs_new_nppbkc",)),
    (
        "company_alcohol_bc",
        "nppbkc_location_inspection_request",
        "nppbkc_status",
        ("needs_new_nppbkc",),
    ),
    (
        "company_alcohol_bc",
        "nppbkc_location_inspection_request",
        "inspection_report_recent",
        ("no",),
    ),
    ("company_alcohol_bc", "premises_site_plan", "nppbkc_status", ("needs_new_nppbkc",)),
    ("company_alcohol_bc", "premises_site_plan", "inspection_report_recent", ("no",)),
    ("company_alcohol_bc", "premises_floor_plan", "nppbkc_status", ("needs_new_nppbkc",)),
    ("company_alcohol_bc", "premises_floor_plan", "inspection_report_recent", ("no",)),
    ("company_alcohol_bc", "building_permit", "nppbkc_status", ("needs_new_nppbkc",)),
    ("company_alcohol_bc", "building_permit", "inspection_report_recent", ("no",)),
)
EXPECTED: dict[tuple[str, str], dict[str, list[str]]] = {}
for _code, _doc, _key_, _answers in RECORDS:
    EXPECTED.setdefault((_code, _doc), {})[_key_] = sorted(_answers)
FOUR_INSPECTION_ROWS = [
    "nppbkc_location_inspection_request",
    "premises_site_plan",
    "premises_floor_plan",
    "building_permit",
]


def _half(name: str, index: int) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)[index]


async def _after_earlier(conn: asyncpg.Connection, *, without: str | None = None) -> None:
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


async def _arm(conn, monkeypatch, *, forward: bool = True, without: str | None = None) -> None:
    await _after_earlier(conn, without=without)
    if forward:
        await conn.execute(_half(M465, 0))
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")


async def _records(conn) -> dict[tuple[str, str], dict[str, list[str]]]:
    out: dict[tuple[str, str], dict[str, list[str]]] = {}
    for r in await conn.fetch(
        f"""SELECT pt.code, d.document_type, c.key, c.answers
            FROM {SCHEMA}.service_card_document_conditions c
            JOIN {SCHEMA}.service_card_documents d ON d.id = c.document_id
            JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id
            WHERE c.key = ANY($1::text[])""",
        KEYS,
    ):
        out.setdefault((r["code"], r["document_type"]), {})[r["key"]] = sorted(r["answers"])
    return out


async def _snapshot(conn) -> dict:
    """Every card row, card and condition, the catalogue, the practices and their slots, and the
    situation tables."""
    docs = {}
    for r in await conn.fetch(
        f"SELECT pt.code, d.* FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id"
    ):
        row = dict(r)
        for dropped in ("id", "practice_type_id", "created_at"):
            row.pop(dropped)
        docs[(row["code"], row["document_type"])] = row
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
    other = {}
    for table in ("situation_questions", "practice_situation", "practices"):
        rows = await conn.fetch(f"SELECT * FROM {SCHEMA}.{table} ORDER BY 1, 2")
        other[table] = [tuple(r.values()) for r in rows]
    slots = await conn.fetch(f"SELECT * FROM {SCHEMA}.practice_required_documents ORDER BY id")
    other["slots"] = [tuple(r.values()) for r in slots]
    return {"docs": docs, "cards": cards, "conditions": conditions, "types": types, "other": other}


def _without_new(snap: dict) -> dict:
    """The snapshot without the 11 questions and the records and answers on their keys."""
    out = copy.deepcopy(snap)
    out["conditions"] = [c for c in out["conditions"] if c[3] not in KEYS]
    out["other"]["situation_questions"] = [
        q for q in out["other"]["situation_questions"] if q[0] not in KEYS
    ]
    out["other"]["practice_situation"] = [
        a for a in out["other"]["practice_situation"] if a[1] not in KEYS
    ]
    return out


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


async def _practice(conn, code: str) -> int:
    type_id = await conn.fetchval(f"SELECT id FROM {SCHEMA}.practice_types WHERE code = $1", code)
    return await conn.fetchval(
        f"INSERT INTO {SCHEMA}.practices (practice_type_id, status) VALUES ($1, 'in_progress') "
        f"RETURNING id",
        type_id,
    )


async def _seeded(conn, code: str) -> int:
    practice = await _practice(conn, code)
    type_id = await conn.fetchval(f"SELECT id FROM {SCHEMA}.practice_types WHERE code = $1", code)
    assert await seed_required_documents_from_card(conn, practice, type_id, "staff") is not None
    return practice


async def _slots(conn, practice: int) -> list[str]:
    rows = await conn.fetch(
        f"SELECT document_type FROM {SCHEMA}.practice_required_documents "
        f"WHERE practice_id = $1 ORDER BY id",
        practice,
    )
    return [r["document_type"] for r in rows]


async def _put(conn, practice: int, key: str, value: str) -> dict:
    return await answer_situation(conn, practice, key, value, USER)


def _added(result: dict) -> list[str]:
    return sorted(slot["document_type"] for slot in result["added"])


# ------------------------------------------------------------------ A: the forward half


def test_a_the_reviewed_list_has_11_questions_34_records_on_30_rows() -> None:
    assert len(QUESTIONS) == 11 and len(RECORDS) == 34 and len(EXPECTED) == 30
    assert {c for c, _ in EXPECTED} == set(SEVEN)
    assert {doc for (_, doc), v in EXPECTED.items() if len(v) == 2} == set(FOUR_INSPECTION_ROWS)
    assert sum(1 for v in EXPECTED.values() if len(v) == 2) == 4
    for conds in EXPECTED.values():
        assert set(conds) <= set(KEYS)


@pytest.mark.asyncio
async def test_a_forward_writes_the_11_questions_and_the_34_records_and_nothing_else(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M465, 0))
    after = await _snapshot(db_tx)

    questions = await db_tx.fetch(
        f"SELECT key, question, fact_of, sort_order, active, answers "
        f"FROM {SCHEMA}.situation_questions WHERE key = ANY($1::text[]) ORDER BY sort_order",
        KEYS,
    )
    assert [
        (
            q["key"],
            q["question"],
            q["fact_of"],
            q["sort_order"],
            tuple(a["value"] for a in json.loads(q["answers"])),
        )
        for q in questions
    ] == list(QUESTIONS)
    assert all(q["active"] for q in questions)
    for q in questions:
        assert all(a["label"] for a in json.loads(q["answers"]))
    assert await _records(db_tx) == EXPECTED

    # Everything else is identical: card rows, cards, catalogue, practices, slots, answers, the
    # questions of 413 and 441 and every other condition record.
    assert _without_new(after) == before
    assert len(after["conditions"]) == len(before["conditions"]) + 34
    assert len(after["other"]["situation_questions"]) == (
        len(before["other"]["situation_questions"]) + 11
    )


@pytest.mark.asyncio
async def test_a_the_questions_continue_the_sort_order_of_413_and_441(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    high = await db_tx.fetchval(f"SELECT max(sort_order) FROM {SCHEMA}.situation_questions")
    assert high == 19
    await db_tx.execute(_half(M465, 0))
    orders = [
        r["sort_order"]
        for r in await db_tx.fetch(
            f"SELECT sort_order FROM {SCHEMA}.situation_questions ORDER BY sort_order"
        )
    ]
    assert orders == list(range(1, 31))


@pytest.mark.asyncio
async def test_a_existing_practices_keep_their_slots_and_their_row(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    seeded = {code: await _seeded(db_tx, code) for code in SEVEN}
    slots_before = {code: await _slots(db_tx, p) for code, p in seeded.items()}
    slot_rows = f"SELECT * FROM {SCHEMA}.practice_required_documents ORDER BY id"
    practice_rows = f"SELECT * FROM {SCHEMA}.practices ORDER BY id"
    rows_before = [tuple(r.values()) for r in await db_tx.fetch(slot_rows)]
    practices_before = [tuple(r.values()) for r in await db_tx.fetch(practice_rows)]
    await db_tx.execute(_half(M465, 0))
    assert {code: await _slots(db_tx, p) for code, p in seeded.items()} == slots_before
    assert [tuple(r.values()) for r in await db_tx.fetch(slot_rows)] == rows_before
    assert [tuple(r.values()) for r in await db_tx.fetch(practice_rows)] == practices_before
    assert await db_tx.fetchval(f"SELECT count(*) FROM {SCHEMA}.practice_situation") == 0


@pytest.mark.asyncio
async def test_a_the_four_inspection_rows_carry_two_keys_and_no_other_row_does(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    records = await _records(db_tx)
    two = {k for k, v in records.items() if len(v) == 2}
    assert two == {(ALCOHOL, d) for d in FOUR_INSPECTION_ROWS}
    for key in two:
        assert set(records[key]) == {"nppbkc_status", "inspection_report_recent"}


@pytest.mark.asyncio
async def test_a_the_retired_revision_card_gets_no_record(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    assert AKTA in CODES
    records = await _records(db_tx)
    assert not [k for k in records if k[0] == AKTA]
    assert {k[0] for k in records} == set(SEVEN)


# ------------------------------------------------------------------ B: the guards


GUARDS = (
    ("edited_sentence", (PT_PMA, "director_passport")),
    ("switched_off", (SLHS, "dam_hygiene_training_certificate")),
    ("reviewer_row", (REVISION, "premises_lease_agreement")),
    ("edited_sentence", (ALCOHOL, "premises_site_plan")),
    ("reviewer_row", (ALCOHOL, "building_permit")),
)


async def _spoil(conn, kind: str, target: tuple[str, str]) -> None:
    if kind == "edited_sentence":
        await _edit(conn, *target, condition_text="only when edited by hand")
    elif kind == "switched_off":
        await _edit(conn, *target, active=False)
    else:
        await _edit(conn, *target, source="request")


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "target"), GUARDS)
async def test_b_a_changed_row_gets_no_record_and_every_other_record_is_written(
    db_tx, monkeypatch, kind, target
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    await _spoil(db_tx, kind, target)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M465, 0))
    assert await _records(db_tx) == {k: v for k, v in EXPECTED.items() if k != target}
    assert _without_new(await _snapshot(db_tx)) == before  # the spoiled row is left as it was


@pytest.mark.asyncio
async def test_b_a_question_switched_off_before_the_forward_half_stays_off_and_gets_no_record(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    answers = json.dumps([{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}])
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.situation_questions "
        f"(key, question, answers, fact_of, sort_order, active) "
        f"VALUES ('drinking_water_depot', 'Held by hand', $1::jsonb, 'practice', 99, false)",
        answers,
    )
    await db_tx.execute(_half(M465, 0))
    row = await db_tx.fetchrow(
        f"SELECT question, sort_order, active FROM {SCHEMA}.situation_questions "
        f"WHERE key = 'drinking_water_depot'"
    )
    assert tuple(row.values()) == ("Held by hand", 99, False)
    expected = {
        k: {kk: vv for kk, vv in v.items() if kk != "drinking_water_depot"}
        for k, v in EXPECTED.items()
    }
    assert await _records(db_tx) == {k: v for k, v in expected.items() if v}


@pytest.mark.asyncio
async def test_b_a_question_present_with_other_answer_values_is_kept_and_gets_no_record(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    answers = json.dumps([{"value": "no", "label": "No"}, {"value": "maybe", "label": "Maybe"}])
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.situation_questions (key, question, answers, fact_of, sort_order) "
        f"VALUES ('director_absent', 'Held by hand', $1::jsonb, 'practice', 99)",
        answers,
    )
    await db_tx.execute(_half(M465, 0))
    stored = await db_tx.fetchval(
        f"SELECT answers FROM {SCHEMA}.situation_questions WHERE key = 'director_absent'"
    )
    assert [a["value"] for a in json.loads(stored)] == ["no", "maybe"]
    assert await _records(db_tx) == {
        k: v for k, v in EXPECTED.items() if k != (DISSOLVING, "notarial_power_of_attorney")
    }


@pytest.mark.asyncio
async def test_b_a_record_already_on_the_same_row_and_key_with_other_answers_is_left_alone(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.service_card_document_conditions c SET answers = '{{no}}' "
        f"FROM {SCHEMA}.service_card_documents d, {SCHEMA}.practice_types pt "
        f"WHERE d.id = c.document_id AND pt.id = d.practice_type_id AND pt.code = $1 "
        f"AND d.document_type = $2 AND c.key = 'director_absent'",
        DISSOLVING,
        "notarial_power_of_attorney",
    )
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M465, 0))
    assert await _snapshot(db_tx) == before
    got = await _records(db_tx)
    assert got[(DISSOLVING, "notarial_power_of_attorney")] == {"director_absent": ["no"]}


@pytest.mark.asyncio
async def test_b_a_key_already_on_a_row_stays_and_the_new_keys_are_added_next_to_it(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_card_document_conditions (document_id, key, answers) "
        f"SELECT d.id, 'sells_alcohol', '{{yes}}' FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id "
        f"WHERE pt.code = $1 AND d.document_type = $2",
        ALCOHOL,
        "building_permit",
    )
    await db_tx.execute(_half(M465, 0))
    rows = await db_tx.fetch(
        f"SELECT c.key FROM {SCHEMA}.service_card_document_conditions c "
        f"JOIN {SCHEMA}.service_card_documents d ON d.id = c.document_id "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id "
        f"WHERE pt.code = $1 AND d.document_type = 'building_permit' ORDER BY c.key",
        ALCOHOL,
    )
    assert [r["key"] for r in rows] == [
        "inspection_report_recent",
        "nppbkc_status",
        "sells_alcohol",
    ]


# ------------------------------------------------------------------ C: absent codes and cards


@pytest.mark.asyncio
@pytest.mark.parametrize("code", SEVEN)
async def test_c_a_code_absent_from_the_database_gets_nothing_and_nothing_fails(
    db_tx, monkeypatch, code
) -> None:
    await _arm(db_tx, monkeypatch, forward=False, without=code)
    await db_tx.execute(_half(M465, 0))
    assert await _records(db_tx) == {k: v for k, v in EXPECTED.items() if k[0] != code}
    count = await db_tx.fetchval(
        f"SELECT count(*) FROM {SCHEMA}.situation_questions WHERE key = ANY($1::text[])", KEYS
    )
    assert count == 11


@pytest.mark.asyncio
@pytest.mark.parametrize("code", SEVEN)
async def test_c_a_card_absent_from_the_database_gets_nothing_and_nothing_fails(
    db_tx, monkeypatch, code
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    await db_tx.execute(
        f"DELETE FROM {SCHEMA}.service_card_documents d USING {SCHEMA}.practice_types pt "
        f"WHERE pt.id = d.practice_type_id AND pt.code = $1",
        code,
    )
    await db_tx.execute(_half(M465, 0))
    assert await _records(db_tx) == {k: v for k, v in EXPECTED.items() if k[0] != code}


# ------------------------------------------------------------------ D: replay and rollback


@pytest.mark.asyncio
async def test_d_forward_twice_leaves_the_state_of_forward_once(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    once = await _snapshot(db_tx)
    await db_tx.execute(_half(M465, 0))
    assert await _snapshot(db_tx) == once


@pytest.mark.asyncio
async def test_d_rollback_restores_the_state_before_the_forward_half(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M465, 0))
    await db_tx.execute(_half(M465, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_d_rollback_twice_and_forward_again_repeat(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    forward = await _snapshot(db_tx)
    await db_tx.execute(_half(M465, 1))
    once = await _snapshot(db_tx)
    await db_tx.execute(_half(M465, 1))
    assert await _snapshot(db_tx) == once
    await db_tx.execute(_half(M465, 0))
    assert await _snapshot(db_tx) == forward


@pytest.mark.asyncio
async def test_d_rollback_without_the_forward_half_changes_nothing(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M465, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_d_rollback_removes_the_answers_on_the_11_keys_and_keeps_every_other_answer(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, PT_PMA)
    await _put(db_tx, practice, "officers_without_shares", "both")
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.practice_situation (practice_id, key, value, source) "
        f"VALUES ($1, 'holder_permit_kind', 'family_spouse', 'confirmed')",
        practice,
    )
    slots = await _slots(db_tx, practice)
    other_records = [c for c in (await _snapshot(db_tx))["conditions"] if c[3] not in KEYS]
    await db_tx.execute(_half(M465, 1))
    left = await db_tx.fetch(f"SELECT key FROM {SCHEMA}.practice_situation")
    assert [r["key"] for r in left] == ["holder_permit_kind"]
    assert await _slots(db_tx, practice) == slots  # a slot already put on a practice stays
    assert not await _records(db_tx)
    assert (await _snapshot(db_tx))["conditions"] == other_records
    count = await db_tx.fetchval(
        f"SELECT count(*) FROM {SCHEMA}.situation_questions WHERE key = ANY($1::text[])", KEYS
    )
    assert count == 0
    assert await db_tx.fetchval(f"SELECT count(*) FROM {SCHEMA}.situation_questions") == 19


# ------------------------------------------------------------------ E: behaviour through D2


SEEDED = {PT_PMA: 1, REVISION: 0, DISSOLVING: 1, SLHS: 5, VILLA: 5, HOTEL: 5, ALCOHOL: 4}
ASKED = {
    PT_PMA: {"officers_without_shares"},
    REVISION: {
        "revision_needs_resolution",
        "revision_concerns_villa_premises",
        "officers_without_shares",
    },
    DISSOLVING: {"director_absent"},
    SLHS: {"drinking_water_depot", "holds_standard_certificate"},
    VILLA: {"outlet_tier", "has_pool_or_bathing"},
    HOTEL: {"outlet_tier", "has_pool_or_bathing"},
    ALCOHOL: {"alcohol_filing", "nppbkc_status", "inspection_report_recent"},
}


@pytest.mark.asyncio
@pytest.mark.parametrize("code", SEVEN)
async def test_e_a_new_practice_opens_with_the_same_slots_and_each_card_asks_its_questions(
    db_tx, monkeypatch, code
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, code)
    assert len(await _slots(db_tx, practice)) == SEEDED[code]
    read = await situation_for_practice(db_tx, practice)
    assert read["available"] is True
    assert {q["key"] for q in read["questions"]} & set(KEYS) == ASKED[code]


@pytest.mark.asyncio
async def test_e_set_up_officers_answer_adds_only_the_matching_passport(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    one = await _seeded(db_tx, PT_PMA)
    assert _added(await _put(db_tx, one, "officers_without_shares", "director")) == [
        "director_passport"
    ]
    assert "commissioner_passport" not in await _slots(db_tx, one)
    two = await _seeded(db_tx, PT_PMA)
    assert _added(await _put(db_tx, two, "officers_without_shares", "none")) == []
    three = await _seeded(db_tx, PT_PMA)
    assert _added(await _put(db_tx, three, "officers_without_shares", "both")) == [
        "commissioner_passport",
        "director_passport",
    ]
    four = await _seeded(db_tx, PT_PMA)
    assert _added(await _put(db_tx, four, "officers_without_shares", "commissioner")) == [
        "commissioner_passport"
    ]


@pytest.mark.asyncio
async def test_e_revision_answers_add_their_rows_and_a_no_adds_nothing(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, REVISION)
    assert await _slots(db_tx, practice) == []
    assert _added(await _put(db_tx, practice, "revision_needs_resolution", "no")) == []
    assert _added(await _put(db_tx, practice, "revision_concerns_villa_premises", "no")) == []
    assert _added(await _put(db_tx, practice, "revision_needs_resolution", "yes")) == [
        "shareholders_resolution"
    ]
    assert _added(await _put(db_tx, practice, "officers_without_shares", "commissioner")) == [
        "commissioner_passport"
    ]
    other = await _seeded(db_tx, REVISION)
    assert _added(await _put(db_tx, other, "revision_concerns_villa_premises", "yes")) == [
        "premises_land_certificate",
        "premises_lease_agreement",
        "premises_location_map",
    ]


@pytest.mark.asyncio
async def test_e_dissolution_adds_the_power_of_attorney_only_when_a_director_is_absent(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, DISSOLVING)
    assert _added(await _put(db_tx, practice, "director_absent", "no")) == []
    assert _added(await _put(db_tx, practice, "director_absent", "yes")) == [
        "notarial_power_of_attorney"
    ]
    assert len(await _slots(db_tx, practice)) == SEEDED[DISSOLVING] + 1


@pytest.mark.asyncio
async def test_e_slhs_depot_adds_two_rows_and_the_certificate_one(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, SLHS)
    assert _added(await _put(db_tx, practice, "drinking_water_depot", "yes")) == [
        "dam_hygiene_training_certificate",
        "depot_water_lab_results",
    ]
    assert _added(await _put(db_tx, practice, "holds_standard_certificate", "yes")) == [
        "sertifikat_standar"
    ]
    other = await _seeded(db_tx, SLHS)
    assert _added(await _put(db_tx, other, "drinking_water_depot", "no")) == [
        "food_safety_training_certificate_handlers"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [VILLA, HOTEL])
async def test_e_accommodation_outlet_tier_and_pool_answers(db_tx, monkeypatch, code) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, code)
    assert _added(await _put(db_tx, practice, "outlet_tier", "label_hsp_level")) == [
        "food_handler_health_briefing_letter"
    ]
    assert _added(await _put(db_tx, practice, "has_pool_or_bathing", "yes")) == [
        "pool_water_lab_results"
    ]
    other = await _seeded(db_tx, code)
    assert _added(await _put(db_tx, other, "outlet_tier", "slhs_level")) == [
        "food_safety_training_certificate_handlers"
    ]
    for answer in ("no_own_outlet", "other_management_own_slhs"):
        quiet = await _seeded(db_tx, code)
        assert _added(await _put(db_tx, quiet, "outlet_tier", answer)) == []
        assert len(await _slots(db_tx, quiet)) == SEEDED[code]


@pytest.mark.asyncio
async def test_e_alcohol_renewal_adds_three_and_a_new_nppbkc_adds_eight_after_both_keys_hold(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    renewal = await _seeded(db_tx, ALCOHOL)
    assert _added(await _put(db_tx, renewal, "alcohol_filing", "renewal")) == [
        "building_permit_or_slf",
        "nppbkc_certificate",
        "slhs_certificate",
    ]

    practice = await _seeded(db_tx, ALCOHOL)
    assert _added(await _put(db_tx, practice, "inspection_report_recent", "no")) == []
    read = await situation_for_practice(db_tx, practice)
    (recent,) = [q for q in read["questions"] if q["key"] == "inspection_report_recent"]
    assert recent["value"] == "no"
    # The four inspection rows still wait for the NPPBKC answer: the read lists it.
    waiting = {d["document_type"]: d["also_needs"] for d in recent["adds"]["no"]}
    assert waiting == {doc: ["nppbkc_status"] for doc in FOUR_INSPECTION_ROWS}
    (status,) = [q for q in read["questions"] if q["key"] == "nppbkc_status"]
    offered = {d["document_type"]: d["also_needs"] for d in status["adds"]["needs_new_nppbkc"]}
    assert sorted(offered) == sorted(
        [
            "nppbkc_application_letter",
            "nppbkc_presentation_readiness_letter",
            "nitku_registration_proof",
            "nppbkc_sworn_statement",
            *FOUR_INSPECTION_ROWS,
        ]
    )
    for doc in FOUR_INSPECTION_ROWS:
        assert offered[doc] == []  # the inspection answer is already given

    added = await _put(db_tx, practice, "nppbkc_status", "needs_new_nppbkc")
    assert len(added["added"]) == 8
    assert _added(added) == sorted(offered)
    assert _added(await _put(db_tx, practice, "nppbkc_status", "needs_new_nppbkc")) == []
    assert _added(await _put(db_tx, practice, "inspection_report_recent", "no")) == []


@pytest.mark.asyncio
async def test_e_the_inspection_rows_wait_for_both_keys_in_either_order(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    one = await _seeded(db_tx, ALCOHOL)
    first = await _put(db_tx, one, "nppbkc_status", "needs_new_nppbkc")
    assert len(first["added"]) == 4  # only the four NPPBKC rows
    assert not set(FOUR_INSPECTION_ROWS) & set(_added(first))
    assert _added(await _put(db_tx, one, "inspection_report_recent", "no")) == sorted(
        FOUR_INSPECTION_ROWS
    )
    recent = await _seeded(db_tx, ALCOHOL)
    await _put(db_tx, recent, "inspection_report_recent", "yes")
    held = await _put(db_tx, recent, "nppbkc_status", "needs_new_nppbkc")
    assert not set(FOUR_INSPECTION_ROWS) & set(_added(held))
    valid = await _seeded(db_tx, ALCOHOL)
    assert _added(await _put(db_tx, valid, "nppbkc_status", "has_valid_nppbkc")) == []


@pytest.mark.asyncio
async def test_e_changing_renewal_to_first_filing_removes_nothing_and_reports_the_untouched_slots(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, ALCOHOL)
    await _put(db_tx, practice, "alcohol_filing", "renewal")
    slots = await _slots(db_tx, practice)
    changed = await _put(db_tx, practice, "alcohol_filing", "first_filing")
    assert changed["added"] == []
    assert sorted(n["document_type"] for n in changed["no_longer_applies"]) == [
        "building_permit_or_slf",
        "nppbkc_certificate",
        "slhs_certificate",
    ]
    assert await _slots(db_tx, practice) == slots


@pytest.mark.asyncio
async def test_e_a_slot_added_before_by_one_click_is_not_doubled(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, ALCOHOL)
    await add_card_document(db_tx, practice, "nppbkc_certificate", "one-click@example.test")
    result = await _put(db_tx, practice, "alcohol_filing", "renewal")
    assert _added(result) == ["building_permit_or_slf", "slhs_certificate"]
    assert (await _slots(db_tx, practice)).count("nppbkc_certificate") == 1


@pytest.mark.asyncio
async def test_e_an_unlisted_answer_or_a_foreign_question_is_refused(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, DISSOLVING)
    with pytest.raises(CardDocumentRefused) as bad:
        await _put(db_tx, practice, "director_absent", "maybe")
    assert bad.value.code == "invalid_answer"
    with pytest.raises(CardDocumentRefused) as foreign:
        await _put(db_tx, practice, "alcohol_filing", "renewal")
    assert foreign.value.code == "not_a_question"
    assert await db_tx.fetchval(f"SELECT count(*) FROM {SCHEMA}.practice_situation") == 0


@pytest.mark.asyncio
async def test_e_a_switched_off_question_leaves_its_row_as_a_one_click_offer(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.situation_questions SET active = false WHERE key = 'director_absent'"
    )
    practice = await _seeded(db_tx, DISSOLVING)
    read = await situation_for_practice(db_tx, practice)
    assert "director_absent" not in {q["key"] for q in read["questions"]}
    with pytest.raises(CardDocumentRefused):
        await _put(db_tx, practice, "director_absent", "yes")
    await add_card_document(db_tx, practice, "notarial_power_of_attorney", "one-click@example.test")
    assert "notarial_power_of_attorney" in await _slots(db_tx, practice)
