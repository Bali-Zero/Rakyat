"""Service cards, company block round 3, on a real Postgres: migration 426 executed (not parsed) on top
of the earlier card migrations (396 to 417) in a scratch schema, compared with the reviewed list and,
for everything it does not name, with what the cards, the conditions, the catalogue, the practices
and their slots held before.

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
SCHEMA = "zz_cards_round3_426"
TAG = "migration_426"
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
)
M426 = "426_service_cards_company_round3.sql"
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


FIXTURE = json.loads((FIXTURES / "company_cards_round3.json").read_text(encoding="utf-8"))
ROWS = FIXTURE["rows"]
REWORDS = [r for r in ROWS if r["kind"] == "reword"]
OFFS = [r for r in ROWS if r["kind"] == "deactivate"]
ADDS = [r for r in ROWS if r["kind"] == "add"]
RETIRED = [c["code"] for c in FIXTURE["catalogue"]]
REPLACED_BY = {c["code"]: c["replaced_by"] for c in FIXTURE["catalogue"]}
PT_PMA, REVISION, ALCOHOL = "company_pt_pma", "company_revision", "company_alcohol_bc"
DISSOLVING, HOTEL, VILLA, SLHS = (
    "company_dissolving",
    "company_sls_hotel",
    "company_sls_villa",
    "company_slhs",
)
AKTA, ALCOHOL_ABC = RETIRED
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
TEXT_FIELDS = ("label", "client_text", "condition_text")
STATE_FIELDS = (*TEXT_FIELDS, "active")
ADD_FIELDS = ("label", "client_text", "provider", "condition_text", "reuse", "source", "active")
EDITS = (
    ("label", "Edited label"),
    ("client_text", "Edited by hand."),
    ("condition_text", "only when edited by hand"),
    ("active", False),
)
# One row of each way a reword can go: an offer stays an offer, a row asked of everyone becomes an
# offer, an offer becomes asked of everyone, a row asked of everyone stays so.
TARGETS = {
    "offer_to_offer": (ALCOHOL, "building_permit"),
    "everyone_to_offer": (HOTEL, "sls_application_form"),
    "offer_to_everyone": (VILLA, "accommodation_cleaning_staff_training_certificate"),
    "everyone_to_everyone": (SLHS, "environmental_lab_test_results"),
}
SWITCHED = (ALCOHOL, "tourism_business_licence")

# What a NEW practice opens with (the rows asked of everyone), in the order the readers use, and what
# it is offered (the active conditional rows), written out.
SLOTS = {
    PT_PMA: ["shareholder_passport"],
    HOTEL: [
        "environmental_lab_test_results",
        "accommodation_cleaning_staff_training_certificate",
        "ikl_self_assessment_form",
        "company_nib",
        "sertifikat_standar",
    ],
    VILLA: [
        "environmental_lab_test_results",
        "ikl_self_assessment_form",
        "accommodation_cleaning_staff_training_certificate",
        "company_nib",
        "sertifikat_standar",
    ],
    SLHS: [
        "food_safety_training_certificate_responsible",
        "environmental_lab_test_results",
        "ikl_inspection_form",
        "company_nib",
        "food_handler_health_certificate",
    ],
    ALCOHOL: [
        "alcohol_distributor_appointment_letter",
        "skpl_technical_data_form",
        "company_nib",
        "sertifikat_standar",
    ],
}
OFFERS = {
    PT_PMA: ["director_passport", "commissioner_passport"],
    HOTEL: [
        "sls_application_form",
        "premises_site_plan",
        "premises_floor_plan",
        "food_safety_training_certificate_handlers",
        "food_handler_health_briefing_letter",
        "accommodation_cleanliness_briefing_letter",
        "pool_water_lab_results",
        "food_handler_swab_results",
    ],
    VILLA: [
        "sls_application_form",
        "premises_site_plan",
        "premises_floor_plan",
        "food_handler_health_briefing_letter",
        "accommodation_cleanliness_briefing_letter",
        "food_safety_training_certificate_handlers",
        "pool_water_lab_results",
        "food_handler_swab_results",
    ],
    SLHS: [
        "food_safety_training_certificate_handlers",
        "dam_hygiene_training_certificate",
        "sertifikat_standar",
        "depot_water_lab_results",
        "further_hazard_test_results",
        "sugar_salt_fat_lab_results",
    ],
    ALCOHOL: [
        "nppbkc_certificate",
        "slhs_certificate",
        "building_permit_or_slf",
        "nppbkc_application_letter",
        "nppbkc_presentation_readiness_letter",
        "nppbkc_location_inspection_request",
        "premises_site_plan",
        "premises_floor_plan",
        "building_permit",
        "nitku_registration_proof",
        "nppbkc_sworn_statement",
    ],
}


def _half(name: str, index: int) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)[index]


def _key(row: dict) -> tuple[str, str]:
    return row["code"], row["document_type"]


def _row(code: str, document_type: str) -> dict:
    (found,) = [r for r in ROWS if _key(r) == (code, document_type)]
    return found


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
        await conn.execute(_half(M426, 0))
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")


async def _snapshot(conn) -> dict:
    """Every card row, card and condition, the catalogue, the practices and their slots, and the
    situation tables that 426 never writes."""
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
    other = {}
    for table in ("situation_questions", "practice_situation", "practices"):
        rows = await conn.fetch(f"SELECT * FROM {SCHEMA}.{table} ORDER BY 1")
        other[table] = [tuple(r.values()) for r in rows]
    slots = await conn.fetch(f"SELECT * FROM {SCHEMA}.practice_required_documents ORDER BY id")
    other["slots"] = [tuple(r.values()) for r in slots]
    return {"docs": docs, "cards": cards, "conditions": conditions, "types": types, "other": other}


def _after_forward(before: dict, *, absent: str | None = None, left: tuple = ()) -> dict:
    """What the forward half must leave, from the snapshot taken before it."""
    expected = copy.deepcopy(before)
    for row in ROWS:
        key = _key(row)
        if row["code"] == absent or key in left:
            continue
        if row["kind"] == "add":
            if key in expected["docs"] or row["code"] not in expected["cards"]:
                continue  # a row of the same key is never replaced; a card that is absent gets nothing
            expected["docs"][key] = {
                "code": row["code"],
                "document_type": row["document_type"],
                **{k: row["new"][k] for k in ADD_FIELDS},
                "source_request_id": None,
                "sort_order": row["sort_order"],
                "created_by": TAG,
            }
        elif key in expected["docs"]:
            expected["docs"][key].update({k: row["new"][k] for k in STATE_FIELDS})
    for code in RETIRED:
        if code != absent and before["types"].get(code):
            expected["types"][code] = False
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


async def _insert_row(
    conn, code: str, document_type: str, values: dict, *, source: str, created_by: str | None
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
        values.get("provider", "client"),
        values["condition_text"],
        values.get("reuse", "fresh"),
        source,
        7 if source == "request" else None,
        values.get("active", True),
        created_by,
    )


async def _delete_row(conn, code: str, document_type: str) -> None:
    await conn.execute(
        f"DELETE FROM {SCHEMA}.service_card_documents d USING {SCHEMA}.practice_types pt "
        f"WHERE pt.id = d.practice_type_id AND pt.code = $1 AND d.document_type = $2",
        code,
        document_type,
    )


async def _as_request(conn, row: dict, values: dict) -> None:
    """Replace a card row by a reviewer's row (source = 'request') on the same key."""
    await _delete_row(conn, *_key(row))
    await _insert_row(conn, *_key(row), values, source="request", created_by="reviewer")


async def _practice(conn: asyncpg.Connection, code: str) -> int:
    type_id = await conn.fetchval(f"SELECT id FROM {SCHEMA}.practice_types WHERE code = $1", code)
    return await conn.fetchval(
        f"INSERT INTO {SCHEMA}.practices (practice_type_id, status) VALUES ($1, 'in_progress') "
        f"RETURNING id",
        type_id,
    )


async def _seeded(conn, code: str) -> tuple[int, dict[str, tuple[str, str]]]:
    practice = await _practice(conn, code)
    type_id = await conn.fetchval(f"SELECT id FROM {SCHEMA}.practice_types WHERE code = $1", code)
    assert await seed_required_documents_from_card(conn, practice, type_id, "staff") is not None
    rows = await conn.fetch(
        f"SELECT document_type, document_label, description "
        f"FROM {SCHEMA}.practice_required_documents WHERE practice_id = $1",
        practice,
    )
    return practice, {r["document_type"]: (r["document_label"], r["description"]) for r in rows}


async def _read_order(conn, practice: int) -> list[str]:
    rows = await conn.fetch(REQUIRED_DOCUMENTS_SQL, practice)
    return [r["document_type"] for r in rows]


# ------------------------------------------------------------------ A, B: the migration


@pytest.mark.asyncio
async def test_a_the_rows_change_the_rows_are_added_the_services_are_retired_and_nothing_else(
    db_tx,
) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    for row in REWORDS + OFFS:
        current = before["docs"][_key(row)]
        assert {k: current[k] for k in STATE_FIELDS} == {
            **{k: row["old"][k] for k in TEXT_FIELDS},
            "active": True,
        }, _key(row)
        assert current["provider"] == row["old"]["provider"], _key(row)
    assert all(_key(r) not in before["docs"] for r in ADDS)
    assert all(before["types"][code] is True for code in RETIRED)

    await db_tx.execute(_half(M426, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before)

    changed = sorted(
        k for k, r in after["docs"].items() if k in before["docs"] and r != before["docs"][k]
    )
    assert changed == sorted(_key(r) for r in REWORDS + OFFS)
    for row in REWORDS:
        got = after["docs"][_key(row)]
        assert {k: got[k] for k in TEXT_FIELDS} == {k: row["new"][k] for k in TEXT_FIELDS}
        assert got["active"] is True and got["created_by"] != TAG
    for row in OFFS:
        got = after["docs"][_key(row)]
        assert got["active"] is False
        assert {k: got[k] for k in TEXT_FIELDS} == {k: row["old"][k] for k in TEXT_FIELDS}
    added = sorted(k for k in after["docs"] if k not in before["docs"])
    assert added == sorted(_key(r) for r in ADDS)
    for row in ADDS:
        got = after["docs"][_key(row)]
        assert {k: got[k] for k in ADD_FIELDS} == row["new"], _key(row)
        assert got["sort_order"] == row["sort_order"] and got["created_by"] == TAG
        assert got["source_request_id"] is None
    assert sorted(c for c, active in after["types"].items() if not active) == sorted(RETIRED)
    assert after["cards"] == before["cards"] and after["conditions"] == before["conditions"]
    assert after["other"] == before["other"]


@pytest.mark.asyncio
async def test_b_the_rollback_after_the_forward_half_restores_everything_and_forward_again_repeats(
    db_tx,
) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    once = await _snapshot(db_tx)
    assert once != before
    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before
    await db_tx.execute(_half(M426, 0))
    assert await _snapshot(db_tx) == once


# ------------------------------------------------------------------ C to G for the rows of part 1


async def _put_new_words(conn, row: dict, **overrides) -> None:
    await _edit(conn, *_key(row), **{**{k: row["new"][k] for k in TEXT_FIELDS}, **overrides})


@pytest.mark.asyncio
@pytest.mark.parametrize("target", sorted(TARGETS))
@pytest.mark.parametrize(("column", "value"), EDITS, ids=[e[0] for e in EDITS])
async def test_c_a_reworded_row_edited_before_the_forward_half_is_left_alone_both_ways(
    db_tx, target, column, value
) -> None:
    row = _row(*TARGETS[target])
    await _after_417(db_tx)
    await _edit(db_tx, *_key(row), **{column: value})
    before = await _snapshot(db_tx)
    assert before["docs"][_key(row)][column] == value
    await db_tx.execute(_half(M426, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before, left=(_key(row),))
    assert after["docs"][_key(row)] == before["docs"][_key(row)]
    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("target", sorted(TARGETS))
@pytest.mark.parametrize(("column", "value"), EDITS, ids=[e[0] for e in EDITS])
async def test_c_a_row_holding_the_new_words_but_one_is_left_alone_both_ways(
    db_tx, target, column, value
) -> None:
    row = _row(*TARGETS[target])
    await _after_417(db_tx)
    await _put_new_words(db_tx, row, **{column: value})
    before = await _snapshot(db_tx)
    assert before["docs"][_key(row)][column] == value
    await db_tx.execute(_half(M426, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before, left=(_key(row),))
    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(("column", "value"), EDITS[:3], ids=[e[0] for e in EDITS[:3]])
async def test_c_a_switched_off_row_edited_before_the_forward_half_is_left_alone_both_ways(
    db_tx, column, value
) -> None:
    await _after_417(db_tx)
    await _edit(db_tx, *SWITCHED, **{column: value})
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before, left=(SWITCHED,))
    assert after["docs"][SWITCHED]["active"] is True
    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_c_the_rollback_switches_on_a_row_that_was_already_off_by_hand_and_holds_its_words(
    db_tx,
) -> None:
    # The limit the header states in plain words: nothing records that the row was off before.
    await _after_417(db_tx)
    await _edit(db_tx, *SWITCHED, active=False)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    assert await _snapshot(db_tx) == _after_forward(before)
    await db_tx.execute(_half(M426, 1))
    rolled = await _snapshot(db_tx)
    assert rolled["docs"][SWITCHED]["active"] is True
    expected = copy.deepcopy(before)
    expected["docs"][SWITCHED]["active"] = True
    assert rolled == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("target", sorted(TARGETS))
async def test_c_a_row_that_held_the_new_words_before_is_written_back_by_the_rollback(
    db_tx, target
) -> None:
    # The other limit of the header: a row holding the new words before the forward half is rewound.
    row = _row(*TARGETS[target])
    await _after_417(db_tx)
    await _put_new_words(db_tx, row)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    assert await _snapshot(db_tx) == _after_forward(before)
    await db_tx.execute(_half(M426, 1))
    rolled = await _snapshot(db_tx)
    assert {k: rolled["docs"][_key(row)][k] for k in TEXT_FIELDS} == {
        k: row["old"][k] for k in TEXT_FIELDS
    }


@pytest.mark.asyncio
async def test_d_a_reviewer_row_on_a_changed_or_added_key_is_never_touched_both_ways(db_tx) -> None:
    await _after_417(db_tx)
    reworded, switched = _row(*TARGETS["offer_to_offer"]), _row(*SWITCHED)
    added = _row(HOTEL, "company_nib")
    await _as_request(db_tx, reworded, reworded["old"])
    await _as_request(db_tx, switched, switched["old"])
    await _as_request(
        db_tx,
        added,
        {"label": "Reviewer label", "client_text": "Reviewer text.", "condition_text": None},
    )
    before = await _snapshot(db_tx)
    for row in (reworded, switched, added):
        assert before["docs"][_key(row)]["source"] == "request"
    await db_tx.execute(_half(M426, 0))
    after = await _snapshot(db_tx)
    left = (_key(reworded), _key(switched), _key(added))
    assert after == _after_forward(before, left=left)
    for key in left:
        assert after["docs"][key] == before["docs"][key], key
    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_d_a_row_that_becomes_a_reviewer_row_after_the_forward_half_is_left_by_the_rollback(
    db_tx,
) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    reworded, switched = _row(*TARGETS["offer_to_offer"]), _row(*SWITCHED)
    added = _row(HOTEL, "company_nib")
    for row in (reworded, switched, added):
        await _edit(db_tx, *_key(row), source="request")
    held = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 1))
    after = await _snapshot(db_tx)
    expected = copy.deepcopy(before)
    for row in (reworded, switched, added):
        expected["docs"][_key(row)] = held["docs"][_key(row)]
    assert after == expected


@pytest.mark.asyncio
async def test_e_a_reworded_row_edited_between_the_halves_keeps_its_words_and_the_rest_goes_back(
    db_tx,
) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    row = _row(*TARGETS["everyone_to_everyone"])
    await db_tx.execute(_half(M426, 0))
    await _edit(db_tx, *_key(row), client_text="Edited by hand.")
    held = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 1))
    after = await _snapshot(db_tx)
    expected = copy.deepcopy(before)
    expected["docs"][_key(row)] = held["docs"][_key(row)]
    assert after == expected
    assert after["docs"][_key(row)]["client_text"] == "Edited by hand."


@pytest.mark.asyncio
async def test_e_a_switched_off_row_edited_between_the_halves_stays_off(db_tx) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    await _edit(db_tx, *SWITCHED, label="Edited label")
    held = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 1))
    after = await _snapshot(db_tx)
    expected = copy.deepcopy(before)
    expected["docs"][SWITCHED] = held["docs"][SWITCHED]
    assert after == expected
    assert after["docs"][SWITCHED]["active"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(("column", "value"), EDITS[:3], ids=[e[0] for e in EDITS[:3]])
async def test_e_an_added_row_edited_between_the_halves_stays(db_tx, column, value) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    edited = ADDS[-1]
    await _edit(db_tx, *_key(edited), **{column: value})
    held = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 1))
    after = await _snapshot(db_tx)
    expected = copy.deepcopy(before)
    expected["docs"][_key(edited)] = held["docs"][_key(edited)]
    assert after == expected
    assert after["docs"][_key(edited)][column] == value


@pytest.mark.asyncio
async def test_f_forward_twice_and_rollback_twice_leave_the_same_state(db_tx) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    forward, rollback = _half(M426, 0), _half(M426, 1)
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
    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_f_the_rollback_alone_never_reactivates_an_inactive_service(db_tx) -> None:
    await _after_417(db_tx)
    await db_tx.execute(f"UPDATE {SCHEMA}.practice_types SET is_active = false")
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before


ABSENT = (PT_PMA, REVISION, DISSOLVING, ALCOHOL, HOTEL, VILLA, SLHS, AKTA, ALCOHOL_ABC)


@pytest.mark.asyncio
@pytest.mark.parametrize("absent", ABSENT)
async def test_g_a_code_absent_from_the_database_changes_nothing_and_does_not_fail(
    db_tx, absent
) -> None:
    await _after_417(db_tx, without=absent)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    assert await _snapshot(db_tx) == _after_forward(before, absent=absent)
    await db_tx.execute(_half(M426, 1))
    expected = copy.deepcopy(before)
    # Limit (d) of the header: where the replacement card is absent no row of part 2 exists, so the
    # rollback leaves the retired service retired.
    for retired, replacement in REPLACED_BY.items():
        if replacement == absent and retired in before["types"]:
            expected["types"][retired] = False
    assert await _snapshot(db_tx) == expected


# ------------------------------------------------------------------ H: part 2


@pytest.mark.asyncio
@pytest.mark.parametrize("created_by", ["someone", TAG], ids=["other_hand", "same_name"])
async def test_h_a_key_already_on_the_card_is_not_replaced_and_not_removed(
    db_tx, created_by
) -> None:
    await _after_417(db_tx)
    target = _row(HOTEL, "pool_water_lab_results")
    other = {**target["new"], "label": "Other label", "client_text": "Other words."}
    await _insert_row(db_tx, *_key(target), other, source="house", created_by=created_by)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before)
    assert after["docs"][_key(target)] == before["docs"][_key(target)]
    assert sum(1 for r in ADDS if _key(r) in after["docs"]) == len(ADDS)
    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_h_a_row_with_the_inserted_words_written_by_someone_else_survives_the_rollback(
    db_tx,
) -> None:
    await _after_417(db_tx)
    target = _row(VILLA, "food_handler_swab_results")
    await _insert_row(db_tx, *_key(target), target["new"], source="official", created_by="someone")
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    assert (await _snapshot(db_tx))["docs"][_key(target)] == before["docs"][_key(target)]
    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_h_a_card_absent_from_the_database_gets_nothing_and_nothing_fails(db_tx) -> None:
    await _after_417(db_tx)
    await db_tx.execute(
        f"DELETE FROM {SCHEMA}.service_cards sc USING {SCHEMA}.practice_types pt "
        f"WHERE pt.id = sc.practice_type_id AND pt.code = $1",
        VILLA,
    )
    before = await _snapshot(db_tx)
    assert not [k for k in before["docs"] if k[0] == VILLA]
    await db_tx.execute(_half(M426, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before)
    assert not [k for k in after["docs"] if k[0] == VILLA]
    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before


# ------------------------------------------------------------------ I: seeding, J: the one-click offers


@pytest.mark.asyncio
@pytest.mark.parametrize("code", sorted(SLOTS))
async def test_i_a_new_practice_opens_with_the_rows_asked_of_everyone_and_none_switched_off(
    db_tx, monkeypatch, code
) -> None:
    await _arm(db_tx, monkeypatch)
    practice, slots = await _seeded(db_tx, code)
    assert sorted(slots) == sorted(SLOTS[code])
    assert await _read_order(db_tx, practice) == SLOTS[code]
    card = {
        d["document_type"]: d
        for d in await db_tx.fetch(
            f"SELECT d.* FROM {SCHEMA}.service_card_documents d "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id WHERE pt.code = $1",
            code,
        )
    }
    for key, (label, description) in slots.items():
        assert (label, description) == (card[key]["label"], card[key]["client_text"]), key
        assert card[key]["active"] and card[key]["condition_text"] is None, key
    assert "tourism_business_licence" not in slots
    for row in (*REWORDS, *ADDS):
        if row["code"] == code and row["new"]["condition_text"] is not None:
            assert row["document_type"] not in slots, _key(row)
    if code in (HOTEL, VILLA, ALCOHOL):
        assert card["tourism_business_licence"]["active"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("code", sorted(OFFERS))
async def test_j_the_offers_of_a_new_practice_are_exactly_its_active_conditional_rows(
    db_tx, monkeypatch, code
) -> None:
    await _arm(db_tx, monkeypatch)
    practice, slots = await _seeded(db_tx, code)
    offers = await card_documents_for_practice(db_tx, practice)
    assert offers is not None and offers["available"] is True
    assert [d["document_type"] for d in offers["documents"]] == OFFERS[code]
    assert not set(OFFERS[code]) & set(slots)
    assert "tourism_business_licence" not in [d["document_type"] for d in offers["documents"]]
    changed = {_key(r): r for r in (*REWORDS, *ADDS)}
    for offered in offers["documents"]:
        assert offered["condition_text"].startswith("only when ")
        row = changed.get((code, offered["document_type"]))
        if row is not None:
            assert offered["label"] == row["new"]["label"]
            assert offered["client_text"] == row["new"]["client_text"]
            assert offered["condition_text"] == row["new"]["condition_text"]


# ------------------------------------------------------------------ K: a practice that exists before


async def _reads(conn, practice: int) -> tuple:
    state, usable = await practice_card_state(conn, practice)
    required = await conn.fetch(REQUIRED_DOCUMENTS_SQL, practice)
    return (
        (state["code"], state["card_active"], usable),
        [(r["document_type"], r["document_label"], r["description"]) for r in required],
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [HOTEL, VILLA, ALCOHOL])
async def test_k_a_practice_created_before_keeps_the_slot_of_a_switched_off_or_reworded_row(
    db_tx, monkeypatch, code
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    practice, slots = await _seeded(db_tx, code)
    assert "tourism_business_licence" in slots
    changed = {r["document_type"] for r in REWORDS + OFFS if r["code"] == code}
    assert changed & set(slots)  # the practice holds a slot of a row this migration changes
    before = await _snapshot(db_tx)
    reads_before = await _reads(db_tx, practice)

    await db_tx.execute(_half(M426, 0))
    after = await _snapshot(db_tx)
    assert after["other"] == before["other"]  # the practice and its slots are not written
    assert await _reads(db_tx, practice) == reads_before
    offered = await card_documents_for_practice(db_tx, practice)
    assert offered is not None and offered["available"] is True
    listed = [d["document_type"] for d in offered["documents"]]
    active = await db_tx.fetch(
        f"SELECT d.document_type FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id "
        f"WHERE pt.code = $1 AND d.active ORDER BY d.sort_order, d.id",
        code,
    )
    assert listed == [r["document_type"] for r in active if r["document_type"] not in slots]
    assert not set(listed) & set(slots)

    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before
    assert await _reads(db_tx, practice) == reads_before


# ------------------------------------------------------------------ L: part 3


@pytest.mark.asyncio
async def test_l_a_service_already_inactive_before_the_forward_half_is_reactivated_by_the_rollback(
    db_tx,
) -> None:
    # The header says so in plain words: nothing records that the service was already inactive.
    await _after_417(db_tx)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.practice_types SET is_active = false WHERE code = $1", AKTA
    )
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    after = await _snapshot(db_tx)
    assert after["types"][AKTA] is False and after["types"][ALCOHOL_ABC] is False
    assert after == _after_forward(before)
    await db_tx.execute(_half(M426, 1))
    rolled = await _snapshot(db_tx)
    assert rolled["types"][AKTA] is True
    assert {**rolled["types"], AKTA: False} == before["types"]


@pytest.mark.asyncio
async def test_l_a_service_with_no_flag_is_neither_switched_off_nor_reactivated(db_tx) -> None:
    await _after_417(db_tx)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.practice_types SET is_active = NULL WHERE code = $1", AKTA
    )
    before = await _snapshot(db_tx)
    assert before["types"][AKTA] is None
    await db_tx.execute(_half(M426, 0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before)
    assert after["types"][AKTA] is None and after["types"][ALCOHOL_ABC] is False
    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_l_a_service_reactivated_by_hand_between_the_halves_is_left_as_it_is(db_tx) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    await db_tx.execute(
        f"UPDATE {SCHEMA}.practice_types SET is_active = true WHERE code = $1", AKTA
    )
    await db_tx.execute(_half(M426, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_l_no_service_is_reactivated_where_the_forward_half_wrote_no_row_on_its_replacement(
    db_tx,
) -> None:
    await _after_417(db_tx)
    for code in (REVISION, ALCOHOL):
        for row in (r for r in ADDS if r["code"] == code):
            await _insert_row(
                db_tx,
                *_key(row),
                {**row["new"], "label": "By hand."},
                source="house",
                created_by="x",
            )
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M426, 0))
    after = await _snapshot(db_tx)
    assert after["types"] == {**before["types"], **dict.fromkeys(RETIRED, False)}
    await db_tx.execute(_half(M426, 1))
    again = await _snapshot(db_tx)
    assert again["types"] == after["types"]
    assert again["docs"] == before["docs"]


@pytest.mark.asyncio
async def test_l_a_practice_of_a_retired_service_created_before_is_still_read(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    practice = await _practice(db_tx, AKTA)
    await db_tx.executemany(
        f"INSERT INTO {SCHEMA}.practice_required_documents "
        f"(practice_id, document_type, document_label, description, created_by) "
        f"VALUES ($1, $2, $3, $4, 'staff')",
        [
            (practice, "premises_location_map", "Map of the premises", "A map."),
            (practice, "shareholders_resolution", "Resolution", "A resolution."),
        ],
    )

    async def reads() -> tuple:
        state, usable = await practice_card_state(db_tx, practice)
        required = await db_tx.fetch(REQUIRED_DOCUMENTS_SQL, practice)
        row = await db_tx.fetchrow(
            f"SELECT p.id, p.status, p.practice_type_id, pt.code "
            f"FROM {SCHEMA}.practices p JOIN {SCHEMA}.practice_types pt ON pt.id = p.practice_type_id "
            f"WHERE p.id = $1",
            practice,
        )
        return (
            (state["code"], state["card_active"], usable),
            dict(row),
            await card_documents_for_practice(db_tx, practice),
            [(r["document_type"], r["document_label"], r["description"]) for r in required],
            await situation_for_practice(db_tx, practice),
        )

    before = await reads()
    assert before[0] == (AKTA, True, True)
    assert before[1]["code"] == AKTA
    assert before[2]["available"] is True and len(before[2]["documents"]) == 2
    assert [r[0] for r in before[3]] == ["shareholders_resolution", "premises_location_map"]

    await db_tx.execute(_half(M426, 0))
    assert (
        await db_tx.fetchval(f"SELECT is_active FROM {SCHEMA}.practice_types WHERE code = $1", AKTA)
        is False
    )
    assert await reads() == before
    await db_tx.execute(_half(M426, 1))
    assert await reads() == before
