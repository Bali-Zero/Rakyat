"""The four routes of the case of a practice (D3a): GET, POST, DELETE on /{id}/case and POST
/{id}/case/decline.

The real router is mounted in a small app with a recording fake connection and the service functions
replaced by doubles: the order of the writes (transaction, locks in ascending id order, visibility
asked again, ownership on the locked rows, then the service), each status code and body shape, the
two body forms and what is logged are exercised end to end. The real tables are covered in
backend/tests/db/test_practice_cases_pg.py and the concurrency file next to it. Names and addresses
are invented.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.services.crm.practice_cases import CaseRefused

CREATOR = "creator@example.test"
ASSIGNEE = "assignee@example.test"
OUTSIDER = "outsider@example.test"
ADMIN = "boss@example.test"
TITLE = "zz_secret_title"
PATH = "/api/crm/practices/7/case"
READ = {
    "case": {
        "id": 4,
        "title": TITLE,
        "done": 0,
        "total": 2,
        "members": [{"practice_id": 7}, {"practice_id": 3}],
    },
    "proposal": None,
}
LEFT = {"left": True, "case_deleted": False}
DECLINED = {"declined": True}
SERVICES = {
    "read": "case_of_practice",
    "create": "create_case",
    "join": "join_case",
    "leave": "leave_case",
    "decline": "decline_case",
}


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
        self.auth_type: str | None = None
        self.doubles = {
            "read": AsyncMock(return_value=READ),
            "create": AsyncMock(return_value=READ),
            "join": AsyncMock(return_value=READ),
            "leave": AsyncMock(return_value=LEFT),
            "decline": AsyncMock(return_value=DECLINED),
        }
        self.cache = AsyncMock()

    def _wrap(self, name: str):
        async def call(*args: Any, **kwargs: Any) -> Any:
            self.events.append(f"service:{name}")
            return await self.doubles[name](*args, **kwargs)

        return call

    def send(self, method: str, url: str = PATH, body: Any = None) -> Any:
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
        patches = [
            patch(f"backend.app.routers.crm_practices.{target}", new=self._wrap(name))
            for name, target in SERVICES.items()
        ]
        patches.append(patch("backend.app.routers.crm_practices.invalidate_cache", new=self.cache))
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


CREATE = {"title": TITLE, "practice_ids": [5, 3]}
JOIN = {"case_id": 4}
WRITES = [
    ("POST", PATH, CREATE, "create"),
    ("POST", PATH, JOIN, "join"),
    ("DELETE", PATH, None, "leave"),
    ("POST", PATH + "/decline", None, "decline"),
]


# ------------------------------------------------------------------ the read


def test_get_answers_the_read_and_asks_for_it_with_the_viewer(world: World) -> None:
    response = world.send("GET")
    assert response.status_code == 200 and response.json() == READ
    assert world.events == ["visible", "visible", "service:read"]
    args = world.doubles["read"].await_args.args
    assert args[1] == 7 and args[2].owners == [CREATOR]
    assert world.cache.await_count == 0


def test_get_asks_visibility_again_on_its_own_connection_before_the_read(world: World) -> None:
    seen: list[tuple[Any, int, dict]] = []

    async def spy(conn: Any, practice_id: int, user: dict, *, owners: Any) -> None:
        seen.append((conn, practice_id, user))
        world.events.append("recheck")

    world.auth_type = "jwt_header"
    with patch("backend.app.routers.crm_practices.require_visible_process", new=spy):
        assert world.send("GET").status_code == 200
    ((conn, practice_id, user),) = seen
    assert conn is world.conn and practice_id == 7 and user["auth_method"] == "jwt_header"
    assert world.events.index("recheck") < world.events.index("service:read")


def test_get_answers_the_same_404_when_the_second_visibility_check_fails(world: World) -> None:
    async def gone(conn: Any, practice_id: int, user: dict, *, owners: Any) -> None:
        world.events.append("recheck")
        raise HTTPException(404, "Practice not found")

    with patch("backend.app.routers.crm_practices.require_visible_process", new=gone):
        response = world.send("GET")
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"
    assert world.events == ["visible", "recheck"]
    world.doubles["read"].assert_not_awaited()


def test_get_is_a_404_when_the_service_finds_no_practice(world: World) -> None:
    world.doubles["read"].return_value = None
    response = world.send("GET")
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"


def test_get_is_open_to_a_member_who_can_see_but_does_not_own_the_practice(world: World) -> None:
    world.user = _user(OUTSIDER)
    assert world.send("GET").status_code == 200
    viewer = world.doubles["read"].await_args.args[2]
    assert viewer.can_change(OUTSIDER, None) is True
    assert viewer.can_change(CREATOR, ASSIGNEE) is False


@pytest.mark.parametrize(("method", "url", "body", "name"), [("GET", PATH, None, "read"), *WRITES])
def test_a_member_who_cannot_see_the_practice_gets_404_from_every_route(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    world.conn.visible = False
    assert world.send(method, url, body).status_code == 404
    world.doubles[name].assert_not_awaited()
    assert world.events == ["visible"]


@pytest.mark.parametrize("role", ["client", "partner"])
@pytest.mark.parametrize(("method", "url", "body", "name"), [("GET", PATH, None, "read"), *WRITES])
def test_a_client_or_a_partner_role_gets_404_from_every_route(
    world: World, role: str, method: str, url: str, body: Any, name: str
) -> None:
    world.user = _user(CREATOR, role)
    assert world.send(method, url, body).status_code == 404
    world.doubles[name].assert_not_awaited()


@pytest.mark.parametrize("auth_type", ["api_key", "service_token", "unknown_channel"])
@pytest.mark.parametrize(("method", "url", "body", "name"), [("GET", PATH, None, "read"), *WRITES])
def test_a_request_that_is_not_a_human_session_gets_404_from_every_route(
    world: World, auth_type: str, method: str, url: str, body: Any, name: str
) -> None:
    world.auth_type = auth_type
    assert world.send(method, url, body).status_code == 404
    world.doubles[name].assert_not_awaited()


# ------------------------------------------------------------------ the writes


def test_create_answers_200_with_the_read_and_hands_the_service_what_it_needs(
    world: World,
) -> None:
    response = world.send("POST", body=CREATE)
    assert response.status_code == 200 and response.json() == READ
    conn, practice, title, others, actor, viewer = world.doubles["create"].await_args.args
    assert (conn, practice, title, others, actor) == (world.conn, 7, TITLE, [5, 3], CREATOR)
    assert viewer.owners == [CREATOR]
    world.cache.assert_not_awaited()


def test_the_title_is_trimmed_before_the_service_sees_it(world: World) -> None:
    assert (
        world.send("POST", body={"title": "  Family move  ", "practice_ids": [3]}).status_code
        == 200
    )
    assert world.doubles["create"].await_args.args[2] == "Family move"


def test_join_answers_200_with_the_read(world: World) -> None:
    response = world.send("POST", body=JOIN)
    assert response.status_code == 200 and response.json() == READ
    assert world.doubles["join"].await_args.args[1:4] == (7, 4, CREATOR)
    world.doubles["create"].assert_not_awaited()


def test_delete_answers_what_the_service_answers(world: World) -> None:
    response = world.send("DELETE")
    assert response.status_code == 200 and response.json() == {"left": True}
    assert world.doubles["leave"].await_args.args[1:] == (7,)


def test_decline_answers_what_the_service_answers(world: World) -> None:
    response = world.send("POST", PATH + "/decline")
    assert response.status_code == 200 and response.json() == DECLINED
    assert world.doubles["decline"].await_args.args[1:] == (7, CREATOR)


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"title": TITLE},
        {"practice_ids": [3]},
        {"title": TITLE, "practice_ids": [3], "case_id": 4},
        {"case_id": 4, "title": TITLE},
        {"case_id": 4, "practice_ids": [3]},
        {"case_id": 0},
        {"case_id": 4, "other": 1},
        {"title": "", "practice_ids": [3]},
        {"title": "   ", "practice_ids": [3]},
        {"title": "x" * 121, "practice_ids": [3]},
        {"title": TITLE, "practice_ids": []},
        {"title": TITLE, "practice_ids": list(range(1, 22))},
        {"title": TITLE, "practice_ids": [0]},
        {"title": TITLE, "practice_ids": [2_147_483_648]},
        {"title": TITLE, "practice_ids": ["a"]},
        {"title": 3, "practice_ids": [3]},
    ],
)
def test_422_unless_the_body_is_exactly_one_of_the_two_forms(world: World, body: Any) -> None:
    assert world.send("POST", body=body).status_code == 422
    for name in ("create", "join"):
        world.doubles[name].assert_not_awaited()
    assert "tx_enter" not in world.events


def test_the_longest_title_and_twenty_others_are_accepted(world: World) -> None:
    body = {"title": "x" * 120, "practice_ids": list(range(8, 28))}
    assert world.send("POST", body=body).status_code == 200


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_a_member_who_can_see_but_neither_created_nor_is_assigned_gets_403(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    world.user = _user(OUTSIDER)
    assert world.send(method, url, body).status_code == 403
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
def test_404_when_the_practice_does_not_exist(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    world.conn.missing = {7}
    response = world.send(method, url, body)
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"
    world.doubles[name].assert_not_awaited()


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_404_when_the_service_finds_the_practice_gone(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    world.doubles[name].side_effect = CaseRefused("practice_not_found", "Practice not found")
    response = world.send(method, url, body)
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"
    assert world.events[-2:] == [f"service:{name}", "tx_rollback"]


CODES = {
    "create": ["practice_closed", "already_in_a_case", "not_available"],
    "join": ["practice_closed", "already_in_a_case", "case_not_available"],
    "leave": ["not_in_a_case"],
    "decline": ["practice_closed", "already_in_a_case"],
}


@pytest.mark.parametrize(
    ("method", "url", "body", "name", "code"),
    [(m, u, b, n, c) for m, u, b, n in WRITES for c in CODES[n]],
)
def test_409_with_the_code_and_a_message_rolls_the_transaction_back(
    world: World, method: str, url: str, body: Any, name: str, code: str
) -> None:
    world.doubles[name].side_effect = CaseRefused(code, f"message for {code}")
    response = world.send(method, url, body)
    assert response.status_code == 409
    assert response.json()["detail"] == {"code": code, "message": f"message for {code}"}
    assert world.events[-2:] == [f"service:{name}", "tx_rollback"]
    world.cache.assert_not_awaited()


# ------------------------------------------------------------------ the order


def test_the_practices_are_locked_in_ascending_id_order_inside_a_transaction(world: World) -> None:
    assert world.send("POST", body={"title": TITLE, "practice_ids": [9, 3, 12]}).status_code == 200
    # entry dependency (visible), then: transaction, lock, visibility again, service, commit
    assert world.events == [
        "visible",
        "tx_enter",
        "lock",
        "visible",
        "service:create",
        "tx_commit",
    ]
    (lock,) = world.conn.locks()
    sql, args = lock
    assert args == ([3, 7, 9, 12],)
    assert sql.index("ORDER BY") < sql.index("FOR UPDATE")


@pytest.mark.parametrize(("method", "url", "body"), [w[:3] for w in WRITES if w[3] != "create"])
def test_a_write_on_one_practice_locks_that_one_practice(
    world: World, method: str, url: str, body: Any
) -> None:
    assert world.send(method, url, body).status_code == 200
    assert [args for _sql, args in world.conn.locks()] == [([7],)]


def test_the_ownership_is_decided_on_the_row_read_under_the_lock(world: World) -> None:
    world.user = _user(OUTSIDER)
    assert world.send("POST", body=CREATE).status_code == 403
    assert world.events.index("lock") < world.events.index("tx_rollback")
    assert "service:create" not in world.events


def test_the_visibility_is_asked_again_on_the_same_connection_with_the_session_user(
    world: World,
) -> None:
    seen: list[tuple[Any, int, dict]] = []

    async def spy(conn: Any, practice_id: int, user: dict, *, owners: Any) -> None:
        seen.append((conn, practice_id, user))
        world.events.append("recheck")

    world.auth_type = "jwt_header"
    with patch("backend.app.routers.crm_practices.require_visible_process", new=spy):
        assert world.send("POST", body=CREATE).status_code == 200
    assert len(seen) == 1
    conn, practice_id, user = seen[0]
    assert conn is world.conn and practice_id == 7
    assert user["email"] == CREATOR and user["auth_method"] == "jwt_header"
    order = [world.events.index(name) for name in ("lock", "recheck", "service:create")]
    assert order == sorted(order)


def test_a_404_from_the_recheck_under_the_lock_stops_before_the_service(world: World) -> None:
    async def gone(conn: Any, practice_id: int, user: dict, *, owners: Any) -> None:
        world.events.append("recheck")
        raise HTTPException(404, "Practice not found")

    with patch("backend.app.routers.crm_practices.require_visible_process", new=gone):
        response = world.send("POST", body=CREATE)
    assert response.status_code == 404
    assert world.events == ["visible", "tx_enter", "lock", "recheck", "tx_rollback"]
    world.doubles["create"].assert_not_awaited()


# ------------------------------------------------------------------ what is logged


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_the_log_carries_ids_and_counts_never_the_title_or_a_name(
    world: World, caplog: pytest.LogCaptureFixture, method: str, url: str, body: Any, name: str
) -> None:
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        assert world.send(method, url, body).status_code == 200
    blob = "\n".join(r.getMessage() + repr(r.__dict__) for r in caplog.records)
    assert TITLE not in blob and "example.test" not in blob
    assert "Practice 7" in blob


def test_a_create_logs_the_case_id_and_the_member_count(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        assert world.send("POST", body=CREATE).status_code == 200
    messages = [r.getMessage() for r in caplog.records]
    assert "Practice 7 made case 4: 2 members" in messages


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_a_failure_of_the_service_is_a_500_that_names_nothing(
    world: World, caplog: pytest.LogCaptureFixture, method: str, url: str, body: Any, name: str
) -> None:
    world.doubles[name].side_effect = RuntimeError(f"boom {TITLE} {CREATOR}")
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        response = world.send(method, url, body)
    assert response.status_code == 500
    assert TITLE not in response.text and "example.test" not in response.text
    blob = "\n".join(r.getMessage() + repr(r.__dict__) for r in caplog.records)
    assert TITLE not in blob and "example.test" not in blob


def test_the_stats_cache_is_never_touched(world: World) -> None:
    for method, url, body, _name in WRITES:
        assert world.send(method, url, body).status_code == 200
    world.cache.assert_not_awaited()


@pytest.mark.asyncio
async def test_case_write_uses_one_assignee_read_for_visibility_and_viewer() -> None:
    from backend.app.routers import crm_practices

    conn = FakeConn([])
    user = _user(CREATOR)
    owners = AsyncMock(side_effect=[["zz-first@example.test"], ["zz-second@example.test"]])
    visible = AsyncMock()
    with (
        patch.object(crm_practices, "process_assignees", owners),
        patch.object(crm_practices, "require_visible_process", visible),
    ):
        viewer = await crm_practices._lock_for_case_write(conn, 7, [7], user, user)
    owners.assert_awaited_once_with(conn, user)
    visible.assert_awaited_once_with(conn, 7, user, owners=["zz-first@example.test"])
    assert viewer.owners == ["zz-first@example.test"]


@pytest.mark.asyncio
async def test_case_write_reads_no_assignee_for_a_practice_that_is_gone() -> None:
    from backend.app.routers import crm_practices

    user = _user(CREATOR)
    owners = AsyncMock(return_value=None)
    visible = AsyncMock()
    with (
        patch.object(crm_practices, "lock_practices", AsyncMock(return_value={})),
        patch.object(crm_practices, "process_assignees", owners),
        patch.object(crm_practices, "require_visible_process", visible),
        pytest.raises(HTTPException) as exc,
    ):
        await crm_practices._lock_for_case_write(FakeConn([]), 7, [7], user, user)
    assert exc.value.status_code == 404
    owners.assert_not_awaited()
    visible.assert_not_awaited()


@pytest.mark.asyncio
async def test_case_read_uses_one_assignee_read_for_visibility_and_viewer() -> None:
    from backend.app.routers import crm_practices

    conn = FakeConn([])
    user = _user(CREATOR)
    owners = AsyncMock(side_effect=[["zz-first@example.test"], ["zz-second@example.test"]])
    visible = AsyncMock()
    service = AsyncMock(return_value=READ)
    with (
        patch.object(crm_practices, "process_assignees", owners),
        patch.object(crm_practices, "require_visible_process", visible),
        patch.object(crm_practices, "case_of_practice", service),
    ):
        await crm_practices.get_practice_case(7, user, user, FakePool(conn))
    owners.assert_awaited_once_with(conn, user)
    visible.assert_awaited_once_with(conn, 7, user, owners=["zz-first@example.test"])
    assert service.await_args.args[2].owners == ["zz-first@example.test"]


SESSION = "zz-session@example.test"


@pytest.mark.asyncio
async def test_case_write_reads_and_checks_as_the_session_and_decides_as_the_caller() -> None:
    from backend.app.routers import crm_practices

    conn = FakeConn([])
    caller, session = _user(CREATOR), _user(SESSION)
    owners = AsyncMock(return_value=[SESSION])
    visible = AsyncMock()
    with (
        patch.object(crm_practices, "process_assignees", owners),
        patch.object(crm_practices, "require_visible_process", visible),
    ):
        viewer = await crm_practices._lock_for_case_write(conn, 7, [7], caller, session)
    owners.assert_awaited_once_with(conn, session)
    visible.assert_awaited_once_with(conn, 7, session, owners=[SESSION])
    # The locked practice was created by the caller: a 403 here means the session decided.
    assert viewer.can_change(CREATOR, None) is True
    assert viewer.can_change(SESSION, None) is False


@pytest.mark.asyncio
async def test_case_read_reads_and_checks_as_the_session_and_its_viewer_is_the_callers() -> None:
    from backend.app.routers import crm_practices

    conn = FakeConn([])
    caller, session = _user(CREATOR), _user(SESSION)
    owners = AsyncMock(return_value=[SESSION])
    visible = AsyncMock()
    service = AsyncMock(return_value=READ)
    with (
        patch.object(crm_practices, "process_assignees", owners),
        patch.object(crm_practices, "require_visible_process", visible),
        patch.object(crm_practices, "case_of_practice", service),
    ):
        await crm_practices.get_practice_case(7, caller, session, FakePool(conn))
    owners.assert_awaited_once_with(conn, session)
    visible.assert_awaited_once_with(conn, 7, session, owners=[SESSION])
    viewer = service.await_args.args[2]
    assert viewer.can_change(CREATOR, None) is True
    assert viewer.can_change(SESSION, None) is False
