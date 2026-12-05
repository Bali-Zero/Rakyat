"""GET /api/crm/practices/{id}/summary through the real router, with doubles for the pool and the
session. The real ``require_visible_process`` runs; the summary function is a double so the cases
can prove that no summary statement is sent for a practice the caller may not see."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_database_pool
from backend.app.deps.process_access import process_session
from backend.app.routers import crm_practice_summary as module

STAFF = {"email": "consultant@example.test", "role": "consultant"}
SUMMARY = {
    "practice_id": 7,
    "status": "waiting_documents",
    "stage": {"key": "documents", "since": "2026-11-26T08:00:00+00:00", "days": 2},
    "turn": {"who": "client", "label": "Client's turn", "detail": "1 document missing"},
    "counts": {"total": 3, "ready": 1, "to_check": 0, "to_send": 1, "to_prepare": 0},
}


@pytest.fixture
def world(monkeypatch):
    conn = MagicMock()
    conn.fetchval = AsyncMock(return_value=1)  # the visibility probe finds the practice
    conn.fetchrow = AsyncMock()
    conn.fetch = AsyncMock(return_value=[])
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    summary = AsyncMock(return_value=dict(SUMMARY))
    monkeypatch.setattr(module, "practice_summary", summary)
    monkeypatch.setattr(
        module,
        "reuse_proposals_for_practice",
        AsyncMock(return_value={"available": False, "proposals": []}),
    )
    monkeypatch.setattr(
        module, "waits_for_practice", AsyncMock(return_value={"available": False, "slots": []})
    )
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[process_session] = lambda: dict(STAFF)
    app.dependency_overrides[get_database_pool] = lambda: pool
    return TestClient(app), conn, summary


def test_200_with_exactly_the_keys_of_the_contract(world):
    client, _conn, summary = world
    response = client.get("/api/crm/practices/7/summary")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"practice_id", "status", "stage", "turn", "counts"}
    assert set(body["stage"]) == {"key", "since", "days"}
    assert set(body["turn"]) == {"who", "label", "detail"}
    assert set(body["counts"]) == {"total", "ready", "to_check", "to_send", "to_prepare"}
    assert summary.await_args.args[1:] == (7, "staff")
    assert "@" not in response.text


def test_a_hidden_or_missing_practice_is_404_and_no_summary_statement_is_sent(world):
    client, conn, summary = world
    conn.fetchval.return_value = None
    response = client.get("/api/crm/practices/7/summary")
    assert response.status_code == 404
    assert response.json()["detail"] == "Practice not found"
    summary.assert_not_awaited()
    conn.fetchrow.assert_not_awaited()


def test_an_id_above_the_integer_range_is_404_without_any_statement(world):
    client, conn, summary = world
    response = client.get("/api/crm/practices/2147483648/summary")
    assert response.status_code == 404
    assert response.json()["detail"] == "Practice not found"
    summary.assert_not_awaited()
    conn.fetchval.assert_not_awaited()


@pytest.mark.parametrize("bad", ["0", "-3"])
def test_a_non_positive_id_is_422(world, bad):
    client, _conn, summary = world
    assert client.get(f"/api/crm/practices/{bad}/summary").status_code == 422
    summary.assert_not_awaited()


def test_a_practice_that_went_away_after_the_check_is_404(world):
    client, _conn, summary = world
    summary.return_value = None
    response = client.get("/api/crm/practices/7/summary")
    assert response.status_code == 404
    assert response.json()["detail"] == "Practice not found"


def test_a_database_error_goes_through_handle_database_error(world, monkeypatch):
    client, _conn, summary = world
    summary.side_effect = RuntimeError("boom")
    seen = []

    def handled(error):
        seen.append(error)
        from fastapi import HTTPException

        return HTTPException(500, "handled")

    monkeypatch.setattr(module, "handle_database_error", handled)
    response = client.get("/api/crm/practices/7/summary")
    assert response.status_code == 500
    assert response.json()["detail"] == "handled"
    assert isinstance(seen[0], RuntimeError)


def test_the_callers_owners_reach_the_check_and_the_proposals_and_the_slots_reach_the_summary(
    world, monkeypatch
):
    client, conn, summary = world
    owners = ["zz.consultant@example.test"]
    monkeypatch.setattr(module, "process_assignees", AsyncMock(return_value=owners))
    module.reuse_proposals_for_practice.return_value = {
        "available": True,
        "proposals": [{"slot_id": 31}, {"slot_id": 12}],
    }
    response = client.get("/api/crm/practices/7/summary")
    assert response.status_code == 200
    module.process_assignees.assert_awaited_once()
    assert owners in conn.fetchval.await_args.args
    assert module.reuse_proposals_for_practice.await_args.args[1:] == (7, owners)
    assert summary.await_args.args[1:] == (7, "staff")
    assert summary.await_args.kwargs == {"proposed_slot_ids": [31, 12]}


def test_no_proposals_pass_no_slots(world):
    client, _conn, summary = world
    module.reuse_proposals_for_practice.return_value = None
    assert client.get("/api/crm/practices/7/summary").status_code == 200
    assert summary.await_args.kwargs == {"proposed_slot_ids": []}


def test_a_hidden_practice_reads_no_proposals(world):
    client, conn, summary = world
    conn.fetchval.return_value = None
    assert client.get("/api/crm/practices/7/summary").status_code == 404
    module.reuse_proposals_for_practice.assert_not_awaited()
    summary.assert_not_awaited()


def test_waits_use_the_same_owners_and_reach_the_summary(world, monkeypatch):
    client, _conn, summary = world
    owners = ["zz.staff@example.test"]
    monkeypatch.setattr(module, "process_assignees", AsyncMock(return_value=owners))
    waits = AsyncMock(
        return_value={
            "slots": [
                {"slot_id": 12, "from_practice_id": 21, "from_service": "Zz Service"},
                {"slot_id": 31, "from_practice_id": 22, "from_service": None},
            ]
        }
    )
    monkeypatch.setattr(module, "waits_for_practice", waits)
    assert client.get("/api/crm/practices/7/summary").status_code == 200
    assert waits.await_args.args[1:] == (7, owners)
    assert summary.await_args.kwargs["waiting"] == {12: (21, "Zz Service"), 31: (22, None)}
