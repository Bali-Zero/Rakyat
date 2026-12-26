"""Cancelled practices stay out of the money figures of the dashboards (real Postgres).

Owner decision Q20 (2026-12-15), already in force on the /clients strip: a cancelled practice is
not revenue and not money to collect, a NULL status keeps counting, and what is left to collect
is net of partial payments. The endpoint functions are the real ones; only the tables that are
not about practices (bank statements, conversations, queries) answer empty.
"""

from __future__ import annotations

import os
import re
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.app.routers import analytics, crm_analytics, dashboard_summary

_SCHEMA_SQL = """
CREATE TABLE practice_types (id SERIAL PRIMARY KEY, code VARCHAR NOT NULL, name VARCHAR NOT NULL);
CREATE TABLE clients (
    id SERIAL PRIMARY KEY, assigned_to VARCHAR, status VARCHAR DEFAULT 'active',
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE practices (
    id SERIAL PRIMARY KEY, client_id INTEGER REFERENCES clients(id),
    practice_type_id INTEGER REFERENCES practice_types(id), status VARCHAR,
    quoted_price NUMERIC, actual_price NUMERIC, payment_status VARCHAR DEFAULT 'unpaid',
    paid_amount NUMERIC, expiry_date DATE, assigned_to VARCHAR,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO practice_types (code, name) VALUES ('synthetic_service', 'Synthetic Service');
"""
_OWN_TABLES = {"practices", "clients", "practice_types"}
_OWNER = "owner@example.test"
_ADMIN = {"email": "admin@example.test", "role": "admin"}

# status, actual price, payment status, paid amount. Not cancelled: price 10 + 2 + 5 + 1 = 18,
# paid 10, left 2 + (5 - 3) + 1 = 5, unpaid 2 (3 left). Each cancelled row is a different size.
_ROWS = [
    ("completed", 10, "paid", 10),
    ("on_process", 2, "unpaid", None),
    ("on_process", 5, "partial", 3),
    (None, 1, "unpaid", 0),
    ("cancelled", 100, "unpaid", None),
    ("cancelled", 2000, "partial", 500),
    ("cancelled", 30000, "paid", 30000),
]


class _PracticeTablesOnly:
    """Sends a query to Postgres when it reads practice tables only; the rest answers empty."""

    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = conn

    @staticmethod
    def _ours(sql: str) -> bool:
        tables = set(re.findall(r"\b(?:FROM|JOIN)\s+([a-z_]+)", sql))
        return bool(tables) and tables <= _OWN_TABLES

    async def fetchrow(self, sql: str, *args: Any) -> Any:
        return await self._conn.fetchrow(sql, *args) if self._ours(sql) else defaultdict(int)

    async def fetchval(self, sql: str, *args: Any) -> Any:
        return await self._conn.fetchval(sql, *args) if self._ours(sql) else 0

    async def fetch(self, sql: str, *args: Any) -> Any:
        return await self._conn.fetch(sql, *args) if self._ours(sql) else []


class _Pool:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = _PracticeTablesOnly(conn)

    @asynccontextmanager
    async def acquire(self):
        yield self._conn


@pytest_asyncio.fixture
async def pool():
    """A per-test schema on TEST_DATABASE_URL (the one the CI shard provides)."""
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "money_cancelled_" + uuid4().hex
    conn = await asyncpg.connect(dsn, server_settings={"search_path": schema})
    try:
        await conn.execute(f"CREATE SCHEMA {schema}")
        await conn.execute(_SCHEMA_SQL)
        client_id = await conn.fetchval(
            "INSERT INTO clients (assigned_to) VALUES ($1) RETURNING id", _OWNER
        )
        await conn.executemany(
            """INSERT INTO practices (client_id, practice_type_id, assigned_to, status,
                   actual_price, quoted_price, payment_status, paid_amount)
               VALUES ($1, 1, $2, $3, $4, $4, $5, $6)""",
            [(client_id, _OWNER, *row) for row in _ROWS],
        )
        yield _Pool(conn)
    finally:
        await conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await conn.close()


@pytest.fixture(params=[None, [_OWNER]], ids=["everyone", "one-assignee"])
def scope(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(crm_analytics, "get_crm_user_filter", lambda _user: request.param)


@pytest.mark.asyncio
async def test_revenue_summary(pool: _Pool, scope: None) -> None:
    result = await crm_analytics.get_revenue_summary(current_user=_ADMIN, db_pool=pool)
    assert (result["total_quoted"], result["total_actual"]) == (18, 18)
    assert (result["total_paid"], result["total_outstanding"]) == (10, 5)
    assert result["avg_per_client"] == 18


@pytest.mark.asyncio
async def test_team_performance(pool: _Pool, scope: None) -> None:
    (member,) = await crm_analytics.get_team_performance(
        period_days=30, current_user=_ADMIN, db_pool=pool
    )
    assert (member["revenue_generated"], member["completed_cases"]) == (10, 1)


@pytest.mark.asyncio
async def test_processes_by_type_counts_every_case_but_no_cancelled_money(
    pool: _Pool, scope: None
) -> None:
    (kind,) = await crm_analytics.get_processes_by_type(current_user=_ADMIN, db_pool=pool)
    assert (kind["total_revenue"], kind["total_cases"]) == (18, len(_ROWS))


@pytest.mark.asyncio
async def test_client_trend(pool: _Pool, scope: None) -> None:
    months = await crm_analytics.get_client_trend(months=1, current_user=_ADMIN, db_pool=pool)
    assert [m["revenue"] for m in months] == [18]


@pytest.mark.asyncio
async def test_dashboard_revenue_block(pool: _Pool) -> None:
    assert await dashboard_summary._get_revenue_stats(pool) == {
        "total_revenue": 18,
        "paid_revenue": 10,
        "outstanding_revenue": 5,
    }


@pytest.mark.asyncio
async def test_overdue_count_and_total(pool: _Pool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dashboard_summary, "_may_read_company_finance", lambda _user: True)
    answer = await dashboard_summary.get_role_metrics(
        role="accounting", user_id="", _current_user=_ADMIN, db_pool=pool
    )
    metrics = answer["metrics"]
    assert (metrics["fatture_overdue"], metrics["overdue_total"]) == (2, 3)


@pytest.mark.asyncio
async def test_analytics_dashboard(pool: _Pool, monkeypatch: pytest.MonkeyPatch) -> None:
    import redis.asyncio

    def no_cache(*_: object, **__: object) -> None:
        raise ConnectionError("no cache in this test")

    monkeypatch.setattr(redis.asyncio.Redis, "from_url", no_cache)
    crm = (await analytics.get_analytics_dashboard(period=30, db_pool=pool))["crm"]
    assert (crm["revenue_quoted"], crm["revenue_paid"]) == (18, 10)
    assert (crm["revenue_outstanding"], crm["practices_total"]) == (5, len(_ROWS))
