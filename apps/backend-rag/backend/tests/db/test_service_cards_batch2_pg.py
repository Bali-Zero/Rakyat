"""Service cards, batch 2 of the held cards, on a real Postgres: migration 407 executed (not
parsed) on top of 396, 405 and 406 in a scratch schema, compared with the reviewed list of the batch
and, for every other card, with what it held before.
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
SCHEMA = "zz_cards_batch2"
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


def _halves(name: str) -> tuple[str, str]:
    forward, rollback = (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)
    return forward, rollback


def _cards(name: str) -> list[dict]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]


SEED = _cards("visa_cards_seed.json")
BATCH = _cards("visa_cards_batch2.json")
BATCH_CODES = {c["code"] for c in BATCH}


async def _after_406(conn, *, without: str | None = None) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(
        "CREATE TABLE practice_types (id serial PRIMARY KEY, code varchar UNIQUE, is_active boolean)"
    )
    await conn.executemany(
        f"INSERT INTO {SCHEMA}.practice_types (code, is_active) VALUES ($1, true)",
        [(c["code"],) for c in SEED if c["code"] != without],
    )
    await conn.execute(_halves("396_service_cards.sql")[0])
    await conn.execute(_halves("405_service_cards_held_batch_1.sql")[0])
    await conn.execute(_halves("406_service_cards_batch_1_followup.sql")[0])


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


def _want(card: dict, created_by: str) -> list[dict]:
    return [
        {
            **{k: d[k] for k in STORED},
            "sort_order": position,
            "active": True,
            "created_by": created_by,
        }
        for position, d in enumerate(card["documents"], 1)
    ]


async def _request_row(conn, code: str, document_type: str, sort_order: int) -> None:
    await conn.execute(
        f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, label, "
        f"client_text, provider, condition_text, reuse, source, source_request_id, sort_order, "
        f"active, created_by) "
        f"SELECT id, $2, 'Reviewer label', 'Reviewer text.', 'client', NULL, 'fresh', 'request', "
        f"7, $3, true, 'reviewer' FROM {SCHEMA}.practice_types WHERE code = $1",
        code,
        document_type,
        sort_order,
    )


@pytest.mark.asyncio
async def test_executed_batch_equals_the_reviewed_list_and_leaves_the_other_cards_alone(
    db_tx,
) -> None:
    await _after_406(db_tx)
    before = await _state(db_tx)
    await db_tx.execute(_halves("407_service_cards_held_batch_2.sql")[0])
    after = await _state(db_tx)

    assert len(after) == len(SEED) == 61
    assert len(BATCH) == 25
    for card in BATCH:
        got = after[card["code"]]
        assert got["active"] is True, card["code"]
        assert got["link"] == (card["block"], card["visa_type_code"], card["stage"]), card["code"]
        assert got["link"] == before[card["code"]]["link"], card["code"]
        assert got["documents"] == _want(card, "migration_407"), card["code"]
    for card in SEED:
        if card["code"] in BATCH_CODES:
            continue
        assert after[card["code"]] == before[card["code"]], card["code"]
    assert sum(1 for c in after.values() if c["active"]) == 17 + 18 + 25
    stamped = await db_tx.fetch(
        f"SELECT pt.code FROM {SCHEMA}.service_cards sc "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = sc.practice_type_id "
        f"WHERE sc.updated_by = 'migration_407'"
    )
    assert {r["code"] for r in stamped} == BATCH_CODES


@pytest.mark.asyncio
async def test_rollback_restores_the_state_before(db_tx) -> None:
    await _after_406(db_tx)
    before = await _state(db_tx)
    forward, rollback = _halves("407_service_cards_held_batch_2.sql")
    await db_tx.execute(forward)
    assert await _state(db_tx) != before
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before


@pytest.mark.asyncio
async def test_a_reviewer_row_survives_both_directions_and_wins_its_key(db_tx) -> None:
    await _after_406(db_tx)
    # The longest and the shortest list of the batch, and one card outside it.
    long_card = max(BATCH, key=lambda c: len(c["documents"]))
    short_card = min(BATCH, key=lambda c: len(c["documents"]))
    outside = next(c for c in SEED if c["code"] not in BATCH_CODES and c["documents"])
    assert len(long_card["documents"]) > len(short_card["documents"]) > 1
    taken = {c["code"]: c["documents"][1]["document_type"] for c in (long_card, short_card)}
    for card in (long_card, short_card):
        # A reviewer row under a key the new list also has, and one under a key of its own, at the
        # positions the document-request loop gives on a card with few rows: inside the new list.
        await db_tx.execute(
            f"DELETE FROM {SCHEMA}.service_card_documents d USING {SCHEMA}.practice_types pt "
            f"WHERE pt.id = d.practice_type_id AND pt.code = $1 AND d.document_type = $2",
            card["code"],
            taken[card["code"]],
        )
        await _request_row(db_tx, card["code"], taken[card["code"]], 1)
        await _request_row(db_tx, card["code"], "zz_reviewer_only", 2)
    await _request_row(db_tx, outside["code"], "zz_reviewer_elsewhere", 1)
    forward, rollback = _halves("407_service_cards_held_batch_2.sql")

    await db_tx.execute(forward)
    state = await _state(db_tx)
    for card in (long_card, short_card):
        documents = state[card["code"]]["documents"]
        reviewer = [d for d in documents if d["created_by"] == "reviewer"]
        assert [(d["document_type"], d["source"], d["label"]) for d in reviewer] == [
            (taken[card["code"]], "request", "Reviewer label"),
            ("zz_reviewer_only", "request", "Reviewer label"),
        ], card["code"]
        listed = [d for d in documents if d["created_by"] == "migration_407"]
        assert [d["document_type"] for d in listed] == [
            d["document_type"]
            for d in card["documents"]
            if d["document_type"] != taken[card["code"]]
        ], card["code"]
        # The reviewer's rows sit right after this card's own list, in their own order.
        last = len(card["documents"])
        assert [d["sort_order"] for d in reviewer] == [last + 1, last + 2], card["code"]
        assert documents == listed + reviewer, card["code"]
    elsewhere = [d for d in state[outside["code"]]["documents"] if d["created_by"] == "reviewer"]
    assert [(d["document_type"], d["sort_order"]) for d in elsewhere] == [
        ("zz_reviewer_elsewhere", 1)
    ]

    await db_tx.execute(rollback)
    state = await _state(db_tx)
    for card in (long_card, short_card):
        documents = state[card["code"]]["documents"]
        assert sorted(
            d["document_type"] for d in documents if d["created_by"] == "reviewer"
        ) == sorted([taken[card["code"]], "zz_reviewer_only"]), card["code"]
        assert not [d for d in documents if d["created_by"] == "migration_407"], card["code"]
        positions = [d["sort_order"] for d in documents]
        assert len(positions) == len(set(positions)), card["code"]
    # The card outside the batch keeps its reviewer row where it was, in this direction too.
    elsewhere = [d for d in state[outside["code"]]["documents"] if d["created_by"] == "reviewer"]
    assert [(d["document_type"], d["sort_order"]) for d in elsewhere] == [
        ("zz_reviewer_elsewhere", 1)
    ]


@pytest.mark.asyncio
async def test_after_rollback_a_reviewer_row_stands_beside_the_restored_rows(db_tx) -> None:
    await _after_406(db_tx)
    # The card of the batch that held the most rows before this migration: the rollback puts
    # them back beside the reviewer's rows.
    seeded = {c["code"]: c for c in SEED}
    card = max(BATCH, key=lambda c: len(seeded[c["code"]]["documents"]))
    before = [d["document_type"] for d in seeded[card["code"]]["documents"]]
    listed = [d["document_type"] for d in card["documents"]]
    taken = next(k for k in before if k in listed)
    assert len(before) > 2
    await db_tx.execute(
        f"DELETE FROM {SCHEMA}.service_card_documents d USING {SCHEMA}.practice_types pt "
        f"WHERE pt.id = d.practice_type_id AND pt.code = $1 AND d.document_type = $2",
        card["code"],
        taken,
    )
    # Where the document-request loop puts them: after the last row the card holds.
    await _request_row(db_tx, card["code"], taken, len(before) + 1)
    await _request_row(db_tx, card["code"], "zz_reviewer_only", len(before) + 2)
    forward, rollback = _halves("407_service_cards_held_batch_2.sql")

    await db_tx.execute(forward)
    documents = (await _state(db_tx))[card["code"]]["documents"]
    reviewer = [d for d in documents if d["created_by"] == "reviewer"]
    assert [(d["document_type"], d["sort_order"]) for d in reviewer] == [
        (taken, len(listed) + len(before) + 1),
        ("zz_reviewer_only", len(listed) + len(before) + 2),
    ]

    await db_tx.execute(rollback)
    documents = (await _state(db_tx))[card["code"]]["documents"]
    restored = [d for d in documents if d["created_by"] == "migration_396"]
    assert [(d["document_type"], d["sort_order"]) for d in restored] == [
        (key, position) for position, key in enumerate(before, 1) if key != taken
    ]
    assert [d["document_type"] for d in documents if d["created_by"] == "reviewer"] == [
        taken,
        "zz_reviewer_only",
    ]
    assert len(documents) == len(restored) + 2
    positions = [d["sort_order"] for d in documents]
    assert len(positions) == len(set(positions))


@pytest.mark.asyncio
async def test_a_code_absent_from_the_database_changes_nothing_and_does_not_fail(db_tx) -> None:
    absent = BATCH[0]["code"]
    # A second code keeps its practice type and loses its card: no row may be written for it,
    # by the forward half or by the rollback (it is the card 396 seeded with the most rows).
    seeded = {c["code"]: len(c["documents"]) for c in SEED}
    cardless = max((c["code"] for c in BATCH[1:]), key=seeded.__getitem__)
    assert seeded[cardless] > 2
    await _after_406(db_tx, without=absent)
    for table in ("service_card_documents", "service_cards"):
        await db_tx.execute(
            f"DELETE FROM {SCHEMA}.{table} t USING {SCHEMA}.practice_types pt "
            f"WHERE pt.id = t.practice_type_id AND pt.code = $1",
            cardless,
        )
    rows_of_the_cardless = (
        f"SELECT count(*) FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id WHERE pt.code = $1"
    )
    forward, rollback = _halves("407_service_cards_held_batch_2.sql")
    await db_tx.execute(forward)
    after = await _state(db_tx)
    assert absent not in after and cardless not in after
    assert await db_tx.fetchval(rows_of_the_cardless, cardless) == 0
    assert sum(1 for c in after.values() if c["active"]) == 17 + 18 + 23
    await db_tx.execute(rollback)
    after = await _state(db_tx)
    assert cardless not in after
    assert await db_tx.fetchval(rows_of_the_cardless, cardless) == 0
    assert sum(1 for c in after.values() if c["active"]) == 17 + 18


@pytest.mark.asyncio
async def test_a_new_practice_of_every_card_is_seeded_with_its_always_asked_rows(
    db_tx, monkeypatch
) -> None:
    await _after_406(db_tx)
    await db_tx.execute(_halves("407_service_cards_held_batch_2.sql")[0])
    await db_tx.execute(SLOTS_DDL)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")
    types = {
        r["code"]: r["id"]
        for r in await db_tx.fetch(f"SELECT id, code FROM {SCHEMA}.practice_types")
    }
    for practice_id, card in enumerate(BATCH, 1):
        asked = [d for d in card["documents"] if d["condition_text"] is None]
        seeded = await seed_required_documents_from_card(
            db_tx, practice_id, types[card["code"]], "staff"
        )
        assert seeded == len(asked) > 0, card["code"]
        slots = await db_tx.fetch(
            f"SELECT document_type, document_label, description, is_required "
            f"FROM {SCHEMA}.practice_required_documents WHERE practice_id = $1 ORDER BY id",
            practice_id,
        )
        assert [tuple(r.values()) for r in slots] == [
            (d["document_type"], d["label"], d["client_text"], True) for d in asked
        ], card["code"]
