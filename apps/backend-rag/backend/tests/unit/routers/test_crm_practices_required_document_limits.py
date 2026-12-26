"""Required-document slots: the models refuse what the table cannot hold, with a 422.

practice_required_documents (migration_054) has ``document_type varchar(50)``,
``document_label varchar(100)`` and a CHECK on ``status``. A value the table cannot hold used to
reach it: a status of up to 20 characters failed the CHECK (400), a longer one, or a longer type or
label, raised a string truncation that was answered 503 "Database service temporarily
unavailable". The real router is mounted in a small app with a recording fake connection; the
test against the real table is backend/tests/db/test_required_document_limits_pg.py. Invented data.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool

WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
ADMIN = {"id": "id-boss", "email": "boss@example.test", "role": "admin", "full_name": "Fixture"}
PATCH_URL = "/api/crm/practices/7/required-documents/55"
POST_URL = "/api/crm/practices/7/required-documents"
STATUSES = ["pending", "uploaded", "verified", "rejected"]


class FakeConn:
    def __init__(self) -> None:
        self.queries: list[tuple[str, tuple]] = []

    def transaction(self):
        @asynccontextmanager
        async def tx():
            yield

        return tx()

    async def fetchval(self, sql: str, *args: Any) -> Any:
        self.queries.append((sql, args))
        return 1

    async def fetchrow(self, sql: str, *args: Any) -> Any:
        self.queries.append((sql, args))
        if "created_by, assigned_to" in sql:
            return {"id": 7, "created_by": "creator@example.test", "assigned_to": None}
        if "UPDATE practice_required_documents" in sql:
            status = next((a for a in args if a in STATUSES), "pending")
            return self._slot(status=status)
        if "INSERT INTO practice_required_documents" in sql:
            return self._slot(document_type=args[1], document_label=args[2])
        return None

    async def execute(self, sql: str, *args: Any) -> str:
        self.queries.append((sql, args))
        return "OK"

    async def fetch(self, sql: str, *args: Any) -> list:
        self.queries.append((sql, args))
        return []

    @staticmethod
    def _slot(**over: Any) -> dict[str, Any]:
        row = {
            "id": 55,
            "practice_id": 7,
            "document_type": "zz_doc",
            "document_label": "Zz Label",
            "description": None,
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
        row.update(over)
        return row

    def writes_to_slots(self) -> list[tuple[str, tuple]]:
        return [
            q
            for q in self.queries
            if "UPDATE practice_required_documents" in q[0]
            or "INSERT INTO practice_required_documents" in q[0]
        ]


class FakePool:
    def __init__(self, conn: FakeConn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


@pytest.fixture
def conn() -> FakeConn:
    return FakeConn()


@pytest.fixture
def client(conn: FakeConn):
    from backend.app.routers import crm_practices

    app = FastAPI()
    app.include_router(crm_practices.router)
    app.dependency_overrides[get_current_user] = lambda: ADMIN
    app.dependency_overrides[get_database_pool] = lambda: FakePool(conn)
    with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
        yield TestClient(app)


@pytest.mark.parametrize("status", STATUSES)
def test_patch_accepts_each_of_the_four_statuses(client: TestClient, conn: FakeConn, status: str):
    response = client.patch(PATCH_URL, json={"status": status})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == status
    (sql, args) = conn.writes_to_slots()[0]
    assert status in args


@pytest.mark.parametrize("status", ["Verified", "done", "", "x" * 21, "pending "])
def test_patch_refuses_any_other_status_with_422_and_writes_nothing(
    client: TestClient, conn: FakeConn, status: str
):
    response = client.patch(PATCH_URL, json={"status": status})
    assert response.status_code == 422, response.text
    # only the visibility check of the entry dependency ran; no slot was written
    assert conn.writes_to_slots() == []


def test_patch_with_only_the_notes_still_works(client: TestClient, conn: FakeConn):
    response = client.patch(PATCH_URL, json={"team_member_notes": "checked by hand"})
    assert response.status_code == 200, response.text
    (sql, args) = conn.writes_to_slots()[0]
    assert "status =" not in sql and "checked by hand" in args


def test_post_accepts_a_type_of_50_and_a_label_of_100(client: TestClient, conn: FakeConn):
    body = {"document_type": "t" * 50, "document_label": "l" * 100}
    response = client.post(POST_URL, json=body)
    assert response.status_code == 200, response.text
    assert response.json()["document_type"] == "t" * 50
    assert response.json()["document_label"] == "l" * 100


def test_post_refuses_a_type_of_51_with_422_and_writes_nothing(client: TestClient, conn: FakeConn):
    response = client.post(POST_URL, json={"document_type": "t" * 51, "document_label": "ok"})
    assert response.status_code == 422, response.text
    # only the visibility check of the entry dependency ran; no slot was written
    assert conn.writes_to_slots() == []


def test_post_refuses_a_label_of_101_with_422_and_writes_nothing(
    client: TestClient, conn: FakeConn
):
    response = client.post(POST_URL, json={"document_type": "zz_doc", "document_label": "l" * 101})
    assert response.status_code == 422, response.text
    # only the visibility check of the entry dependency ran; no slot was written
    assert conn.writes_to_slots() == []
