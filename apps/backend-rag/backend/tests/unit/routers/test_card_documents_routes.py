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
from fastapi import FastAPI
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


class FakeConn:
    def __init__(self) -> None:
        self.queries: list[tuple[str, tuple]] = []
        self.visible = True
        self.exists = True
        self.status = "in_progress"
        self.card: dict[str, Any] | None = {"code": "zz_card", "active": True}
        self.offered: dict[str, Any] | None = {"label": CARD_LABEL, "client_text": CARD_TEXT}
        self.duplicate = False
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

    @asynccontextmanager
    async def transaction(self):
        yield

    async def fetchval(self, sql: str, *args: Any) -> Any:
        self.queries.append((sql, args))
        if "FROM practices p WHERE p.id" in sql:
            return 1 if self.visible else None
        return None

    async def fetchrow(self, sql: str, *args: Any) -> Any:
        self.queries.append((sql, args))
        if "FOR UPDATE" in sql:
            if not self.exists:
                return None
            return {"status": self.status, "practice_type_id": 10}
        if "created_by, assigned_to" in sql:
            return {"id": 7, "created_by": CREATOR, "assigned_to": ASSIGNEE}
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

    def client(self) -> TestClient:
        from backend.app.routers.crm_practices import router

        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_current_user] = lambda: self.user
        app.dependency_overrides[get_database_pool] = lambda: FakePool(self.conn)
        return TestClient(app)

    def get(self, practice_id: int = 7) -> Any:
        return self.client().get(URL.format(practice_id))

    def post(self, body: dict[str, Any], practice_id: int = 7) -> Any:
        with patch("backend.app.routers.crm_practices.invalidate_cache", new=self.cache):
            return self.client().post(URL.format(practice_id), json=body)


@pytest.fixture
def world(monkeypatch) -> World:
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_card")
    return World()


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
    # The ownership read finds it, the locked read does not: the service answers practice_not_found.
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


def test_the_response_and_the_logs_carry_no_other_label_and_no_address(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.user = _user(ASSIGNEE)
    with caplog.at_level(logging.DEBUG, logger="backend.app.routers.crm_practices"):
        ok = world.post({"document_type": "zz_doc"})
        world.conn.duplicate = True
        refused = world.post({"document_type": "zz_doc"})
        world.cache.side_effect = RuntimeError("cache down")
        world.conn.duplicate = False
        cache_down = world.post({"document_type": "zz_doc"})
    assert ok.status_code == 201 and refused.status_code == 409
    assert cache_down.status_code == 201, "a cache that cannot be cleared must not answer 500"
    assert OTHER_LABEL not in ok.text
    mine = [r for r in caplog.records if r.name == "backend.app.routers.crm_practices"]
    assert mine
    blob = "\n".join(r.getMessage() + repr(r.__dict__.get("extra", "")) for r in mine)
    for forbidden in (CARD_LABEL, CARD_TEXT, OTHER_LABEL, "@example.test", "zz_doc"):
        assert forbidden not in blob, forbidden
