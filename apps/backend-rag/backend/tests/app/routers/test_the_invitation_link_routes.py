"""`POST /api/portal/invite/enter` and `/renew`, through the real application.

Both are public: the press of a client who has no session yet. `enter` answers with the
session of an e-mail link or one 401 for every refusal; `renew` answers the same words for
every token and never names an address.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from backend.app import main_api as _main_api_module
from backend.app.auth.public_endpoints import is_public_path
from backend.app.dependencies import get_database_pool
from backend.app.routers.portal_invite import get_invite_service

_APP = _main_api_module.app
_LOGIN = {
    "success": True,
    "user_id": "login-7",
    "client_id": 42,
    "email": "client@example.test",
    "name": "Client Name",
}

pytestmark = pytest.mark.asyncio


@pytest.fixture
def invites():
    service = MagicMock()
    _APP.dependency_overrides[get_invite_service] = lambda: service
    _APP.dependency_overrides[get_database_pool] = lambda: MagicMock()
    audit = MagicMock(pool=object(), log_auth_event=AsyncMock())
    with (
        patch("backend.services.monitoring.audit_service.get_audit_service", return_value=audit),
        patch(
            "backend.services.portal.challenge_events.publish_registration_goal", new=AsyncMock()
        ) as goal,
    ):
        service.audit, service.goal = audit, goal
        yield service
    _APP.dependency_overrides.pop(get_invite_service, None)
    _APP.dependency_overrides.pop(get_database_pool, None)


async def _post(path: str, body: dict):
    async with AsyncClient(transport=ASGITransport(app=_APP), base_url="https://test") as client:
        return await client.post(f"/api/portal/invite/{path}", json=body)


async def test_entering_answers_with_a_client_session(invites):
    invites.enter = AsyncMock(return_value=_LOGIN)

    response = await _post("enter", {"token": "raw-token"})

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["redirectTo"] == "/portal"
    assert (data["user"]["role"], data["user"]["client_id"]) == ("client", 42)
    assert response.cookies.get("nz_access_token")
    assert response.cookies.get("nz_csrf_token")
    invites.enter.assert_awaited_once_with("raw-token")
    assert invites.audit.log_auth_event.await_args.kwargs["success"] is True
    invites.goal.assert_awaited_once()


async def test_every_refusal_is_the_same_401_and_sets_no_cookie(invites):
    answers = []
    for reason in ("Invitation expired", "This client already has an active portal account"):
        invites.enter = AsyncMock(side_effect=ValueError(reason))
        response = await _post("enter", {"token": "raw-token"})
        answers.append((response.status_code, response.json()["detail"], dict(response.cookies)))

    assert answers[0] == answers[1]
    assert answers[0][0] == 401
    assert not answers[0][2]
    assert invites.audit.log_auth_event.await_args.kwargs["success"] is False
    invites.goal.assert_not_awaited()


async def test_renewing_mails_the_address_on_record_and_says_nothing_about_it(invites):
    answers = []
    with patch("backend.app.routers.portal_invite.send_sign_in_link", new=AsyncMock()) as send_link:
        for lookup in (
            AsyncMock(return_value="client@example.test"),
            AsyncMock(return_value=None),
            AsyncMock(side_effect=RuntimeError("database is away")),
        ):
            invites.address_on_record = lookup
            response = await _post("renew", {"token": "raw-token", "email": "else@example.test"})
            answers.append((response.status_code, response.text))

    assert len(set(answers)) == 1
    assert answers[0][0] == 200
    assert "client@example.test" not in answers[0][1]
    send_link.assert_awaited_once()
    assert send_link.await_args.args[0] == "client@example.test"


async def test_a_token_is_required_and_only_these_two_paths_are_public(invites):
    for path in ("enter", "renew"):
        assert (await _post(path, {"token": ""})).status_code == 422
        assert (await _post(path, {"token": "x" * 513})).status_code == 422
        assert is_public_path(f"/api/portal/invite/{path}")
        assert not is_public_path(f"/api/portal/invite/{path}/more")
