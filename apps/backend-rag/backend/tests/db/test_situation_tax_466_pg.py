"""Tax questions on the live tax cards, on a real Postgres: migration 466 executed (not parsed) on
top of the card migrations (396 to 417), 426, 441, 427 and 465 in a scratch schema, compared with the
reviewed list of 9 questions and 45 condition records and, for everything it does not name, with what
the cards, the conditions, the catalogue, the practices and their slots held before. The behaviour half
drives answer_situation and situation_for_practice with seeding armed, one practice per tax card family.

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
from backend.services.crm.card_documents import add_card_document
from backend.services.crm.practice_situation import answer_situation, situation_for_practice
from backend.services.crm.service_cards import seed_required_documents_from_card

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
FIXTURES = BACKEND / "tests" / "unit" / "services" / "crm" / "fixtures"
MARK = "-- === ROLLBACK ==="
SCHEMA = "zz_situation_tax_466"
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
    "426_service_cards_company_round3.sql",  # 465 depends on it
    "441_service_links.sql",  # has_employees, and the write asks the links (D5a)
    "427_service_cards_tax_round3.sql",  # the live tax cards and their sentences
    "465_situation_company_questions.sql",  # the questions and records 466 must leave alone
)
M466 = "466_situation_tax_questions.sql"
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
CARD_FIXTURES = (
    "visa_cards_seed.json",
    "visa_cards_batch1.json",
    "visa_cards_batch1_followup.json",
    "visa_cards_batch2.json",
    "visa_cards_batch3.json",
    "company_cards_batch4.json",
    "tax_cards_batch5.json",
    "tax_cards_round3.json",
)


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


LEGACY = (
    "tax_monthly_basic_100_200",
    "tax_monthly_basic_200_plus",
    "tax_monthly_bundled_100_200",
    "tax_monthly_bundled_200_plus",
)
LIVE_COMPANY_ANNUAL = "tax_annual_company"
NON_TAX_SENTINEL = "company_pt_pma"
CODES = sorted(
    {card["code"] for name in CARD_FIXTURES for card in _fixture(name)["cards"]}
    | {c["code"] for c in _fixture("company_cards_round3.json")["catalogue"]}
    | {c["code"] for c in _fixture("tax_cards_round3.json")["catalogue"]}
    | set(LEGACY)
)
TIERS = (
    "0_50",
    "50_100",
    "100_150",
    "150_200",
    "200_250",
    "250_300",
    "300_350",
    "350_400",
    "400_plus",
)
BASIC = [f"tax_monthly_basic_{t}" for t in TIERS]
BUNDLED = [f"tax_monthly_bundled_{t}" for t in TIERS]
MONTHLY = BASIC + BUNDLED
PERSONAL, BPJS, NPWPD = "tax_annual_personal", "tax_bpjs_employee", "tax_npwpd_registration"
BASIC_FIRST, BUNDLED_FIRST, BUNDLED_LAST = BASIC[0], BUNDLED[0], BUNDLED[-1]
YES_NO = (("yes", "Yes"), ("no", "No"))

# The 9 questions, written out: key, question, fact_of, sort order, (answer value, label) in order.
QUESTIONS = (
    (
        "customer_withheld_tax",
        "Did a customer withhold or collect income tax from a payment to the company in this period?",
        "practice",
        31,
        YES_NO,
    ),
    (
        "employed_in_indonesia",
        "Was the person employed in Indonesia during the tax year?",
        "practice",
        32,
        YES_NO,
    ),
    (
        "registers_foreign_worker",
        "Does this registration include a foreign worker employed in Indonesia for at least 6 months?",
        "practice",
        33,
        YES_NO,
    ),
    (
        "registers_indonesian_worker",
        "Does this registration include an Indonesian worker?",
        "practice",
        34,
        YES_NO,
    ),
    ("owner_is_indonesian", "Is the owner of the company Indonesian?", "company", 35, YES_NO),
    (
        "worker_had_bpjs_tk",
        "Was any worker already a BPJS Ketenagakerjaan member through a previous employer?",
        "practice",
        36,
        YES_NO,
    ),
    (
        "business_run_by",
        "Is the business run by an individual owner, or through a PT or CV?",
        "practice",
        37,
        (("individual", "By an individual owner"), ("company", "Through a PT or CV")),
    ),
    (
        "holds_business_licences",
        "Does the business already hold licences?",
        "practice",
        38,
        YES_NO,
    ),
    (
        "npwpd_regency",
        "In which regency is the business?",
        "practice",
        39,
        (
            ("gianyar", "Gianyar"),
            ("badung", "Badung"),
            ("denpasar", "Denpasar"),
            ("other", "Another regency"),
        ),
    ),
)
KEYS = [q[0] for q in QUESTIONS]
ALL_KEYS = [*KEYS, "has_employees"]
# The 45 condition records, written out: (code, document_type, key, answers).
RECORDS = (
    *[
        (code, doc, key, ("yes",))
        for code in MONTHLY
        for doc, key in (
            ("payroll_records", "has_employees"),
            ("withholding_slip_received", "customer_withheld_tax"),
        )
    ],
    (PERSONAL, "employer_income_tax_slip", "employed_in_indonesia", ("yes",)),
    (BPJS, "employee_passport", "registers_foreign_worker", ("yes",)),
    (BPJS, "worker_e_ktp", "registers_indonesian_worker", ("yes",)),
    (BPJS, "owner_e_ktp", "owner_is_indonesian", ("yes",)),
    (BPJS, "family_card", "owner_is_indonesian", ("yes",)),
    (BPJS, "previous_bpjs_tk_member_number", "worker_had_bpjs_tk", ("yes",)),
    (NPWPD, "company_npwp", "business_run_by", ("company",)),
    (NPWPD, "business_permit_proof", "holds_business_licences", ("yes",)),
    (
        NPWPD,
        "signed_npwpd_registration_form",
        "npwpd_regency",
        ("gianyar", "badung", "denpasar"),
    ),
)
EXPECTED: dict[tuple[str, str], dict[str, list[str]]] = {}
for _code, _doc, _key, _answers in RECORDS:
    EXPECTED.setdefault((_code, _doc), {})[_key] = sorted(_answers)
# 441 wrote no condition record on has_employees: none exists before 466 (the question only).
PRE_EXISTING: dict[tuple[str, str], dict[str, list[str]]] = {}
OFFER_ROWS = [
    (code, doc)
    for code in BUNDLED
    for doc in ("lkpm_investment_labor_revenue_data", "assets_and_debts_list")
]
# One tier of each family, one of each other card: enough to prove an absent code or card.
SAMPLE = (BASIC_FIRST, BUNDLED_LAST, PERSONAL, BPJS, NPWPD)
SEEDED = {BASIC_FIRST: 2, BUNDLED_FIRST: 2, PERSONAL: 1, BPJS: 3, NPWPD: 3}
ASKED = {
    BASIC_FIRST: {"has_employees", "customer_withheld_tax"},
    BUNDLED_FIRST: {"has_employees", "customer_withheld_tax"},
    BUNDLED_LAST: {"has_employees", "customer_withheld_tax"},
    PERSONAL: {"employed_in_indonesia"},
    BPJS: {
        "registers_foreign_worker",
        "registers_indonesian_worker",
        "owner_is_indonesian",
        "worker_had_bpjs_tk",
    },
    NPWPD: {"business_run_by", "holds_business_licences", "npwpd_regency"},
}


def _half(name: str, index: int) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)[index]


async def _after_earlier(conn: asyncpg.Connection, *, without: str | None = None) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    for ddl in SCRATCH_DDL:
        await conn.execute(ddl)
    await conn.executemany(
        f"INSERT INTO {SCHEMA}.practice_types (code, is_active) VALUES ($1, $2)",
        [(code, code not in LEGACY) for code in CODES if code != without],
    )
    for name in EARLIER:
        await conn.execute(_half(name, 0))


async def _arm(conn, monkeypatch, *, forward: bool = True, without: str | None = None) -> None:
    await _after_earlier(conn, without=without)
    if forward:
        await conn.execute(_half(M466, 0))
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")


async def _records(conn) -> dict[tuple[str, str], dict[str, list[str]]]:
    """Every condition record on one of the 10 keys, on every card."""
    out: dict[tuple[str, str], dict[str, list[str]]] = {}
    for r in await conn.fetch(
        f"""SELECT pt.code, d.document_type, c.key, c.answers
            FROM {SCHEMA}.service_card_document_conditions c
            JOIN {SCHEMA}.service_card_documents d ON d.id = c.document_id
            JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id
            WHERE c.key = ANY($1::text[])""",
        ALL_KEYS,
    ):
        out.setdefault((r["code"], r["document_type"]), {})[r["key"]] = sorted(r["answers"])
    return out


def _with_pre_existing(records: dict) -> dict:
    return {**PRE_EXISTING, **records}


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
    """The snapshot without the 9 questions, the 45 records and the answers on the 9 keys."""
    out = copy.deepcopy(snap)
    ours = {(code, doc) for code, doc, _, _ in RECORDS}
    out["conditions"] = [c for c in out["conditions"] if not (c[3] in ALL_KEYS and c[:2] in ours)]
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


async def _insert_question(conn, key: str, answers: list[dict], *, active: bool = True) -> None:
    await conn.execute(
        f"INSERT INTO {SCHEMA}.situation_questions "
        f"(key, question, answers, fact_of, sort_order, active) "
        f"VALUES ($1, 'Held by hand', $2::jsonb, 'practice', 99, $3)",
        key,
        json.dumps(answers),
        active,
    )


# ------------------------------------------------------------------ 1: the forward half


def test_the_reviewed_list_has_9_questions_45_records_on_45_rows() -> None:
    assert len(QUESTIONS) == 9 and len(RECORDS) == 45 and len(EXPECTED) == 45
    assert len({c for c, _ in EXPECTED}) == 21
    assert sum(1 for _, _, k, _ in RECORDS if k == "has_employees") == 18
    assert sum(1 for _, _, k, _ in RECORDS if k == "customer_withheld_tax") == 18
    assert [q[3] for q in QUESTIONS] == list(range(31, 40))
    for conds in EXPECTED.values():
        assert len(conds) == 1 and set(conds) <= set(ALL_KEYS)


@pytest.mark.asyncio
async def test_forward_writes_the_9_questions_and_the_45_records_and_nothing_else(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    for code in SEEDED:  # practices that exist before keep their slots and their row
        await _seeded(db_tx, code)
    has_employees = "SELECT * FROM {}.situation_questions WHERE key = 'has_employees'"
    employees_before = tuple((await db_tx.fetchrow(has_employees.format(SCHEMA))).values())
    before = await _snapshot(db_tx)
    assert await _records(db_tx) == PRE_EXISTING
    await db_tx.execute(_half(M466, 0))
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
            tuple((a["value"], a["label"]) for a in json.loads(q["answers"])),
        )
        for q in questions
    ] == list(QUESTIONS)
    assert all(q["active"] for q in questions)
    assert await _records(db_tx) == _with_pre_existing(EXPECTED)

    # Everything else is identical: card rows, cards, catalogue, practices, slots, answers, the
    # questions of 413, 441 and 465 (has_employees included) and every other condition record.
    assert _without_new(after) == before
    assert tuple((await db_tx.fetchrow(has_employees.format(SCHEMA))).values()) == employees_before
    assert len(after["conditions"]) == len(before["conditions"]) + 45
    assert len(after["other"]["situation_questions"]) == (
        len(before["other"]["situation_questions"]) + 9
    )
    assert after["docs"] == before["docs"] and after["cards"] == before["cards"]
    assert after["types"] == before["types"]
    assert after["other"]["slots"] == before["other"]["slots"]
    assert after["other"]["practices"] == before["other"]["practices"]


@pytest.mark.asyncio
async def test_the_questions_continue_the_sort_order_of_413_441_and_465(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    assert await db_tx.fetchval(f"SELECT max(sort_order) FROM {SCHEMA}.situation_questions") == 30
    await db_tx.execute(_half(M466, 0))
    orders = [
        r["sort_order"]
        for r in await db_tx.fetch(
            f"SELECT sort_order FROM {SCHEMA}.situation_questions ORDER BY sort_order"
        )
    ]
    assert orders == list(range(1, 40))


@pytest.mark.asyncio
async def test_each_record_sits_on_one_row_of_a_live_card_with_its_sentence_untouched(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    sentences = {
        (r["code"], r["document_type"]): r["condition_text"]
        for r in await db_tx.fetch(
            f"SELECT pt.code, d.document_type, d.condition_text "
            f"FROM {SCHEMA}.service_card_documents d "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id"
        )
    }
    await db_tx.execute(_half(M466, 0))
    for code, doc in EXPECTED:
        assert sentences[(code, doc)], (code, doc)
    after = {
        (r["code"], r["document_type"]): r["condition_text"]
        for r in await db_tx.fetch(
            f"SELECT pt.code, d.document_type, d.condition_text "
            f"FROM {SCHEMA}.service_card_documents d "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id"
        )
    }
    assert after == sentences


# ------------------------------------------------------------------ 2: the guards


GUARDS = (
    ("edited_sentence", (BASIC_FIRST, "payroll_records")),
    ("edited_sentence", (BUNDLED_LAST, "withholding_slip_received")),
    ("edited_sentence", (BPJS, "owner_e_ktp")),
    ("switched_off", (BUNDLED_FIRST, "withholding_slip_received")),
    ("switched_off", (NPWPD, "company_npwp")),
    ("reviewer_row", (BPJS, "worker_e_ktp")),
    ("reviewer_row", (PERSONAL, "employer_income_tax_slip")),
    ("reviewer_row", (BASIC_FIRST, "payroll_records")),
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
async def test_a_changed_row_gets_no_record_and_every_other_record_is_written(
    db_tx, monkeypatch, kind, target
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    await _spoil(db_tx, kind, target)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M466, 0))
    assert await _records(db_tx) == _with_pre_existing(
        {k: v for k, v in EXPECTED.items() if k != target}
    )
    assert _without_new(await _snapshot(db_tx)) == before  # the spoiled row is left as it was


@pytest.mark.asyncio
async def test_has_employees_switched_off_before_the_forward_half_stays_off_and_gets_no_record(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.situation_questions SET active = false WHERE key = 'has_employees'"
    )
    await db_tx.execute(_half(M466, 0))
    assert not await db_tx.fetchval(
        f"SELECT active FROM {SCHEMA}.situation_questions WHERE key = 'has_employees'"
    )
    assert await _records(db_tx) == _with_pre_existing(
        {k: v for k, v in EXPECTED.items() if k[1] != "payroll_records"}
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("key", "rows"),
    [
        (
            "customer_withheld_tax",
            {(code, "withholding_slip_received") for code in MONTHLY},
        ),
        ("owner_is_indonesian", {(BPJS, "owner_e_ktp"), (BPJS, "family_card")}),
    ],
)
async def test_a_new_question_switched_off_before_the_forward_half_stays_off_and_gets_no_record(
    db_tx, monkeypatch, key, rows
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    await _insert_question(
        db_tx, key, [{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}], active=False
    )
    await db_tx.execute(_half(M466, 0))
    row = await db_tx.fetchrow(
        f"SELECT question, sort_order, active FROM {SCHEMA}.situation_questions WHERE key = $1",
        key,
    )
    assert tuple(row.values()) == ("Held by hand", 99, False)
    assert await _records(db_tx) == _with_pre_existing(
        {k: v for k, v in EXPECTED.items() if k not in rows}
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("key", "answers", "row"),
    [
        (
            "npwpd_regency",
            [{"value": "gianyar", "label": "Gianyar"}, {"value": "other", "label": "Other"}],
            (NPWPD, "signed_npwpd_registration_form"),
        ),
        (
            "business_run_by",
            [{"value": "individual", "label": "Alone"}, {"value": "maybe", "label": "Maybe"}],
            (NPWPD, "company_npwp"),
        ),
        (
            "employed_in_indonesia",
            [{"value": "no", "label": "No"}, {"value": "maybe", "label": "Maybe"}],
            (PERSONAL, "employer_income_tax_slip"),
        ),
    ],
)
async def test_a_question_present_with_other_answer_values_is_kept_and_gets_no_record(
    db_tx, monkeypatch, key, answers, row
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    await _insert_question(db_tx, key, answers)
    await db_tx.execute(_half(M466, 0))
    stored = await db_tx.fetchval(
        f"SELECT answers FROM {SCHEMA}.situation_questions WHERE key = $1", key
    )
    assert [a["value"] for a in json.loads(stored)] == [a["value"] for a in answers]
    assert await _records(db_tx) == _with_pre_existing(
        {k: v for k, v in EXPECTED.items() if k != row}
    )


@pytest.mark.asyncio
async def test_a_record_already_on_the_same_row_and_key_with_other_answers_is_left_alone(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_card_document_conditions (document_id, key, answers) "
        f"SELECT d.id, 'has_employees', '{{no}}' FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id "
        f"WHERE pt.code = $1 AND d.document_type = 'payroll_records'",
        BASIC_FIRST,
    )
    await db_tx.execute(_half(M466, 0))
    await db_tx.execute(
        f"UPDATE {SCHEMA}.service_card_document_conditions c SET answers = '{{no}}' "
        f"FROM {SCHEMA}.service_card_documents d, {SCHEMA}.practice_types pt "
        f"WHERE d.id = c.document_id AND pt.id = d.practice_type_id AND pt.code = $1 "
        f"AND d.document_type = 'withholding_slip_received' AND c.key = 'customer_withheld_tax'",
        BUNDLED_FIRST,
    )
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M466, 0))
    assert await _snapshot(db_tx) == before
    got = await _records(db_tx)
    assert got[(BASIC_FIRST, "payroll_records")] == {"has_employees": ["no"]}
    assert got[(BUNDLED_FIRST, "withholding_slip_received")] == {"customer_withheld_tax": ["no"]}
    assert {
        k: v
        for k, v in got.items()
        if k
        not in (
            (BASIC_FIRST, "payroll_records"),
            (BUNDLED_FIRST, "withholding_slip_received"),
        )
    } == _with_pre_existing(
        {
            k: v
            for k, v in EXPECTED.items()
            if k
            not in ((BASIC_FIRST, "payroll_records"), (BUNDLED_FIRST, "withholding_slip_received"))
        }
    )


# ------------------------------------------------------------------ 3: absent codes and cards,
# retired and company cards, the bundled offer rows


@pytest.mark.asyncio
@pytest.mark.parametrize("code", SAMPLE)
async def test_a_code_absent_from_the_database_gets_nothing_and_nothing_fails(
    db_tx, monkeypatch, code
) -> None:
    await _arm(db_tx, monkeypatch, forward=False, without=code)
    await db_tx.execute(_half(M466, 0))
    assert await _records(db_tx) == _with_pre_existing(
        {k: v for k, v in EXPECTED.items() if k[0] != code}
    )
    count = await db_tx.fetchval(
        f"SELECT count(*) FROM {SCHEMA}.situation_questions WHERE key = ANY($1::text[])", KEYS
    )
    assert count == 9


@pytest.mark.asyncio
@pytest.mark.parametrize("code", SAMPLE)
async def test_a_card_absent_from_the_database_gets_nothing_and_nothing_fails(
    db_tx, monkeypatch, code
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    await db_tx.execute(
        f"DELETE FROM {SCHEMA}.service_card_documents d USING {SCHEMA}.practice_types pt "
        f"WHERE pt.id = d.practice_type_id AND pt.code = $1",
        code,
    )
    await db_tx.execute(_half(M466, 0))
    assert await _records(db_tx) == _with_pre_existing(
        {k: v for k, v in EXPECTED.items() if k[0] != code}
    )


@pytest.mark.asyncio
async def test_the_retired_tiers_the_company_annual_card_and_the_bundled_offer_rows_get_none(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    assert LIVE_COMPANY_ANNUAL in CODES and all(code in CODES for code in LEGACY)
    snap = await _snapshot(db_tx)
    assert LIVE_COMPANY_ANNUAL in snap["cards"]  # the card is there and gets nothing
    assert len(OFFER_ROWS) == 18
    for pair in OFFER_ROWS:
        assert pair in snap["docs"]  # the offer row exists, with its sentence
        assert snap["docs"][pair]["condition_text"]
    records = await _records(db_tx)
    for code in (*LEGACY, LIVE_COMPANY_ANNUAL):
        assert not [k for k in records if k[0] == code]
    assert not [k for k in records if k in OFFER_ROWS]
    # No condition record at all on those rows, whatever its key.
    on_offer_rows = [c for c in snap["conditions"] if c[:2] in OFFER_ROWS]
    assert on_offer_rows == []
    assert {k[0] for k in records} == {c for c, _ in EXPECTED}


# ------------------------------------------------------------------ 4: replay


@pytest.mark.asyncio
async def test_forward_twice_leaves_the_state_of_forward_once(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    once = await _snapshot(db_tx)
    await db_tx.execute(_half(M466, 0))
    assert await _snapshot(db_tx) == once


@pytest.mark.asyncio
async def test_rollback_twice_and_forward_again_repeat(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    forward = await _snapshot(db_tx)
    await db_tx.execute(_half(M466, 1))
    once = await _snapshot(db_tx)
    await db_tx.execute(_half(M466, 1))
    assert await _snapshot(db_tx) == once
    await db_tx.execute(_half(M466, 0))
    assert await _snapshot(db_tx) == forward


@pytest.mark.asyncio
async def test_rollback_without_the_forward_half_changes_nothing(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M466, 1))
    assert await _snapshot(db_tx) == before


# ------------------------------------------------------------------ 5: the rollback


@pytest.mark.asyncio
async def test_rollback_restores_the_state_before_the_forward_half(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M466, 0))
    await db_tx.execute(_half(M466, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_rollback_removes_the_45_records_the_answers_and_the_9_questions_and_nothing_of_441(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    # A has_employees record on a non-tax card and one on a tax row that is not a payroll row,
    # written by hand: both stay.
    for code, document_type in (
        (NON_TAX_SENTINEL, "director_passport"),
        (LIVE_COMPANY_ANNUAL, "financial_statement"),
    ):
        status = await db_tx.execute(
            f"INSERT INTO {SCHEMA}.service_card_document_conditions (document_id, key, answers) "
            f"SELECT d.id, 'has_employees', '{{yes}}' FROM {SCHEMA}.service_card_documents d "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id "
            f"WHERE pt.code = $1 AND d.document_type = $2",
            code,
            document_type,
        )
        assert status == "INSERT 0 1", (code, document_type, status)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M466, 0))
    practice = await _seeded(db_tx, BUNDLED_FIRST)
    await _put(db_tx, practice, "has_employees", "yes")
    await _put(db_tx, practice, "customer_withheld_tax", "yes")
    other = await _seeded(db_tx, NPWPD)
    await _put(db_tx, other, "business_run_by", "company")
    slots = {p: await _slots(db_tx, p) for p in (practice, other)}
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.practice_situation (practice_id, key, value, source) "
        f"VALUES ($1, 'holder_permit_kind', 'family_spouse', 'confirmed')",
        practice,
    )
    await db_tx.execute(_half(M466, 1))
    after = await _snapshot(db_tx)

    left = await db_tx.fetch(
        f"SELECT practice_id, key FROM {SCHEMA}.practice_situation ORDER BY 1, 2"
    )
    assert [(r["practice_id"], r["key"]) for r in left] == [
        (practice, "has_employees"),
        (practice, "holder_permit_kind"),
    ]
    assert {p: await _slots(db_tx, p) for p in slots} == slots  # a slot already put stays
    assert await _records(db_tx) == _with_pre_existing(
        {
            (NON_TAX_SENTINEL, "director_passport"): {"has_employees": ["yes"]},
            (LIVE_COMPANY_ANNUAL, "financial_statement"): {"has_employees": ["yes"]},
        }
    )
    assert after["conditions"] == before["conditions"]  # 413, 441, 465 and the hand-written one
    assert after["other"]["situation_questions"] == before["other"]["situation_questions"]
    count = await db_tx.fetchval(
        f"SELECT count(*) FROM {SCHEMA}.situation_questions WHERE key = ANY($1::text[])", KEYS
    )
    assert count == 0
    assert await db_tx.fetchval(f"SELECT count(*) FROM {SCHEMA}.situation_questions") == 30
    assert await db_tx.fetchval(
        f"SELECT active FROM {SCHEMA}.situation_questions WHERE key = 'has_employees'"
    )
    assert after["docs"] == before["docs"] and after["cards"] == before["cards"]


@pytest.mark.asyncio
async def test_rollback_keeps_the_465_and_441_questions_and_records(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    await db_tx.execute(_half(M466, 1))
    after = await _snapshot(db_tx)
    keys = {q[0] for q in after["other"]["situation_questions"]}
    assert len(keys) == 30 and "has_employees" in keys and "director_absent" in keys
    assert "officers_without_shares" in keys
    ours = {(code, doc) for code, doc, _, _ in RECORDS}
    assert not [c for c in after["conditions"] if c[:2] in ours and c[3] in ALL_KEYS]
    assert any(c[0] == "company_pt_pma" for c in after["conditions"])  # 465's records stay


# ------------------------------------------------------------------ 6: behaviour through D2


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [*SEEDED, BUNDLED_LAST])
async def test_a_new_practice_opens_with_the_same_slots_and_each_card_asks_its_questions(
    db_tx, monkeypatch, code
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, code)
    if code in SEEDED:
        assert len(await _slots(db_tx, practice)) == SEEDED[code]
    read = await situation_for_practice(db_tx, practice)
    assert read["available"] is True
    assert {q["key"] for q in read["questions"]} == ASKED[code]


@pytest.mark.asyncio
async def test_monthly_bundled_answers_add_the_payroll_and_withholding_rows_and_a_no_adds_nothing(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, BUNDLED_FIRST)
    start = await _slots(db_tx, practice)
    assert _added(await _put(db_tx, practice, "has_employees", "no")) == []
    assert _added(await _put(db_tx, practice, "customer_withheld_tax", "no")) == []
    assert await _slots(db_tx, practice) == start
    assert _added(await _put(db_tx, practice, "has_employees", "yes")) == ["payroll_records"]
    assert _added(await _put(db_tx, practice, "customer_withheld_tax", "yes")) == [
        "withholding_slip_received"
    ]
    assert len(await _slots(db_tx, practice)) == SEEDED[BUNDLED_FIRST] + 2
    # The same answer twice adds nothing, and an answer changed back removes nothing.
    assert _added(await _put(db_tx, practice, "has_employees", "yes")) == []
    assert _added(await _put(db_tx, practice, "customer_withheld_tax", "yes")) == []
    back = await _put(db_tx, practice, "has_employees", "no")
    assert back["added"] == []
    assert [n["document_type"] for n in back["no_longer_applies"]] == ["payroll_records"]
    assert len(await _slots(db_tx, practice)) == SEEDED[BUNDLED_FIRST] + 2


@pytest.mark.asyncio
async def test_monthly_basic_answers_add_both_rows(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, BASIC_FIRST)
    assert len(await _slots(db_tx, practice)) == SEEDED[BASIC_FIRST]
    assert _added(await _put(db_tx, practice, "has_employees", "yes")) == ["payroll_records"]
    assert _added(await _put(db_tx, practice, "customer_withheld_tax", "yes")) == [
        "withholding_slip_received"
    ]
    other = await _seeded(db_tx, BASIC_FIRST)
    assert _added(await _put(db_tx, other, "customer_withheld_tax", "no")) == []
    assert len(await _slots(db_tx, other)) == SEEDED[BASIC_FIRST]


@pytest.mark.asyncio
async def test_a_slot_added_before_by_one_click_is_not_doubled(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, BUNDLED_FIRST)
    await add_card_document(db_tx, practice, "withholding_slip_received", "one-click@example.test")
    result = await _put(db_tx, practice, "customer_withheld_tax", "yes")
    assert result["added"] == []
    assert (await _slots(db_tx, practice)).count("withholding_slip_received") == 1


@pytest.mark.asyncio
async def test_the_personal_annual_return_adds_the_employer_slip_only_when_employed(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, PERSONAL)
    assert _added(await _put(db_tx, practice, "employed_in_indonesia", "no")) == []
    assert _added(await _put(db_tx, practice, "employed_in_indonesia", "yes")) == [
        "employer_income_tax_slip"
    ]
    assert len(await _slots(db_tx, practice)) == SEEDED[PERSONAL] + 1
    assert _added(await _put(db_tx, practice, "employed_in_indonesia", "yes")) == []


@pytest.mark.asyncio
async def test_bpjs_registration_answers_add_their_rows(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, BPJS)
    assert len(await _slots(db_tx, practice)) == SEEDED[BPJS]
    assert _added(await _put(db_tx, practice, "owner_is_indonesian", "no")) == []
    assert _added(await _put(db_tx, practice, "registers_foreign_worker", "yes")) == [
        "employee_passport"
    ]
    assert _added(await _put(db_tx, practice, "registers_indonesian_worker", "yes")) == [
        "worker_e_ktp"
    ]
    assert _added(await _put(db_tx, practice, "worker_had_bpjs_tk", "yes")) == [
        "previous_bpjs_tk_member_number"
    ]
    assert len(await _slots(db_tx, practice)) == SEEDED[BPJS] + 3
    assert _added(await _put(db_tx, practice, "worker_had_bpjs_tk", "yes")) == []
    other = await _seeded(db_tx, BPJS)
    assert _added(await _put(db_tx, other, "owner_is_indonesian", "yes")) == [
        "family_card",
        "owner_e_ktp",
    ]
    no = await _seeded(db_tx, BPJS)
    for key in ("registers_foreign_worker", "registers_indonesian_worker", "worker_had_bpjs_tk"):
        assert _added(await _put(db_tx, no, key, "no")) == []
    assert len(await _slots(db_tx, no)) == SEEDED[BPJS]


@pytest.mark.asyncio
async def test_npwpd_registration_answers_add_their_rows(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, NPWPD)
    assert len(await _slots(db_tx, practice)) == SEEDED[NPWPD]
    assert _added(await _put(db_tx, practice, "business_run_by", "individual")) == []
    assert _added(await _put(db_tx, practice, "npwpd_regency", "other")) == []
    assert _added(await _put(db_tx, practice, "holds_business_licences", "yes")) == [
        "business_permit_proof"
    ]
    assert _added(await _put(db_tx, practice, "business_run_by", "company")) == ["company_npwp"]
    assert len(await _slots(db_tx, practice)) == SEEDED[NPWPD] + 2
    for regency in ("gianyar", "badung", "denpasar"):
        fresh = await _seeded(db_tx, NPWPD)
        assert _added(await _put(db_tx, fresh, "npwpd_regency", regency)) == [
            "signed_npwpd_registration_form"
        ]
    changed = await _put(db_tx, practice, "npwpd_regency", "badung")
    assert _added(changed) == ["signed_npwpd_registration_form"]
    assert _added(await _put(db_tx, practice, "npwpd_regency", "badung")) == []


@pytest.mark.asyncio
async def test_changing_company_to_individual_removes_nothing_and_reports_the_untouched_slot(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, NPWPD)
    await _put(db_tx, practice, "business_run_by", "company")
    slots = await _slots(db_tx, practice)
    assert "company_npwp" in slots
    changed = await _put(db_tx, practice, "business_run_by", "individual")
    assert changed["added"] == []
    assert [n["document_type"] for n in changed["no_longer_applies"]] == ["company_npwp"]
    assert await _slots(db_tx, practice) == slots
