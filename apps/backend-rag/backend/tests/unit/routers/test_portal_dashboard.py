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
    not_read: set[str] = set()
    actions = await _fetch_open_actions(mock_conn, 42, not_read)
    assert not_read == set()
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
async def test_deadlines_are_the_clients_own_sorted_and_no_matters() -> None:
    mock_conn = AsyncMock()
    future_visa = date.today() + timedelta(days=20)
    future_passport = date.today() + timedelta(days=25)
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
    # by date, not by urgency as kita does; the matter ends sooner (5 days) and is not told
    assert [d["kind"] for d in deadlines] == ["visa", "passport"]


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
    not_read: set[str] = set()
    assert await _fetch_unread_count(mock_conn, 42, not_read) == 3
    assert not_read == set()


@pytest.mark.asyncio
async def test_unread_count_graceful_on_missing_table() -> None:
    mock_conn = AsyncMock()
    mock_conn.fetchval.side_effect = Exception("no portal_messages table")
    not_read: set[str] = set()
    assert await _fetch_unread_count(mock_conn, 42, not_read) == 0
    assert not_read == {"unread_messages"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("fails", "not_read"),
    [
        (None, []),
        ("missing_documents", ["open_actions"]),
        ("visa_expiry_date", ["upcoming_deadlines"]),
        ("portal_messages", ["unread_messages"]),
        ("FROM ", ["open_actions", "unread_messages", "upcoming_deadlines"]),
    ],
)
async def test_dashboard_summary_says_what_it_could_not_read(fails, not_read) -> None:
    """A LIVE client gets 200 with the three sections, the names of the ones that
    failed, and no recap sentence when one did."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers.portal import get_current_client
    from backend.app.routers.portal_dashboard import router

    app = FastAPI()
    app.include_router(router)

    def answer(value: Any):
        async def read(sql: str, *_: object) -> Any:
            if "SELECT id FROM clients" in sql:
                return {"id": 42}
            if fails and fails in sql:
                raise RuntimeError("the database refused this reading")
            return value

        return read

    mock_conn = AsyncMock()
    mock_conn.fetch.side_effect = answer([])
    mock_conn.fetchrow.side_effect = answer({"visa_expiry_date": None, "passport_expiry": None})
    mock_conn.fetchval.side_effect = answer(2)

    class _Pool:
        def acquire(self):
            return self

        async def __aenter__(self):
            return mock_conn

        async def __aexit__(self, *a):
            return False

    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42}
    app.dependency_overrides[get_database_pool] = lambda: _Pool()

    r = TestClient(app).get("/api/portal/dashboard/summary")
    assert r.status_code == 200
    body = r.json()
    recap = body.pop("recap")
    assert (recap is None) == bool(not_read)
    assert body == {
        "open_actions": [],
        "upcoming_deadlines": [],
        "unread_messages": 0 if "unread_messages" in not_read else 2,
        "not_read": not_read,
    }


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
