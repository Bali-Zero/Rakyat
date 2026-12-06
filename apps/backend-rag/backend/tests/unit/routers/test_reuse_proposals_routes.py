"""Reuse routes enforce the visibility door and locked write access."""

from contextlib import asynccontextmanager
from unittest.mock import ANY, AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps.process_access import process_session, visible_process_target
from backend.app.routers.crm_practices import router
from backend.services.crm.document_reuse import DocumentReuseRefused

ACTOR = {"email": "owner@example.test", "role": "team"}
SESSION = {"email": "reader@example.test", "role": "team"}
RESULT = {"available": True, "proposals": []}


class Connection:
    def transaction(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def fetchrow(self, sql, *args):
        return {"id": 7, "created_by": ACTOR["email"], "assigned_to": None}


class Pool:
    @asynccontextmanager
    async def acquire(self):
        yield Connection()


@pytest.fixture
def world(monkeypatch):
    from backend.app.utils import client_pools, crm_utils

    # The "may not" tests must not lean on the environment: no global admin, no client pool.
    monkeypatch.setattr(crm_utils, "_settings_admin_emails", lambda: frozenset())
    monkeypatch.setattr(client_pools, "_VALIDATED", None)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: ACTOR
    app.dependency_overrides[process_session] = lambda: SESSION
    app.dependency_overrides[get_database_pool] = lambda: Pool()
    door = AsyncMock()

    async def door_override():
        await door()

    app.dependency_overrides[visible_process_target] = door_override
    assignees = AsyncMock(return_value=["reader@example.test"])
    visible = AsyncMock()
    read = AsyncMock(return_value=RESULT)
    confirm = AsyncMock(return_value=RESULT)
    decline = AsyncMock(return_value=RESULT)
    with (
        patch("backend.app.routers.crm_practices.process_assignees", assignees),
        patch("backend.app.routers.crm_practices.require_visible_process", visible),
        patch("backend.app.routers.crm_practices.reuse_proposals_for_practice", read),
        patch("backend.app.routers.crm_practices.confirm_reuse", confirm),
        patch("backend.app.routers.crm_practices.decline_reuse", decline),
    ):
        yield TestClient(app), door, assignees, visible, read, confirm, decline, app


@pytest.mark.parametrize("action", ["read", "confirm", "decline"])
def test_visibility_and_owners_are_shared(world, action):
    client, door, assignees, visible, read, confirm, decline, _ = world
    assignees.side_effect = [["reader@example.test"], ["other@example.test"]]
    url = "/api/crm/practices/7/reuse-proposals"
    if action == "read":
        response = client.get(url)
        service = read
    else:
        body = {"from_practice_id": 8}
        if action == "confirm":
            body["document_id"] = None
        response = client.post(f"{url}/passport/{action}", json=body)
        service = confirm if action == "confirm" else decline
    assert response.status_code == 200
    door.assert_awaited_once()
    assignees.assert_awaited_once()
    assert assignees.await_args.args[1] == SESSION
    assert visible.await_args.args[2] == SESSION
    assert visible.await_args.kwargs["owners"] == ["reader@example.test"]
    assert ["reader@example.test"] in service.await_args.args


@pytest.mark.parametrize("action", ["confirm", "decline"])
def test_caller_controls_ownership(world, action):
    client, _, _, _, _, confirm, decline, app = world
    app.dependency_overrides[get_current_user] = lambda: SESSION
    body = {"from_practice_id": 8, **({"document_id": None} if action == "confirm" else {})}
    response = client.post(f"/api/crm/practices/7/reuse-proposals/passport/{action}", json=body)
    assert response.status_code == 403
    assert not confirm.await_count and not decline.await_count


@pytest.mark.parametrize("action", ["confirm", "decline"])
@pytest.mark.parametrize(
    "code,status",
    [
        ("practice_not_found", 404),
        ("practice_closed", 409),
        ("no_card", 409),
        ("proposal_changed", 409),
    ],
)
def test_refusal_codes(world, action, code, status):
    client, _, _, _, _, confirm, decline, _ = world
    (confirm if action == "confirm" else decline).side_effect = DocumentReuseRefused(
        code, "Zz refusal"
    )
    body = {"from_practice_id": 8, **({"document_id": None} if action == "confirm" else {})}
    response = client.post(f"/api/crm/practices/7/reuse-proposals/passport/{action}", json=body)
    assert response.status_code == status
    assert response.json()["detail"] == {"code": code, "message": "Zz refusal"}


@pytest.mark.parametrize("action", ["confirm", "decline"])
@pytest.mark.parametrize(
    "body",
    [
        {"from_practice_id": -1},
        {"from_practice_id": "0"},
        {"from_practice_id": 2147483648},
        {"from_practice_id": "8"},
        {"from_practice_id": 8, "extra": 1},
    ],
)
def test_invalid_bodies_do_not_call_service(world, action, body):
    client, _, _, _, _, confirm, decline, _ = world
    if action == "confirm":
        body = {**body, "document_id": None}
    response = client.post(f"/api/crm/practices/7/reuse-proposals/passport/{action}", json=body)
    assert response.status_code == 422
    assert not confirm.await_count and not decline.await_count


@pytest.mark.parametrize("document_id", [0, 2147483648, "8"])
def test_document_id_bounds(world, document_id):
    client, _, _, _, _, confirm, _, _ = world
    response = client.post(
        "/api/crm/practices/7/reuse-proposals/passport/confirm",
        json={"from_practice_id": 8, "document_id": document_id},
    )
    assert response.status_code == 422
    confirm.assert_not_awaited()


@pytest.mark.parametrize("action", ["confirm", "decline"])
def test_a_document_type_longer_than_fifty_characters_is_refused(world, action):
    client, _, _, _, _, confirm, decline, _ = world
    body = {"from_practice_id": 8, **({"document_id": None} if action == "confirm" else {})}
    response = client.post(f"/api/crm/practices/7/reuse-proposals/{'a' * 51}/{action}", json=body)
    assert response.status_code == 422
    assert not confirm.await_count and not decline.await_count


def test_missing_practice_read_is_404(world):
    client, _, _, _, read, _, _, _ = world
    read.return_value = None
    assert client.get("/api/crm/practices/7/reuse-proposals").status_code == 404


def test_denial_does_not_log_mailboxes(world, caplog):
    client, _, _, _, _, _, _, app = world
    app.dependency_overrides[get_current_user] = lambda: SESSION
    with caplog.at_level("WARNING"):
        assert (
            client.post(
                "/api/crm/practices/7/reuse-proposals/passport/decline",
                json={"from_practice_id": 8},
            ).status_code
            == 403
        )
    assert ACTOR["email"] not in caplog.text
    assert SESSION["email"] not in caplog.text


def test_door_refusal_stops_handler(world):
    from fastapi import HTTPException

    client, door, assignees, visible, read, _, _, _ = world
    door.side_effect = HTTPException(status_code=404, detail="Practice not found")
    assert client.get("/api/crm/practices/7/reuse-proposals").status_code == 404
    assignees.assert_not_awaited()
    visible.assert_not_awaited()
    read.assert_not_awaited()


def test_swapped_session_and_caller_fails_ownership(world):
    client, _, assignees, visible, _, _, decline, app = world
    app.dependency_overrides[get_current_user] = lambda: SESSION
    app.dependency_overrides[process_session] = lambda: ACTOR
    response = client.post(
        "/api/crm/practices/7/reuse-proposals/passport/decline", json={"from_practice_id": 8}
    )
    assert response.status_code == 403
    assert assignees.await_args.args[1] == ACTOR
    assert visible.await_args.args[2] == ACTOR
    decline.assert_not_awaited()


def test_the_read_answers_what_the_service_read(world):
    client, _, _, _, read, _, _, _ = world
    read.return_value = {"available": True, "proposals": [{"slot_id": 3}]}
    response = client.get("/api/crm/practices/7/reuse-proposals")
    assert response.json() == {"available": True, "proposals": [{"slot_id": 3}]}
    read.assert_awaited_once_with(ANY, 7, ["reader@example.test"])


@pytest.mark.parametrize("document_id", [9, None])
def test_confirm_hands_the_service_what_the_person_saw_and_who_decided(world, document_id):
    client, _, _, _, _, confirm, decline, _ = world
    confirm.return_value = {"available": True, "proposals": [{"slot_id": 4}]}
    response = client.post(
        "/api/crm/practices/7/reuse-proposals/zz_passport/confirm",
        json={"from_practice_id": 8, "document_id": document_id},
    )
    assert response.status_code == 200
    assert response.json() == {"available": True, "proposals": [{"slot_id": 4}]}
    confirm.assert_awaited_once_with(
        ANY, 7, "zz_passport", 8, document_id, ["reader@example.test"], ACTOR["email"]
    )
    decline.assert_not_awaited()


def test_decline_hands_the_service_the_source_and_who_decided(world):
    client, _, _, _, _, confirm, decline, _ = world
    decline.return_value = {"available": True, "proposals": [{"slot_id": 5}]}
    response = client.post(
        "/api/crm/practices/7/reuse-proposals/zz_passport/decline", json={"from_practice_id": 8}
    )
    assert response.status_code == 200
    assert response.json() == {"available": True, "proposals": [{"slot_id": 5}]}
    decline.assert_awaited_once_with(
        ANY, 7, "zz_passport", 8, ["reader@example.test"], ACTOR["email"]
    )
    confirm.assert_not_awaited()


def test_confirm_must_say_which_file_even_when_there_is_none(world):
    client, _, _, _, _, confirm, _, _ = world
    response = client.post(
        "/api/crm/practices/7/reuse-proposals/zz_passport/confirm", json={"from_practice_id": 8}
    )
    assert response.status_code == 422
    confirm.assert_not_awaited()


@pytest.mark.parametrize("action", ["confirm", "decline"])
def test_zero_names_an_intake_document_as_the_source(world, action):
    client, _, _, _, _, confirm, decline, _ = world
    service = confirm if action == "confirm" else decline
    service.return_value = {"available": True, "proposals": []}
    body = {"from_practice_id": 0, **({"document_id": 9} if action == "confirm" else {})}
    response = client.post(f"/api/crm/practices/7/reuse-proposals/passport/{action}", json=body)
    assert response.status_code == 200
    assert service.await_args.args[3] == 0
