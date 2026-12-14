"""Every aggregate of GET /api/crm/shared-memory/team-overview follows the caller's scope."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.app.routers.crm_shared_memory import (
    DEFAULT_RECENT_DAYS,
    RENEWALS_DASHBOARD_DAYS,
    get_team_overview,
)

CALLER_SCOPE = ["member@example.test"]
NON_ADMIN = {"email": "member@example.test", "role": "team"}
ADMIN = {"email": "admin@example.test", "role": "admin"}

EXPECTED_ADMIN_QUERIES = [
    (
        "fetchrow",
        "SELECT COUNT(*) as count FROM clients WHERE status = 'active'",
        (),
    ),
    (
        "fetch",
        "\n"
        "                SELECT p.status, COUNT(*) as count\n"
        "                FROM practices p\n"
        "                JOIN clients c ON p.client_id = c.id\n"
        "             GROUP BY p.status",
        (),
    ),
    (
        "fetch",
        "\n"
        "                SELECT assigned_to, COUNT(*) as count\n"
        "                FROM practices\n"
        "                WHERE assigned_to IS NOT NULL\n"
        "                AND status IN ('inquiry', 'waiting_documents', 'sending_invoice', 'on_process')\n"
        "                GROUP BY assigned_to\n"
        "                ORDER BY count DESC\n"
        "                ",
        (),
    ),
    (
        "fetchrow",
        "\n"
        "                SELECT COUNT(*) as count\n"
        "                FROM practices\n"
        "                WHERE expiry_date IS NOT NULL\n"
        "                AND expiry_date > CURRENT_DATE\n"
        "                AND expiry_date <= CURRENT_DATE + INTERVAL '1 day' * $1\n"
        "                ",
        (RENEWALS_DASHBOARD_DAYS,),
    ),
    (
        "fetchrow",
        "\n"
        "                SELECT COUNT(*) as count\n"
        "                FROM interactions\n"
        "                WHERE interaction_date >= NOW() - INTERVAL '1 day' * $1\n"
        "                ",
        (DEFAULT_RECENT_DAYS,),
    ),
    (
        "fetch",
        "\n"
        "                SELECT\n"
        "                    pt.code,\n"
        "                    pt.name,\n"
        "                    COUNT(p.id) as count\n"
        "                FROM practices p\n"
        "                JOIN practice_types pt ON p.practice_type_id = pt.id\n"
        "                WHERE p.status IN ('inquiry', 'waiting_documents', 'sending_invoice', 'on_process')\n"
        "                GROUP BY pt.code, pt.name\n"
        "                ORDER BY count DESC\n"
        "                ",
        (),
    ),
]


def _recording_pool() -> tuple[MagicMock, list[tuple[str, str, tuple[Any, ...]]]]:
    queries: list[tuple[str, str, tuple[Any, ...]]] = []
    conn = MagicMock()

    async def _fetchrow(query: str, *params: Any) -> dict[str, int]:
        queries.append(("fetchrow", query, params))
        return {"count": 0}

    async def _fetch(query: str, *params: Any) -> list[dict[str, Any]]:
        queries.append(("fetch", query, params))
        if "GROUP BY p.status" in query:
            return [{"status": "on_process", "count": 2}]
        if "GROUP BY p.assigned_to" in query or "GROUP BY assigned_to" in query:
            return [{"assigned_to": CALLER_SCOPE[0], "count": 2}]
        if "GROUP BY pt.code" in query:
            return [{"code": "KITAS", "name": "KITAS", "count": 1}]
        return []

    conn.fetchrow = AsyncMock(side_effect=_fetchrow)
    conn.fetch = AsyncMock(side_effect=_fetch)

    class _Acquire:
        async def __aenter__(self) -> MagicMock:
            return conn

        async def __aexit__(self, *args: Any) -> None:
            return None

    pool = MagicMock()
    pool.acquire = MagicMock(return_value=_Acquire())
    return pool, queries


def _stub_cache_miss(monkeypatch: pytest.MonkeyPatch) -> None:
    for cell in get_team_overview.__closure__ or ():
        cache = cell.cell_contents
        if hasattr(cache, "_generate_key") and hasattr(cache, "get") and hasattr(cache, "set"):
            monkeypatch.setattr(cache, "get", AsyncMock(return_value=None))
            monkeypatch.setattr(cache, "set", AsyncMock(return_value=True))
            return
    raise AssertionError("get_team_overview did not retain a cache instance")


def _normalized(entry: tuple[str, str, tuple[Any, ...]]) -> tuple[str, tuple[Any, ...]]:
    _, sql, params = entry
    return " ".join(sql.split()), params


@pytest.mark.asyncio
async def test_non_admin_scopes_all_six_aggregate_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_cache_miss(monkeypatch)
    pool, queries = _recording_pool()

    result = await get_team_overview(current_user=NON_ADMIN, db_pool=pool)

    assert len(queries) == 6

    clients_sql, clients_params = _normalized(queries[0])
    assert "FROM clients WHERE status = 'active'" in clients_sql
    assert "AND LOWER(assigned_to) = ANY($1::text[])" in clients_sql
    assert clients_params == (CALLER_SCOPE,)

    status_sql, status_params = _normalized(queries[1])
    assert "JOIN clients c ON p.client_id = c.id" in status_sql
    assert "WHERE LOWER(c.assigned_to) = ANY($1::text[])" in status_sql
    assert status_params == (CALLER_SCOPE,)

    member_sql, member_params = _normalized(queries[2])
    assert "SELECT p.assigned_to AS assigned_to" in member_sql
    assert "JOIN clients c ON c.id = p.client_id" in member_sql
    assert "AND LOWER(c.assigned_to) = ANY($1::text[])" in member_sql
    assert "GROUP BY p.assigned_to ORDER BY count DESC" in member_sql
    assert member_params == (CALLER_SCOPE,)

    renewals_sql, renewals_params = _normalized(queries[3])
    assert "JOIN clients c ON c.id = p.client_id" in renewals_sql
    assert "INTERVAL '1 day' * $1" in renewals_sql
    assert "AND LOWER(c.assigned_to) = ANY($2::text[])" in renewals_sql
    assert renewals_params == (RENEWALS_DASHBOARD_DAYS, CALLER_SCOPE)

    interactions_sql, interactions_params = _normalized(queries[4])
    assert "INTERVAL '1 day' * $1" in interactions_sql
    assert (
        "AND (LOWER(team_member) = ANY($2::text[]) OR client_id IN "
        "(SELECT id FROM clients WHERE LOWER(assigned_to) = ANY($2::text[])))"
    ) in interactions_sql
    assert interactions_params == (DEFAULT_RECENT_DAYS, CALLER_SCOPE)

    type_sql, type_params = _normalized(queries[5])
    assert "JOIN clients c ON c.id = p.client_id" in type_sql
    assert "AND LOWER(c.assigned_to) = ANY($1::text[])" in type_sql
    assert "ORDER BY count DESC" in type_sql
    assert type_params == (CALLER_SCOPE,)

    assert result == {
        "total_active_clients": 0,
        "practices_by_status": {"on_process": 2},
        "active_practices_by_team_member": [{"assigned_to": CALLER_SCOPE[0], "count": 2}],
        "renewals_next_30_days": 0,
        "interactions_last_7_days": 0,
        "active_practices_by_type": [{"code": "KITAS", "name": "KITAS", "count": 1}],
    }


@pytest.mark.asyncio
async def test_admin_keeps_unscoped_sql_and_params(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_cache_miss(monkeypatch)
    pool, queries = _recording_pool()

    await get_team_overview(current_user=ADMIN, db_pool=pool)

    assert queries == EXPECTED_ADMIN_QUERIES
