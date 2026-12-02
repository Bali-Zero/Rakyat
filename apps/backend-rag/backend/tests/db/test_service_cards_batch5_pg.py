"""Service cards, batch 5 (the first card of the tax block), on a real Postgres: migration 417
executed (not parsed) on top of 396, 405, 406, 408, 409, 411 and 414 in a scratch schema, compared
with the reviewed list of the batch and, for every other card, with what it held before.

Every table lives in the scratch schema, first on the search path: the file never reads or writes
a ``public.`` table.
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
STORED = ("document_type", "label", "client_text", "provider", "condition_text", "reuse", "source")
SCHEMA = "zz_cards_batch5"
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
# The offers read practices; the scratch practice_types shadows the public one, so practices
# is scratch too (the public one points its foreign key at the public practice_types).
PRACTICES_DDL = f"""
CREATE TABLE {SCHEMA}.practices (
    id integer PRIMARY KEY, status text, practice_type_id integer
)
"""
MIGRATION_417 = "417_service_cards_tax.sql"
EARLIER_MIGRATIONS = (
    "396_service_cards.sql",
    "405_service_cards_held_batch_1.sql",
    "406_service_cards_batch_1_followup.sql",
    "408_service_cards_held_batch_2.sql",
    "409_service_cards_wording.sql",
    "411_service_cards_batch_3.sql",
    "414_service_cards_company.sql",
)


def _halves(name: str) -> tuple[str, str]:
    forward, rollback = (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)
    return forward, rollback


def _cards(name: str) -> list[dict]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]


SEED = _cards("visa_cards_seed.json")
BATCH3_CODES = [c["code"] for c in _cards("visa_cards_batch3.json")]
BATCH4_CODES = [c["code"] for c in _cards("company_cards_batch4.json")]
BATCH = _cards("tax_cards_batch5.json")
CARD = BATCH[0]
CODE = CARD["code"]


async def _after_414(conn, *, without: str | None = None) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(
        "CREATE TABLE practice_types (id serial PRIMARY KEY, code varchar UNIQUE, is_active boolean)"
    )
    # The codes of batches 3, 4 and 5 are not in the seed: they get a practice type of their own.
    codes = [c["code"] for c in SEED] + BATCH3_CODES + BATCH4_CODES + [CODE]
    await conn.executemany(
        f"INSERT INTO {SCHEMA}.practice_types (code, is_active) VALUES ($1, true)",
        [(code,) for code in codes if code != without],
    )
    for name in EARLIER_MIGRATIONS:
        await conn.execute(_halves(name)[0])


async def _state(conn) -> dict[str, dict]:
    """Every card of the scratch schema: its flags and its documents in sort order."""
    cards = {
        r["code"]: {
            "active": r["active"],
            "updated_by": r["updated_by"],
            "link": (r["block"], r["visa_type_code"], r["stage"]),
            "documents": [],
        }
        for r in await conn.fetch(
            f"SELECT pt.code, sc.active, sc.updated_by, sc.block, sc.visa_type_code, sc.stage "
            f"FROM {SCHEMA}.service_cards sc "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = sc.practice_type_id"
        )
    }
    for r in await conn.fetch(
        f"SELECT pt.code, d.* FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id "
        f"ORDER BY pt.code, d.sort_order, d.id"
    ):
        cards[r["code"]]["documents"].append(
            {
                **{k: r[k] for k in STORED},
                "sort_order": r["sort_order"],
                "active": r["active"],
                "created_by": r["created_by"],
            }
        )
    return cards


def _others(state: dict[str, dict]) -> dict[str, dict]:
    return {code: card for code, card in state.items() if code != CODE}


def _want() -> list[dict]:
    return [
        {
            **{k: d[k] for k in STORED},
            "sort_order": position,
            "active": True,
            "created_by": "migration_417",
        }
        for position, d in enumerate(CARD["documents"], 1)
    ]


async def _ids(conn) -> list:
    return [
        tuple(r.values())
        for r in await conn.fetch(
            f"SELECT pt.code, d.document_type, d.id FROM {SCHEMA}.service_card_documents d "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id "
            f"ORDER BY pt.code, d.sort_order, d.id"
        )
    ]


async def _request_row(conn, created_by: str | None) -> None:
    await conn.execute(
        f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, label, "
        f"client_text, provider, condition_text, reuse, source, source_request_id, sort_order, "
        f"active, created_by) "
        f"SELECT id, 'zz_reviewer_only', 'Reviewer label', 'Reviewer text.', 'client', NULL, "
        f"'fresh', 'request', 7, 100, true, $2 FROM {SCHEMA}.practice_types WHERE code = $1",
        CODE,
        created_by,
    )
    # What the document-request loop does to the card when a row is added: it stamps the reviewer.
    await conn.execute(
        f"UPDATE {SCHEMA}.service_cards SET updated_by = $2, updated_at = now() "
        f"WHERE practice_type_id = (SELECT id FROM {SCHEMA}.practice_types WHERE code = $1)",
        CODE,
        created_by or "reviewer_loop",
    )


async def _type_id(conn) -> int:
    return await conn.fetchval(f"SELECT id FROM {SCHEMA}.practice_types WHERE code = $1", CODE)


@pytest.mark.asyncio
async def test_executed_batch_equals_the_reviewed_list_and_leaves_the_other_cards_alone(
    db_tx,
) -> None:
    await _after_414(db_tx)
    before = await _state(db_tx)
    await db_tx.execute(_halves(MIGRATION_417)[0])
    after = await _state(db_tx)

    assert [c["code"] for c in BATCH] == ["tax_annual_company"]
    assert CODE not in before
    assert len(after) == len(before) + 1
    got = after[CODE]
    assert got["active"] is True
    assert got["updated_by"] == "migration_417"
    assert got["link"] == ("tax", None, "new")
    assert got["link"] == (CARD["block"], CARD["visa_type_code"], CARD["stage"])
    assert got["documents"] == _want()
    assert [d["document_type"] for d in got["documents"]] == [
        "financial_statement",
        "withholding_slip_received",
    ]
    assert _others(after) == before


@pytest.mark.asyncio
async def test_rollback_after_forward_removes_the_batch_and_restores_the_rest(db_tx) -> None:
    await _after_414(db_tx)
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_417)
    await db_tx.execute(forward)
    assert await _state(db_tx) != before
    await db_tx.execute(rollback)
    after = await _state(db_tx)
    assert CODE not in after
    assert after == before


@pytest.mark.asyncio
async def test_a_card_that_existed_before_is_left_as_it_was_in_both_directions(db_tx) -> None:
    await _after_414(db_tx)
    # An ACTIVE card of someone else, with a row of its own: a rollback that switched off a card
    # this migration did not create would show here.
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_cards (practice_type_id, block, active, updated_by) "
        f"SELECT id, 'tax', true, 'someone' FROM {SCHEMA}.practice_types WHERE code = $1",
        CODE,
    )
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, label, "
        f"client_text, provider, reuse, source, sort_order, active, created_by) "
        f"SELECT id, 'house', 'House paper', 'A house paper.', 'client', 'fresh', 'house', "
        f"1, true, 'someone' FROM {SCHEMA}.practice_types WHERE code = $1",
        CODE,
    )
    before = await _state(db_tx)
    assert before[CODE]["active"] is True and len(before[CODE]["documents"]) == 1
    assert before[CODE]["updated_by"] == "someone"
    forward, rollback = _halves(MIGRATION_417)

    await db_tx.execute(forward)
    assert await _state(db_tx) == before

    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("who", ["reviewer", None])
async def test_a_reviewer_row_keeps_its_card_through_the_rollback(db_tx, who) -> None:
    await _after_414(db_tx)
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_417)
    await db_tx.execute(forward)
    await _request_row(db_tx, who)
    assert (await _state(db_tx))[CODE]["updated_by"] != "migration_417"

    await db_tx.execute(rollback)
    after = await _state(db_tx)
    assert after[CODE]["active"] is False
    assert [
        (d["document_type"], d["source"], d["created_by"]) for d in after[CODE]["documents"]
    ] == [("zz_reviewer_only", "request", who)]
    assert _others(after) == before


@pytest.mark.asyncio
async def test_a_code_absent_from_the_database_changes_nothing_and_does_not_fail(db_tx) -> None:
    await _after_414(db_tx, without=CODE)
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_417)

    await db_tx.execute(forward)
    assert await _state(db_tx) == before
    assert CODE not in before
    assert (
        await db_tx.fetchval(f"SELECT count(*) FROM {SCHEMA}.practice_types WHERE code = $1", CODE)
        == 0
    )

    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_the_forward_half_run_twice_changes_nothing_the_second_time(db_tx) -> None:
    await _after_414(db_tx)
    forward, _ = _halves(MIGRATION_417)
    await db_tx.execute(forward)
    state, ids = await _state(db_tx), await _ids(db_tx)
    await db_tx.execute(forward)
    assert await _state(db_tx) == state
    assert await _ids(db_tx) == ids
    assert len(state[CODE]["documents"]) == 2


@pytest.mark.asyncio
async def test_a_new_practice_of_the_service_is_seeded_with_exactly_the_two_slots(
    db_tx, monkeypatch
) -> None:
    await _after_414(db_tx)
    await db_tx.execute(_halves(MIGRATION_417)[0])
    await db_tx.execute(SLOTS_DDL)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")
    seeded = await seed_required_documents_from_card(db_tx, 1, await _type_id(db_tx), "staff")
    assert seeded == 2
    slots = await db_tx.fetch(
        f"SELECT document_type, document_label, description, is_required, created_by "
        f"FROM {SCHEMA}.practice_required_documents WHERE practice_id = 1 ORDER BY id"
    )
    assert [tuple(r.values()) for r in slots] == [
        (d["document_type"], d["label"], d["client_text"], True, "staff") for d in CARD["documents"]
    ]
    assert [r["document_type"] for r in slots] == [
        "financial_statement",
        "withholding_slip_received",
    ]
    assert [r["document_label"] for r in slots] == [
        "Income statement and balance sheet for the tax year",
        "Income tax withholding or collection slips received",
    ]


@pytest.mark.asyncio
async def test_the_card_has_no_one_click_offer_once_the_practice_is_seeded(
    db_tx, monkeypatch
) -> None:
    await _after_414(db_tx)
    await db_tx.execute(_halves(MIGRATION_417)[0])
    await db_tx.execute(SLOTS_DDL)
    await db_tx.execute(PRACTICES_DDL)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")
    type_id = await _type_id(db_tx)
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.practices (id, status, practice_type_id) "
        f"VALUES (1, 'in_progress', $1)",
        type_id,
    )

    # Before the seeding both rows are on offer: the query reads this card.
    unseeded = await card_documents_for_practice(db_tx, 1)
    assert unseeded["available"] is True
    assert [d["document_type"] for d in unseeded["documents"]] == [
        "financial_statement",
        "withholding_slip_received",
    ]

    assert await seed_required_documents_from_card(db_tx, 1, type_id, "staff") == 2
    seeded = await card_documents_for_practice(db_tx, 1)
    assert seeded == {"available": True, "documents": []}
