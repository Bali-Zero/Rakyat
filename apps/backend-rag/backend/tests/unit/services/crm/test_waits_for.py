"""Ranking and visibility for computed waits, without database fixtures."""

from unittest.mock import AsyncMock

import pytest

from backend.services.crm.waits_for import waits_for_practice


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
