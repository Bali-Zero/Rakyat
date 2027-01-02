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
from backend.services.crm.client_attention import today_wita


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
        "full_name": "Person One",
        "visa_expiry_date": future_visa,
        "passport_expiry": future_passport,
    }
    practice = {"id": 7, "label": "Tax report", "expiry_date": future_practice, "kind": "tax"}
    mock_conn.fetch.side_effect = lambda sql, *_: (
        [practice] if "practice_types" in sql and "AS closes" not in sql else []
    )
    not_read: set[str] = set()
    deadlines = await _fetch_deadlines(mock_conn, 42, not_read)
    assert not_read == set()
    # by date, not by urgency as kita does; the matter ends sooner (5 days) and is not told
    assert [d["kind"] for d in deadlines] == ["visa", "passport"]


@pytest.mark.asyncio
async def test_an_end_of_stay_without_a_date_is_last_and_not_the_next_deadline(
    monkeypatch,
) -> None:
    from backend.app.routers import portal_dashboard

    due = (today_wita() + timedelta(days=20)).isoformat()
    items = [
        {"kind": "permit", "date": None, "days": None},
        {"kind": "passport", "date": due, "days": 20},
    ]
    monkeypatch.setattr(portal_dashboard, "fetch_client_dates", AsyncMock(return_value=items))
    recap = AsyncMock(return_value=None)
    monkeypatch.setattr(portal_dashboard, "build_recap", recap)
    for name in ("_fetch_open_actions", "_fetch_open_practices"):
        monkeypatch.setattr(portal_dashboard, name, AsyncMock(return_value=[]))
    monkeypatch.setattr(portal_dashboard, "fetch_client_case_officer", AsyncMock(return_value=None))
    monkeypatch.setattr(portal_dashboard, "_fetch_unread_count", AsyncMock(return_value=0))
    conn = AsyncMock()
    pool = AsyncMock()
    pool.acquire = lambda: conn
    conn.__aenter__.return_value = conn

    body = await portal_dashboard.summary(client={"client_id": 42}, pool=pool)

    assert [d["due_date"] for d in body["upcoming_deadlines"]] == [due, None]
    assert body["not_read"] == []
    assert recap.await_args.kwargs["upcoming_deadlines"] == body["upcoming_deadlines"][:1]


@pytest.mark.asyncio
async def test_a_date_that_passed_is_told_without_a_day_or_a_number(monkeypatch) -> None:
    from backend.app.routers import portal_dashboard

    item = {"kind": "permit", "date": None, "days": None, "note": "date_passed"}
    monkeypatch.setattr(portal_dashboard, "fetch_client_dates", AsyncMock(return_value=[item]))

    assert await _fetch_deadlines(AsyncMock(), 42, set()) == [
        {
            "id": "visa-42",
            "label": "End of stay: the date on our records has passed",
            "due_date": None,
            "kind": "visa",
        }
    ]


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
        ("missing_documents", ["open_actions", "open_practices"]),
        ("visa_expiry_date", ["upcoming_deadlines"]),
        ("portal_messages", ["unread_messages"]),
        ("FROM ", ["open_actions", "open_practices", "unread_messages", "upcoming_deadlines"]),
    ],
)
async def test_dashboard_summary_says_what_it_could_not_read(fails, not_read) -> None:
    """Each section has something to say. The one that fails is named and empty, the
    others are given as they are, and there is no recap sentence."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers.portal import get_current_client
    from backend.app.routers.portal_dashboard import router

    app = FastAPI()
    app.include_router(router)

    matter = {
        "id": 7,
        "title": "KITAS Extension",
        "type": "kitas_ext",
        "pending_from_client": ["passport_scan"],
        "status": "waiting_documents",
        "updated_at": None,
    }
    passport = today_wita() + timedelta(days=20)

    def answer(value: Any):
        async def read(sql: str, *_: object) -> Any:
            if "SELECT id FROM clients" in sql:
                return {"id": 42}
            if fails and fails in sql:
                raise RuntimeError("the database refused this reading")
            return [matter] if "missing_documents" in sql else value

        return read

    mock_conn = AsyncMock()
    mock_conn.fetch.side_effect = answer([])
    mock_conn.fetchrow.side_effect = answer({"visa_expiry_date": None, "passport_expiry": passport})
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
    open_practice = {
        "id": 7,
        "title": "KITAS Extension",
        "type": "kitas_ext",
        "category": "other",
        "status": "waiting_documents",
        "baton": "your_turn",
        "progress": 30,
        "pending_from_client": ["passport_scan"],
        "missing_docs": [],
        "handler": None,
        "next_step_code": "upload_documents",
        "next_step": "Upload the requested documents",
        "filing": None,
        "updated_at": None,
    }
    whole = {
        "open_actions": [
            {k: v for k, v in matter.items() if k != "updated_at"},
        ],
        "open_practices": [open_practice],
        "case_officer": None,
        "upcoming_deadlines": [
            {
                "id": "passport-42",
                "label": "Passport expiry",
                "due_date": passport.isoformat(),
                "kind": "passport",
            },
        ],
        "unread_messages": 2,
    }
    empty = {
        "open_actions": [],
        "open_practices": [],
        "case_officer": None,
        "upcoming_deadlines": [],
        "unread_messages": 0,
    }
    assert body == {
        **{name: (empty if name in not_read else whole)[name] for name in whole},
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
