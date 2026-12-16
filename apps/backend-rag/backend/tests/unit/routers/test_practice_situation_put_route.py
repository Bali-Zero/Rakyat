"""PUT /api/crm/practices/{id}/situation/{key} (D2b): confirming an answer about the case.

The real router is mounted in a small app with a recording fake connection and the service
replaced by a double: the permission cases, the status codes, the body and what is logged are
exercised end to end. The real tables are covered in backend/tests/db/test_situation_write_pg.py.
Names and addresses here are invented.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.services.crm.card_documents import CardDocumentRefused

CREATOR = "creator@example.test"
ASSIGNEE = "assignee@example.test"
OUTSIDER = "outsider@example.test"
ADMIN = "boss@example.test"
URL = "/api/crm/practices/{}/situation/zz_question"
WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
VALUE = "zz_secret_answer"


def _slot(doc: str, slot_id: int) -> dict[str, Any]:
    return {
        "id": slot_id,
        "practice_id": 7,
        "document_type": doc,
        "document_label": f"Label {doc}",
        "description": "Card text",
        "is_required": True,
        "uploaded_by_client": False,
        "uploaded_file_id": None,
        "uploaded_at": None,
        "client_notes": None,
        "team_member_notes": None,
        "status": "pending",
        "created_by": CREATOR,
        "created_at": WHEN,
        "updated_at": WHEN,
    }


def _result(added: list[dict] | None = None) -> dict[str, Any]:
    return {
        "key": "zz_question",
        "value": VALUE,
        "added": [_slot("zz_doc_a", 55), _slot("zz_doc_b", 56)] if added is None else added,
        "no_longer_applies": [{"document_type": "zz_old", "label": "Old"}],
    }


class FakeTransaction:
    """Records when the transaction block is entered and left, and whether it ended on an error."""

    def __init__(self, events: list[str]) -> None:
        self.events = events

    async def __aenter__(self) -> FakeTransaction:
        self.events.append("tx_enter")
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.events.append("tx_rollback" if exc_type else "tx_commit")
        return False


class FakeConn:
    def __init__(self, events: list[str] | None = None) -> None:
        self.queries: list[tuple[str, tuple]] = []
        self.events: list[str] = [] if events is None else events
        self.visible = True
        self.exists = True

    def transaction(self) -> FakeTransaction:
        return FakeTransaction(self.events)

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
        self.service = AsyncMock(return_value=_result())
        self.cache = AsyncMock()
        self.events = self.conn.events

    async def _service(self, *args: Any, **kwargs: Any) -> Any:
        self.events.append("service")
        return await self.service(*args, **kwargs)

    async def _cache(self, *args: Any, **kwargs: Any) -> Any:
        self.events.append("cache")
        return await self.cache(*args, **kwargs)

    def put(self, body: Any = None, practice_id: int = 7, url: str = URL) -> Any:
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
            patch("backend.app.routers.crm_practices.answer_situation", new=self._service),
            patch("backend.app.routers.crm_practices.invalidate_cache", new=self._cache),
        ):
            return TestClient(app).put(
                url.format(practice_id), json={"value": VALUE} if body is None else body
            )


@pytest.fixture
def world() -> World:
    return World()


def _user(email: str, role: str = "team") -> dict[str, Any]:
    return {"id": f"id-{email}", "email": email, "role": role, "full_name": "Fixture"}


def test_200_returns_the_result_with_the_slots_serialised_like_the_card_documents_post(
    world: World,
) -> None:
    response = world.put()
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["key"], body["value"]) == ("zz_question", VALUE)
    assert [s["document_type"] for s in body["added"]] == ["zz_doc_a", "zz_doc_b"]
    assert set(body["added"][0]) == {
        "id",
        "practice_id",
        "document_type",
        "document_label",
        "description",
        "is_required",
        "uploaded_by_client",
        "uploaded_file_id",
        "uploaded_at",
        "client_notes",
        "team_member_notes",
        "status",
        "created_at",
        "updated_at",
    }
    assert body["added"][0]["created_at"] == WHEN.isoformat()
    assert body["no_longer_applies"] == [{"document_type": "zz_old", "label": "Old"}]
    args = world.service.await_args.args
    assert args[1:] == (7, "zz_question", VALUE, CREATOR)
    world.cache.assert_awaited_once_with("zantara:crm_practices_stats:*")


def test_the_cache_is_not_touched_when_nothing_was_added(world: World) -> None:
    world.service.return_value = _result(added=[])
    response = world.put()
    assert response.status_code == 200 and response.json()["added"] == []
    world.cache.assert_not_awaited()


def test_404_when_the_practice_does_not_exist(world: World) -> None:
    world.conn.exists = False
    response = world.put()
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"
    world.service.assert_not_awaited()


def test_404_when_the_practice_vanishes_before_the_lock(world: World) -> None:
    world.service.side_effect = CardDocumentRefused("practice_not_found", "Practice not found")
    response = world.put()
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"
    world.cache.assert_not_awaited()


@pytest.mark.parametrize("code", ["practice_closed", "no_card", "not_a_question"])
def test_409_with_the_code_and_a_message(world: World, code: str) -> None:
    world.service.side_effect = CardDocumentRefused(code, f"message for {code}")
    response = world.put()
    assert response.status_code == 409
    assert response.json()["detail"] == {"code": code, "message": f"message for {code}"}
    world.cache.assert_not_awaited()


def test_422_with_the_code_when_the_value_is_not_an_answer(world: World) -> None:
    world.service.side_effect = CardDocumentRefused("invalid_answer", "Not an answer")
    response = world.put()
    assert response.status_code == 422
    assert response.json()["detail"] == {"code": "invalid_answer", "message": "Not an answer"}


@pytest.mark.parametrize(
    "body", [{}, {"value": ""}, {"value": "x" * 101}, {"other": "a"}, {"value": 3}]
)
def test_422_for_a_body_without_a_usable_value(world: World, body: dict) -> None:
    assert world.put(body).status_code == 422
    world.service.assert_not_awaited()


@pytest.mark.parametrize("key", ["Bad", "1abc", "a", "has space", "x" * 41])
def test_422_for_a_key_that_breaks_the_pattern(world: World, key: str) -> None:
    assert world.put(url="/api/crm/practices/{}/situation/" + key).status_code in (404, 422)
    world.service.assert_not_awaited()


@pytest.mark.parametrize(
    ("email", "role"), [(CREATOR, "team"), (ASSIGNEE, "team"), (ADMIN, "admin")]
)
def test_creator_assignee_and_admin_may_answer(world: World, email: str, role: str) -> None:
    world.user = _user(email, role)
    assert world.put().status_code == 200
    assert world.service.await_args.args[4] == email


def test_a_member_who_can_see_but_neither_created_nor_is_assigned_gets_403(world: World) -> None:
    world.user = _user(OUTSIDER)
    response = world.put()
    assert response.status_code == 403
    assert world.conn.sql_like("created_by, assigned_to"), "the ownership check never ran"
    world.service.assert_not_awaited()
    world.cache.assert_not_awaited()


def test_a_member_who_cannot_see_the_practice_gets_404_and_the_service_never_runs(
    world: World,
) -> None:
    world.conn.visible = False
    response = world.put()
    assert response.status_code == 404
    assert world.conn.sql_like("FROM practices p WHERE p.id"), "visible_process_target never ran"
    world.service.assert_not_awaited()


@pytest.mark.parametrize("role", ["client", "partner"])
def test_a_client_or_a_partner_role_gets_404_and_the_service_never_runs(
    world: World, role: str
) -> None:
    world.user = _user(CREATOR, role)
    response = world.put()
    assert response.status_code == 404
    world.service.assert_not_awaited()
    world.cache.assert_not_awaited()


@pytest.mark.parametrize("auth_type", ["api_key", "service_token", "unknown_channel"])
def test_a_request_that_is_not_a_human_session_gets_404(world: World, auth_type: str) -> None:
    world.auth_type = auth_type
    assert world.put().status_code == 404
    world.service.assert_not_awaited()


def test_a_cache_that_cannot_be_cleared_still_answers_200(world: World) -> None:
    world.cache.side_effect = RuntimeError("cache down")
    assert world.put().status_code == 200


def test_the_log_carries_the_count_and_never_the_answer(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        assert world.put().status_code == 200
    blob = "\n".join(r.getMessage() + repr(r.__dict__) for r in caplog.records)
    assert "2 slots added" in blob
    assert VALUE not in blob and "example.test" not in blob


def test_a_failure_of_the_service_is_a_500_that_names_nothing(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.service.side_effect = RuntimeError(f"boom {VALUE} {CREATOR}")
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        response = world.put()
    assert response.status_code == 500
    assert VALUE not in response.text and "example.test" not in response.text
    blob = "\n".join(r.getMessage() + repr(r.__dict__) for r in caplog.records)
    assert VALUE not in blob and "example.test" not in blob


def test_the_practice_is_locked_inside_a_transaction_before_anything_is_decided(
    world: World,
) -> None:
    assert world.put().status_code == 200
    # entry dependency (visible), then: transaction, lock, visibility again, service, commit, cache
    assert world.events == [
        "visible",
        "tx_enter",
        "lock",
        "visible",
        "service",
        "tx_commit",
        "cache",
    ]
    lock = world.conn.sql_like("created_by, assigned_to")
    assert len(lock) == 1 and "FOR UPDATE" in lock[0][0] and lock[0][1] == (7,)


def test_the_ownership_is_decided_on_the_row_read_under_the_lock(world: World) -> None:
    world.user = _user(OUTSIDER)
    assert world.put().status_code == 403
    assert world.events == ["visible", "tx_enter", "lock", "visible", "tx_rollback"]


def test_the_visibility_is_asked_again_on_the_same_connection_with_the_session_user(
    world: World,
) -> None:
    seen: list[tuple[Any, int, dict]] = []

    async def spy(conn: Any, practice_id: int, user: dict, *, owners: Any) -> None:
        seen.append((conn, practice_id, user))
        world.events.append("recheck")

    world.auth_type = "jwt_header"
    with patch("backend.app.routers.crm_practices.require_visible_process", new=spy):
        assert world.put().status_code == 200
    assert len(seen) == 1
    conn, practice_id, user = seen[0]
    assert conn is world.conn and practice_id == 7
    assert user["email"] == CREATOR and user["auth_method"] == "jwt_header"
    order = [world.events.index(name) for name in ("lock", "recheck", "service")]
    assert order == sorted(order)


def test_a_404_from_the_recheck_under_the_lock_stops_before_the_service(world: World) -> None:
    from fastapi import HTTPException

    async def gone(conn: Any, practice_id: int, user: dict, *, owners: Any) -> None:
        world.events.append("recheck")
        raise HTTPException(404, "Practice not found")

    with patch("backend.app.routers.crm_practices.require_visible_process", new=gone):
        response = world.put()
    assert response.status_code == 404
    assert world.events == ["visible", "tx_enter", "lock", "recheck", "tx_rollback"]
    world.service.assert_not_awaited()
    world.cache.assert_not_awaited()


def test_a_refusal_of_the_service_rolls_the_transaction_back_and_clears_nothing(
    world: World,
) -> None:
    world.service.side_effect = CardDocumentRefused("practice_closed", "Closed")
    assert world.put().status_code == 409
    assert world.events[-2:] == ["service", "tx_rollback"]
    assert "cache" not in world.events


def test_the_cache_is_cleared_only_after_the_transaction_has_ended(world: World) -> None:
    assert world.put().status_code == 200
    assert world.events.index("tx_commit") < world.events.index("cache")
    assert world.events.index("service") < world.events.index("tx_commit")
