"""GET /api/crm/practices/{id}/situation (D2a): the staff read of the questions of a practice.

The real router is mounted in a small app with a recording fake connection and the service
replaced by a double: the access rule, the 404s and the body are exercised end to end. The real
tables are covered in backend/tests/db/test_situation_413_pg.py. Names here are invented.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool

URL = "/api/crm/practices/{}/situation"
BODY = {
    "available": True,
    "questions": [
        {
            "key": "zz_question",
            "question": "Zz question?",
            "fact_of": "practice",
            "answers": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}],
            "value": None,
            "source": None,
            "adds": {"a": [{"document_type": "zz_doc", "label": "Zz", "also_needs": []}], "b": []},
        }
    ],
}


class FakeConn:
    def __init__(self) -> None:
        self.queries: list[tuple[str, tuple]] = []
        self.visible = True

    async def fetchval(self, sql: str, *args: Any) -> Any:
        self.queries.append((sql, args))
        if "FROM practices p WHERE p.id" in sql:
            owners = args[1] if len(args) > 1 else None
            if owners is not None and not owners:
                return None
            return 1 if self.visible else None
        return None


class FakePool:
    def __init__(self, conn: FakeConn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


class World:
    def __init__(self) -> None:
        self.conn = FakeConn()
        self.user = {
            "id": "id-1",
            "email": "member@example.test",
            "role": "team",
            "full_name": "Fx",
        }
        self.auth_type: str | None = None
        self.service = AsyncMock(return_value=BODY)

    def get(self, practice_id: int = 7) -> Any:
        from backend.app.routers.crm_practices import router

        app = FastAPI()
        app.include_router(router)
        if self.auth_type is not None:

            @app.middleware("http")
            async def _channel(request: Request, call_next):
                request.state.auth_type = self.auth_type
                return await call_next(request)

        app.dependency_overrides[get_current_user] = lambda: self.user
        app.dependency_overrides[get_database_pool] = lambda: FakePool(self.conn)
        with patch("backend.app.routers.crm_practices.situation_for_practice", new=self.service):
            return TestClient(app).get(URL.format(practice_id))


@pytest.fixture
def world() -> World:
    return World()


def test_200_returns_the_body_of_the_service(world: World) -> None:
    response = world.get()
    assert response.status_code == 200, response.text
    assert response.json() == BODY
    world.service.assert_awaited_once()
    assert world.service.await_args.args[1] == 7


def test_404_when_the_practice_does_not_exist(world: World) -> None:
    world.service.return_value = None
    response = world.get()
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"


def test_404_when_the_practice_is_not_visible_and_the_service_never_runs(world: World) -> None:
    world.conn.visible = False
    assert world.get().status_code == 404
    assert world.conn.queries, "require_visible_process never ran"
    world.service.assert_not_awaited()


@pytest.mark.parametrize("auth_type", ["api_key", "service_token", "unknown_channel"])
def test_404_when_the_request_is_not_a_human_session(world: World, auth_type: str) -> None:
    world.auth_type = auth_type
    assert world.get().status_code == 404
    world.service.assert_not_awaited()


@pytest.mark.parametrize("auth_type", ["jwt_header", "jwt_cookie", "jwt_stateless"])
def test_200_for_each_human_session_channel(world: World, auth_type: str) -> None:
    world.auth_type = auth_type
    assert world.get().status_code == 200


def test_the_visibility_dependency_is_wired_and_a_fake_that_accepts_any_assignee_lets_a_member_read(
    world: World,
) -> None:
    # Wiring only: the fake answers visible for any assignee list, so real visibility is not proved here.
    world.user = {**world.user, "email": "outsider@example.test"}
    assert world.get().status_code == 200


def test_422_for_an_id_that_is_not_positive(world: World) -> None:
    assert world.get(0).status_code == 422
    world.service.assert_not_awaited()


def test_a_failure_of_the_service_is_a_500_that_names_nothing(world: World) -> None:
    world.service.side_effect = RuntimeError("boom Zz question? member@example.test")
    response = world.get()
    assert response.status_code == 500
    assert "Zz question" not in response.text and "example.test" not in response.text


@pytest.mark.parametrize("role", ["client", "partner"])
def test_a_client_or_a_partner_role_gets_404_and_the_service_never_runs(
    world: World, role: str
) -> None:
    world.user = {**world.user, "role": role}
    assert world.get().status_code == 404
    world.service.assert_not_awaited()


def test_no_portal_route_path_contains_situation() -> None:
    """Checks the paths of the portal router, nothing more: the read and the write are staff routes."""
    from backend.app.routers import crm_practices, portal

    paths = [getattr(route, "path", "") for route in portal.router.routes]
    assert paths and not [p for p in paths if "situation" in p]
    staff = {
        (method, route.path)
        for route in crm_practices.router.routes
        if "situation" in getattr(route, "path", "")
        for method in route.methods
    }
    assert staff == {
        ("GET", "/api/crm/practices/{practice_id}/situation"),
        ("PUT", "/api/crm/practices/{practice_id}/situation/{key}"),
    }
