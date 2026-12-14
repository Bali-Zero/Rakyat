"""Dashboard summary runs the real CRM interaction handlers with the caller and pool."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.utils import client_pools
from backend.core.cache import get_cache_service

MEMBER = {
    "sub": "5f0c1a52-0000-4000-8000-0000000000a1",
    "email": "member@example.test",
    "role": "member",
}
ADMIN = {
    "sub": "5f0c1a52-0000-4000-8000-0000000000b1",
    "email": "admin@example.test",
    "role": "admin",
}


class _FakeInteractionConnection:
    def __init__(self) -> None:
        self.fetch_calls: list[tuple[str, tuple[Any, ...]]] = []
        self.fetchrow_calls: list[tuple[str, tuple[Any, ...]]] = []

    async def fetch(self, sql: str, *params: Any) -> list[dict[str, Any]]:
        self.fetch_calls.append((sql, params))
        if "FROM interactions i" in sql:
            return [
                {
                    "id": 42,
                    "client_id": 7,
                    "practice_id": 11,
                    "conversation_id": "conv-1",
                    "interaction_type": "whatsapp",
                    "summary": "Synthetic WhatsApp message",
                    "full_content": "Synthetic full content",
                    "created_at": "2026-12-14T10:00:00",
                    "read_receipt": True,
                }
            ]
        if "SELECT interaction_type, COUNT(*) as count" in sql:
            return [
                {"interaction_type": "whatsapp", "count": 3},
                {"interaction_type": "email", "count": 1},
            ]
        if "SELECT sentiment, COUNT(*) as count" in sql:
            return [{"sentiment": "positive", "count": 2}]
        if "SELECT team_member, COUNT(*) as count" in sql:
            return [{"team_member": "member@example.test", "count": 4}]
        raise AssertionError(f"Unexpected fetch SQL: {sql}")

    async def fetchrow(self, sql: str, *params: Any) -> dict[str, Any]:
        self.fetchrow_calls.append((sql, params))
        if "interaction_date >=" in sql:
            return {"count": 2}
        raise AssertionError(f"Unexpected fetchrow SQL: {sql}")


@pytest.fixture(autouse=True)
def _isolate_cache_and_pools(monkeypatch):
    cache_service = get_cache_service()
    monkeypatch.setattr(cache_service, "get", AsyncMock(return_value=None))
    monkeypatch.setattr(cache_service, "set", AsyncMock(return_value=True))
    monkeypatch.setattr(client_pools, "_VALIDATED", ())


async def _run_summary(
    current_user: dict[str, Any],
) -> tuple[dict[str, Any], _FakeInteractionConnection]:
    from backend.app.routers.dashboard_summary import get_dashboard_summary

    conn = _FakeInteractionConnection()
    pool = MagicMock()
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=acquire_cm)

    with (
        patch(
            "backend.app.routers.dashboard_summary.get_practices_stats",
            new_callable=AsyncMock,
            return_value={
                "total_practices": 2,
                "active_practices": 1,
                "by_status": {"in_progress": 1},
                "by_type": [],
                "revenue": {},
            },
        ),
        patch(
            "backend.app.routers.dashboard_summary.list_practices",
            new_callable=AsyncMock,
            return_value=[],
        ),
        patch(
            "backend.app.routers.dashboard_summary._get_email_stats",
            new_callable=AsyncMock,
            return_value={"connected": False, "unread_count": 0},
        ),
        patch(
            "backend.app.routers.dashboard_summary._get_critical_deadlines",
            new_callable=AsyncMock,
            return_value=0,
        ),
        patch(
            "backend.app.routers.dashboard_summary._get_revenue_stats",
            new_callable=AsyncMock,
            return_value={"total_revenue": 0, "paid_revenue": 0, "outstanding_revenue": 0},
        ),
        patch(
            "backend.app.routers.dashboard_summary._calculate_revenue_growth",
            new_callable=AsyncMock,
            return_value=0.0,
        ),
        patch(
            "backend.app.routers.dashboard_summary._get_total_clients",
            new_callable=AsyncMock,
            return_value=0,
        ),
    ):
        summary = await get_dashboard_summary(current_user=current_user, db_pool=pool)

    return summary, conn


def _list_call(conn: _FakeInteractionConnection) -> tuple[str, tuple[Any, ...]]:
    matches = [call for call in conn.fetch_calls if "FROM interactions i" in call[0]]
    assert len(matches) == 1, f"list_interactions did not query the pool: {conn.fetch_calls}"
    return matches[0]


def _stats_calls(conn: _FakeInteractionConnection) -> list[tuple[str, tuple[Any, ...]]]:
    matches = [
        call
        for call in [*conn.fetch_calls, *conn.fetchrow_calls]
        if "FROM interactions i" not in call[0]
    ]
    assert len(matches) == 4, f"get_interactions_stats did not run all four queries: {matches}"
    return matches


@pytest.mark.asyncio
async def test_non_admin_gets_real_interaction_panels_scoped_to_caller_email():
    summary, conn = await _run_summary(MEMBER)

    assert summary["system_status"] == "healthy"
    assert summary["stats"]["whatsappUnread"] == 3
    assert summary["stats"]["hoursWorked"] == "1h 0m"
    assert summary["data"]["interactions"] == [
        {
            "id": "42",
            "contactName": "Anonymous",
            "message": "Synthetic WhatsApp message",
            "timestamp": "2026-12-",
            "isRead": True,
            "hasAiSuggestion": True,
            "practiceId": 11,
        }
    ]

    list_sql, list_params = _list_call(conn)
    assert "LOWER(c.assigned_to) = ANY($1::text[])" in list_sql
    assert "LOWER(i.team_member) = ANY($1::text[])" in list_sql
    assert list_params == (["member@example.test"], "whatsapp", 5, 0)

    for sql, params in _stats_calls(conn):
        assert "LOWER(team_member) = ANY($1::text[])" in sql
        assert "AND FALSE" not in sql
        assert params == (["member@example.test"],)


@pytest.mark.asyncio
async def test_admin_gets_real_interaction_panels_without_caller_scope_params():
    summary, conn = await _run_summary(ADMIN)

    assert summary["system_status"] == "healthy"
    assert summary["stats"]["whatsappUnread"] == 3
    assert summary["stats"]["hoursWorked"] == "1h 0m"
    assert [item["id"] for item in summary["data"]["interactions"]] == ["42"]

    list_sql, list_params = _list_call(conn)
    assert "assigned_to" not in list_sql
    assert list_params == ("whatsapp", 5, 0)

    for sql, params in _stats_calls(conn):
        assert "assigned_to" not in sql
        assert params == ()
