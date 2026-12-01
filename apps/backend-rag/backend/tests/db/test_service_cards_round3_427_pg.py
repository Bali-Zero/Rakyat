"""Service cards, tax round 3, on a real Postgres: migration 427 executed (not parsed) on top of the
earlier card migrations, the situation (413) and 417 in a scratch schema, compared with the reviewed
list and, for everything it does not name, with what the cards, the conditions and the catalogue
held before.

Everything the code under test touches lives in a scratch schema first on the search path: the
card and situation tables, and also ``practice_types``, ``practices`` and
``practice_required_documents``, created there by name. The public tables are never written.
Invented names only.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import asyncpg
import pytest

from backend.app.core.config import settings
from backend.app.routers.crm_practices import REQUIRED_DOCUMENTS_SQL
from backend.services.crm.card_documents import (
    add_card_document,
    card_documents_for_practice,
    practice_card_state,
)
from backend.services.crm.practice_situation import situation_for_practice
from backend.services.crm.service_cards import seed_required_documents_from_card

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
FIXTURES = BACKEND / "tests" / "unit" / "services" / "crm" / "fixtures"
MARK = "-- === ROLLBACK ==="
SCHEMA = "zz_cards_tax_427"
TAG = "migration_427"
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
M427 = "427_service_cards_tax_round3.sql"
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
)
FIXTURE = json.loads((FIXTURES / "tax_cards_round3.json").read_text(encoding="utf-8"))
NEW_CARDS = FIXTURE["cards"]
NEW_CODES = [c["code"] for c in NEW_CARDS]
RETIRED = "tax_efin_application"
REPLACEMENT = "tax_sertel"
LIVE_TAX = "tax_annual_company"
LEGACY = (
    "tax_monthly_basic_100_200",
    "tax_monthly_basic_200_plus",
    "tax_monthly_bundled_100_200",
    "tax_monthly_bundled_200_plus",
)
CODES = sorted(
    {
        card["code"]
        for name in CARD_FIXTURES
        for card in json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]
    }
    | set(NEW_CODES)
    | set(LEGACY)
    | {RETIRED, REPLACEMENT}
)
STORED = ("document_type", "label", "client_text", "provider", "condition_text", "reuse", "source")
NPWPD, CORETAX, NO_KITAS, BPJS, LKPM, PERSONAL = NEW_CODES[:6]
BASIC_FIRST, BUNDLED_LAST = "tax_monthly_basic_0_50", "tax_monthly_bundled_400_plus"
ABSENT = (NPWPD, BASIC_FIRST, "tax_monthly_basic_400_plus", BUNDLED_LAST, RETIRED)


def _half(index: int, name: str = M427) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)[index]


def _card(code: str) -> dict:
    (found,) = [c for c in NEW_CARDS if c["code"] == code]
    return found


def _asked(code: str) -> list[dict]:
    return [d for d in _card(code)["documents"] if d["condition_text"] is None]


def _offers(code: str) -> list[dict]:
    return [d for d in _card(code)["documents"] if d["condition_text"] is not None]


async def _after_417(conn: asyncpg.Connection, *, without: tuple[str, ...] = ()) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    for ddl in SCRATCH_DDL:
        await conn.execute(ddl)
    await conn.executemany(
        f"INSERT INTO {SCHEMA}.practice_types (code, is_active) VALUES ($1, $2)",
        [(code, code not in LEGACY) for code in CODES if code not in without],
    )
    for name in EARLIER:
        await conn.execute(_half(0, name))


async def _arm(conn: asyncpg.Connection, monkeypatch, *, forward: bool = True) -> None:
    await _after_417(conn)
    if forward:
        await conn.execute(_half(0))
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")


async def _snapshot(conn: asyncpg.Connection) -> dict:
    """Every card and card row (without the row ids), condition and catalogue row, and the tables
    427 never writes."""
    docs = {}
    for r in await conn.fetch(
        f"SELECT pt.code, d.* FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id"
    ):
        row = dict(r)
        row.pop("id")
        row.pop("practice_type_id")
        docs[(row["code"], row["document_type"])] = row
    cards = {
        r["code"]: {
            k: r[k]
            for k in ("block", "visa_type_code", "stage", "active", "updated_by", "updated_at")
        }
        for r in await conn.fetch(
            f"SELECT pt.code, sc.* FROM {SCHEMA}.service_cards sc "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = sc.practice_type_id"
        )
    }
    conditions = [
        tuple(r.values())
        for r in await conn.fetch(
            f"""SELECT pt.code, d.document_type, c.key, c.answers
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
        "now": await conn.fetchval("SELECT now()"),
    }


async def _ids(conn: asyncpg.Connection) -> dict[tuple[str, str], int]:
    return {
        (r["code"], r["document_type"]): r["id"]
        for r in await conn.fetch(
            f"SELECT pt.code, d.document_type, d.id FROM {SCHEMA}.service_card_documents d "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id"
        )
    }


def _after_forward(
    before: dict, *, absent: tuple[str, ...] = (), cards_left: tuple[str, ...] = ()
) -> dict:
    """What the forward half must leave, from the snapshot taken before it."""
    expected = copy.deepcopy(before)
    for card in NEW_CARDS:
        code = card["code"]
        if code in absent or code in cards_left:
            continue
        expected["cards"][code] = {
            "block": card["block"],
            "visa_type_code": card["visa_type_code"],
            "stage": card["stage"],
            "active": True,
            "updated_by": TAG,
            "updated_at": before["now"],
        }
        for position, d in enumerate(card["documents"], 1):
            expected["docs"][(code, d["document_type"])] = {
                "code": code,
                **{k: d[k] for k in STORED},
                "source_request_id": None,
                "sort_order": position,
                "active": True,
                "created_by": TAG,
                "created_at": before["now"],
            }
    if RETIRED not in absent and before["types"].get(RETIRED) is True:
        expected["types"][RETIRED] = False
    return expected


async def _preexisting_card(
    conn: asyncpg.Connection, code: str, *, active: bool = True, row: str | None = None
) -> None:
    """A card of someone else on a target code, active or not, with at most one row of its own."""
    await conn.execute(
        f"INSERT INTO {SCHEMA}.service_cards (practice_type_id, block, active, updated_by) "
        f"SELECT id, 'tax', $2, 'someone' FROM {SCHEMA}.practice_types WHERE code = $1",
        code,
        active,
    )
    if row is not None:
        source = "request" if row == "request" else "house"
        await conn.execute(
            f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, "
            f"label, client_text, provider, reuse, source, sort_order, active, created_by) "
            f"SELECT id, 'zz_house_paper', 'House paper', 'A house paper.', 'client', 'fresh', "
            f"$2, 1, true, $3 FROM {SCHEMA}.practice_types WHERE code = $1",
            code,
            source,
            "reviewer" if row == "request" else "someone",
        )


async def _request_row_on_a_new_card(
    conn: asyncpg.Connection, code: str, created_by: str | None
) -> None:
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


async def _type_id(conn: asyncpg.Connection, code: str) -> int:
    return await conn.fetchval(f"SELECT id FROM {SCHEMA}.practice_types WHERE code = $1", code)


async def _practice(conn: asyncpg.Connection, code: str) -> int:
    return await conn.fetchval(
        f"INSERT INTO {SCHEMA}.practices (practice_type_id, status) VALUES ($1, 'in_progress') "
        f"RETURNING id",
        await _type_id(conn, code),
    )


async def _set_active(conn: asyncpg.Connection, code: str, flag: str) -> None:
    """Set the catalogue flag of one service by hand: ``true``, ``false`` or ``NULL``."""
    await conn.execute(
        f"UPDATE {SCHEMA}.practice_types SET is_active = {flag} WHERE code = $1", code
    )


async def _slots(conn: asyncpg.Connection, practice: int) -> list[tuple]:
    return [
        tuple(r.values())
        for r in await conn.fetch(
            f"SELECT document_type, document_label, description, is_required, created_by "
            f"FROM {SCHEMA}.practice_required_documents WHERE practice_id = $1 ORDER BY id",
            practice,
        )
    ]


def _slots_of(documents: list[dict], by: str = "staff") -> list[tuple]:
    return [(d["document_type"], d["label"], d["client_text"], True, by) for d in documents]


# ------------------------------------------------------------------ A, B: the migration


@pytest.mark.asyncio
async def test_a_forward_lands_every_card_and_leaves_everything_else_byte_for_byte(db_tx) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    ids_before = await _ids(db_tx)
    assert LIVE_TAX in before["cards"]
    assert not set(NEW_CODES) & set(before["cards"])
    assert before["types"][RETIRED] is True

    await db_tx.execute(_half(0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before)
    ids_after = await _ids(db_tx)
    assert {k: ids_after[k] for k in ids_before} == ids_before

    assert sorted(c for c in after["cards"] if c not in before["cards"]) == sorted(NEW_CODES)
    for card in NEW_CARDS:
        listed = [d for k, d in after["docs"].items() if k[0] == card["code"]]
        assert len(listed) == len(card["documents"]), card["code"]
        assert {d["created_by"] for d in listed} == {TAG}
        assert after["cards"][card["code"]]["active"] is True
    assert len([k for k in after["docs"] if k[0] in NEW_CODES]) == 115
    assert not [c for c in after["cards"] if c in LEGACY]
    for key, row in before["docs"].items():
        assert after["docs"][key] == row, key
    for code, card in before["cards"].items():
        assert after["cards"][code] == card, code
    assert after["cards"][LIVE_TAX] == before["cards"][LIVE_TAX]
    switched_off = [c for c, active in after["types"].items() if not active and before["types"][c]]
    assert switched_off == [RETIRED]
    assert after["types"][REPLACEMENT] is True
    assert after["conditions"] == before["conditions"]
    assert after["untouched"] == before["untouched"]


@pytest.mark.asyncio
async def test_b_the_rollback_restores_everything_and_the_forward_half_again_brings_the_cards_back(
    db_tx,
) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    ids_before = await _ids(db_tx)
    await db_tx.execute(_half(0))
    once = await _snapshot(db_tx)
    assert once != before

    await db_tx.execute(_half(1))
    assert await _snapshot(db_tx) == before
    assert await _ids(db_tx) == ids_before

    await db_tx.execute(_half(0))
    again = await _snapshot(db_tx)
    assert again == _after_forward(before)
    assert all(again["cards"][code]["active"] is True for code in NEW_CODES)


# ------------------------------------------------------------------ C, D: cards that existed before


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [LKPM, BASIC_FIRST, BUNDLED_LAST])
@pytest.mark.parametrize("row", [None, "house"])
async def test_c_an_active_card_of_someone_else_is_left_as_it_was_in_both_directions(
    db_tx, code, row
) -> None:
    await _after_417(db_tx)
    await _preexisting_card(db_tx, code, row=row)
    before = await _snapshot(db_tx)
    ids_before = await _ids(db_tx)
    assert before["cards"][code]["active"] is True
    assert before["cards"][code]["updated_by"] == "someone"
    assert len([k for k in before["docs"] if k[0] == code]) == (0 if row is None else 1)

    await db_tx.execute(_half(0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before, cards_left=(code,))
    assert after["cards"][code] == before["cards"][code]
    assert {k for k in after["docs"] if k[0] == code} == {k for k in before["docs"] if k[0] == code}
    assert sum(1 for c in NEW_CODES if c in after["cards"]) == 24

    await db_tx.execute(_half(1))
    assert await _snapshot(db_tx) == before
    assert await _ids(db_tx) == ids_before


@pytest.mark.asyncio
@pytest.mark.parametrize("active", [True, False])
async def test_c_a_pre_existing_card_with_a_reviewer_row_is_untouched_by_both_halves(
    db_tx, active
) -> None:
    await _after_417(db_tx)
    await _preexisting_card(db_tx, BPJS, active=active, row="request")
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before, cards_left=(BPJS,))
    assert {k for k in after["docs"] if k[0] == BPJS} == {(BPJS, "zz_house_paper")}
    assert after["docs"][(BPJS, "zz_house_paper")]["source"] == "request"
    await db_tx.execute(_half(1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("who", ["reviewer", None])
async def test_d_a_reviewer_row_keeps_its_card_through_the_rollback(db_tx, who) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(0))
    await _request_row_on_a_new_card(db_tx, NPWPD, who)
    assert (await _snapshot(db_tx))["cards"][NPWPD]["updated_by"] != TAG

    await db_tx.execute(_half(1))
    after = await _snapshot(db_tx)
    assert after["cards"][NPWPD]["active"] is False
    assert [k for k in after["docs"] if k[0] == NPWPD] == [(NPWPD, "zz_reviewer_only")]
    assert after["docs"][(NPWPD, "zz_reviewer_only")]["created_by"] == who
    assert after["docs"][(NPWPD, "zz_reviewer_only")]["source"] == "request"
    assert not [c for c in after["cards"] if c in NEW_CODES and c != NPWPD]
    assert after["types"] == before["types"]
    assert after["conditions"] == before["conditions"]
    for key, row in before["docs"].items():
        assert after["docs"][key] == row, key
    for code, card in before["cards"].items():
        assert after["cards"][code] == card, code

    await db_tx.execute(_half(0))
    third = await _snapshot(db_tx)
    assert third["cards"][NPWPD]["active"] is False
    assert [k for k in third["docs"] if k[0] == NPWPD] == [(NPWPD, "zz_reviewer_only")]
    assert len([c for c in third["cards"] if c in NEW_CODES]) == 24


# ------------------------------------------------------------------ E, F: absent codes, twice


@pytest.mark.asyncio
@pytest.mark.parametrize("absent", ABSENT)
async def test_e_a_code_absent_from_the_database_changes_nothing_and_does_not_fail(
    db_tx, absent
) -> None:
    await _after_417(db_tx, without=(absent,))
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before, absent=(absent,))
    assert absent not in after["types"]
    assert len([c for c in after["cards"] if c in NEW_CODES]) == (24 if absent == RETIRED else 23)
    await db_tx.execute(_half(1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_e_no_code_of_the_migration_in_the_database_changes_nothing(db_tx) -> None:
    gone = (*NEW_CODES, RETIRED)
    await _after_417(db_tx, without=gone)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(0))
    assert await _snapshot(db_tx) == before
    await db_tx.execute(_half(1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_f_forward_twice_and_rollback_twice_leave_the_same_state(db_tx) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    forward, rollback = _half(0), _half(1)
    await db_tx.execute(forward)
    once, ids = await _snapshot(db_tx), await _ids(db_tx)
    await db_tx.execute(forward)
    assert await _snapshot(db_tx) == once
    assert await _ids(db_tx) == ids
    await db_tx.execute(rollback)
    await db_tx.execute(rollback)
    assert await _snapshot(db_tx) == before
    await db_tx.execute(forward)
    assert await _snapshot(db_tx) == _after_forward(before)


@pytest.mark.asyncio
async def test_f_the_rollback_without_the_forward_half_changes_nothing(db_tx) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    ids = await _ids(db_tx)
    await db_tx.execute(_half(1))
    assert await _snapshot(db_tx) == before
    assert await _ids(db_tx) == ids
    assert before["types"][RETIRED] is True


# ------------------------------------------------------------------ G, H, I: practices


@pytest.mark.asyncio
async def test_g_a_new_practice_of_every_card_opens_with_exactly_its_rows_asked_of_everyone(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    for code in NEW_CODES:
        practice = await _practice(db_tx, code)
        seeded = await seed_required_documents_from_card(
            db_tx, practice, await _type_id(db_tx, code), "staff"
        )
        assert seeded == len(_asked(code)), code
        assert await _slots(db_tx, practice) == _slots_of(_asked(code)), code


@pytest.mark.asyncio
async def test_g_the_literal_slots_of_the_listed_cases(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    basic = [
        ("company_bank_statement", "Company bank statements for the month"),
        ("sales_purchase_records", "Sales and purchase records for the month"),
    ]
    for code in (BASIC_FIRST, "tax_monthly_basic_400_plus", "tax_monthly_bundled_0_50"):
        slots = await _slots(db_tx, await _seeded(db_tx, code))
        assert [(s[0], s[1]) for s in slots] == basic, code
    bundled_slots = await _slots(db_tx, await _seeded(db_tx, BUNDLED_LAST))
    assert [(s[0], s[1]) for s in bundled_slots] == basic
    npwpd_slots = await _slots(db_tx, await _seeded(db_tx, NPWPD))
    assert [s[0] for s in npwpd_slots] == [
        "npwpd_business_details",
        "npwpd_owner_id",
        "business_front_photo",
    ]
    assert "signed_npwpd_registration_form" not in [s[0] for s in npwpd_slots]
    assert [s[0] for s in await _slots(db_tx, await _seeded(db_tx, BPJS))] == [
        "company_npwp",
        "business_licence_or_application_proof",
        "worker_wage_data",
    ]
    assert [s[0] for s in await _slots(db_tx, await _seeded(db_tx, NO_KITAS))] == [
        "passport",
        "photo",
        "photo_holding_passport",
        "personal_contact_details",
    ]
    assert [s[0] for s in await _slots(db_tx, await _seeded(db_tx, PERSONAL))] == [
        "assets_and_debts_list"
    ]


async def _seeded(conn: asyncpg.Connection, code: str) -> int:
    practice = await _practice(conn, code)
    assert (
        await seed_required_documents_from_card(conn, practice, await _type_id(conn, code), "staff")
        is not None
    )
    return practice


@pytest.mark.asyncio
async def test_g_a_card_that_is_not_armed_seeds_nothing(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "visa_c1_tourism")
    practice = await _practice(db_tx, NPWPD)
    assert (
        await seed_required_documents_from_card(
            db_tx, practice, await _type_id(db_tx, NPWPD), "staff"
        )
        is None
    )
    assert await _slots(db_tx, practice) == []


@pytest.mark.asyncio
async def test_h_the_one_click_offers_are_exactly_the_conditional_rows_with_their_sentence(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    for code in NEW_CODES:
        practice = await _seeded(db_tx, code)
        offered = await card_documents_for_practice(db_tx, practice)
        assert offered["available"] is True, code
        assert [
            (d["document_type"], d["label"], d["client_text"], d["condition_text"], d["provider"])
            for d in offered["documents"]
        ] == [
            (d["document_type"], d["label"], d["client_text"], d["condition_text"], d["provider"])
            for d in _offers(code)
        ], code
        # No structured condition exists: the situation read has no question to ask.
        assert await situation_for_practice(db_tx, practice) == {
            "available": True,
            "questions": [],
        }, code
    assert sum(len(_offers(code)) for code in NEW_CODES) == 63


@pytest.mark.asyncio
async def test_h_an_offer_is_put_on_the_practice_by_its_key_and_leaves_the_offers(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _seeded(db_tx, NPWPD)
    slot = await add_card_document(db_tx, practice, "signed_npwpd_registration_form", "staff")
    wanted = next(d for d in _offers(NPWPD) if d["document_type"] == slot["document_type"])
    assert slot["document_label"] == wanted["label"] == "Signed NPWPD registration form"
    assert slot["description"] == wanted["client_text"]
    left = await card_documents_for_practice(db_tx, practice)
    assert [d["document_type"] for d in left["documents"]] == [
        "company_npwp",
        "business_permit_proof",
    ]


@pytest.mark.asyncio
async def test_i_a_practice_whose_type_is_changed_to_a_card_gets_the_slots_of_that_card(
    db_tx, monkeypatch
) -> None:
    # The update route calls the seeder with the id of the new type: the same function, here.
    await _arm(db_tx, monkeypatch)
    practice = await _practice(db_tx, RETIRED)
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.practice_required_documents "
        f"(practice_id, document_type, document_label, description, created_by) "
        f"VALUES ($1, 'old_paper', 'Old paper', 'An old paper.', 'staff')",
        practice,
    )
    assert (
        await seed_required_documents_from_card(
            db_tx, practice, await _type_id(db_tx, RETIRED), "staff"
        )
        is None
    )
    target = "tax_monthly_bundled_50_100"
    await db_tx.execute(
        f"UPDATE {SCHEMA}.practices SET practice_type_id = $2 WHERE id = $1",
        practice,
        await _type_id(db_tx, target),
    )
    assert await seed_required_documents_from_card(
        db_tx, practice, await _type_id(db_tx, target), "staff"
    ) == len(_asked(target))
    assert await _slots(db_tx, practice) == [
        ("old_paper", "Old paper", "An old paper.", True, "staff"),
        *_slots_of(_asked(target)),
    ]
    offered = await card_documents_for_practice(db_tx, practice)
    assert [d["document_type"] for d in offered["documents"]] == [
        d["document_type"] for d in _offers(target)
    ]


# ------------------------------------------------------------------ J: part 2, the retired service


@pytest.mark.asyncio
async def test_j_a_service_already_inactive_before_the_forward_half_is_reactivated_by_the_rollback(
    db_tx,
) -> None:
    # The header says so in plain words: nothing records that the service was already inactive.
    await _after_417(db_tx)
    await _set_active(db_tx, RETIRED, "false")
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(0))
    after = await _snapshot(db_tx)
    assert after["types"][RETIRED] is False
    assert after == _after_forward(before)
    await db_tx.execute(_half(1))
    rolled = await _snapshot(db_tx)
    assert rolled["types"][RETIRED] is True
    assert {**rolled["types"], RETIRED: False} == before["types"]


@pytest.mark.asyncio
async def test_j_the_rollback_alone_never_reactivates_an_inactive_service(db_tx) -> None:
    await _after_417(db_tx)
    await db_tx.execute(f"UPDATE {SCHEMA}.practice_types SET is_active = false")
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_j_a_service_with_no_flag_is_neither_switched_off_nor_reactivated(db_tx) -> None:
    await _after_417(db_tx)
    await _set_active(db_tx, RETIRED, "NULL")
    before = await _snapshot(db_tx)
    assert before["types"][RETIRED] is None
    await db_tx.execute(_half(0))
    after = await _snapshot(db_tx)
    assert after == _after_forward(before)
    assert after["types"][RETIRED] is None
    await db_tx.execute(_half(1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_j_a_service_reactivated_by_hand_between_the_halves_is_left_as_it_is(db_tx) -> None:
    await _after_417(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(0))
    await _set_active(db_tx, RETIRED, "true")
    await db_tx.execute(_half(1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_j_the_service_is_not_reactivated_where_the_forward_half_wrote_no_row(db_tx) -> None:
    await _after_417(db_tx)
    for code in NEW_CODES:
        await _preexisting_card(db_tx, code)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(0))
    after = await _snapshot(db_tx)
    assert after["types"] == {**before["types"], RETIRED: False}
    assert after["docs"] == before["docs"]
    await db_tx.execute(_half(1))
    again = await _snapshot(db_tx)
    assert again["types"] == after["types"]
    assert again["docs"] == before["docs"]
    assert again["cards"] == before["cards"]


@pytest.mark.asyncio
async def test_j_a_practice_of_the_retired_service_created_before_is_still_read(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=False)
    practice = await _practice(db_tx, RETIRED)
    await db_tx.executemany(
        f"INSERT INTO {SCHEMA}.practice_required_documents "
        f"(practice_id, document_type, document_label, description, created_by) "
        f"VALUES ($1, $2, $3, $4, 'staff')",
        [
            (practice, "tax_id", "Tax ID", "Your tax number."),
            (practice, "passport", "Passport", "Your passport."),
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
    assert before[0] == (RETIRED, None, False)
    assert before[1] == {"available": False, "documents": []}
    assert [r[0] for r in before[2]] == ["passport", "tax_id"]

    await db_tx.execute(_half(0))
    assert (
        await db_tx.fetchval(
            f"SELECT is_active FROM {SCHEMA}.practice_types WHERE code = $1", RETIRED
        )
        is False
    )
    assert await reads() == before
    await db_tx.execute(_half(1))
    assert await reads() == before
