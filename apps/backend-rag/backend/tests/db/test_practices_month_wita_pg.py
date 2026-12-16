"""The practice month filter cuts months at Bali midnight, on the real timestamptz columns.

Real router function on a real PostgreSQL in a per-test schema. The edges are chosen one second
either side of 2026-12-01 00:00 WITA (= 2026-11-30 16:00 UTC), so only the SQL comparison can
decide them. Invented people and example.test addresses only.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.app.routers import crm_practices
from backend.tests.db.test_practice_status_history_pg import _build_schema

ADMIN = {"email": "admin@example.test", "role": "admin"}


def _dsn() -> str:
    """A local test database or the mandate-owned disposable cluster pgrun.sh provides."""
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    local_test_db = (
        bool(dsn) and url.hostname in {"localhost", "127.0.0.1", "::1"} and "test" in url.path
    )
    expected_system = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    disposable = bool(expected_system) and "universal_db_test" in url.path
    if not (local_test_db or disposable):
        pytest.skip("Requires a local test database or the mandate-owned disposable PostgreSQL")
    return dsn


@pytest_asyncio.fixture
async def pool(monkeypatch: pytest.MonkeyPatch):
    dsn = _dsn()
    schema = "month_wita_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({ADMIN["email"]: "all"}))
    monkeypatch.setattr(crm_practices, "invalidate_cache", AsyncMock(return_value=0))
    monkeypatch.setattr(crm_practices, "spawn", MagicMock())
    db = await asyncpg.create_pool(
        dsn, min_size=1, max_size=2, server_settings={"search_path": schema}
    )
    try:
        await _build_schema(db)
        await db.execute(
            "CREATE TABLE client_family_members"
            " (id BIGINT PRIMARY KEY, client_id INTEGER, full_name VARCHAR, relationship VARCHAR)"
        )
        yield db
    finally:
        await db.close()
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


def _utc(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


async def _practice(
    pool: asyncpg.Pool,
    *,
    created_at: datetime,
    status: str = "on_process",
    completion_date: datetime | None = None,
    historical: bool = False,
) -> int:
    client = await pool.fetchval(
        "INSERT INTO clients (full_name, email, assigned_to)"
        " VALUES ('Synthetic Person','p@example.test',$1) RETURNING id",
        ADMIN["email"],
    )
    return await pool.fetchval(
        """INSERT INTO practices (client_id, practice_type_id, practice_type_code, status,
               assigned_to, created_by, quoted_price, created_at, completion_date, metadata)
           SELECT $1, id, code, $2, $3, $3, 1000000, $4, $5,
                  CASE WHEN $6 THEN '{"historical_tax_completion": {}}'::jsonb ELSE '{}'::jsonb END
           FROM practice_types WHERE code = 'ext_b1_voa'
           RETURNING id""",
        client,
        status,
        ADMIN["email"],
        created_at,
        completion_date,
        historical,
    )


async def _listed(pool: asyncpg.Pool, month: str | None) -> set[int]:
    rows = await crm_practices.list_practices(
        db_pool=pool, current_user=ADMIN, month=month, limit=200
    )
    return {item["id"] for item in rows}


async def _seed(pool: asyncpg.Pool) -> dict[str, int]:
    ids = {
        "A": await _practice(pool, created_at=_utc(2026, 11, 30, 15, 59, 59)),
        "B": await _practice(pool, created_at=_utc(2026, 11, 30, 16, 0, 0)),
        "C": await _practice(pool, created_at=_utc(2026, 12, 31, 15, 59, 59)),
        "D": await _practice(pool, created_at=_utc(2026, 12, 31, 16, 0, 0)),
        "E": await _practice(pool, created_at=_utc(2026, 6, 1, 3)),
        "F": await _practice(pool, created_at=_utc(2026, 12, 10, 3), status="cancelled"),
        "G": await _practice(
            pool,
            created_at=_utc(2026, 6, 1, 3),
            status="completed",
            completion_date=_utc(2026, 11, 30, 16, 0, 0),
            historical=True,
        ),
    }
    await pool.execute(
        "INSERT INTO activity_log (entity_type, entity_id, action, performed_by, performed_at)"
        " VALUES ('practice', $1, 'updated', 'admin@example.test', $2)",
        ids["E"],
        _utc(2026, 11, 30, 17, 0, 0),
    )
    return ids


@pytest.mark.asyncio
async def test_month_edges_follow_bali_midnight(pool: asyncpg.Pool) -> None:
    ids = await _seed(pool)

    assert await _listed(pool, "2026-11") == {ids["A"]}
    assert await _listed(pool, "2026-12") == {ids["B"], ids["C"], ids["E"], ids["G"]}
    assert await _listed(pool, "2027-01") == {ids["D"]}


@pytest.mark.asyncio
async def test_cancelled_is_in_no_month_and_no_month_lists_everything(pool: asyncpg.Pool) -> None:
    ids = await _seed(pool)

    for month in ("2026-11", "2026-12", "2027-01"):
        assert ids["F"] not in await _listed(pool, month)
    assert await _listed(pool, None) == set(ids.values())
    assert await _listed(pool, "") == set(ids.values())
