from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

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
    app = FastAPI()
    app.include_router(route.router)
    app.dependency_overrides[route.get_database_pool] = Pool
    app.dependency_overrides[route.get_current_user] = lambda: {
        "email": "zz@example.test",
        "role": "admin",
    }
    spy = AsyncMock(return_value={"practices": [], "total_slots": 0})
    monkeypatch.setattr(route, "list_client_uploads_to_check", spy)
    return app, spy


def test_admin_and_caller_scopes(app):
    application, spy = app
    with TestClient(application) as client:
        assert client.get("/api/crm/notifications/client-uploads").status_code == 200
        assert spy.await_args.kwargs == {"owner_filter": None, "limit": 20}
        application.dependency_overrides[route.get_current_user] = lambda: {
            "email": "zz@example.test",
            "role": "Junior Consultant",
        }
        assert client.get("/api/crm/notifications/client-uploads?limit=4").status_code == 200
        assert spy.await_args.kwargs == {"owner_filter": ["zz@example.test"], "limit": 4}


def test_limit_and_error(app):
    application, spy = app
    with TestClient(application) as client:
        assert client.get("/api/crm/notifications/client-uploads?limit=0").status_code == 422
        assert client.get("/api/crm/notifications/client-uploads?limit=51").status_code == 422
        spy.side_effect = ValueError("Zz private")
        response = client.get("/api/crm/notifications/client-uploads")
        assert response.status_code == 500
        assert response.json() == {"detail": "Database error"}
