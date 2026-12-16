"""GET /api/crm/practices/{id}/leads-to (D5a): the staff read of what a practice leads to.

The real router is mounted in a small app with a recording fake connection and the service
replaced by a double: the access rule, the 404s and the body are exercised end to end. The real
tables are covered in backend/tests/db/test_service_links_pg.py. Names here are invented.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool

URL = "/api/crm/practices/{}/leads-to"
BODY = {
    "questions": [
        {
            "key": "zz_question",
            "question": "Zz question?",
            "fact_of": "company",
            "answers": [{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}],
            "value": None,
            "source": None,
        }
    ],
    "links": [
        {
            "id": 3,
            "to": {
                "key": "zz_group",
                "label": "Zz service",
                "types": [{"id": 9, "code": "zz_type", "name": "Zz type"}],
            },
            "one_per": "case",
            "period": None,
            "earliest": None,
            "needs_document_type": None,
            "reason": "Zz reason.",
            "source": "house",
            "applies": "unknown",
            "waits_for": ["zz_question"],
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
        self.order: list[str] = []

        async def service(conn: Any, practice_id: int, **kwargs: Any) -> Any:
            self.order.append("read")
            return self.result

        self.result: Any = BODY
        self.service = AsyncMock(side_effect=service)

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
        with patch("backend.app.routers.crm_practices.leads_to_for_practice", new=self.service):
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
    world.result = None
    response = world.get()
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"


def test_visibility_is_asked_before_the_read(world: World) -> None:
    class Spy(FakeConn):
        async def fetchval(self, sql: str, *args: Any) -> Any:
            if "FROM practices p WHERE p.id" in sql:
                world.order.append("visible")
            return await super().fetchval(sql, *args)

    world.conn = Spy()
    assert world.get().status_code == 200
    assert world.order == ["visible", "read"]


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


@pytest.mark.parametrize("role", ["client", "partner"])
def test_a_client_or_a_partner_role_gets_404_and_the_service_never_runs(
    world: World, role: str
) -> None:
    world.user = {**world.user, "role": role}
    assert world.get().status_code == 404
    world.service.assert_not_awaited()


def test_422_for_an_id_that_is_not_positive(world: World) -> None:
    assert world.get(0).status_code == 422
    world.service.assert_not_awaited()


def test_a_failure_of_the_service_is_a_500_that_names_nothing(world: World) -> None:
    world.service.side_effect = RuntimeError("boom Zz reason member@example.test")
    response = world.get()
    assert response.status_code == 500
    assert "Zz reason" not in response.text and "example.test" not in response.text


def test_the_route_is_a_staff_route_only() -> None:
    from backend.app.routers import crm_practices, portal

    assert not [r for r in portal.router.routes if "leads-to" in getattr(r, "path", "")]
    staff = {
        (method, route.path)
        for route in crm_practices.router.routes
        if "leads-to" in getattr(route, "path", "")
        for method in route.methods
    }
    base = "/api/crm/practices/{practice_id}/leads-to"
    assert staff == {
        ("GET", "/api/crm/practices/leads-to/by-client/{client_id}"),
        ("GET", base),
        ("PUT", base + "/{link_id}/decision"),
        ("DELETE", base + "/{link_id}/decision"),
        ("POST", base + "/{link_id}/open"),
    }


@pytest.mark.asyncio
async def test_leads_to_uses_one_assignee_read_for_visibility_and_viewer() -> None:
    from backend.app.routers import crm_practices

    conn = FakeConn()
    user = {"email": "zz-caller@example.test", "role": "team"}
    owners = AsyncMock(side_effect=[["zz-first@example.test"], ["zz-second@example.test"]])
    visible = AsyncMock()
    service = AsyncMock(return_value=BODY)
    with (
        patch.object(crm_practices, "process_assignees", owners),
        patch.object(crm_practices, "require_visible_process", visible),
        patch.object(crm_practices, "leads_to_for_practice", service),
    ):
        await crm_practices.get_practice_leads_to(7, user, user, FakePool(conn))
    owners.assert_awaited_once_with(conn, user)
    visible.assert_awaited_once_with(conn, 7, user, owners=["zz-first@example.test"])
    assert service.await_args.kwargs["viewer"].owners == ["zz-first@example.test"]


@pytest.mark.asyncio
async def test_leads_to_answers_404_above_the_bound_without_a_query() -> None:
    from backend.app.routers import crm_practices

    conn = FakeConn()
    user = {"email": "zz-caller@example.test", "role": "team"}
    service = AsyncMock(return_value=BODY)
    with (
        patch.object(crm_practices, "process_assignees", AsyncMock(return_value=None)),
        patch.object(crm_practices, "leads_to_for_practice", service),
        pytest.raises(HTTPException) as exc,
    ):
        await crm_practices.get_practice_leads_to(2**31, user, user, FakePool(conn))
    assert exc.value.status_code == 404
    assert exc.value.detail == "Practice not found"
    assert conn.queries == []
    service.assert_not_awaited()


@pytest.mark.asyncio
async def test_leads_to_reads_and_checks_as_the_session_and_its_viewer_is_the_callers() -> None:
    from backend.app.routers import crm_practices

    conn = FakeConn()
    caller = {"email": "zz-caller@example.test", "role": "team"}
    session = {"email": "zz-session@example.test", "role": "team"}
    owners = AsyncMock(return_value=["zz-session@example.test"])
    visible = AsyncMock()
    service = AsyncMock(return_value=BODY)
    with (
        patch.object(crm_practices, "process_assignees", owners),
        patch.object(crm_practices, "require_visible_process", visible),
        patch.object(crm_practices, "leads_to_for_practice", service),
    ):
        await crm_practices.get_practice_leads_to(7, session, caller, FakePool(conn))
    owners.assert_awaited_once_with(conn, session)
    visible.assert_awaited_once_with(conn, 7, session, owners=["zz-session@example.test"])
    viewer = service.await_args.kwargs["viewer"]
    assert viewer.can_change("zz-caller@example.test", None) is True
    assert viewer.can_change("zz-session@example.test", None) is False
    assert service.await_args.kwargs["can_act"]("zz-caller@example.test", None) is True
    assert service.await_args.kwargs["can_act"]("zz-session@example.test", None) is False
