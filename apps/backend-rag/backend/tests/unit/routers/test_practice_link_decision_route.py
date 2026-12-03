"""PUT and DELETE /api/crm/practices/{id}/leads-to/{link_id}/decision (D5b-A), and what the
read route hands to the service so that ``can_act`` and the writes cannot disagree.

The real router is mounted in a small app with a recording fake connection and the services
replaced by doubles: access, status codes, bodies and the transaction are exercised end to end.
The real tables are covered in backend/tests/db/test_link_decisions_pg.py. Names are invented.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.services.crm.service_links import LinkRefused

CREATOR = "creator@example.test"
ASSIGNEE = "assignee@example.test"
OUTSIDER = "outsider@example.test"
ADMIN = "boss@example.test"
URL = "/api/crm/practices/{}/leads-to/{}/decision"
READ = {"questions": [], "links": [], "closed": False, "can_act": True}
DENIAL = "You don't have permission to decide for this practice"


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
    def __init__(self) -> None:
        self.events: list[str] = []
        self.visible = True
        self.exists = True

    def transaction(self) -> FakeTransaction:
        return FakeTransaction(self.events)

    async def fetchval(self, sql: str, *args: Any) -> Any:
        if "FROM practices p WHERE p.id" in sql:
            self.events.append("visible")
            owners = args[1] if len(args) > 1 else None
            if owners is not None and not owners:
                return None
            return 1 if self.visible else None
        return None

    async def fetchrow(self, sql: str, *args: Any) -> Any:
        if "created_by, assigned_to" in sql:
            self.events.append("lock")
            if not self.exists:
                return None
            return {"id": 7, "created_by": CREATOR, "assigned_to": ASSIGNEE}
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
        self.user = {"id": "id-1", "email": CREATOR, "role": "team", "full_name": "Fixture"}
        self.auth_type: str | None = None
        self.decide = AsyncMock(return_value=None)
        self.clear = AsyncMock(return_value=None)
        self.read = AsyncMock(return_value=READ)

    async def _decide(self, *args: Any, **kwargs: Any) -> Any:
        self.conn.events.append("decide")
        return await self.decide(*args, **kwargs)

    async def _clear(self, *args: Any, **kwargs: Any) -> Any:
        self.conn.events.append("clear")
        return await self.clear(*args, **kwargs)

    async def _read(self, *args: Any, **kwargs: Any) -> Any:
        self.conn.events.append("read")
        return await self.read(*args, **kwargs)

    def call(self, method: str, body: Any = None, practice_id: int = 7, link_id: int = 3) -> Any:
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
        with (
            patch("backend.app.routers.crm_practices.decide_link", new=self._decide),
            patch("backend.app.routers.crm_practices.clear_decision", new=self._clear),
            patch("backend.app.routers.crm_practices.leads_to_for_practice", new=self._read),
        ):
            client = TestClient(app)
            url = URL.format(practice_id, link_id)
            if method == "put":
                return client.put(url, json={"state": "later"} if body is None else body)
            return client.delete(url)

    @property
    def services_called(self) -> bool:
        return bool(self.decide.await_count or self.clear.await_count or self.read.await_count)


@pytest.fixture
def world() -> World:
    return World()


def _user(email: str, role: str = "team") -> dict[str, Any]:
    return {"id": f"id-{email}", "email": email, "role": role, "full_name": "Fixture"}


METHODS = ["put", "delete"]


@pytest.mark.parametrize("method", METHODS)
def test_200_returns_the_read_computed_in_the_same_transaction(world: World, method) -> None:
    response = world.call(method)
    assert response.status_code == 200, response.text
    assert response.json() == READ
    events = world.conn.events
    # the entry dependency checks visibility, then the lock is taken before access is decided
    assert events[:4] == ["visible", "tx_enter", "lock", "visible"]
    assert events[-1] == "tx_commit"
    assert events.index("read") < events.index("tx_commit")
    assert events.index("decide" if method == "put" else "clear") < events.index("read")


def test_put_hands_the_service_the_state_the_reason_and_the_caller(world: World) -> None:
    world.call("put", {"state": "not_needed", "reason": "  Because  "})
    args = world.decide.await_args.args
    assert args[1:] == (7, 3, "not_needed", "  Because  ", CREATOR)


def test_put_without_a_reason_hands_none(world: World) -> None:
    world.call("put", {"state": "later"})
    assert world.decide.await_args.args[4] is None
    world.call("put", {"state": "later", "reason": None})
    assert world.decide.await_args.args[4] is None


def test_delete_hands_the_service_the_practice_and_the_link(world: World) -> None:
    world.call("delete")
    assert world.clear.await_args.args[1:] == (7, 3)


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("who,role", [(CREATOR, "team"), (ASSIGNEE, "team"), (ADMIN, "admin")])
def test_the_creator_the_assignee_and_an_admin_may_decide(world: World, method, who, role) -> None:
    world.user = _user(who, role)
    if role == "admin":
        world.conn.visible = True
    assert world.call(method).status_code == 200


@pytest.mark.parametrize("method", METHODS)
def test_a_person_who_is_none_of_them_gets_403_and_no_service_call(world: World, method) -> None:
    world.user = _user(OUTSIDER)
    response = world.call(method)
    assert response.status_code == 403
    assert response.json()["detail"] == DENIAL
    assert not world.services_called
    assert world.conn.events[-1] == "tx_rollback"


@pytest.mark.parametrize("method", METHODS)
def test_visibility_is_decided_after_the_lock_and_before_access(world: World, method) -> None:
    world.conn.visible = False
    response = world.call(method)
    assert response.status_code == 404
    assert not world.services_called


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("auth_type", ["api_key", "service_token", "unknown_channel"])
def test_a_request_that_is_not_a_human_session_gets_404(world: World, method, auth_type) -> None:
    world.auth_type = auth_type
    assert world.call(method).status_code == 404
    assert not world.services_called


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("role", ["client", "partner"])
def test_a_client_or_a_partner_role_gets_404(world: World, method, role) -> None:
    world.user = _user(CREATOR, role)
    assert world.call(method).status_code == 404
    assert not world.services_called


@pytest.mark.parametrize("method", METHODS)
def test_a_practice_that_does_not_exist_is_404_before_any_service(world: World, method) -> None:
    world.conn.exists = False
    response = world.call(method)
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"
    assert not world.services_called


@pytest.mark.parametrize("code", ["practice_closed", "link_not_available", "reason_required"])
def test_a_refusal_of_the_service_is_a_409_with_its_code_and_message(world: World, code) -> None:
    world.decide.side_effect = LinkRefused(code, f"message of {code}")
    response = world.call("put")
    assert response.status_code == 409
    assert response.json()["detail"] == {"code": code, "message": f"message of {code}"}
    assert world.conn.events[-1] == "tx_rollback"
    world.read.assert_not_awaited()


def test_a_practice_that_vanished_under_the_service_is_a_404(world: World) -> None:
    world.decide.side_effect = LinkRefused("practice_not_found", "Practice not found")
    response = world.call("put")
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"


@pytest.mark.parametrize(
    "body",
    [
        {"state": "maybe"},
        {"state": "LATER"},
        {},
        {"reason": "x"},
        {"state": "later", "extra": 1},
        {"state": "later", "reason": "x" * 501},
        {"state": "later", "reason": 5},
        {"state": None},
        [],
    ],
)
def test_a_malformed_body_is_422_and_nothing_runs(world: World, body) -> None:
    response = world.call("put", body)
    assert response.status_code == 422
    assert not world.services_called


def test_a_reason_of_exactly_500_characters_is_accepted(world: World) -> None:
    assert world.call("put", {"state": "later", "reason": "x" * 500}).status_code == 200


@pytest.mark.parametrize("method", METHODS)
def test_an_id_that_is_not_positive_is_422(world: World, method) -> None:
    assert world.call(method, practice_id=0).status_code == 422
    assert world.call(method, link_id=0).status_code == 422
    assert world.call(method, link_id=-1).status_code == 422
    assert not world.services_called


@pytest.mark.parametrize("method", METHODS)
def test_a_failure_of_a_service_is_an_error_that_names_nothing(
    world: World, method, caplog: pytest.LogCaptureFixture
) -> None:
    boom = RuntimeError("boom zz_secret member@example.test")
    world.decide.side_effect = boom
    world.clear.side_effect = boom
    with caplog.at_level(logging.DEBUG):
        response = world.call(method)
    assert response.status_code >= 500
    assert "zz_secret" not in response.text and "example.test" not in response.text
    assert "zz_secret" not in caplog.text and "example.test" not in caplog.text


@pytest.mark.parametrize("method", METHODS)
def test_nothing_is_logged_with_a_reason_or_an_email_on_success(
    world: World, method, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        world.call(method, {"state": "not_needed", "reason": "zz_private_reason"})
    assert "zz_private_reason" not in caplog.text and "example.test" not in caplog.text


def test_the_read_route_hands_the_service_the_access_rule_of_the_writes() -> None:
    from backend.app.routers.crm_practices import _may_decide_on

    admin = _may_decide_on(_user(ADMIN, "admin"))
    creator = _may_decide_on(_user(CREATOR))
    assignee = _may_decide_on(_user(ASSIGNEE))
    outsider = _may_decide_on(_user(OUTSIDER))
    assert admin(None, None) is True
    assert creator(CREATOR, None) is True and assignee(None, ASSIGNEE) is True
    assert outsider(CREATOR, ASSIGNEE) is False and outsider(None, None) is False
    assert creator(CREATOR.upper(), None) is True


def test_the_read_route_passes_that_rule_to_the_service(world: World) -> None:
    from backend.app.dependencies import get_current_user as dep

    world.user = _user(ASSIGNEE)
    from backend.app.routers.crm_practices import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[dep] = lambda: world.user
    app.dependency_overrides[get_database_pool] = lambda: FakePool(world.conn)
    with patch("backend.app.routers.crm_practices.leads_to_for_practice", new=world._read):
        response = TestClient(app).get("/api/crm/practices/7/leads-to")
    assert response.status_code == 200 and response.json() == READ
    can_act = world.read.await_args.kwargs["can_act"]
    assert can_act(None, ASSIGNEE) is True
    assert can_act(CREATOR, None) is False


@pytest.mark.parametrize("method", METHODS)
def test_a_link_id_larger_than_a_bigint_is_422_and_nothing_runs(world: World, method) -> None:
    assert world.call(method, link_id=2**63).status_code == 422
    assert not world.services_called
    assert world.call(method, link_id=2**63 - 1).status_code == 200


@pytest.mark.parametrize("reason", ["\x00", "text\x00more"])
def test_a_reason_with_a_nul_character_is_422_and_nothing_runs(world: World, reason: str) -> None:
    response = world.call("put", {"state": "later", "reason": reason})
    assert response.status_code == 422
    assert not world.services_called


@pytest.fixture
def no_global_admins(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.app.utils import client_pools, crm_utils

    monkeypatch.setattr(crm_utils, "_settings_admin_emails", lambda: frozenset())
    # No client pool either: one validated by an earlier test would make its members owners.
    monkeypatch.setattr(client_pools, "_VALIDATED", None)


@pytest.mark.asyncio
async def test_locked_with_owners_reads_once_and_yields_the_checked_scope(no_global_admins) -> None:
    from backend.app.routers import crm_practices

    conn = FakeConn()
    caller = _user("zz-caller@example.test")
    row = {"id": 7, "created_by": caller["email"], "assigned_to": None}
    conn.fetchrow = AsyncMock(return_value=row)
    reader = AsyncMock(side_effect=[["zz-first@example.test"], ["zz-second@example.test"]])
    check = AsyncMock()
    with (
        patch.object(crm_practices, "process_assignees", reader),
        patch.object(crm_practices, "require_visible_process", check),
    ):
        async with crm_practices._practice_locked_with_owners(
            conn, 7, caller, caller, DENIAL
        ) as got:
            assert got == (row, ["zz-first@example.test"])
    reader.assert_awaited_once_with(conn, caller)
    check.assert_awaited_once_with(conn, 7, caller, owners=["zz-first@example.test"])


@pytest.mark.asyncio
async def test_locked_with_owners_missing_before_reads() -> None:
    from fastapi import HTTPException

    from backend.app.routers import crm_practices

    conn = FakeConn()
    conn.exists = False
    user = _user("zz-caller@example.test")
    reader, check = AsyncMock(), AsyncMock()
    with (
        patch.object(crm_practices, "process_assignees", reader),
        patch.object(crm_practices, "require_visible_process", check),
        pytest.raises(HTTPException) as exc,
    ):
        async with crm_practices._practice_locked_with_owners(conn, 7, user, user, DENIAL):
            pytest.fail("missing practice entered block")
    assert exc.value.status_code == 404
    reader.assert_not_awaited()
    check.assert_not_awaited()


@pytest.mark.asyncio
async def test_locked_with_owners_uses_session_for_visibility_caller_for_ownership(
    no_global_admins,
) -> None:
    from fastapi import HTTPException

    from backend.app.routers import crm_practices

    conn = FakeConn()
    caller = _user("zz-caller@example.test")
    session = _user("zz-session@example.test")
    row = {"id": 7, "created_by": caller["email"], "assigned_to": None}
    conn.fetchrow = AsyncMock(return_value=row)
    reader = AsyncMock(return_value=["zz-first@example.test"])
    check = AsyncMock()
    with (
        patch.object(crm_practices, "process_assignees", reader),
        patch.object(crm_practices, "require_visible_process", check),
    ):
        async with crm_practices._practice_locked_with_owners(conn, 7, caller, session, DENIAL):
            pass
        reader.assert_awaited_once_with(conn, session)
        check.assert_awaited_once_with(conn, 7, session, owners=["zz-first@example.test"])
        with pytest.raises(HTTPException) as exc:
            async with crm_practices._practice_locked_with_owners(conn, 7, session, caller, DENIAL):
                pytest.fail("non-owner entered block")
        assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_locked_for_write_yields_row_and_reads_once(no_global_admins) -> None:
    from backend.app.routers import crm_practices

    conn = FakeConn()
    caller = _user("zz-caller@example.test")
    row = {"id": 7, "created_by": caller["email"], "assigned_to": None}
    conn.fetchrow = AsyncMock(return_value=row)
    reader = AsyncMock(return_value=None)
    with (
        patch.object(crm_practices, "process_assignees", reader),
        patch.object(crm_practices, "require_visible_process", AsyncMock()),
    ):
        async with crm_practices._practice_locked_for_write(conn, 7, caller, caller, DENIAL) as got:
            assert got is row
    reader.assert_awaited_once_with(conn, caller)


@pytest.mark.asyncio
async def test_locked_for_write_decides_ownership_by_the_caller(no_global_admins) -> None:
    from fastapi import HTTPException

    from backend.app.routers import crm_practices

    conn = FakeConn()
    caller = _user("zz-caller@example.test")
    session = _user("zz-session@example.test")
    row = {"id": 7, "created_by": caller["email"], "assigned_to": None}
    conn.fetchrow = AsyncMock(return_value=row)
    reader = AsyncMock(return_value=["zz-first@example.test"])
    check = AsyncMock()
    with (
        patch.object(crm_practices, "process_assignees", reader),
        patch.object(crm_practices, "require_visible_process", check),
    ):
        async with crm_practices._practice_locked_for_write(
            conn, 7, caller, session, DENIAL
        ) as got:
            assert got is row
        reader.assert_awaited_once_with(conn, session)
        check.assert_awaited_once_with(conn, 7, session, owners=["zz-first@example.test"])
        with pytest.raises(HTTPException) as exc:
            async with crm_practices._practice_locked_for_write(conn, 7, session, caller, DENIAL):
                pytest.fail("non-owner entered block")
        assert exc.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("method", METHODS)
async def test_decision_reads_assignees_once_for_viewer(method, no_global_admins) -> None:
    from backend.app.deps import process_access
    from backend.app.routers import crm_practices

    conn = FakeConn()
    caller = _user("zz-caller@example.test")
    conn.fetchrow = AsyncMock(
        return_value={"id": 7, "created_by": caller["email"], "assigned_to": None}
    )
    reader = AsyncMock(side_effect=[["zz-first@example.test"], ["zz-second@example.test"]])
    service = AsyncMock(return_value=READ)
    with (
        patch.object(crm_practices, "process_assignees", reader),
        patch.object(process_access, "process_assignees", reader),
        patch.object(crm_practices, "decide_link", AsyncMock()),
        patch.object(crm_practices, "clear_decision", AsyncMock()),
        patch.object(crm_practices, "leads_to_for_practice", service),
    ):
        if method == "put":
            await crm_practices.put_practice_link_decision(
                7, 3, crm_practices.LinkDecision(state="later"), caller, caller, FakePool(conn)
            )
        else:
            await crm_practices.delete_practice_link_decision(7, 3, caller, caller, FakePool(conn))
    reader.assert_awaited_once_with(conn, caller)
    assert service.await_args.kwargs["viewer"].owners == ["zz-first@example.test"]


@pytest.mark.asyncio
@pytest.mark.parametrize("method", METHODS)
async def test_decision_reads_as_session_but_acts_as_caller(method, no_global_admins) -> None:
    from backend.app.routers import crm_practices

    conn = FakeConn()
    caller = _user("zz-caller@example.test")
    session = _user("zz-session@example.test")
    conn.fetchrow = AsyncMock(
        return_value={"id": 7, "created_by": caller["email"], "assigned_to": None}
    )
    reader = AsyncMock(return_value=[session["email"]])
    service = AsyncMock(return_value=READ)
    with (
        patch.object(crm_practices, "process_assignees", reader),
        patch.object(crm_practices, "require_visible_process", AsyncMock()),
        patch.object(crm_practices, "decide_link", AsyncMock()),
        patch.object(crm_practices, "clear_decision", AsyncMock()),
        patch.object(crm_practices, "leads_to_for_practice", service),
    ):
        if method == "put":
            await crm_practices.put_practice_link_decision(
                7, 3, crm_practices.LinkDecision(state="later"), caller, session, FakePool(conn)
            )
        else:
            await crm_practices.delete_practice_link_decision(7, 3, caller, session, FakePool(conn))
    reader.assert_awaited_once_with(conn, session)
    viewer = service.await_args.kwargs["viewer"]
    can_act = service.await_args.kwargs["can_act"]
    assert viewer.can_change(caller["email"], None) is True
    assert viewer.can_change(session["email"], None) is False
    assert can_act(caller["email"], None) is True
    assert can_act(session["email"], None) is False
