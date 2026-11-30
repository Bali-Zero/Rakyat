"""Service cards, batch 3, on a real Postgres: migration 411 executed (not parsed) on top of 396,
405, 406 and 408 in a scratch schema, compared with the reviewed list of the batch and, for every
other card, with what it held before.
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
STORED = ("document_type", "label", "client_text", "provider", "condition_text", "reuse", "source")
SCHEMA = "zz_cards_batch3"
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
MIGRATION_411 = "411_service_cards_batch_3.sql"


def _halves(name: str) -> tuple[str, str]:
    forward, rollback = (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)
    return forward, rollback


def _cards(name: str) -> list[dict]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]


SEED = _cards("visa_cards_seed.json")
BATCH = _cards("visa_cards_batch3.json")
BATCH_CODES = [c["code"] for c in BATCH]
CODES_NOT_IN_THE_SEED = [code for code in BATCH_CODES if code not in {c["code"] for c in SEED}]


async def _after_408(conn, *, without: str | None = None) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(
        "CREATE TABLE practice_types (id serial PRIMARY KEY, code varchar UNIQUE, is_active boolean)"
    )
    # The codes of this batch are not in the seed: they get a practice type of their own.
    codes = [c["code"] for c in SEED] + BATCH_CODES
    await conn.executemany(
        f"INSERT INTO {SCHEMA}.practice_types (code, is_active) VALUES ($1, true)",
        [(code,) for code in codes if code != without],
    )
    await conn.execute(_halves("396_service_cards.sql")[0])
    await conn.execute(_halves("405_service_cards_held_batch_1.sql")[0])
    await conn.execute(_halves("406_service_cards_batch_1_followup.sql")[0])
    await conn.execute(_halves("408_service_cards_held_batch_2.sql")[0])


async def _state(conn) -> dict[str, dict]:
    """Every card of the scratch schema: its flags and its documents in sort order."""
    cards = {
        r["code"]: {
            "active": r["active"],
            "updated_by": r["updated_by"],
            "link": (r["block"], r["visa_type_code"], r["stage"]),
        }
        for r in await conn.fetch(
            f"SELECT pt.code, sc.active, sc.updated_by, sc.block, sc.visa_type_code, sc.stage "
            f"FROM {SCHEMA}.service_cards sc "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = sc.practice_type_id"
        )
    }
    for card in cards.values():
        card["documents"] = []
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


def _others(state: dict[str, dict], codes=BATCH_CODES) -> dict[str, dict]:
    return {code: card for code, card in state.items() if code not in codes}


def _want(card: dict) -> list[dict]:
    return [
        {
            **{k: d[k] for k in STORED},
            "sort_order": position,
            "active": True,
            "created_by": "migration_411",
        }
        for position, d in enumerate(card["documents"], 1)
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


async def _request_row(conn, code: str, created_by: str | None) -> None:
    await conn.execute(
        f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, label, "
        f"client_text, provider, condition_text, reuse, source, source_request_id, sort_order, "
        f"active, created_by) "
        f"SELECT id, 'zz_reviewer_only', 'Reviewer label', 'Reviewer text.', 'client', NULL, "
        f"'fresh', 'request', 7, 100, true, $2 FROM {SCHEMA}.practice_types WHERE code = $1",
        code,
        created_by,
    )
    # What the document-request loop does to the card when a row is added (`_TOUCH_CARD` of
    # document_requests.py): it stamps the reviewer. The loop always has a reviewer name.
    await conn.execute(
        f"UPDATE {SCHEMA}.service_cards SET updated_by = $2, updated_at = now() "
        f"WHERE practice_type_id = (SELECT id FROM {SCHEMA}.practice_types WHERE code = $1)",
        code,
        created_by or "reviewer_loop",
    )


@pytest.mark.asyncio
async def test_executed_batch_equals_the_reviewed_list_and_leaves_the_other_cards_alone(
    db_tx,
) -> None:
    await _after_408(db_tx)
    before = await _state(db_tx)
    await db_tx.execute(_halves(MIGRATION_411)[0])
    after = await _state(db_tx)

    assert len(BATCH) == len(CODES_NOT_IN_THE_SEED) == 3
    assert not set(BATCH_CODES) & set(before)
    assert len(after) == len(before) + len(BATCH)
    for card in BATCH:
        got = after[card["code"]]
        assert got["active"] is True, card["code"]
        assert got["updated_by"] == "migration_411", card["code"]
        assert got["link"] == ("visa", None, "new"), card["code"]
        assert got["link"] == (card["block"], card["visa_type_code"], card["stage"])
        assert got["documents"] == _want(card), card["code"]
    assert _others(after) == before


@pytest.mark.asyncio
async def test_rollback_after_forward_removes_the_batch_and_restores_the_rest(db_tx) -> None:
    await _after_408(db_tx)
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_411)
    await db_tx.execute(forward)
    assert await _state(db_tx) != before
    await db_tx.execute(rollback)
    after = await _state(db_tx)
    assert not set(BATCH_CODES) & set(after)
    assert after == before


@pytest.mark.asyncio
async def test_a_card_that_existed_before_is_left_as_it_was_in_both_directions(db_tx) -> None:
    await _after_408(db_tx)
    old = BATCH_CODES[0]
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_cards (practice_type_id, block, active, updated_by) "
        f"SELECT id, 'visa', false, 'someone' FROM {SCHEMA}.practice_types WHERE code = $1",
        old,
    )
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, label, "
        f"client_text, provider, reuse, source, sort_order, active, created_by) "
        f"SELECT id, 'house_paper', 'House paper', 'A house paper.', 'client', 'fresh', 'house', "
        f"1, true, 'someone' FROM {SCHEMA}.practice_types WHERE code = $1",
        old,
    )
    before = await _state(db_tx)
    assert before[old]["active"] is False and len(before[old]["documents"]) == 1
    forward, rollback = _halves(MIGRATION_411)

    await db_tx.execute(forward)
    after = await _state(db_tx)
    assert after[old] == before[old]
    for card in BATCH[1:]:
        assert after[card["code"]]["documents"] == _want(card), card["code"]
    assert len(after) == len(before) + len(BATCH) - 1
    assert _others(after, BATCH_CODES[1:]) == before

    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("active", [False, True])
async def test_a_card_that_existed_before_with_no_row_is_kept_by_the_rollback(
    db_tx, active: bool
) -> None:
    await _after_408(db_tx)
    old = BATCH_CODES[1]
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_cards (practice_type_id, block, active, updated_by, "
        f"updated_at) SELECT id, 'visa', $2, 'someone', '2020-01-01T00:00:00+00' "
        f"FROM {SCHEMA}.practice_types WHERE code = $1",
        old,
        active,
    )
    card = f"SELECT sc.* FROM {SCHEMA}.service_cards sc JOIN {SCHEMA}.practice_types pt ON pt.id = sc.practice_type_id WHERE pt.code = $1"
    rows = f"SELECT count(*) FROM {SCHEMA}.service_card_documents d JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id WHERE pt.code = $1"
    before = dict(await db_tx.fetchrow(card, old))
    state_before = await _state(db_tx)
    assert state_before[old]["documents"] == []
    forward, rollback = _halves(MIGRATION_411)

    await db_tx.execute(forward)
    after = await db_tx.fetchrow(card, old)
    assert after is not None, "the forward half deleted a card that existed before this migration"
    assert dict(after) == before
    assert await db_tx.fetchval(rows, old) == 0

    await db_tx.execute(rollback)
    after = await db_tx.fetchrow(card, old)
    assert after is not None, "the rollback deleted a card that existed before this migration"
    assert dict(after) == before
    assert await db_tx.fetchval(rows, old) == 0
    assert await _state(db_tx) == state_before


@pytest.mark.asyncio
async def test_a_reviewer_row_keeps_its_card_through_the_rollback(db_tx) -> None:
    await _after_408(db_tx)
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_411)
    await db_tx.execute(forward)
    named, anonymous = BATCH_CODES[0], BATCH_CODES[2]
    await _request_row(db_tx, named, "reviewer")
    await _request_row(db_tx, anonymous, None)
    stamped = await _state(db_tx)
    for code in (named, anonymous):
        assert stamped[code]["updated_by"] != "migration_411", code

    await db_tx.execute(rollback)
    after = await _state(db_tx)
    for code, who in ((named, "reviewer"), (anonymous, None)):
        assert after[code]["active"] is False, code
        assert [
            (d["document_type"], d["source"], d["created_by"]) for d in after[code]["documents"]
        ] == [("zz_reviewer_only", "request", who)], code
    assert {code for code in after if code in BATCH_CODES} == {named, anonymous}
    assert _others(after, [named, anonymous]) == _others(before, [named, anonymous])


@pytest.mark.asyncio
async def test_rows_a_reviewer_switched_off_still_go_with_the_rollback(db_tx) -> None:
    await _after_408(db_tx)
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_411)
    await db_tx.execute(forward)
    first, second, third = BATCH_CODES
    await db_tx.execute(
        f"UPDATE {SCHEMA}.service_card_documents d SET active = false "
        f"FROM {SCHEMA}.practice_types pt WHERE pt.id = d.practice_type_id "
        f"AND pt.code = ANY($1::text[]) AND d.created_by = 'migration_411'",
        [first, second],
    )
    await _request_row(db_tx, second, "reviewer")
    switched = await _state(db_tx)
    assert not any(d["active"] for d in switched[first]["documents"])

    await db_tx.execute(rollback)
    after = await _state(db_tx)
    assert first not in after and third not in after
    assert after[second]["active"] is False
    assert [(d["document_type"], d["created_by"]) for d in after[second]["documents"]] == [
        ("zz_reviewer_only", "reviewer")
    ]
    assert _others(after, [second]) == _others(before, [second])


@pytest.mark.asyncio
async def test_a_code_absent_from_the_database_changes_nothing_and_does_not_fail(db_tx) -> None:
    absent = BATCH_CODES[2]
    await _after_408(db_tx, without=absent)
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_411)

    await db_tx.execute(forward)
    after = await _state(db_tx)
    assert absent not in after
    assert {code for code in after if code in BATCH_CODES} == set(BATCH_CODES) - {absent}
    assert len(after) == len(before) + len(BATCH) - 1
    assert _others(after) == before
    assert (
        await db_tx.fetchval(
            f"SELECT count(*) FROM {SCHEMA}.practice_types WHERE code = $1", absent
        )
        == 0
    )

    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_the_forward_half_run_twice_changes_nothing_the_second_time(db_tx) -> None:
    await _after_408(db_tx)
    forward, _ = _halves(MIGRATION_411)
    await db_tx.execute(forward)
    state, ids = await _state(db_tx), await _ids(db_tx)
    await db_tx.execute(forward)
    assert await _state(db_tx) == state
    assert await _ids(db_tx) == ids
    assert sum(len(c["documents"]) for code, c in state.items() if code in BATCH_CODES) == 44


@pytest.mark.asyncio
async def test_a_new_practice_of_every_card_is_seeded_with_its_always_asked_rows(
    db_tx, monkeypatch
) -> None:
    await _after_408(db_tx)
    await db_tx.execute(_halves(MIGRATION_411)[0])
    await db_tx.execute(SLOTS_DDL)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")
    types = {
        r["code"]: r["id"]
        for r in await db_tx.fetch(f"SELECT id, code FROM {SCHEMA}.practice_types")
    }
    counts = []
    for practice_id, card in enumerate(BATCH, 1):
        asked = [d for d in card["documents"] if d["condition_text"] is None]
        seeded = await seed_required_documents_from_card(
            db_tx, practice_id, types[card["code"]], "staff"
        )
        assert seeded == len(asked), card["code"]
        counts.append(seeded)
        slots = await db_tx.fetch(
            f"SELECT document_type, document_label, description, is_required "
            f"FROM {SCHEMA}.practice_required_documents WHERE practice_id = $1 ORDER BY id",
            practice_id,
        )
        assert [tuple(r.values()) for r in slots] == [
            (d["document_type"], d["label"], d["client_text"], True) for d in asked
        ], card["code"]
    assert counts == [7, 7, 5]


@pytest.mark.asyncio
async def test_the_slots_of_a_practice_seeded_from_a_card_outlive_the_rollback(
    db_tx, monkeypatch
) -> None:
    await _after_408(db_tx)
    forward, rollback = _halves(MIGRATION_411)
    await db_tx.execute(forward)
    await db_tx.execute(SLOTS_DDL)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")
    types = {
        r["code"]: r["id"]
        for r in await db_tx.fetch(f"SELECT id, code FROM {SCHEMA}.practice_types")
    }
    for practice_id, card in enumerate(BATCH, 1):
        await seed_required_documents_from_card(db_tx, practice_id, types[card["code"]], "staff")
    read = f"SELECT * FROM {SCHEMA}.practice_required_documents ORDER BY id"
    slots = [dict(r) for r in await db_tx.fetch(read)]
    assert len(slots) == 7 + 7 + 5

    await db_tx.execute(rollback)
    assert not set(BATCH_CODES) & set(await _state(db_tx))
    assert [dict(r) for r in await db_tx.fetch(read)] == slots
