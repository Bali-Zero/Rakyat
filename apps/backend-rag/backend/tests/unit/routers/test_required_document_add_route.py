"""POST /api/crm/practices/{id}/required-documents: the hand add of a slot, order of its steps.

The real router is mounted in a small app with a recording fake connection. What is pinned here is
the ORDER (the practice is locked inside one transaction before anything is decided; the log line
and the cache come after the commit) and the refusals. The real tables, the lock and the
deadlock are covered in backend/tests/db/test_situation_write_pg.py. Names are invented.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool

CREATOR = "creator@example.test"
ASSIGNEE = "assignee@example.test"
OUTSIDER = "outsider@example.test"
ADMIN = "boss@example.test"
WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
URL = "/api/crm/practices/{}/required-documents"
BODY = {"document_type": "zz_doc", "document_label": "Zz Label", "description": "Zz text"}


class FakeTransaction:
    """Records when the OUTER transaction is entered and left, and whether it ended on an error."""

    def __init__(self, conn: FakeConn) -> None:
        self.conn = conn

    async def __aenter__(self) -> FakeTransaction:
        if self.conn.tx_depth == 0:
            self.conn.events.append("tx_enter")
        self.conn.tx_depth += 1
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.conn.tx_depth -= 1
        if self.conn.tx_depth == 0:
            self.conn.events.append("tx_rollback" if exc_type else "tx_commit")
        return False


class FakeConn:
    def __init__(self) -> None:
        self.queries: list[tuple[str, tuple]] = []
        self.events: list[str] = []
        self.tx_depth = 0
        self.visible = True
        self.exists = True
        self.duplicate = False

    def transaction(self) -> FakeTransaction:
        return FakeTransaction(self)

    def sql_like(self, fragment: str) -> list[tuple[str, tuple]]:
        return [q for q in self.queries if fragment in q[0]]

    async def fetchval(self, sql: str, *args: Any) -> Any:
        self.queries.append((sql, args))
        if "FROM practices p WHERE p.id" in sql:
            self.events.append("visible")
            owners = args[1] if len(args) > 1 else None
            if owners is not None and not owners:
                return None
            return 1 if self.visible else None
        return None

    async def fetchrow(self, sql: str, *args: Any) -> Any:
        self.queries.append((sql, args))
        if "created_by, assigned_to" in sql:
            self.events.append("lock" if "FOR UPDATE" in sql else "read")
            if not self.exists:
                return None
            return {"id": 7, "created_by": CREATOR, "assigned_to": ASSIGNEE}
        if "INSERT INTO practice_required_documents" in sql:
            self.events.append("insert")
            if self.duplicate:
                return None
            return {
                "id": 55,
                "practice_id": args[0],
                "document_type": args[1],
                "document_label": args[2],
                "description": args[3],
                "is_required": args[4],
                "uploaded_by_client": False,
                "uploaded_file_id": None,
                "uploaded_at": None,
                "client_notes": None,
                "team_member_notes": None,
                "status": "pending",
                "created_at": WHEN,
                "updated_at": WHEN,
            }
        return None

    async def execute(self, sql: str, *args: Any) -> str:
        self.queries.append((sql, args))
        if "UPDATE practices" in sql:
            self.events.append("update_practice")
        return "OK"

    async def fetch(self, sql: str, *args: Any) -> list:
        self.queries.append((sql, args))
        return []


class FakePool:
    def __init__(self, conn: FakeConn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


def _user(email: str, role: str = "team") -> dict[str, Any]:
    return {"id": f"id-{email}", "email": email, "role": role, "full_name": "Fixture"}


class World:
    def __init__(self) -> None:
        self.conn = FakeConn()
        self.user = _user(CREATOR)
        self.cache = AsyncMock()
        self.auth_type: str | None = None

    def post(self, body: dict[str, Any] | None = None, practice_id: int = 7) -> Any:
        from backend.app.routers import crm_practices

        app = FastAPI()
        app.include_router(crm_practices.router)
        if self.auth_type is not None:

            @app.middleware("http")
            async def _channel(request: Request, call_next):
                request.state.auth_type = self.auth_type
                return await call_next(request)

        app.dependency_overrides[get_current_user] = lambda: self.user
        app.dependency_overrides[get_database_pool] = lambda: FakePool(self.conn)

        async def cache(*args: Any, **kwargs: Any) -> Any:
            self.conn.events.append("cache")
            return await self.cache(*args, **kwargs)

        real_info = crm_practices.logger.info

        def info(message: str, *args: Any, **kwargs: Any) -> None:
            if "Added required document" in str(message):
                self.conn.events.append("log")
            real_info(message, *args, **kwargs)

        with (
            patch("backend.app.routers.crm_practices.invalidate_cache", new=cache),
            patch.object(crm_practices.logger, "info", new=info),
        ):
            return TestClient(app).post(
                URL.format(practice_id), json=BODY if body is None else body
            )


@pytest.fixture
def world() -> World:
    return World()


def test_200_returns_the_slot_the_caller_described(world: World) -> None:
    response = world.post()
    assert response.status_code == 200, response.text
    out = response.json()
    assert out["document_type"] == "zz_doc" and out["document_label"] == "Zz Label"
    assert out["description"] == "Zz text" and out["practice_id"] == 7
    assert "client_notification_sent = FALSE" in world.conn.sql_like("UPDATE practices")[0][0]
    world.cache.assert_awaited_once_with("zantara:crm_practices_stats:*")


def test_the_insert_statement_is_do_nothing_and_never_do_update(world: World) -> None:
    world.post()
    (insert, _) = world.conn.sql_like("INSERT INTO practice_required_documents")[0]
    assert "DO NOTHING" in insert and "DO UPDATE" not in insert


def test_the_practice_is_locked_inside_a_transaction_before_anything_is_decided(
    world: World,
) -> None:
    assert world.post().status_code == 200
    # entry dependency (visible), then: transaction, lock, visibility again, insert, practice
    # update, commit, and only then the log line and the cache.
    assert world.conn.events == [
        "visible",
        "tx_enter",
        "lock",
        "visible",
        "insert",
        "update_practice",
        "tx_commit",
        "log",
        "cache",
    ]
    lock = world.conn.sql_like("created_by, assigned_to")
    assert len(lock) == 1 and "FOR UPDATE" in lock[0][0] and lock[0][1] == (7,)


def test_the_ownership_is_decided_on_the_row_read_under_the_lock(world: World) -> None:
    world.user = _user(OUTSIDER)
    assert world.post().status_code == 403
    assert world.conn.events == ["visible", "tx_enter", "lock", "visible", "tx_rollback"]
    assert world.conn.sql_like("INSERT") == [] and world.conn.sql_like("UPDATE practices") == []
    world.cache.assert_not_awaited()


def test_the_visibility_is_asked_again_on_the_same_connection_with_the_session_user(
    world: World,
) -> None:
    seen: list[tuple[Any, int, dict]] = []

    async def spy(conn: Any, practice_id: int, user: dict, *, owners: Any) -> None:
        seen.append((conn, practice_id, user))
        world.conn.events.append("recheck")

    world.auth_type = "jwt_header"
    with patch("backend.app.routers.crm_practices.require_visible_process", new=spy):
        assert world.post().status_code == 200
    assert len(seen) == 1
    conn, practice_id, user = seen[0]
    assert conn is world.conn and practice_id == 7
    assert user["email"] == CREATOR and user["auth_method"] == "jwt_header"
    order = [world.conn.events.index(name) for name in ("lock", "recheck", "insert")]
    assert order == sorted(order)


def test_a_404_from_the_recheck_under_the_lock_stops_before_any_write(world: World) -> None:
    async def gone(conn: Any, practice_id: int, user: dict, *, owners: Any) -> None:
        world.conn.events.append("recheck")
        raise HTTPException(404, "Practice not found")

    with patch("backend.app.routers.crm_practices.require_visible_process", new=gone):
        response = world.post()
    assert response.status_code == 404
    assert world.conn.events == ["visible", "tx_enter", "lock", "recheck", "tx_rollback"]
    assert world.conn.sql_like("INSERT") == []
    world.cache.assert_not_awaited()


def test_a_practice_that_does_not_exist_is_404_and_nothing_is_written(world: World) -> None:
    world.conn.exists = False
    response = world.post()
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"
    assert world.conn.sql_like("INSERT") == [] and world.conn.sql_like("UPDATE practices") == []


def test_a_key_that_exists_is_409_already_on_practice_and_writes_nothing_more(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.conn.duplicate = True
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        response = world.post()
    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "already_on_practice",
        "message": "This document is already on this practice.",
    }
    assert world.conn.events[-2:] == ["insert", "tx_rollback"]
    assert world.conn.sql_like("UPDATE practices") == []
    assert "log" not in world.conn.events and "cache" not in world.conn.events
    world.cache.assert_not_awaited()
    assert not any("Added required document" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("role", ["client", "partner"])
def test_a_client_or_a_partner_role_gets_404_and_nothing_is_written(
    world: World, role: str
) -> None:
    world.user = _user(CREATOR, role)
    assert world.post().status_code == 404
    assert world.conn.sql_like("INSERT") == []


def test_the_log_line_names_the_practice_and_comes_after_the_commit(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        assert world.post().status_code == 200
    logged = [r for r in caplog.records if "Added required document" in r.getMessage()]
    assert len(logged) == 1
    assert "practice 7" in logged[0].getMessage() and logged[0].practice_id == 7
    assert "zz_doc" not in logged[0].getMessage()
    events = world.conn.events
    assert events.index("tx_commit") < events.index("log") < events.index("cache")


@pytest.mark.parametrize(
    ("email", "role"), [(CREATOR, "team"), (ASSIGNEE, "team"), (ADMIN, "admin")]
)
def test_creator_assignee_and_admin_may_add(world: World, email: str, role: str) -> None:
    world.user = _user(email, role)
    assert world.post().status_code == 200
