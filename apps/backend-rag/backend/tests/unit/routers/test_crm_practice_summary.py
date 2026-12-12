"""GET /api/crm/practices/{id}/summary through the real router, with doubles for the pool and the
session. The real ``require_visible_process`` runs; the summary function is a double so the cases
can prove that no summary statement is sent for a practice the caller may not see."""

import importlib
import sys
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_database_pool
from backend.app.deps.process_access import process_session
from backend.app.routers import crm_practice_summary as module
from backend.app.setup.route_walk import iter_leaf_routes
from backend.app.setup.router_manifest import ordered_entries
from backend.services.crm import practice_filings
from backend.services.crm.practice_summary import DESK_COLUMNS, DESK_STATUSES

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
    monkeypatch.setattr(module, "company_slots_to_confirm", AsyncMock(return_value=[]))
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
    assert summary.await_args.kwargs == {"proposed_slot_ids": [12, 31]}


def test_the_summary_gets_the_sorted_union_of_the_proposals_and_the_company_slots(world):
    client, _conn, summary = world
    module.reuse_proposals_for_practice.return_value = {
        "available": True,
        "proposals": [{"slot_id": 31}, {"slot_id": 12}],
    }
    module.company_slots_to_confirm.return_value = [{"slot_id": 31}, {"slot_id": 4}]
    assert client.get("/api/crm/practices/7/summary").status_code == 200
    assert summary.await_args.kwargs == {"proposed_slot_ids": [4, 12, 31]}
    assert module.company_slots_to_confirm.await_args.kwargs == {"practice_id": 7}


def test_no_proposals_pass_no_slots(world):
    client, _conn, summary = world
    module.reuse_proposals_for_practice.return_value = None
    module.company_slots_to_confirm.return_value = [{"slot_id": 4}]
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


DESK_DAY = date(2026, 12, 10)
DESK_ROW = {"practice_id": 7, "service": "Zz Service", "turn": {"who": "ours"}}


@pytest.fixture
def desk(world, monkeypatch):
    client, conn, _summary = world
    columns = {key: [] for key in DESK_COLUMNS}
    columns["ours"] = [dict(DESK_ROW)]
    columns["client"] = [dict(DESK_ROW, practice_id=8), dict(DESK_ROW, practice_id=9)]
    reads = {
        "assignees": AsyncMock(return_value=None),
        "proposals": AsyncMock(return_value={"practices": [], "total_proposals": 0}),
        "waits": AsyncMock(return_value={}),
        "desk": AsyncMock(return_value=columns),
    }
    monkeypatch.setattr(module, "process_assignees", reads["assignees"])
    monkeypatch.setattr(module, "reuse_to_confirm_with_company", reads["proposals"])
    monkeypatch.setattr(module, "waits_for_practices", reads["waits"])
    monkeypatch.setattr(module, "practice_desk", reads["desk"])
    monkeypatch.setattr(module, "business_today", lambda: DESK_DAY)
    return client, conn, reads


def test_the_desk_answers_with_exactly_the_keys_of_the_contract(desk):
    client, _conn, _reads = desk
    response = client.get("/api/crm/practices/desk")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"today", "total", "columns"}
    assert body["today"] == "2026-12-10" and body["total"] == 3
    assert list(body["columns"]) == ["ours", "client", "accounting", "authority"]
    assert [row["practice_id"] for row in body["columns"]["client"]] == [8, 9]


def test_the_callers_owners_reach_every_read_of_the_desk(desk):
    client, conn, reads = desk
    owners = ["zz.consultant@example.test"]
    reads["assignees"].return_value = owners
    reads["proposals"].return_value = {
        "practices": [
            {"practice_id": 1, "proposals": [{"slot_id": 31}, {"slot_id": 12}]},
            {"practice_id": 2, "proposals": [{"slot_id": 40}]},
        ],
        "total_proposals": 3,
    }
    reads["waits"].return_value = {
        1: [{"slot_id": 5, "from_practice_id": 21, "from_service": "Zz Holder"}],
        3: [{"slot_id": 6, "from_practice_id": 22, "from_service": None}],
    }
    assert client.get("/api/crm/practices/desk").status_code == 200
    assert reads["proposals"].await_args.args == (conn, owners)
    assert reads["proposals"].await_args.kwargs == {"limit": sys.maxsize}
    assert reads["waits"].await_args.args == (conn, owners, list(DESK_STATUSES))
    assert reads["desk"].await_args.args == (conn, owners, DESK_DAY)
    kwargs = reads["desk"].await_args.kwargs
    assert kwargs["proposed_slot_ids"] == [31, 12, 40]
    assert kwargs["waiting"] == {5: (21, "Zz Holder"), 6: (22, None)}
    assert kwargs["day_count"] is practice_filings.working_days_after


def test_a_caller_who_sees_nothing_gets_an_empty_desk_and_no_read(desk):
    client, _conn, reads = desk
    reads["assignees"].return_value = []
    response = client.get("/api/crm/practices/desk")
    assert response.status_code == 200
    assert response.json() == {
        "today": "2026-12-10",
        "total": 0,
        "columns": {key: [] for key in DESK_COLUMNS},
    }
    for name in ("proposals", "waits", "desk"):
        reads[name].assert_not_awaited()


def test_a_database_error_of_the_desk_goes_through_handle_database_error(desk, monkeypatch):
    client, _conn, reads = desk
    reads["desk"].side_effect = RuntimeError("boom")
    seen = []

    def handled(error):
        seen.append(error)
        from fastapi import HTTPException

        return HTTPException(500, "handled")

    monkeypatch.setattr(module, "handle_database_error", handled)
    response = client.get("/api/crm/practices/desk")
    assert response.status_code == 500 and response.json()["detail"] == "handled"
    assert isinstance(seen[0], RuntimeError)


@pytest.mark.parametrize("target", ["rag", "full"])
def test_desk_reaches_the_desk_route_in_the_registration_order_of_the_target(target):
    names = [e.name for e in ordered_entries(target)]
    assert names.index("crm_practice_summary") < names.index("crm_practices")
    app = FastAPI()
    for entry in ordered_entries(target):
        if entry.name in ("crm_practice_summary", "crm_practices"):
            app.include_router(
                getattr(importlib.import_module(f"backend.app.routers.{entry.name}"), entry.attr)
            )
    leaves = [
        route
        for route in iter_leaf_routes(app)
        if getattr(route, "path", None)
        in ("/api/crm/practices/desk", "/api/crm/practices/{practice_id}")
        and "GET" in getattr(route, "methods", ())
    ]
    assert leaves[0].path == "/api/crm/practices/desk"
    assert leaves[0].endpoint is module.get_practice_desk
    assert [route.path for route in leaves][1:] == ["/api/crm/practices/{practice_id}"]
