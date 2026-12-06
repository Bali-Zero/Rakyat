"""team_drive.get_drive closes the httpx client of the service it built.

Each request to /api/drive builds a TeamDriveService, and with it an
httpx.AsyncClient with its own connection pool. Nothing closed that client:
every request left one behind for the garbage collector.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

import backend.app.routers.team_drive as team_drive
from backend.app.dependencies import get_current_user, get_database_pool


class _FakeDrive:
    def __init__(self, configured: bool) -> None:
        self.configured = configured
        self.closed = 0
        self.service_account_available = True

    def is_configured(self) -> bool:
        return self.configured

    async def list_files(self, **kwargs: Any) -> dict[str, Any]:
        return {"files": [{"id": "f1"}]}

    async def close(self) -> None:
        self.closed += 1


@pytest.fixture
def built(monkeypatch) -> dict[str, Any]:
    state: dict[str, Any] = {"configured": True, "drives": []}

    def _build(db_pool: Any = None) -> _FakeDrive:
        drive = _FakeDrive(state["configured"])
        state["drives"].append(drive)
        return drive

    monkeypatch.setattr(team_drive, "get_team_drive_service", _build)
    return state


def _client() -> TestClient:
    app = FastAPI()

    @app.get("/served")
    async def served(drive: Any = Depends(team_drive.get_drive)) -> dict[str, int]:
        return {"closed_while_serving": drive.closed}

    @app.get("/fails")
    async def fails(drive: Any = Depends(team_drive.get_drive)) -> None:
        raise HTTPException(status_code=500, detail="drive error")

    app.include_router(team_drive.router)
    app.dependency_overrides[get_database_pool] = lambda: object()
    app.dependency_overrides[get_current_user] = lambda: {
        "email": "consultant@example.com",
        "user_id": "1",
        "role": "Consultant",
        "permissions": [],
    }
    return TestClient(app)


def test_the_client_is_closed_once_the_request_is_served(built) -> None:
    response = _client().get("/served")

    assert response.status_code == 200
    assert response.json() == {"closed_while_serving": 0}
    assert [drive.closed for drive in built["drives"]] == [1]


def test_the_client_is_closed_when_the_route_fails(built) -> None:
    assert _client().get("/fails").status_code == 500
    assert [drive.closed for drive in built["drives"]] == [1]


def test_an_unconfigured_service_is_closed_and_answers_503(built) -> None:
    built["configured"] = False

    assert _client().get("/served").status_code == 503
    assert [drive.closed for drive in built["drives"]] == [1]


def test_a_route_of_the_router_closes_the_client_it_was_given(built) -> None:
    client = _client()

    first = client.get("/api/drive/status")
    second = client.get("/api/drive/status")

    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["files_accessible"] is True
    assert [drive.closed for drive in built["drives"]] == [1, 1]
