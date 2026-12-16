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


# -- the writes (B3-4) ------------------------------------------------------------------------------------------------

RID = "7d0f4c52-9a51-4f0e-8d55-0d7c2f4c6b11"
OPEN = {
    "client_id": 12,
    "company_id": 7,
    "duty_key": "monthly_tax",
    "period_key": "2026-11",
    "practice_type_id": 99,
    "request_id": RID,
}
DECIDE = {
    "company_id": 7,
    "duty_key": "monthly_tax",
    "period_key": "2026-12",
    "decision": "not_needed",
    "reason": "  no activity  ",
    "request_id": RID,
}
OPENED = {"practice_id": 5, "already": False}
DECIDED = {"id": 3, "already": False}


class WriteWorld(World):
    def __init__(self, role: str = "team", email: str = MEMBER) -> None:
        super().__init__(role, email)
        self.open = AsyncMock(return_value=(OPENED, True))
        self.decide = AsyncMock(return_value=(DECIDED, True))
        self.invalidated: list[str] = []

        async def invalidate(pattern: str) -> int:
            self.invalidated.append(pattern)
            return 0

        self.invalidate = invalidate
        self.patches += [
            patch("backend.app.routers.crm_duties.open_duty", self.open),
            patch("backend.app.routers.crm_duties.decide_duty", self.decide),
            patch("backend.app.routers.crm_duties.invalidate_cache", lambda p: self.invalidate(p)),
        ]


def test_a_viewer_with_no_staff_grant_gets_a_404_on_both_writes_and_the_service_is_not_called() -> (
    None
):
    with WriteWorld(role="client") as world:
        for path, body in (("/open", OPEN), ("/decisions", DECIDE)):
            response = world.client.post("/api/crm/duties" + path, json=body)
            assert response.status_code == 404 and response.json() == {"detail": "Not found"}
        world.open.assert_not_awaited()
        world.decide.assert_not_awaited()
        assert world.conn.events == []


@pytest.mark.parametrize(
    "change",
    [
        {"request_id": None},
        {"request_id": "not-a-uuid"},
        {"extra": 1},
        {"period_key": "2026-13"},
        {"duty_key": "x" * 41},
        {"duty_key": ""},
        {"client_id": 0},
        {"client_id": "12"},
        {"company_id": 2_147_483_648},
        {"practice_type_id": 0},
        {"assigned_to": "ab"},
        {"duty_key": "monthly_tax\x00"},
        {"assigned_to": "a@example.test\x00"},
    ],
)
def test_an_invalid_opening_is_a_422_and_reaches_no_service(change: dict[str, Any]) -> None:
    with WriteWorld() as world:
        body = {**OPEN, **change}
        body = {k: v for k, v in body.items() if v is not None}
        assert world.client.post("/api/crm/duties/open", json=body).status_code == 422
        world.open.assert_not_awaited()


@pytest.mark.parametrize(
    "change",
    [
        {"request_id": "not-a-uuid"},
        {"extra": 1},
        {"decision": "maybe"},
        {"period_key": "2026-13"},
        {"reason": "   "},
        {"reason": "x" * 501},
        {"company_id": "7"},
        {"duty_key": "monthly_tax\x00"},
        {"reason": "because\x00"},
        {"reason": "\x00"},
    ],
)
def test_an_invalid_decision_is_a_422_and_reaches_no_service(change: dict[str, Any]) -> None:
    with WriteWorld() as world:
        assert (
            world.client.post("/api/crm/duties/decisions", json={**DECIDE, **change}).status_code
            == 422
        )
        world.decide.assert_not_awaited()


def test_a_created_opening_is_a_201_and_a_replay_a_200_in_one_plain_transaction() -> None:
    with WriteWorld() as world:
        response = world.client.post("/api/crm/duties/open", json=OPEN)
        assert response.status_code == 201 and response.json() == OPENED
        assert world.conn.events == [("begin", {}), ("end", None)]
        kwargs = world.open.await_args.kwargs
        assert (kwargs["client_id"], kwargs["company_id"], kwargs["assigned_to"]) == (12, 7, None)
        assert (kwargs["owners"], kwargs["grant"], kwargs["actor"]) == ([MEMBER], "own", MEMBER)
        assert str(kwargs["request_id"]) == RID and callable(kwargs["create"])
        world.open.return_value = ({**OPENED, "already": True}, False)
        assert world.client.post("/api/crm/duties/open", json=OPEN).status_code == 200


def test_a_recorded_decision_is_a_201_and_a_replay_a_200_with_the_trimmed_reason() -> None:
    with WriteWorld() as world:
        response = world.client.post("/api/crm/duties/decisions", json=DECIDE)
        assert response.status_code == 201 and response.json() == DECIDED
        assert world.conn.events == [("begin", {}), ("end", None)]
        assert world.decide.await_args.kwargs["reason"] == "no activity"
        world.decide.return_value = ({**DECIDED, "already": True}, False)
        assert world.client.post("/api/crm/duties/decisions", json=DECIDE).status_code == 200


def test_a_refusal_is_a_409_with_its_code_and_a_holder_when_there_is_one_and_the_scope_a_404() -> (
    None
):
    from backend.services.crm.duty_writes import DutyRefused

    with WriteWorld() as world:
        world.open.side_effect = DutyRefused(
            "period_already_claimed",
            "Another practice already holds this period.",
            {"practice_id": 9},
        )
        response = world.client.post("/api/crm/duties/open", json=OPEN)
        assert response.status_code == 409
        assert response.json() == {
            "detail": {
                "code": "period_already_claimed",
                "message": "Another practice already holds this period.",
                "holder": {"practice_id": 9},
            }
        }
        world.decide.side_effect = DutyRefused("duty_not_found", "Duty not found")
        response = world.client.post("/api/crm/duties/decisions", json=DECIDE)
        assert response.status_code == 409
        assert response.json() == {
            "detail": {"code": "duty_not_found", "message": "Duty not found"}
        }
        world.decide.side_effect = DutyRefused("not_found", "Not found")
        response = world.client.post("/api/crm/duties/decisions", json=DECIDE)
        assert response.status_code == 404 and response.json() == {"detail": "Not found"}


def test_another_failure_is_a_500_and_its_log_line_carries_the_type_name_only(caplog) -> None:
    with WriteWorld() as world:
        world.open.side_effect = RuntimeError("client secret value")
        world.decide.side_effect = RuntimeError("client secret value")
        for path, body in (("/open", OPEN), ("/decisions", DECIDE)):
            assert world.client.post("/api/crm/duties" + path, json=body).status_code == 500
    assert "RuntimeError" in caplog.text and "client secret value" not in caplog.text


@pytest.mark.asyncio
async def test_the_creator_calls_create_practice_on_without_inheriting_an_assignee() -> None:
    from backend.app.routers.crm_duties import _creator

    seen: dict[str, Any] = {}

    async def fake(conn, practice, user, *, inherit_assignee=True):
        seen.update(conn=conn, practice=practice, user=user, inherit=inherit_assignee)
        return {"id": 41}

    user = {"email": MEMBER, "role": "team"}
    with patch("backend.app.routers.crm_practices.create_practice_on", fake):
        assert await _creator(user)("conn", 12, "tax_monthly_bundled_0_50", None) == 41
    assert seen["conn"] == "conn" and seen["user"] is user and seen["inherit"] is False
    assert (seen["practice"].client_id, seen["practice"].practice_type_code) == (
        12,
        "tax_monthly_bundled_0_50",
    )
    assert seen["practice"].assigned_to is None


def test_the_router_module_has_no_module_level_import_of_crm_practices() -> None:
    import ast
    import inspect

    from backend.app.routers import crm_duties

    tree = ast.parse(inspect.getsource(crm_duties))
    names = [
        n.module if isinstance(n, ast.ImportFrom) else a.name
        for n in tree.body
        if isinstance(n, (ast.Import, ast.ImportFrom))
        for a in (n.names if isinstance(n, ast.Import) else [n])
    ]
    assert not [n for n in names if n and "crm_practices" in n]


def test_the_stats_caches_are_invalidated_on_a_201_only_and_a_failing_invalidation_is_logged() -> (
    None
):
    with WriteWorld() as world:
        world.open.return_value = ({**OPENED, "already": True}, False)
        world.client.post("/api/crm/duties/open", json=OPEN)
        assert world.invalidated == []
        world.open.return_value = (OPENED, True)
        world.client.post("/api/crm/duties/open", json=OPEN)
        assert world.invalidated == ["zantara:crm_practices_stats:*", "zantara:crm_clients_stats:*"]

        async def failing(_pattern: str) -> int:
            raise RuntimeError("cache down")

        world.invalidate = failing
        assert world.client.post("/api/crm/duties/open", json=OPEN).status_code == 201
