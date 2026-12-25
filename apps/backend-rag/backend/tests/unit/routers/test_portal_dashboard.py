"""Tests for portal dashboard summary endpoint."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock

import pytest

from backend.app.routers.portal_dashboard import (
    _fetch_deadlines,
    _fetch_open_actions,
    _fetch_unread_count,
)


@pytest.mark.asyncio
async def test_open_actions_returns_formatted_list() -> None:
    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = [
        {
            "id": 1,
            "title": "KITAS Extension",
            "type": "kitas_ext",
            "pending_from_client": ["passport_scan"],
            "status": "waiting_documents",
            "updated_at": datetime.now(timezone.utc),
        },
    ]
    actions = await _fetch_open_actions(mock_conn, 42, set())
    assert len(actions) == 1
    assert actions[0]["id"] == 1
    assert actions[0]["pending_from_client"] == ["passport_scan"]


@pytest.mark.asyncio
async def test_open_actions_graceful_on_missing_table() -> None:
    mock_conn = AsyncMock()
    mock_conn.fetch.side_effect = Exception("relation 'practices' does not exist")
    not_read: set[str] = set()
    assert await _fetch_open_actions(mock_conn, 42, not_read) == []
    assert not_read == {"open_actions"}


@pytest.mark.asyncio
async def test_deadlines_merges_visa_and_practices_sorted() -> None:
    mock_conn = AsyncMock()
    future_visa = date.today() + timedelta(days=10)
    future_passport = date.today() + timedelta(days=20)
    future_practice = datetime.now(timezone.utc) + timedelta(days=5)

    mock_conn.fetchrow.return_value = {
        "visa_expiry_date": future_visa,
        "passport_expiry": future_passport,
    }
    practice = {"id": 7, "label": "Tax report", "expiry_date": future_practice, "kind": "tax"}
    mock_conn.fetch.side_effect = lambda sql, *_: [practice] if "practice_types" in sql else []
    not_read: set[str] = set()
    deadlines = await _fetch_deadlines(mock_conn, 42, not_read)
    assert not_read == set()
    assert len(deadlines) == 3
    # Practice is soonest (5 days) then visa (10) then passport (20)
    assert deadlines[0]["kind"] == "tax"
    assert deadlines[1]["kind"] == "visa"
    assert deadlines[2]["kind"] == "passport"


@pytest.mark.asyncio
async def test_deadlines_graceful_on_missing_column() -> None:
    mock_conn = AsyncMock()
    mock_conn.fetchrow.side_effect = Exception("column 'visa_expiry_date' does not exist")
    mock_conn.fetch.side_effect = Exception("relation 'practices' does not exist")
    not_read: set[str] = set()
    assert await _fetch_deadlines(mock_conn, 42, not_read) == []
    assert not_read == {"upcoming_deadlines"}


@pytest.mark.asyncio
async def test_unread_count_returns_int() -> None:
    mock_conn = AsyncMock()
    mock_conn.fetchval.return_value = 3
    assert await _fetch_unread_count(mock_conn, 42, set()) == 3


@pytest.mark.asyncio
async def test_unread_count_graceful_on_missing_table() -> None:
    mock_conn = AsyncMock()
    mock_conn.fetchval.side_effect = Exception("no portal_messages table")
    not_read: set[str] = set()
    assert await _fetch_unread_count(mock_conn, 42, not_read) == 0
    assert not_read == {"unread_messages"}


def _live_client_fetchrow_side_effect(sql: str, *args: object) -> dict[str, Any] | None:
    """
    Route a shared AsyncMock's `.fetchrow` by query shape so the top-level
    liveness gate (`SELECT id FROM clients WHERE id = $1 AND deleted_at IS
    NULL`) sees a row while `_fetch_deadlines`'s own unrelated
    `SELECT visa_expiry_date, passport_expiry FROM clients WHERE id = $1`
    still exercises its own (independently tested) None branch.
    """
    if "deleted_at IS NULL" in sql:
        return {"id": 42}
    return None


@pytest.mark.asyncio
async def test_dashboard_summary_has_three_sections(monkeypatch) -> None:
    """Integration-ish: a LIVE client gets 200 with the 3 required keys."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers.portal import get_current_client
    from backend.app.routers.portal_dashboard import router

    app = FastAPI()
    app.include_router(router)

    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = []
    mock_conn.fetchrow.side_effect = _live_client_fetchrow_side_effect
    mock_conn.fetchval.return_value = 0

    class _PoolCtx:
        async def __aenter__(self):
            return mock_conn

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _PoolCtx()

    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42}
    app.dependency_overrides[get_database_pool] = lambda: _Pool()

    client = TestClient(app)
    r = client.get("/api/portal/dashboard/summary")
    assert r.status_code == 200
    body = r.json()
    assert "open_actions" in body
    assert "upcoming_deadlines" in body
    assert "unread_messages" in body
    assert isinstance(body["open_actions"], list)
    assert isinstance(body["upcoming_deadlines"], list)
    assert isinstance(body["unread_messages"], int)


@pytest.mark.parametrize(
    ("broken", "not_read"),
    [
        (None, []),
        ("missing_documents", ["open_actions"]),
        ("passport_expiry", ["upcoming_deadlines"]),
        ("FROM documents", ["upcoming_deadlines"]),
        ("p.expiry_date", ["upcoming_deadlines"]),
        ("portal_messages", ["unread_messages"]),
    ],
)
def test_summary_names_what_it_could_not_read(broken: str | None, not_read: list[str]) -> None:
    """One reading fails, the others are given, and no recap says that all is well."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers.portal import get_current_client
    from backend.app.routers.portal_dashboard import router

    soon = date.today() + timedelta(days=5)

    class _Conn:
        def _read(self, sql: str, answer: Any) -> Any:
            if broken and broken in sql:
                raise TimeoutError
            return answer

        async def fetchrow(self, sql: str, *_: Any) -> Any:
            card = {"id": 42, "visa_expiry_date": soon, "passport_expiry": None}
            return self._read(sql, card)

        async def fetch(self, sql: str, *_: Any) -> Any:
            if "missing_documents" in sql:
                action = {"id": 1, "title": "A", "type": "a", "status": "waiting_documents"}
                return self._read(sql, [{**action, "pending_from_client": ["passport"]}])
            if "FROM documents" in sql:
                return self._read(sql, [])
            return self._read(sql, [{"id": 7, "label": "B", "expiry_date": soon, "kind": "tax"}])

        async def fetchval(self, sql: str, *_: Any) -> Any:
            return self._read(sql, 3)

        async def __aenter__(self) -> Any:
            return self

        async def __aexit__(self, *_: Any) -> bool:
            return False

    class _Pool:
        def acquire(self) -> _Conn:
            return _Conn()

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42}
    app.dependency_overrides[get_database_pool] = _Pool
    body = TestClient(app).get("/api/portal/dashboard/summary").json()

    assert body["not_read"] == not_read
    assert (body["recap"] is None) == bool(not_read)
    assert len(body["open_actions"]) == (0 if broken == "missing_documents" else 1)
    assert [d["id"] for d in body["upcoming_deadlines"]] == [
        d
        for d, needs in (
            ("visa-42", ("passport_expiry", "FROM documents")),
            ("practice-7", ("p.expiry_date",)),
        )
        if broken not in needs
    ]
    assert body["unread_messages"] == (0 if broken == "portal_messages" else 3)


@pytest.mark.asyncio
async def test_dashboard_summary_archived_client_returns_404(monkeypatch) -> None:
    """
    2026-08-20 class-fix: archived clients (clients.deleted_at set) must get
    the same 404 every other portal endpoint gives. `/dashboard/summary` was
    one of two handlers that bypassed the deleted_at IS NULL gate every
    sibling resolves through PortalService — instead it served the archived
    client's visa/passport expiry as "upcoming deadlines" (see
    _fetch_deadlines's own SELECT, which never filtered deleted_at).

    GUILT: with no client row surviving the liveness query (soft-deleted or
    plain missing — the predicate can't tell them apart, matching every
    sibling), the endpoint must 404 before touching the 3 data sources.
    """
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers.portal import get_current_client
    from backend.app.routers.portal_dashboard import router

    app = FastAPI()
    app.include_router(router)

    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = []
    mock_conn.fetchrow.return_value = None  # liveness gate finds nothing
    mock_conn.fetchval.return_value = 0

    class _PoolCtx:
        async def __aenter__(self):
            return mock_conn

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _PoolCtx()

    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42}
    app.dependency_overrides[get_database_pool] = lambda: _Pool()

    client = TestClient(app)
    r = client.get("/api/portal/dashboard/summary")
    assert r.status_code == 404

    # Mutation-sensitive: proves the 404 comes from a deleted_at-filtered
    # query, not merely from the mock defaulting to None for any query.
    first_call_sql = mock_conn.fetchrow.call_args_list[0].args[0]
    assert "FROM clients" in first_call_sql
    assert "deleted_at IS NULL" in first_call_sql

    # Data sources must never be reached once the client fails the gate.
    mock_conn.fetch.assert_not_called()
    mock_conn.fetchval.assert_not_called()
