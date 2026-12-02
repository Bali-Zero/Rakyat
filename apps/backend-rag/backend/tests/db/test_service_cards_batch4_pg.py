"""Service cards, batch 4 (the company block), on a real Postgres: migration 414 executed (not
parsed) on top of 396, 405, 406, 408, 409 and 411 in a scratch schema, compared with the reviewed
list of the batch and, for every other card, with what it held before.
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
SCHEMA = "zz_cards_batch4"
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
MIGRATION_414 = "414_service_cards_company.sql"
EARLIER_MIGRATIONS = (
    "396_service_cards.sql",
    "405_service_cards_held_batch_1.sql",
    "406_service_cards_batch_1_followup.sql",
    "408_service_cards_held_batch_2.sql",
    "409_service_cards_wording.sql",
    "411_service_cards_batch_3.sql",
)


def _halves(name: str) -> tuple[str, str]:
    forward, rollback = (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)
    return forward, rollback


def _cards(name: str) -> list[dict]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]


SEED = _cards("visa_cards_seed.json")
BATCH3_CODES = [c["code"] for c in _cards("visa_cards_batch3.json")]
BATCH = _cards("company_cards_batch4.json")
BATCH_CODES = [c["code"] for c in BATCH]
ASKED = [1, 0, 0, 1, 3, 6, 6, 3]


async def _after_411(conn, *, without: str | None = None) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(
        "CREATE TABLE practice_types (id serial PRIMARY KEY, code varchar UNIQUE, is_active boolean)"
    )
    # The codes of batches 3 and 4 are not in the seed: they get a practice type of their own.
    codes = [c["code"] for c in SEED] + BATCH3_CODES + BATCH_CODES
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


def _others(state: dict[str, dict], codes=BATCH_CODES) -> dict[str, dict]:
    return {code: card for code, card in state.items() if code not in codes}


def _want(card: dict) -> list[dict]:
    return [
        {
            **{k: d[k] for k in STORED},
            "sort_order": position,
            "active": True,
            "created_by": "migration_414",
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
    # What the document-request loop does to the card when a row is added: it stamps the reviewer.
    await conn.execute(
        f"UPDATE {SCHEMA}.service_cards SET updated_by = $2, updated_at = now() "
        f"WHERE practice_type_id = (SELECT id FROM {SCHEMA}.practice_types WHERE code = $1)",
        code,
        created_by or "reviewer_loop",
    )


async def _types(conn) -> dict[str, int]:
    return {
        r["code"]: r["id"]
        for r in await conn.fetch(f"SELECT id, code FROM {SCHEMA}.practice_types")
    }


@pytest.mark.asyncio
async def test_executed_batch_equals_the_reviewed_list_and_leaves_the_other_cards_alone(
    db_tx,
) -> None:
    await _after_411(db_tx)
    before = await _state(db_tx)
    await db_tx.execute(_halves(MIGRATION_414)[0])
    after = await _state(db_tx)

    assert len(BATCH) == 8
    assert not set(BATCH_CODES) & set(before)
    assert len(after) == len(before) + len(BATCH)
    for card in BATCH:
        got = after[card["code"]]
        assert got["active"] is True, card["code"]
        assert got["updated_by"] == "migration_414", card["code"]
        assert got["link"] == ("company", None, "new"), card["code"]
        assert got["link"] == (card["block"], card["visa_type_code"], card["stage"])
        assert got["documents"] == _want(card), card["code"]
    assert sum(len(c["documents"]) for c in BATCH) == 45
    assert _others(after) == before


@pytest.mark.asyncio
async def test_rollback_after_forward_removes_the_batch_and_restores_the_rest(db_tx) -> None:
    await _after_411(db_tx)
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_414)
    await db_tx.execute(forward)
    assert await _state(db_tx) != before
    await db_tx.execute(rollback)
    after = await _state(db_tx)
    assert not set(BATCH_CODES) & set(after)
    assert after == before


@pytest.mark.asyncio
async def test_a_card_that_existed_before_is_left_as_it_was_in_both_directions(db_tx) -> None:
    await _after_411(db_tx)
    old = BATCH_CODES[4]
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_cards (practice_type_id, block, active, updated_by) "
        f"SELECT id, 'company', false, 'someone' FROM {SCHEMA}.practice_types WHERE code = $1",
        old,
    )
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, label, "
        f"client_text, provider, reuse, source, sort_order, active, created_by) "
        f"SELECT id, 'house', 'House paper', 'A house paper.', 'client', 'fresh', 'house', "
        f"1, true, 'someone' FROM {SCHEMA}.practice_types WHERE code = $1",
        old,
    )
    before = await _state(db_tx)
    assert before[old]["active"] is False and len(before[old]["documents"]) == 1
    forward, rollback = _halves(MIGRATION_414)

    await db_tx.execute(forward)
    after = await _state(db_tx)
    assert after[old] == before[old]
    others = [c for c in BATCH if c["code"] != old]
    assert len(others) == 7
    for card in others:
        assert after[card["code"]]["documents"] == _want(card), card["code"]
    assert len(after) == len(before) + 7
    assert _others(after, [c["code"] for c in others]) == before

    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_a_reviewer_row_keeps_its_card_through_the_rollback(db_tx) -> None:
    await _after_411(db_tx)
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_414)
    await db_tx.execute(forward)
    named, anonymous = BATCH_CODES[1], BATCH_CODES[7]
    await _request_row(db_tx, named, "reviewer")
    await _request_row(db_tx, anonymous, None)
    stamped = await _state(db_tx)
    for code in (named, anonymous):
        assert stamped[code]["updated_by"] != "migration_414", code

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
async def test_a_code_absent_from_the_database_changes_nothing_and_does_not_fail(db_tx) -> None:
    absent = BATCH_CODES[3]
    await _after_411(db_tx, without=absent)
    before = await _state(db_tx)
    forward, rollback = _halves(MIGRATION_414)

    await db_tx.execute(forward)
    after = await _state(db_tx)
    assert absent not in after
    assert {code for code in after if code in BATCH_CODES} == set(BATCH_CODES) - {absent}
    assert len(after) == len(before) + 7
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
    await _after_411(db_tx)
    forward, _ = _halves(MIGRATION_414)
    await db_tx.execute(forward)
    state, ids = await _state(db_tx), await _ids(db_tx)
    await db_tx.execute(forward)
    assert await _state(db_tx) == state
    assert await _ids(db_tx) == ids
    assert sum(len(c["documents"]) for code, c in state.items() if code in BATCH_CODES) == 45


@pytest.mark.asyncio
async def test_a_new_practice_of_every_card_is_seeded_with_its_always_asked_rows(
    db_tx, monkeypatch
) -> None:
    await _after_411(db_tx)
    await db_tx.execute(_halves(MIGRATION_414)[0])
    await db_tx.execute(SLOTS_DDL)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")
    types = await _types(db_tx)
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
    assert counts == ASKED
    for code in ("company_revision", "company_revision_akta"):
        practice_id = BATCH_CODES.index(code) + 1
        assert counts[practice_id - 1] == 0
        assert (
            await db_tx.fetchval(
                f"SELECT count(*) FROM {SCHEMA}.practice_required_documents WHERE practice_id = $1",
                practice_id,
            )
            == 0
        )


@pytest.mark.asyncio
async def test_the_offers_are_the_conditional_rows_the_seeding_did_not_put_on_the_practice(
    db_tx, monkeypatch
) -> None:
    await _after_411(db_tx)
    await db_tx.execute(_halves(MIGRATION_414)[0])
    await db_tx.execute(SLOTS_DDL)
    await db_tx.execute(PRACTICES_DDL)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")
    types = await _types(db_tx)
    cards = {c["code"]: c for c in BATCH}
    for practice_id, code in ((1, "company_alcohol_bc"), (2, "company_revision")):
        await db_tx.execute(
            f"INSERT INTO {SCHEMA}.practices (id, status, practice_type_id) "
            f"VALUES ($1, 'in_progress', $2)",
            practice_id,
            types[code],
        )
        await seed_required_documents_from_card(db_tx, practice_id, types[code], "staff")

    alcohol = await card_documents_for_practice(db_tx, 1)
    assert alcohol["available"] is True
    conditional = [d for d in cards["company_alcohol_bc"]["documents"] if d["condition_text"]]
    assert len(conditional) == 11
    assert alcohol["documents"] == [
        {k: d[k] for k in ("document_type", "label", "client_text", "condition_text", "provider")}
        for d in conditional
    ]
    seeded = {d["document_type"] for d in cards["company_alcohol_bc"]["documents"]} - {
        d["document_type"] for d in conditional
    }
    assert len(seeded) == 3
    assert not seeded & {d["document_type"] for d in alcohol["documents"]}

    revision = await card_documents_for_practice(db_tx, 2)
    assert revision["available"] is True
    assert [d["document_type"] for d in revision["documents"]] == [
        d["document_type"] for d in cards["company_revision"]["documents"]
    ]
    assert len(revision["documents"]) == 4
