"""GET and POST /api/crm/practices/{id}/card-documents (D1a: "the card also has").

The real router is mounted in a small app with a recording fake connection, so the permission
cases, the validation, the 409 bodies and what is logged are exercised end to end. The real tables
are covered in backend/tests/db/test_card_documents_pg.py. Names and addresses here are invented.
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

from backend.app.core.config import settings
from backend.app.dependencies import get_current_user, get_database_pool

CREATOR = "creator@example.test"
ASSIGNEE = "assignee@example.test"
OUTSIDER = "outsider@example.test"
ADMIN = "boss@example.test"
CARD_LABEL = "Zz Card Label"
CARD_TEXT = "Zz card text for the client"
OTHER_LABEL = "Zz Label Of Another Document"
WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
URL = "/api/crm/practices/{}/card-documents"


def _user(email: str, role: str = "team") -> dict[str, Any]:
    return {"id": f"id-{email}", "email": email, "role": role, "full_name": "Fixture"}


class FakeTransaction:
    """Records when the OUTER transaction block is entered and left (the service opens a nested
    one of its own, a savepoint), and whether it ended on an error."""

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
        self.status = "in_progress"
        self.card: dict[str, Any] | None = {"code": "zz_card", "active": True}
        self.offered: dict[str, Any] | None = {"label": CARD_LABEL, "client_text": CARD_TEXT}
        self.duplicate = False
        self.fail_on: str | None = None
        self.offers = [
            {
                "document_type": "other_doc",
                "label": OTHER_LABEL,
                "client_text": "Other text",
                "condition_text": "only when X",
                "provider": "client",
            }
        ]

    def writes(self) -> list[tuple[str, tuple]]:
        return [q for q in self.queries if q[0].lstrip().upper().startswith(("INSERT", "UPDATE"))]

    def sql_like(self, fragment: str) -> list[tuple[str, tuple]]:
        return [q for q in self.queries if fragment in q[0]]

    def transaction(self) -> FakeTransaction:
        return FakeTransaction(self)

    async def fetchval(self, sql: str, *args: Any) -> Any:
        self.queries.append((sql, args))
        if "FROM practices p WHERE p.id" in sql:
            self.events.append("visible")
            # The assignment clause binds the owners the caller may see: an empty list sees none.
            owners = args[1] if len(args) > 1 else None
            if owners is not None and not owners:
                return None
            return 1 if self.visible else None
        return None

    async def fetchrow(self, sql: str, *args: Any) -> Any:
        self.queries.append((sql, args))
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError(f"boom {CARD_LABEL} {ADMIN} {CARD_TEXT}")
        if "created_by, assigned_to" in sql:
            self.events.append("lock" if "FOR UPDATE" in sql else "read")
            if not self.exists:
                return None
            return {"id": 7, "created_by": CREATOR, "assigned_to": ASSIGNEE}
        if "FOR UPDATE" in sql:
            if not self.exists:
                return None
            return {"status": self.status, "practice_type_id": 10}
        if "LEFT JOIN service_cards" in sql:
            if not self.exists:
                return None
            return {
                "status": self.status,
                "practice_type_id": 10,
                "code": "zz_card",
                "card_active": True,
            }
        if "JOIN practice_types pt ON pt.id = sc.practice_type_id" in sql:
            return self.card
        if "FROM service_card_documents" in sql:
            return self.offered
        if "INSERT INTO practice_required_documents" in sql:
            if self.duplicate:
                return None
            return {
                "id": 55,
                "practice_id": args[0],
                "document_type": args[1],
                "document_label": args[2],
                "description": args[3],
                "is_required": True,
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
        return "OK"

    async def fetch(self, sql: str, *args: Any) -> list:
        self.queries.append((sql, args))
        if "FROM service_card_documents d" in sql:
            return self.offers
        return []


class FakePool:
    def __init__(self, conn: FakeConn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


class World:
    def __init__(self) -> None:
        self.conn = FakeConn()
        self.user = _user(CREATOR)
        self.cache = AsyncMock()
        self.auth_type: str | None = None

    def client(self) -> TestClient:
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
        return TestClient(app)

    def get(self, practice_id: int = 7) -> Any:
        return self.client().get(URL.format(practice_id))

    def post(self, body: dict[str, Any], practice_id: int = 7) -> Any:
        from backend.app.routers import crm_practices

        real_service = crm_practices.add_card_document

        async def service(*args: Any, **kwargs: Any) -> Any:
            self.conn.events.append("service")
            return await real_service(*args, **kwargs)

        async def cache(*args: Any, **kwargs: Any) -> Any:
            self.conn.events.append("cache")
            return await self.cache(*args, **kwargs)

        real_info = crm_practices.logger.info

        def info(message: str, *args: Any, **kwargs: Any) -> None:
            if "Card document" in str(message) and "added on practice" in str(message):
                self.conn.events.append("log")
            real_info(message, *args, **kwargs)

        with (
            patch("backend.app.routers.crm_practices.invalidate_cache", new=cache),
            patch("backend.app.routers.crm_practices.add_card_document", new=service),
            patch.object(crm_practices.logger, "info", new=info),
        ):
            return self.client().post(URL.format(practice_id), json=body)


@pytest.fixture
def world(monkeypatch) -> World:
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_card")
    return World()


STANDARD_FIELDS = set(logging.LogRecord("n", 0, "p", 0, "m", (), None).__dict__) | {
    "message",
    "asctime",
}


def _log_blob(caplog: pytest.LogCaptureFixture) -> str:
    """The message and every non-standard attribute (what ``extra=`` adds) of each record."""
    parts = []
    for record in caplog.records:
        extras = {k: v for k, v in record.__dict__.items() if k not in STANDARD_FIELDS}
        parts.append(record.getMessage() + " " + repr(sorted(extras.items(), key=str)))
    return "\n".join(parts)


# ---------------------------------------------------------------- GET


def test_get_is_404_when_the_practice_is_not_visible(world: World) -> None:
    world.conn.visible = False
    assert world.get().status_code == 404
    assert world.conn.sql_like("FROM practices p WHERE p.id"), "require_visible_process never ran"
    assert world.conn.sql_like("service_card_documents") == []


def test_get_is_404_when_the_practice_does_not_exist(world: World) -> None:
    world.conn.exists = False
    response = world.get()
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"


def test_get_is_200_for_a_member_who_neither_created_nor_is_assigned(world: World) -> None:
    world.user = _user(OUTSIDER)
    response = world.get()
    assert response.status_code == 200, response.text
    assert response.json() == {"available": True, "documents": world.conn.offers}
    assert world.conn.writes() == []


@pytest.mark.parametrize("auth_type", ["api_key", "service_token", "unknown_channel"])
def test_get_is_404_when_the_request_is_not_a_human_session(world: World, auth_type: str) -> None:
    world.auth_type = auth_type
    response = world.get()
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"
    assert world.conn.sql_like("service_card_documents") == []


@pytest.mark.parametrize("auth_type", ["jwt_header", "jwt_cookie", "jwt_stateless"])
def test_get_is_200_for_each_human_session_channel(world: World, auth_type: str) -> None:
    world.auth_type = auth_type
    assert world.get().status_code == 200


# ---------------------------------------------------------------- POST: who may


@pytest.mark.parametrize(
    ("email", "role"), [(CREATOR, "team"), (ASSIGNEE, "team"), (ADMIN, "admin")]
)
def test_creator_assignee_and_admin_may_add_and_get_the_slot_back(
    world: World, email: str, role: str
) -> None:
    world.user = _user(email, role)
    response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 201, response.text
    out = response.json()
    assert set(out) == {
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
    assert out["document_type"] == "zz_doc" and out["practice_id"] == 7
    assert out["document_label"] == CARD_LABEL and out["description"] == CARD_TEXT
    assert out["is_required"] is True and out["status"] == "pending"
    (_, slot_args) = world.conn.sql_like("INSERT INTO practice_required_documents")[0]
    assert slot_args == (7, "zz_doc", CARD_LABEL, CARD_TEXT, email)
    assert "client_notification_sent = FALSE" in world.conn.sql_like("UPDATE practices")[0][0]
    world.cache.assert_awaited_once_with("zantara:crm_practices_stats:*")


def test_a_member_who_can_see_but_neither_created_nor_is_assigned_gets_403(world: World) -> None:
    world.user = _user(OUTSIDER)
    response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 403
    assert world.conn.sql_like("created_by, assigned_to"), "the ownership check never ran"
    assert world.conn.writes() == []
    world.cache.assert_not_awaited()


def test_a_member_who_cannot_see_the_practice_gets_404_and_nothing_is_written(
    world: World,
) -> None:
    world.conn.visible = False
    response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 404
    assert world.conn.sql_like("FROM practices p WHERE p.id"), "visible_process_target never ran"
    assert world.conn.writes() == []


# ---------------------------------------------------------------- POST: refusals


def test_a_practice_that_vanishes_before_the_lock_is_404(world: World) -> None:
    world.conn.exists = False
    # The locked read, the first statement of the helper, finds no row: the route answers 404
    # itself, before the visibility recheck and before the service.
    response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"
    assert world.conn.writes() == []


@pytest.mark.parametrize("status", ["completed", "cancelled", "canceled", " Completed "])
def test_a_closed_practice_is_409_practice_closed(world: World, status: str) -> None:
    world.conn.status = status
    response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "practice_closed" and detail["message"]
    assert world.conn.writes() == []
    world.cache.assert_not_awaited()


@pytest.mark.parametrize(
    "card", [None, {"code": "zz_card", "active": False}, {"code": "zz_unlisted", "active": True}]
)
def test_no_usable_card_is_409_no_card(world: World, card: dict | None) -> None:
    world.conn.card = card
    response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "no_card"
    assert world.conn.writes() == []


def test_a_key_the_card_does_not_have_is_409_not_on_card(world: World) -> None:
    world.conn.offered = None
    response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "not_on_card" and detail["message"]
    assert world.conn.sql_like("INSERT INTO practice_required_documents") == []


def test_a_slot_of_the_same_key_is_409_already_on_practice(world: World) -> None:
    world.conn.duplicate = True
    response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "already_on_practice" and detail["message"]
    assert world.conn.sql_like("UPDATE practices") == []
    world.cache.assert_not_awaited()


# ---------------------------------------------------------------- POST: input


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"document_type": "Bad Key"},
        {"document_type": "1starts_with_digit"},
        {"document_type": "x"},
        {"document_type": "a" * 51},
        {"document_type": ""},
    ],
)
def test_a_key_that_breaks_the_pattern_or_is_missing_is_422(world: World, body: dict) -> None:
    assert world.post(body).status_code == 422
    assert world.conn.writes() == []
    assert world.conn.sql_like("service_card") == []


def test_the_label_and_text_of_the_caller_are_ignored(world: World) -> None:
    response = world.post(
        {"document_type": "zz_doc", "document_label": "Mine", "description": "My text"}
    )
    assert response.status_code == 201, response.text
    out = response.json()
    assert out["document_label"] == CARD_LABEL and out["description"] == CARD_TEXT
    (_, slot_args) = world.conn.sql_like("INSERT INTO practice_required_documents")[0]
    assert "Mine" not in slot_args and "My text" not in slot_args


# ---------------------------------------------------------------- no label, no address in logs

FORBIDDEN_IN_LOGS = (CARD_LABEL, CARD_TEXT, OTHER_LABEL, "@example.test", "zz_doc")


def _only_ids_are_logged(caplog: pytest.LogCaptureFixture) -> None:
    assert caplog.records
    blob = _log_blob(caplog)
    for forbidden in FORBIDDEN_IN_LOGS:
        assert forbidden not in blob, forbidden


def test_a_201_logs_the_ids_and_nothing_else(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.user = _user(ASSIGNEE)
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 201
    assert "@example.test" not in response.text
    assert "Card document 55 added on practice 7" in _log_blob(caplog)
    _only_ids_are_logged(caplog)


def test_a_cache_that_cannot_be_cleared_still_answers_201_and_logs_no_text(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.cache.side_effect = RuntimeError(f"cache down {CARD_LABEL} {ADMIN}")
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 201
    _only_ids_are_logged(caplog)


def test_a_403_logs_no_label_and_no_address(world: World, caplog: pytest.LogCaptureFixture) -> None:
    world.user = _user(OUTSIDER)
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 403
    _only_ids_are_logged(caplog)


def test_a_500_on_the_write_logs_no_label_and_no_address(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.conn.fail_on = "INSERT INTO practice_required_documents"
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 500
    assert CARD_LABEL not in response.text and "@example.test" not in response.text
    _only_ids_are_logged(caplog)


def test_a_500_on_the_read_logs_no_label_and_no_address(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.conn.fail_on = "LEFT JOIN service_cards"
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        response = world.get()
    assert response.status_code == 500
    assert CARD_LABEL not in response.text and "@example.test" not in response.text
    _only_ids_are_logged(caplog)


def test_the_offers_carry_the_other_label_in_the_response_but_not_in_the_logs(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        response = world.get()
    assert response.status_code == 200 and OTHER_LABEL in response.text
    assert OTHER_LABEL not in _log_blob(caplog)


# ---------------------------------------------------------------- POST: the lock comes first


def test_the_practice_is_locked_inside_a_transaction_before_anything_is_decided(
    world: World,
) -> None:
    assert world.post({"document_type": "zz_doc"}).status_code == 201
    # entry dependency (visible), then: transaction, lock, visibility again, service, commit, cache
    assert world.conn.events == [
        "visible",
        "tx_enter",
        "lock",
        "visible",
        "service",
        "tx_commit",
        "log",
        "cache",
    ]
    lock = world.conn.sql_like("created_by, assigned_to")
    assert len(lock) == 1 and "FOR UPDATE" in lock[0][0] and lock[0][1] == (7,)


def test_the_ownership_is_decided_on_the_row_read_under_the_lock(world: World) -> None:
    world.user = _user(OUTSIDER)
    assert world.post({"document_type": "zz_doc"}).status_code == 403
    assert world.conn.events == ["visible", "tx_enter", "lock", "visible", "tx_rollback"]


def test_the_visibility_is_asked_again_on_the_same_connection_with_the_session_user(
    world: World,
) -> None:
    seen: list[tuple[Any, int, dict]] = []

    async def spy(conn: Any, practice_id: int, user: dict, *, owners: Any) -> None:
        seen.append((conn, practice_id, user))
        world.conn.events.append("recheck")

    world.auth_type = "jwt_header"
    with patch("backend.app.routers.crm_practices.require_visible_process", new=spy):
        assert world.post({"document_type": "zz_doc"}).status_code == 201
    assert len(seen) == 1
    conn, practice_id, user = seen[0]
    assert conn is world.conn and practice_id == 7
    assert user["email"] == CREATOR and user["auth_method"] == "jwt_header"
    order = [world.conn.events.index(name) for name in ("lock", "recheck", "service")]
    assert order == sorted(order)


def test_a_404_from_the_recheck_under_the_lock_stops_before_the_service(world: World) -> None:
    from fastapi import HTTPException

    async def gone(conn: Any, practice_id: int, user: dict, *, owners: Any) -> None:
        world.conn.events.append("recheck")
        raise HTTPException(404, "Practice not found")

    with patch("backend.app.routers.crm_practices.require_visible_process", new=gone):
        response = world.post({"document_type": "zz_doc"})
    assert response.status_code == 404
    assert world.conn.events == ["visible", "tx_enter", "lock", "recheck", "tx_rollback"]
    assert world.conn.writes() == []
    world.cache.assert_not_awaited()


def test_a_refusal_of_the_service_rolls_the_transaction_back_and_clears_nothing(
    world: World,
) -> None:
    world.conn.status = "completed"
    assert world.post({"document_type": "zz_doc"}).status_code == 409
    assert world.conn.events[-2:] == ["service", "tx_rollback"]
    assert "cache" not in world.conn.events
    world.cache.assert_not_awaited()


def test_the_cache_is_cleared_only_after_the_transaction_has_ended(world: World) -> None:
    assert world.post({"document_type": "zz_doc"}).status_code == 201
    events = world.conn.events
    assert events.index("service") < events.index("tx_commit") < events.index("cache")


def test_the_log_line_names_the_practice_and_is_emitted_after_the_transaction_has_ended(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        assert world.post({"document_type": "zz_doc"}).status_code == 201
    logged = [r for r in caplog.records if "added on practice" in r.getMessage()]
    assert len(logged) == 1 and "on practice 7" in logged[0].getMessage()
    events = world.conn.events
    assert events.index("service") < events.index("tx_commit") < events.index("log")
    assert events.index("log") < events.index("cache")
