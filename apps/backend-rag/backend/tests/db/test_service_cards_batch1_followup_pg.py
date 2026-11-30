"""Service cards, follow-up to batch 1, on a real Postgres: migration 406 executed (not parsed) on
top of 396 and 405 in a scratch schema, compared with the reviewed list of the eleven cards and,
for every other card, with what it held before.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
FIXTURES = BACKEND / "tests" / "unit" / "services" / "crm" / "fixtures"
MARK = "-- === ROLLBACK ==="
STORED = ("document_type", "label", "client_text", "provider", "condition_text", "reuse", "source")
SCHEMA = "zz_cards_batch1_followup"
FOLLOW_UP_SQL = "406_service_cards_batch_1_followup.sql"


def _halves(name: str) -> tuple[str, str]:
    forward, rollback = (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)
    return forward, rollback


def _cards(name: str) -> list[dict]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]


SEED = _cards("visa_cards_seed.json")
BATCH_1 = {c["code"]: c for c in _cards("visa_cards_batch1.json")}
FOLLOW_UP = _cards("visa_cards_batch1_followup.json")
FOLLOW_UP_CODES = {c["code"] for c in FOLLOW_UP}


async def _after_405(conn, *, without: str | None = None) -> None:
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


async def _state(conn) -> dict[str, dict]:
    """Every card of the scratch schema: its flags, its stamp and its documents in sort order."""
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


async def _loop_row(conn, code: str, document_type: str) -> int:
    """A reviewer row placed as the document-request loop places it: after the card's last row."""
    position = await conn.fetchval(
        f"SELECT COALESCE(MAX(d.sort_order), 0) + 1 FROM {SCHEMA}.service_card_documents d "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id WHERE pt.code = $1",
        code,
    )
    await _request_row(conn, code, document_type, position)
    return position


def _positions_are_unique(documents: list[dict]) -> bool:
    positions = [d["sort_order"] for d in documents]
    return len(positions) == len(set(positions))


@pytest.mark.asyncio
async def test_executed_follow_up_equals_the_reviewed_list_and_leaves_the_other_cards_alone(
    db_tx,
) -> None:
    await _after_405(db_tx)
    before = await _state(db_tx)
    await db_tx.execute(_halves(FOLLOW_UP_SQL)[0])
    after = await _state(db_tx)

    assert len(after) == len(SEED) == 61
    assert len(FOLLOW_UP) == 12
    for card in FOLLOW_UP:
        got = after[card["code"]]
        assert got["active"] is True and before[card["code"]]["active"] is True, card["code"]
        assert got["updated_by"] == "migration_406", card["code"]
        assert got["link"] == before[card["code"]]["link"], card["code"]
        assert got["documents"] == _want(card, "migration_406"), card["code"]
        assert before[card["code"]]["documents"] == _want(BATCH_1[card["code"]], "migration_405"), (
            card["code"]
        )
    for code in after:
        if code not in FOLLOW_UP_CODES:
            assert after[code] == before[code], code
    assert sum(1 for c in after.values() if c["active"]) == 17 + 18
    assert sum(1 for c in before.values() if c["active"]) == 17 + 18


@pytest.mark.asyncio
async def test_rollback_restores_what_405_left(db_tx) -> None:
    await _after_405(db_tx)
    before = await _state(db_tx)
    forward, rollback = _halves(FOLLOW_UP_SQL)
    await db_tx.execute(forward)
    assert await _state(db_tx) != before
    await db_tx.execute(rollback)
    after = await _state(db_tx)
    assert after == before
    for card in FOLLOW_UP:
        assert after[card["code"]]["updated_by"] == "migration_405", card["code"]
        assert after[card["code"]]["active"] is True, card["code"]


@pytest.mark.asyncio
async def test_a_reviewer_row_survives_both_directions_and_wins_its_key(db_tx) -> None:
    await _after_405(db_tx)
    # The card whose list gets shorter by the most rows, the longest one, and a card outside.
    shrinks = max(
        FOLLOW_UP, key=lambda c: len(BATCH_1[c["code"]]["documents"]) - len(c["documents"])
    )
    longest = max(FOLLOW_UP, key=lambda c: len(c["documents"]))
    outside = next(code for code in BATCH_1 if code not in FOLLOW_UP_CODES)
    assert len(BATCH_1[shrinks["code"]]["documents"]) > len(shrinks["documents"]) + 1
    assert shrinks["code"] != longest["code"]
    taken = {c["code"]: c["documents"][1]["document_type"] for c in (shrinks, longest)}
    placed: dict[str, list[int]] = {}
    for card in (shrinks, longest):
        # A reviewer row under a key the new list also has, and one under a key of its own, placed
        # as the document-request loop places them on the card 405 left.
        await db_tx.execute(
            f"DELETE FROM {SCHEMA}.service_card_documents d USING {SCHEMA}.practice_types pt "
            f"WHERE pt.id = d.practice_type_id AND pt.code = $1 AND d.document_type = $2",
            card["code"],
            taken[card["code"]],
        )
        placed[card["code"]] = [
            await _loop_row(db_tx, card["code"], taken[card["code"]]),
            await _loop_row(db_tx, card["code"], "zz_reviewer_only"),
        ]
    elsewhere = await _loop_row(db_tx, outside, "zz_reviewer_elsewhere")
    forward, rollback = _halves(FOLLOW_UP_SQL)

    await db_tx.execute(forward)
    state = await _state(db_tx)
    for card in (shrinks, longest):
        documents = state[card["code"]]["documents"]
        reviewer = [d for d in documents if d["created_by"] == "reviewer"]
        assert [(d["document_type"], d["source"], d["label"]) for d in reviewer] == [
            (taken[card["code"]], "request", "Reviewer label"),
            ("zz_reviewer_only", "request", "Reviewer label"),
        ], card["code"]
        listed = [d for d in documents if d["created_by"] == "migration_406"]
        assert [d["document_type"] for d in listed] == [
            d["document_type"]
            for d in card["documents"]
            if d["document_type"] != taken[card["code"]]
        ], card["code"]
        # The reviewer's rows move by this card's own new length, in their own order.
        last = len(card["documents"])
        assert [d["sort_order"] for d in reviewer] == [p + last for p in placed[card["code"]]]
        assert documents == listed + reviewer, card["code"]
    moved = [d for d in state[outside]["documents"] if d["created_by"] == "reviewer"]
    assert [(d["document_type"], d["sort_order"]) for d in moved] == [
        ("zz_reviewer_elsewhere", elsewhere)
    ]

    await db_tx.execute(rollback)
    state = await _state(db_tx)
    for card in (shrinks, longest):
        documents = state[card["code"]]["documents"]
        restored = [d for d in documents if d["created_by"] == "migration_405"]
        was = [d["document_type"] for d in BATCH_1[card["code"]]["documents"]]
        assert [(d["document_type"], d["sort_order"]) for d in restored] == [
            (key, position) for position, key in enumerate(was, 1) if key != taken[card["code"]]
        ], card["code"]
        assert [d["document_type"] for d in documents if d["created_by"] == "reviewer"] == [
            taken[card["code"]],
            "zz_reviewer_only",
        ], card["code"]
        assert not [d for d in documents if d["created_by"] == "migration_406"], card["code"]
        assert documents == restored + [d for d in documents if d["created_by"] == "reviewer"]
        assert _positions_are_unique(documents), card["code"]
    # The card outside the follow-up keeps its reviewer row where the loop put it, in this direction too.
    still = [d for d in state[outside]["documents"] if d["created_by"] == "reviewer"]
    assert [(d["document_type"], d["sort_order"]) for d in still] == [
        ("zz_reviewer_elsewhere", elsewhere)
    ]


@pytest.mark.asyncio
async def test_a_reviewer_row_added_after_the_follow_up_does_not_collide_on_rollback(db_tx) -> None:
    await _after_405(db_tx)
    forward, rollback = _halves(FOLLOW_UP_SQL)
    await db_tx.execute(forward)
    # Every card whose list got shorter: the loop's next position falls inside the list 405 gave.
    shorter = [c for c in FOLLOW_UP if len(c["documents"]) < len(BATCH_1[c["code"]]["documents"])]
    assert len(shorter) >= 4
    placed = {c["code"]: await _loop_row(db_tx, c["code"], "zz_reviewer_late") for c in shorter}
    for card in shorter:
        assert placed[card["code"]] == len(card["documents"]) + 1
        assert placed[card["code"]] <= len(BATCH_1[card["code"]]["documents"])

    await db_tx.execute(rollback)
    state = await _state(db_tx)
    for card in shorter:
        documents = state[card["code"]]["documents"]
        was = len(BATCH_1[card["code"]]["documents"])
        late = [d for d in documents if d["created_by"] == "reviewer"]
        assert [(d["document_type"], d["sort_order"]) for d in late] == [
            ("zz_reviewer_late", placed[card["code"]] + was)
        ], card["code"]
        assert [d["sort_order"] for d in documents if d["created_by"] == "migration_405"] == list(
            range(1, was + 1)
        ), card["code"]
        assert _positions_are_unique(documents), card["code"]


@pytest.mark.asyncio
async def test_a_code_absent_from_the_database_changes_nothing_and_does_not_fail(db_tx) -> None:
    absent = FOLLOW_UP[0]["code"]
    await _after_405(db_tx, without=absent)
    before = await _state(db_tx)
    forward, rollback = _halves(FOLLOW_UP_SQL)
    await db_tx.execute(forward)
    after = await _state(db_tx)
    assert absent not in after
    assert (
        sum(1 for c in after.values() if c["updated_by"] == "migration_406") == len(FOLLOW_UP) - 1
    )
    assert sum(1 for c in after.values() if c["active"]) == 17 + 17
    await db_tx.execute(rollback)
    assert await _state(db_tx) == before
