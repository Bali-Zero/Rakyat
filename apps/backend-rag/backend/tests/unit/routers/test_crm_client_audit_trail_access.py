"""GET /api/crm/clients/{id}/audit-trail through the real router: who may read a client's change
history, and which fields of the SELECT * snapshots leave the API. The pool, the audit logger and
the admin set are doubles; ``require_process_actor`` and ``verify_client_access`` run for real."""

from unittest.mock import AsyncMock, MagicMock

import json

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import crm_clients as module
from backend.app.utils import client_pools, crm_utils

OWNER = "owner@example.test"
OTHER = "other@example.test"
ADMIN = "admin@example.test"
TAX = "tax.consultant@example.test"
OTHER_TAX = "other.tax@example.test"
INTERNAL = "internal_only_column"


def _snapshot(**extra):
    return {"id": 5, "full_name": "Test Client", "status": "active", INTERNAL: "secret", **extra}


TRAIL = [
    {
        "entity_type": "client",
        "entity_id": 5,
        "change_type": "update",
        "user_email": OWNER,
        "old_state": _snapshot(status="lead"),
        "new_state": _snapshot(),
        "changes": {
            "status": {"old": "lead", "new": "active"},
            INTERNAL: {"old": "a", "new": "secret"},
        },
        "metadata": {},
        "timestamp": "2026-12-01T00:00:00+00:00",
    }
]


@pytest.fixture
def world(monkeypatch):
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        side_effect=[
            {"id": 5, "assigned_to": OWNER, "created_by": OWNER},
            {"id": 5, "full_name": "Test Client", "assigned_to": OWNER},
        ]
    )
    pool = MagicMock()
    conn.pool = pool
    pool.acquire.return_value.__aenter__.return_value = conn
    trail = AsyncMock(return_value=[dict(entry) for entry in TRAIL])
    monkeypatch.setattr(module.audit_logger, "get_audit_trail", trail)
    monkeypatch.setattr(crm_utils, "ensure_client_pools_validated", AsyncMock())
    monkeypatch.setattr(crm_utils, "_settings_admin_emails", lambda: frozenset({ADMIN}))
    monkeypatch.setattr(client_pools, "_VALIDATED", frozenset())
    app = FastAPI()
    app.include_router(module.router)
    state = {"user": {"email": OWNER, "role": "consultant"}, "auth": "jwt_header"}

    @app.middleware("http")
    async def _auth(request: Request, call_next):
        request.state.auth_type = state["auth"]
        return await call_next(request)

    app.dependency_overrides[get_current_user] = lambda: dict(state["user"])
    app.dependency_overrides[get_database_pool] = lambda: pool
    return TestClient(app), state, conn, trail


def _get(client):
    return client.get("/api/crm/clients/5/audit-trail")


def test_api_key_caller_is_refused(world):
    client, state, conn, trail = world
    state.update(user={"email": OWNER, "role": "consultant"}, auth="api_key")
    assert _get(client).status_code == 403
    trail.assert_not_awaited()
    conn.pool.acquire.assert_not_called()
    conn.fetchrow.assert_not_awaited()


def test_monitoring_caller_is_refused(world):
    client, state, conn, trail = world
    state.update(user={"email": "monitor@example.test", "role": "monitoring"}, auth="jwt_header")
    assert _get(client).status_code == 403
    trail.assert_not_awaited()
    conn.pool.acquire.assert_not_called()
    conn.fetchrow.assert_not_awaited()


def test_human_who_neither_owns_nor_is_assigned_is_denied(world):
    client, state, conn, trail = world
    state.update(user={"email": OTHER, "role": "consultant"})
    conn.fetchrow.side_effect = [
        {"id": 5, "assigned_to": OWNER, "created_by": OWNER},
        {"assigned_to": OWNER, "created_by": OWNER, "tax_consultant": None},
    ]
    response = _get(client)
    assert response.status_code == 403
    assert response.json()["detail"] == "You do not have access to this client's change history."
    trail.assert_not_awaited()


def test_tax_consultant_reads_the_history(world):
    client, state, conn, trail = world
    state.update(user={"email": TAX, "role": "Tax Consultant"})
    conn.fetchrow.side_effect = [
        {"id": 5, "assigned_to": OWNER, "created_by": OWNER},
        {"assigned_to": OWNER, "created_by": OWNER, "tax_consultant": TAX},
        {"id": 5, "full_name": "Test Client", "assigned_to": OWNER},
    ]
    response = _get(client)
    assert response.status_code == 200
    assert response.json()["audit_trail"][0]["change_type"] == "update"
    assert INTERNAL not in response.text
    trail.assert_awaited_once()


def test_tax_consultant_of_another_client_is_refused(world):
    client, state, conn, trail = world
    state.update(user={"email": OTHER_TAX, "role": "Tax Consultant"})
    conn.fetchrow.side_effect = [
        {"id": 5, "assigned_to": OWNER, "created_by": OWNER},
        {"assigned_to": OWNER, "created_by": OWNER, "tax_consultant": TAX},
    ]
    response = _get(client)
    assert response.status_code == 403
    assert response.json()["detail"] == "You do not have access to this client's change history."
    trail.assert_not_awaited()


@pytest.mark.parametrize("role", ["Manager", "Team Leader", "Supervisor", "Direktur"])
def test_titled_stranger_is_still_refused(world, role):
    client, state, conn, trail = world
    state.update(user={"email": OTHER, "role": role})
    conn.fetchrow.side_effect = [
        {"id": 5, "assigned_to": OWNER, "created_by": OWNER},
        {"assigned_to": OWNER, "created_by": OWNER, "tax_consultant": None},
    ]
    response = _get(client)
    assert response.status_code == 403
    assert response.json()["detail"] == "You do not have access to this client's change history."
    trail.assert_not_awaited()


def test_a_missing_client_stays_404(world):
    client, _state, conn, trail = world
    conn.fetchrow.side_effect = [None]
    assert _get(client).status_code == 404
    trail.assert_not_awaited()


@pytest.mark.parametrize(
    "root",
    [
        [{INTERNAL: "secret"}],
        json.dumps([{INTERNAL: "secret"}]),
        json.dumps(json.dumps({INTERNAL: "secret", "status": "x"})),
        7,
        None,
    ],
)
def test_a_snapshot_root_that_is_not_an_object_becomes_empty(world, root):
    client, _state, _conn, trail = world
    trail.return_value = [{**TRAIL[0], "old_state": root, "new_state": root, "changes": root}]
    response = _get(client)
    assert response.status_code == 200
    entry = response.json()["audit_trail"][0]
    assert entry["old_state"] == {} and entry["new_state"] == {} and entry["changes"] == {}
    assert INTERNAL not in response.text


def test_owner_gets_the_trail_limited_to_exposed_fields(world):
    client, _state, _conn, trail = world
    response = _get(client)
    assert response.status_code == 200
    entry = response.json()["audit_trail"][0]
    assert set(entry["new_state"]) == {"id", "full_name", "status"}
    assert INTERNAL not in entry["old_state"]
    assert INTERNAL not in entry["new_state"]
    assert set(entry["changes"]) == {"status"}
    assert entry["user_email"] == OWNER
    assert entry["change_type"] == "update"
    assert INTERNAL not in response.text


def test_admin_gets_the_trail_of_any_client(world):
    client, state, conn, trail = world
    state.update(user={"email": ADMIN, "role": "admin"})
    conn.fetchrow.side_effect = [
        {"id": 5, "assigned_to": OTHER, "created_by": OTHER},
        {"id": 5, "full_name": "Test Client", "assigned_to": OTHER},
    ]
    response = _get(client)
    assert response.status_code == 200
    assert INTERNAL not in response.text
