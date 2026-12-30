"""Sheet writes, plan-step approval and agent-memory deletion need an admin.

These routes were open to every signed-in member of staff. A person now needs
admin authority; a server-side tool that authenticates with a key keeps the
access it had; reads and the other routes of the same routers stay with the team.

Every request goes through ``HybridAuthMiddleware`` and the mounted routers, so
the credential is resolved the way production resolves it.
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.middleware.hybrid_auth as hybrid_auth
from backend.app.core.config import settings
from backend.app.routers import autonomous_execution, lam_memory, sheets
from backend.app.routers.auth import create_access_token

API_KEY_USER = "test_api_key_1"
ADMIN_KEY = "test-admin-key-for-admin-only-writes"
INTERNAL_KEY = "test-internal-key-for-admin-only-writes"
REFUSED = {"detail": "Admin access required"}

_RANGE = {"spreadsheet_id": "sheet-1", "range": "Tab!A1:B1", "values": [["a", "b"]]}
_ROW = {
    "spreadsheet_id": "sheet-1",
    "sheet_name": "Tab",
    "row_number": 2,
    "column_start": "A",
    "values": ["a"],
}

# (method, path, body, name of the effect that must not happen on a refusal)
WRITES = [
    ("POST", "/api/sheets/write", _RANGE, "write_range"),
    ("POST", "/api/sheets/append", _RANGE, "append_row"),
    ("POST", "/api/sheets/update-row", _ROW, "write_range"),
    (
        "POST",
        "/api/v1/autonomous-execution/plans/plan-1/steps/step-1/approve",
        {"approved": True},
        "record_approval",
    ),
    ("DELETE", "/api/memory/lam/episodes/episode-1", None, "delete"),
]
WRITE_IDS = [w[1] for w in WRITES]

TEAM_ROUTES = [
    ("GET", "/api/sheets/read?spreadsheet_id=sheet-1&range=Tab!A1", None),
    ("POST", "/api/sheets/read", {"spreadsheet_id": "sheet-1", "range": "Tab!A1"}),
    (
        "POST",
        "/api/sheets/find",
        {"spreadsheet_id": "sheet-1", "range": "Tab!A:B", "search_value": "a"},
    ),
    ("GET", "/api/v1/autonomous-execution/plans", None),
    ("GET", "/api/v1/autonomous-execution/plans/plan-1", None),
    ("GET", "/api/memory/lam/episodes", None),
]


@pytest.fixture
def effects(monkeypatch) -> dict[str, AsyncMock]:
    """Stand-ins for Google Sheets, the plan executor and the episode store."""
    plan = {"plan_id": "plan-1", "steps": [{"step_id": "step-1"}]}
    mocks = {
        "write_range": AsyncMock(return_value={"updatedCells": 1}),
        "append_row": AsyncMock(return_value={"updates": {"updatedRange": "Tab!A2:B2"}}),
        "record_approval": AsyncMock(return_value=None),
        "delete": AsyncMock(return_value={"success": True}),
    }
    service = MagicMock(
        read_range=AsyncMock(return_value=[["a"]]),
        find_row_by_value=AsyncMock(return_value=1),
        write_range=mocks["write_range"],
        append_row=mocks["append_row"],
    )
    executor = MagicMock(
        get_plan_status=AsyncMock(return_value=plan),
        list_plans=AsyncMock(return_value=[plan]),
        record_approval=mocks["record_approval"],
    )
    store = MagicMock(scroll=AsyncMock(return_value=[]), delete=mocks["delete"])
    monkeypatch.setattr(sheets, "_get_sheets_service", lambda: service)
    monkeypatch.setattr(autonomous_execution, "get_executor", lambda: executor)
    monkeypatch.setattr(lam_memory, "_get_qdrant", AsyncMock(return_value=store))
    for module in (sheets, autonomous_execution, lam_memory):
        monkeypatch.setattr(module, "invalidate_cache", AsyncMock())
    return mocks


@pytest.fixture
def client(monkeypatch, effects) -> TestClient:
    async def _not_revoked(_payload) -> bool:
        return False

    monkeypatch.setattr(hybrid_auth, "is_session_revoked", _not_revoked)
    monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY, raising=False)
    monkeypatch.setattr(settings, "wa_mirror_internal_key", INTERNAL_KEY, raising=False)
    app = FastAPI()
    for module in (sheets, autonomous_execution, lam_memory):
        app.include_router(module.router)
    app.add_middleware(hybrid_auth.HybridAuthMiddleware)
    return TestClient(app, raise_server_exceptions=False)


def _bearer(role: str, **claims) -> dict[str, str]:
    data = {"sub": "person-1", "email": "person@example.com", "role": role, **claims}
    token = create_access_token(data, expires_delta=timedelta(hours=1))
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize(("method", "path", "body", "effect"), WRITES, ids=WRITE_IDS)
@pytest.mark.parametrize(
    "role", ["Consultant", "Team Leader", "Tax Lead", "member", "user", "monitoring", ""]
)
def test_staff_without_admin_authority_is_refused(
    client, effects, method, path, body, effect, role
) -> None:
    r = client.request(method, path, json=body, headers=_bearer(role))
    assert (r.status_code, r.json()) == (403, REFUSED)
    effects[effect].assert_not_awaited()


@pytest.mark.parametrize(("method", "path", "body", "effect"), WRITES, ids=WRITE_IDS)
@pytest.mark.parametrize("role", ["admin", "Founder", "CEO", "Board Member"])
def test_admin_roles_pass(client, effects, method, path, body, effect, role) -> None:
    r = client.request(method, path, json=body, headers=_bearer(role))
    assert r.status_code == 200, r.text[:200]
    effects[effect].assert_awaited_once()


@pytest.mark.parametrize(("method", "path", "body", "effect"), WRITES, ids=WRITE_IDS)
@pytest.mark.parametrize("header", [{"X-API-Key": API_KEY_USER}, {"X-Debug-Key": ADMIN_KEY}])
def test_service_keys_keep_their_access(
    client, effects, method, path, body, effect, header
) -> None:
    r = client.request(method, path, json=body, headers=header)
    assert r.status_code == 200, r.text[:200]
    effects[effect].assert_awaited_once()


@pytest.mark.parametrize(("method", "path", "body", "effect"), WRITES, ids=WRITE_IDS)
def test_the_wa_mirror_key_is_not_one_of_those_services(
    client, effects, method, path, body, effect
) -> None:
    r = client.request(method, path, json=body, headers={"X-Internal-Key": INTERNAL_KEY})
    assert (r.status_code, r.json()) == (403, REFUSED)
    effects[effect].assert_not_awaited()


@pytest.mark.parametrize(("method", "path", "body", "effect"), WRITES, ids=WRITE_IDS)
def test_a_token_claim_cannot_present_a_person_as_a_service(
    client, effects, method, path, body, effect
) -> None:
    headers = _bearer("Consultant", auth_method="api_key")
    r = client.request(method, path, json=body, headers=headers)
    assert r.status_code == 403
    effects[effect].assert_not_awaited()


@pytest.mark.parametrize(("method", "path", "body", "effect"), WRITES, ids=WRITE_IDS)
def test_no_credential_is_401(client, effects, method, path, body, effect) -> None:
    assert client.request(method, path, json=body).status_code == 401
    effects[effect].assert_not_awaited()


@pytest.mark.parametrize(("method", "path", "body"), TEAM_ROUTES)
def test_the_team_keeps_the_other_routes(client, method, path, body) -> None:
    r = client.request(method, path, json=body, headers=_bearer("Consultant"))
    assert r.status_code == 200, r.text[:200]
