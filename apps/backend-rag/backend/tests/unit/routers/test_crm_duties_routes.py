"""The two routes of the duty reads (B3-3): the router mounted in a small app, the service functions replaced by
doubles, so the status codes, the query validation, what is passed to the service and the 404 of a viewer with no staff
grant are exercised end to end. The real tables are covered in backend/tests/db/test_duty_reads_pg.py. Invented
addresses only."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers.crm_duties import router

DESK = {
    "as_of": "2026-12-09",
    "duties": [],
    "proposals": [],
    "practices_without_period": [],
    "inactive_company_open_duty": [],
    "to_review": [],
}
HISTORY = {"client_id": 12, "as_of": "2026-12-09", "companies": []}
MEMBER = "member@example.test"
DAY = date(2026, 12, 9)


class FakeTransaction:
    def __init__(self, events: list[Any], kwargs: dict[str, Any]) -> None:
        self.events, self.kwargs = events, kwargs

    async def __aenter__(self) -> None:
        self.events.append(("begin", self.kwargs))

    async def __aexit__(self, *_: Any) -> None:
        self.events.append(("end", None))


class FakeConn:
    def __init__(self) -> None:
        self.events: list[Any] = []

    def transaction(self, **kwargs: Any) -> FakeTransaction:
        return FakeTransaction(self.events, kwargs)


class FakePool:
    def __init__(self, conn: FakeConn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


class World:
    def __init__(self, role: str = "team", email: str = MEMBER) -> None:
        self.conn = FakeConn()
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_current_user] = lambda: {
            "email": email,
            "role": role,
            "id": "u1",
        }
        app.dependency_overrides[get_database_pool] = lambda: FakePool(self.conn)
        self.client = TestClient(app, raise_server_exceptions=False)
        self.desk = AsyncMock(return_value=DESK)
        self.history = AsyncMock(return_value=HISTORY)
        self.owners = AsyncMock(return_value=[MEMBER])
        self.patches = [
            patch("backend.app.routers.crm_duties.due_desk", self.desk),
            patch("backend.app.routers.crm_duties.company_duties", self.history),
            patch("backend.app.routers.crm_duties.process_assignees", self.owners),
            patch("backend.app.routers.crm_duties.today_wita", lambda: DAY),
        ]

    def __enter__(self) -> World:
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, *_: Any) -> None:
        for p in self.patches:
            p.stop()


def test_the_desk_answers_what_the_service_gives_inside_one_read_only_snapshot() -> None:
    with World() as world:
        response = world.client.get("/api/crm/duties/due")
        assert response.status_code == 200 and response.json() == DESK
        assert world.conn.events == [
            ("begin", {"isolation": "repeatable_read", "readonly": True}),
            ("end", None),
        ]
        kwargs = world.desk.await_args.kwargs
        assert kwargs == {
            "owners": [MEMBER],
            "grant": "own",
            "today": DAY,
            "consultant": None,
            "client_id": None,
            "company_id": None,
        }


def test_the_filters_are_passed_through_as_given() -> None:
    with World() as world:
        response = world.client.get(
            "/api/crm/duties/due",
            params={"consultant": "a@example.test", "client_id": 12, "company_id": 7},
        )
        assert response.status_code == 200
        kwargs = world.desk.await_args.kwargs
        assert (kwargs["consultant"], kwargs["client_id"], kwargs["company_id"]) == (
            "a@example.test",
            12,
            7,
        )


def test_the_owners_the_viewer_scope_gave_are_the_ones_the_service_receives() -> None:
    with World() as world:
        world.owners.return_value = None  # an unrestricted viewer
        world.client.get("/api/crm/duties/due")
        assert world.desk.await_args.kwargs["owners"] is None
        world.client.get("/api/crm/duties/companies", params={"client_id": 12})
        assert world.history.await_args.kwargs["owners"] is None


def test_the_companies_read_answers_the_service_and_takes_the_wita_day() -> None:
    with World() as world:
        response = world.client.get("/api/crm/duties/companies", params={"client_id": 12})
        assert response.status_code == 200 and response.json() == HISTORY
        assert world.history.await_args.args[1] == 12
        assert world.history.await_args.kwargs == {"owners": [MEMBER], "today": DAY}
        assert world.conn.events[0] == ("begin", {"isolation": "repeatable_read", "readonly": True})


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/api/crm/duties/due", {"client_id": 0}),
        ("/api/crm/duties/due", {"client_id": "x"}),
        ("/api/crm/duties/due", {"company_id": -1}),
        ("/api/crm/duties/due", {"company_id": 2_147_483_648}),
        ("/api/crm/duties/due", {"consultant": "ab"}),
        ("/api/crm/duties/due", {"consultant": "a" * 256}),
        ("/api/crm/duties/companies", {}),
        ("/api/crm/duties/companies", {"client_id": 0}),
        ("/api/crm/duties/companies", {"client_id": "x"}),
    ],
)
def test_a_malformed_query_is_a_422_and_reads_nothing(path: str, params: dict[str, Any]) -> None:
    with World() as world:
        assert world.client.get(path, params=params).status_code == 422
        assert (
            not world.desk.await_count and not world.history.await_count and world.conn.events == []
        )


@pytest.mark.parametrize(
    ("path", "params"),
    [("/api/crm/duties/due", {}), ("/api/crm/duties/companies", {"client_id": 12})],
)
def test_a_viewer_with_no_staff_grant_gets_a_404_and_nothing_is_read(
    path: str, params: dict[str, Any]
) -> None:
    with World(role="client", email="client@example.test") as world:
        response = world.client.get(path, params=params)
        assert (response.status_code, response.json()) == (404, {"detail": "Not found"})
        assert (
            not world.desk.await_count and not world.history.await_count and world.conn.events == []
        )


def test_no_session_is_a_401() -> None:
    app = FastAPI()
    app.include_router(router)
    assert TestClient(app).get("/api/crm/duties/due").status_code in (401, 403)


@pytest.mark.parametrize("path", ["/api/crm/duties/due", "/api/crm/duties/companies?client_id=12"])
def test_a_failing_read_is_an_error_answer_that_does_not_carry_the_exception_text(
    path: str,
) -> None:
    with World() as world:
        world.desk.side_effect = RuntimeError("secret detail")
        world.history.side_effect = RuntimeError("secret detail")
        response = world.client.get(path)
        assert response.status_code >= 500 and "secret detail" not in response.text
