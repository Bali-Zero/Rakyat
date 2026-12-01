"""The three routes of the subject company of a practice (D3c-a): GET, PUT, DELETE on
/{id}/subject-company.

The real router is mounted in a small app with a recording fake connection and the service functions
replaced by doubles: the order of the calls (transaction, lock, visibility asked again, ownership on the
locked row, then the service), the body of the PUT, each status code and body shape and what is logged
are exercised end to end. The real tables are covered in
backend/tests/db/test_practice_subject_company_pg.py. Names and addresses are invented.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.services.crm.practice_subject_company import SubjectRefused

CREATOR = "creator@example.test"
ASSIGNEE = "assignee@example.test"
OUTSIDER = "outsider@example.test"
ADMIN = "boss@example.test"
COMPANY = "zz_secret_company"
PATH = "/api/crm/practices/7/subject-company"
READ = {
    "subject": {
        "company_id": 4,
        "company_name": COMPANY,
        "linked": True,
        "set_by": CREATOR,
        "set_at": "2026-01-01T00:00:00+00:00",
    },
    "candidates": [{"company_id": 4, "company_name": COMPANY, "role": "owner", "is_subject": True}],
}
SERVICES = {
    "read": "subject_of_practice",
    "set": "set_subject",
    "clear": "clear_subject",
}
BODY = {"company_id": 4}
WRITES = [("PUT", PATH, BODY, "set"), ("DELETE", PATH, None, "clear")]
VERBS = {"set": "set", "clear": "cleared"}


class FakeTransaction:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    async def __aenter__(self) -> FakeTransaction:
        self.events.append("tx_enter")
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.events.append("tx_rollback" if exc_type else "tx_commit")
        return False


class FakeConn:
    def __init__(self, events: list[str]) -> None:
        self.queries: list[tuple[str, tuple]] = []
        self.events = events
        self.visible = True
        self.missing: set[int] = set()

    def transaction(self) -> FakeTransaction:
        return FakeTransaction(self.events)

    def locks(self) -> list[tuple[str, tuple]]:
        return [q for q in self.queries if "FOR UPDATE" in q[0]]

    async def fetchval(self, sql: str, *args: Any) -> Any:
        self.queries.append((sql, args))
        if "FROM practices p WHERE p.id" in sql:
            self.events.append("visible")
            owners = args[1] if len(args) > 1 else None
            if owners is not None and not owners:
                return None
            return 1 if self.visible else None
        return None

    async def fetch(self, sql: str, *args: Any) -> Any:
        self.queries.append((sql, args))
        if "FOR UPDATE" in sql:
            self.events.append("lock")
            return [
                {
                    "id": i,
                    "status": "in_progress",
                    "client_id": 1,
                    "created_by": CREATOR,
                    "assigned_to": ASSIGNEE,
                }
                for i in args[0]
                if i not in self.missing
            ]
        return []


class FakePool:
    def __init__(self, conn: FakeConn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


class World:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.conn = FakeConn(self.events)
        self.user = {"id": "id-1", "email": CREATOR, "role": "team", "full_name": "Fixture"}
        self.doubles = {
            "read": AsyncMock(return_value=READ),
            "set": AsyncMock(return_value=READ),
            "clear": AsyncMock(return_value={"subject": None, "candidates": []}),
        }

    def _wrap(self, name: str):
        async def call(*args: Any, **kwargs: Any) -> Any:
            self.events.append(f"service:{name}")
            return await self.doubles[name](*args, **kwargs)

        return call

    def send(self, method: str, url: str = PATH, body: Any = None) -> Any:
        from backend.app.routers.crm_practices import router

        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_current_user] = lambda: self.user
        app.dependency_overrides[get_database_pool] = lambda: FakePool(self.conn)
        patches = [
            patch(f"backend.app.routers.crm_practices.{target}", new=self._wrap(name))
            for name, target in SERVICES.items()
        ]
        for p in patches:
            p.start()
        try:
            return TestClient(app).request(method, url, json=body)
        finally:
            for p in patches:
                p.stop()


@pytest.fixture
def world() -> World:
    return World()


def _user(email: str, role: str = "team") -> dict[str, Any]:
    return {"id": f"id-{email}", "email": email, "role": role, "full_name": "Fixture"}


# ------------------------------------------------------------------ 1. the read


def test_get_answers_the_read_as_the_service_gives_it_and_asks_visibility(world: World) -> None:
    response = world.send("GET")
    assert response.status_code == 200 and response.json() == READ
    assert world.events == ["visible", "visible", "service:read"]
    assert world.doubles["read"].await_args.args[1] == 7


def test_get_is_a_404_when_the_service_finds_no_practice(world: World) -> None:
    world.doubles["read"].return_value = None
    response = world.send("GET")
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"


def test_get_answers_the_same_404_when_the_second_visibility_check_fails(world: World) -> None:
    async def gone(conn: Any, practice_id: int, user: dict) -> None:
        world.events.append("recheck")
        raise HTTPException(404, "Practice not found")

    with patch("backend.app.routers.crm_practices.require_visible_process", new=gone):
        response = world.send("GET")
    assert response.status_code == 404
    world.doubles["read"].assert_not_awaited()


def test_get_is_open_to_a_member_who_sees_but_does_not_own_the_practice(world: World) -> None:
    world.user = _user(OUTSIDER)
    assert world.send("GET").status_code == 200


@pytest.mark.parametrize(
    ("method", "body", "name"), [("GET", None, "read"), *[w[:1] + w[2:] for w in WRITES]]
)
def test_a_member_who_cannot_see_the_practice_gets_404_from_every_route(
    world: World, method: str, body: Any, name: str
) -> None:
    world.conn.visible = False
    assert world.send(method, PATH, body).status_code == 404
    world.doubles[name].assert_not_awaited()
    assert world.events == ["visible"]


# ------------------------------------------------------------------ 2. the body


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"company_id": 0},
        {"company_id": -3},
        {"company_id": "a"},
        {"company_id": "4"},
        {"company_id": 4.5},
        {"company_id": True},
        {"company_id": None},
        {"company_id": 2_147_483_648},
        {"company_id": 4, "other": 1},
        [4],
    ],
)
def test_422_unless_the_body_is_exactly_one_positive_company_id(world: World, body: Any) -> None:
    assert world.send("PUT", body=body).status_code == 422
    world.doubles["set"].assert_not_awaited()
    assert "tx_enter" not in world.events


def test_the_company_id_reaches_the_service_with_the_actor(world: World) -> None:
    response = world.send("PUT", body=BODY)
    assert response.status_code == 200 and response.json() == READ
    conn, practice, company, actor = world.doubles["set"].await_args.args
    assert (conn, practice, company, actor) == (world.conn, 7, 4, CREATOR)


def test_delete_answers_the_read_the_service_gives(world: World) -> None:
    response = world.send("DELETE")
    assert response.status_code == 200 and response.json() == {"subject": None, "candidates": []}
    assert world.doubles["clear"].await_args.args[1:] == (7,)


# ------------------------------------------------------------------ 3. permissions


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_a_member_who_sees_but_neither_created_nor_is_assigned_gets_403(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    world.user = _user(OUTSIDER)
    response = world.send(method, url, body)
    assert response.status_code == 403
    assert response.json()["detail"] == (
        "You don't have permission to change the subject company of this practice"
    )
    world.doubles[name].assert_not_awaited()
    assert world.events == ["visible", "tx_enter", "lock", "visible", "tx_rollback"]


@pytest.mark.parametrize(
    ("email", "role"), [(CREATOR, "team"), (ASSIGNEE, "team"), (ADMIN, "admin")]
)
@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_creator_assignee_and_admin_may_write(
    world: World, email: str, role: str, method: str, url: str, body: Any, name: str
) -> None:
    world.user = _user(email, role)
    assert world.send(method, url, body).status_code == 200
    world.doubles[name].assert_awaited_once()


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_the_decision_is_taken_after_the_lock_and_before_the_service(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    assert world.send(method, url, body).status_code == 200
    assert world.events == [
        "visible",
        "tx_enter",
        "lock",
        "visible",
        f"service:{name}",
        "tx_commit",
    ]
    ((sql, args),) = world.conn.locks()
    assert args == ([7],) and sql.index("ORDER BY") < sql.index("FOR UPDATE")


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_404_when_the_practice_does_not_exist(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    world.conn.missing = {7}
    response = world.send(method, url, body)
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"
    world.doubles[name].assert_not_awaited()


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_a_404_from_the_recheck_under_the_lock_stops_before_the_service(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    async def gone(conn: Any, practice_id: int, user: dict) -> None:
        world.events.append("recheck")
        raise HTTPException(404, "Practice not found")

    with patch("backend.app.routers.crm_practices.require_visible_process", new=gone):
        response = world.send(method, url, body)
    assert response.status_code == 404
    assert world.events == ["visible", "tx_enter", "lock", "recheck", "tx_rollback"]
    world.doubles[name].assert_not_awaited()


# ------------------------------------------------------------------ 4. the refusals

CODES = {
    "set": ["practice_closed", "company_not_found", "company_not_linked"],
    "clear": ["practice_closed"],
}


@pytest.mark.parametrize(
    ("method", "url", "body", "name", "code"),
    [(m, u, b, n, c) for m, u, b, n in WRITES for c in CODES[n]],
)
def test_409_with_the_code_and_a_message_rolls_the_transaction_back(
    world: World, method: str, url: str, body: Any, name: str, code: str
) -> None:
    world.doubles[name].side_effect = SubjectRefused(code, f"message for {code}")
    response = world.send(method, url, body)
    assert response.status_code == 409
    assert response.json()["detail"] == {"code": code, "message": f"message for {code}"}
    assert world.events[-2:] == [f"service:{name}", "tx_rollback"]


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_404_when_the_service_finds_the_practice_gone(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    world.doubles[name].side_effect = SubjectRefused("practice_not_found", "Practice not found")
    response = world.send(method, url, body)
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"
    assert world.events[-2:] == [f"service:{name}", "tx_rollback"]


# ------------------------------------------------------------------ 5. one transaction


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_a_failure_after_the_lock_rolls_back_the_one_transaction_and_names_nothing(
    world: World,
    caplog: pytest.LogCaptureFixture,
    method: str,
    url: str,
    body: Any,
    name: str,
) -> None:
    world.doubles[name].side_effect = RuntimeError(f"boom {COMPANY} {CREATOR}")
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        response = world.send(method, url, body)
    assert response.status_code == 500
    assert world.events.count("tx_enter") == 1
    assert world.events.index("tx_enter") < world.events.index("lock")
    assert world.events[-2:] == [f"service:{name}", "tx_rollback"]
    assert COMPANY not in response.text and "example.test" not in response.text
    blob = "\n".join(r.getMessage() + repr(r.__dict__) for r in caplog.records)
    assert COMPANY not in blob and "example.test" not in blob


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_the_log_carries_the_practice_id_never_a_name(
    world: World,
    caplog: pytest.LogCaptureFixture,
    method: str,
    url: str,
    body: Any,
    name: str,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        assert world.send(method, url, body).status_code == 200
    blob = "\n".join(r.getMessage() + repr(r.__dict__) for r in caplog.records)
    messages = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    assert f"Practice 7 subject company {VERBS[name]}" in messages
    assert COMPANY not in blob and "example.test" not in blob
