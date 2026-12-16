import logging
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user
from backend.app.deps.owner import OWNER_EMAILS
from backend.app.routers import crm_notifications as route


class Pool:
    def acquire(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass


@pytest.fixture
def app(monkeypatch):
    monkeypatch.delenv("PROCESS_VIEW_GRANTS_JSON", raising=False)
    app = FastAPI()
    app.include_router(route.router)
    app.dependency_overrides[route.get_database_pool] = Pool
    spy = AsyncMock(return_value={"practices": [], "total_slots": 0})
    monkeypatch.setattr(route, "list_client_uploads_to_check", spy)
    return app, spy


@pytest.mark.parametrize(
    "email,role,owners",
    [
        (sorted(OWNER_EMAILS)[0], "admin", None),
        ("zz@example.test", "admin", ["zz@example.test"]),
        ("Zz@Example.test ", "Junior Consultant", ["zz@example.test"]),
        ("zz-service@example.test", "service", []),
    ],
    ids=["owner-mailbox", "admin-role-alone", "consultant", "not-a-team-member"],
)
def test_the_list_takes_the_practices_the_caller_may_open(app, email, role, owners):
    application, spy = app
    application.dependency_overrides[route.process_session] = lambda: {
        "email": email,
        "role": role,
    }
    with TestClient(application) as client:
        assert client.get("/api/crm/notifications/client-uploads?limit=4").status_code == 200
    assert spy.await_args.kwargs == {"owner_filter": owners, "limit": 4}


def test_limit_and_error(app, caplog):
    application, spy = app
    application.dependency_overrides[route.process_session] = lambda: {
        "email": "zz@example.test",
        "role": "admin",
    }
    caplog.set_level(logging.WARNING, logger=route.logger.name)
    with TestClient(application) as client:
        assert client.get("/api/crm/notifications/client-uploads").status_code == 200
        assert spy.await_args.kwargs["limit"] == 20
        assert client.get("/api/crm/notifications/client-uploads?limit=0").status_code == 422
        assert client.get("/api/crm/notifications/client-uploads?limit=51").status_code == 422
        spy.side_effect = ValueError("Zz private")
        response = client.get("/api/crm/notifications/client-uploads")
        assert response.status_code == 500
        assert response.json() == {"detail": "Database error"}
    assert [r.getMessage() for r in caplog.records if r.name == route.logger.name] == [
        "Failed to list client uploads"
    ]
    assert "Zz private" not in caplog.text


@pytest.mark.parametrize("channel,owners", [("api_key", []), ("jwt_cookie", None)])
def test_an_owner_mailbox_on_a_machine_key_opens_nothing(app, channel, owners):
    application, spy = app
    application.dependency_overrides[get_current_user] = lambda: {
        "email": sorted(OWNER_EMAILS)[0],
        "role": "admin",
    }

    @application.middleware("http")
    async def _channel(request: Request, call_next):
        request.state.auth_type = channel
        return await call_next(request)

    with TestClient(application) as client:
        assert client.get("/api/crm/notifications/client-uploads").status_code == 200
    assert spy.await_args.kwargs["owner_filter"] == owners


class Roster(Pool):
    def __init__(self):
        self.calls = []

    async def fetch(self, sql, *args):
        self.calls.append(args)
        return [{"email": "zz@example.test"}, {"email": "two@example.test"}]


def test_a_department_grant_lists_the_practices_of_the_department(app, monkeypatch):
    application, spy = app
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", '{"zz@example.test": "setup"}')
    roster = Roster()
    application.dependency_overrides[route.get_database_pool] = lambda: roster
    application.dependency_overrides[route.process_session] = lambda: {
        "email": " Zz@Example.test",
        "role": "Junior Consultant",
    }
    with TestClient(application) as client:
        assert client.get("/api/crm/notifications/client-uploads").status_code == 200
    assert spy.await_args.kwargs["owner_filter"] == ["two@example.test", "zz@example.test"]
    assert roster.calls[0][:2] == ("zz@example.test", "setup")
