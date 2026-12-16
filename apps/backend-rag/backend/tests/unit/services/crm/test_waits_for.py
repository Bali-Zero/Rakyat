"""Ranking and visibility for computed waits, without database fixtures."""

import hashlib
from unittest.mock import AsyncMock

import pytest

from backend.services.crm.waits_for import waits_for_practice, waits_for_practices


def candidate(practice, rank, visible=True, status="inquiry", to_follow=False):
    return {
        "slot_id": 1,
        "document_type": "zz_paper",
        "document_label": "Zz Paper",
        "from_practice_id": practice,
        "from_service": "Zz Service",
        "from_status": status,
        "from_person": "Zz Person",
        "from_is_client": False,
        "rank": rank,
        "visible": visible,
        "to_follow": to_follow,
    }


@pytest.mark.asyncio
async def test_a_hidden_practice_is_no_candidate_and_ties_do_not_guess():
    conn = AsyncMock()
    conn.fetchrow.return_value = {"status": "inquiry", "case_id": 1}
    conn.fetch.return_value = [candidate(2, 1, False), candidate(3, 2)]
    slots = (await waits_for_practice(conn, 1, ["zz.staff@example.test"]))["slots"]
    assert [slot["from_practice_id"] for slot in slots] == [3]
    assert conn.fetch.await_args.args[1:] == (1, ["zz.staff@example.test"])
    conn.fetch.return_value = [candidate(2, 1), candidate(3, 1, False)]
    slots = (await waits_for_practice(conn, 1, ["zz.staff@example.test"]))["slots"]
    assert [slot["from_practice_id"] for slot in slots] == [2]
    conn.fetch.return_value = [candidate(2, 1), candidate(3, 1), candidate(4, 2)]
    assert (await waits_for_practice(conn, 1, None))["slots"] == []
    conn.fetch.return_value = [candidate(2, 0, status="completed"), candidate(3, 1)]
    slots = (await waits_for_practice(conn, 1, None))["slots"]
    assert slots[0]["from_practice_id"] == 3
    assert "visible" not in slots[0] and "rank" not in slots[0] and "to_follow" not in slots[0]
    conn.fetch.return_value = [
        candidate(2, 0, status=" Completed ", to_follow=True),
        candidate(3, 1),
    ]
    assert [s["from_practice_id"] for s in (await waits_for_practice(conn, 1, None))["slots"]] == [
        2
    ]
    conn.fetch.return_value = [
        candidate(2, 1, status="completed", to_follow=True),
        candidate(3, 1),
    ]
    assert (await waits_for_practice(conn, 1, None))["slots"] == []


@pytest.mark.asyncio
async def test_missing_closed_and_without_case_use_one_statement():
    conn = AsyncMock()
    for row, expected in [
        (None, None),
        ({"status": "completed", "case_id": 1}, {"available": False, "slots": []}),
        ({"status": "inquiry", "case_id": None}, {"available": False, "slots": []}),
    ]:
        conn.reset_mock()
        conn.fetchrow.return_value = row
        assert await waits_for_practice(conn, 1, None) == expected
        conn.fetchrow.assert_awaited_once()
        conn.fetch.assert_not_awaited()


# The rows statement of `waits_for_practice` as `main` sent it before the desk (V6a): its sha256.
STATEMENT_BEFORE_THE_DESK = {
    None: "9bddc14ad6a9cacfe8a4ec2f96d1cb3bae2b07306bc58562173abcc20d1a993c",  # pragma: allowlist secret - a sha256 of SQL text
    "owned": "818b90adcf216af74706239d146e08558cc00a904dc286392643e37f49bae101",  # pragma: allowlist secret - a sha256 of SQL text
}


@pytest.mark.asyncio
@pytest.mark.parametrize("owners", [None, ["zz@example.test"]])
async def test_the_statement_of_one_practice_is_that_of_main_byte_for_byte(owners):
    conn = AsyncMock()
    conn.fetchrow.return_value = {"status": "inquiry", "case_id": 1}
    conn.fetch.return_value = []
    await waits_for_practice(conn, 5, owners)
    sql, *args = conn.fetch.await_args.args
    assert (
        hashlib.sha256(sql.encode()).hexdigest()
        == STATEMENT_BEFORE_THE_DESK["owned" if owners else None]
    )
    assert args == ([5] if owners is None else [5, owners])


@pytest.mark.asyncio
async def test_the_batch_runs_one_statement_and_keys_each_winner_to_its_practice():
    def row(practice, slot, from_practice, rank=1, visible=True):
        got = candidate(from_practice, rank, visible)
        return {**got, "for_practice": practice, "slot_id": slot}

    conn = AsyncMock()
    conn.fetch.return_value = [
        row(1, 10, 2),
        row(1, 11, 3, visible=False),
        row(4, 10 + 1000, 5),
        row(4, 20, 6),
        row(4, 20, 7),  # a tie leaves the slot waiting for nobody
    ]
    owners = ["zz.staff@example.test"]
    found = await waits_for_practices(conn, owners, ["inquiry", "on_process"])
    conn.fetch.assert_awaited_once()
    sql, *args = conn.fetch.await_args.args
    assert args == [["inquiry", "on_process"], owners, owners]
    assert "p.status = ANY($1::text[]) AND LOWER(BTRIM(p.assigned_to)) = ANY($3::text[])" in sql
    assert "p.id AS for_practice, r.id AS slot_id" in sql and "ORDER BY p.id, r.id" in sql
    assert {k: [s["from_practice_id"] for s in v] for k, v in found.items()} == {1: [2], 4: [5]}
    assert all("for_practice" not in s for slots in found.values() for s in slots)
