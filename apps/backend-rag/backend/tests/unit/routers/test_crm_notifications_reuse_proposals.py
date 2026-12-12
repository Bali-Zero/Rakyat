import logging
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
    application = FastAPI()
    application.include_router(route.router)
    application.dependency_overrides[route.get_database_pool] = Pool
    application.dependency_overrides[route.process_session] = lambda: {"email": "zz@example.test"}
    owners = AsyncMock()
    service = AsyncMock(return_value={"practices": [], "total_proposals": 0})
    monkeypatch.setattr(route, "process_assignees", owners)
    monkeypatch.setattr(route, "reuse_to_confirm_with_company", service)
    return application, owners, service


@pytest.mark.parametrize("owners", [None, ["one@example.test"], []])
def test_owners_are_passed_to_service(app, owners):
    application, assignees, service = app
    assignees.return_value = owners
    with TestClient(application) as client:
        assert client.get("/api/crm/notifications/reuse-proposals?limit=4").status_code == 200
    assert assignees.await_args.args[1] == {"email": "zz@example.test"}
    assert service.await_args.args[1] == owners
    assert service.await_args.kwargs == {"limit": 4}


def test_limit_and_error(app, caplog):
    application, _, service = app
    caplog.set_level(logging.WARNING, logger=route.logger.name)
    with TestClient(application) as client:
        assert client.get("/api/crm/notifications/reuse-proposals").status_code == 200
        assert service.await_args.kwargs["limit"] == 20
        for limit in (1, 50):
            assert (
                client.get(f"/api/crm/notifications/reuse-proposals?limit={limit}").status_code
                == 200
            )
            assert service.await_args.kwargs["limit"] == limit
        assert client.get("/api/crm/notifications/reuse-proposals?limit=0").status_code == 422
        assert client.get("/api/crm/notifications/reuse-proposals?limit=51").status_code == 422
        service.side_effect = ValueError("Zz private")
        response = client.get("/api/crm/notifications/reuse-proposals")
        assert response.status_code == 500
        assert response.json() == {"detail": "Database error"}
    assert [r.getMessage() for r in caplog.records if r.name == route.logger.name] == [
        "Failed to list reuse proposals"
    ]
    assert "Zz private" not in caplog.text
