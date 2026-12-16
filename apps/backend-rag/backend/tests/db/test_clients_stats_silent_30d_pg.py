"""Clients without a passport expiry on file still count as silent for 30 days (real Postgres).

``GET /api/crm/clients/stats/overview`` computes ``expired``, ``expiring_soon`` and
``silent_30d`` in one aggregate over non-deleted, non-inactive clients. Filtering the
whole query on ``passport_expiry IS NOT NULL`` silently drops leads, company clients and
imports without a passport from ``silent_30d`` (where a NULL ``last_interaction_date``
already counts as silent). The passport predicate belongs in the two passport FILTERs only.
"""

from __future__ import annotations

import os
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import Request

from backend.app.routers import crm_clients

_SCHEMA_SQL = """
CREATE TABLE clients (
    id SERIAL PRIMARY KEY,
    status VARCHAR,
    deleted_at TIMESTAMPTZ,
    passport_expiry DATE,
    last_interaction_date TIMESTAMPTZ,
    assigned_to VARCHAR,
    tax_consultant VARCHAR,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE practice_types (
    id SERIAL PRIMARY KEY,
    name VARCHAR NOT NULL
);
CREATE TABLE practices (
    id SERIAL PRIMARY KEY,
    practice_type_id INTEGER REFERENCES practice_types(id),
    assigned_to VARCHAR
);
"""

_ADMIN = {"email": "synthetic.admin@example.invalid", "role": "admin"}
_OWNER = {"email": "synthetic.owner@example.invalid", "role": "Consultant"}


@pytest_asyncio.fixture
async def pool():
    """A per-test schema on TEST_DATABASE_URL (the one the CI shard provides)."""
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "clients_stats_silent_30d_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    db = None
    try:
        db = await asyncpg.create_pool(
            dsn, min_size=1, max_size=4, server_settings={"search_path": schema}
        )
        await db.execute(_SCHEMA_SQL)
        yield db
    finally:
        if db is not None:
            await db.close()
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


async def _seed_client(
    pool: asyncpg.Pool,
    *,
    status: str,
    passport_expiry: date | None = None,
    last_interaction_date: datetime | None = None,
    deleted_at: datetime | None = None,
    assigned_to: str | None = None,
) -> int:
    return await pool.fetchval(
        """INSERT INTO clients (
               status, passport_expiry, last_interaction_date, deleted_at, assigned_to
           ) VALUES ($1, $2, $3, $4, $5)
           RETURNING id""",
        status,
        passport_expiry,
        last_interaction_date,
        deleted_at,
        assigned_to,
    )


@pytest.mark.asyncio
async def test_silent_30d_counts_clients_without_passport_expiry(pool: asyncpg.Pool) -> None:
    now = datetime.now(UTC)
    today = now.date()

    # A: active, no passport expiry, never contacted -> silent
    await _seed_client(pool, status="active")
    # B: active, passport expiring in 30 days, silent for 90 days -> expiring_soon + silent
    await _seed_client(
        pool,
        status="active",
        passport_expiry=today + timedelta(days=30),
        last_interaction_date=now - timedelta(days=90),
    )
    # C: active, passport expired, contacted yesterday -> expired, not silent
    await _seed_client(
        pool,
        status="active",
        passport_expiry=today - timedelta(days=1),
        last_interaction_date=now - timedelta(days=1),
    )
    # D: active, no passport expiry, contacted yesterday -> not silent
    await _seed_client(pool, status="active", last_interaction_date=now - timedelta(days=1))
    # E: inactive, no passport expiry, never contacted -> excluded
    await _seed_client(pool, status="inactive")
    # F: soft-deleted, no passport expiry, never contacted -> excluded
    await _seed_client(pool, status="active", deleted_at=now)
    # G: active, no passport expiry, silent for 40 days, owned by the scoped user -> silent
    await _seed_client(
        pool,
        status="active",
        last_interaction_date=now - timedelta(days=40),
        assigned_to=_OWNER["email"],
    )

    request = Request({"type": "http", "method": "GET", "headers": []})
    global_stats = await crm_clients.get_clients_stats.__wrapped__(
        _request=request, db_pool=pool, current_user=_ADMIN
    )

    assert global_stats["silent_30d"] == 3  # A, B, G
    assert global_stats["passport_expired"] == 1  # C
    assert global_stats["passport_expiring_soon"] == 1  # B

    scoped_stats = await crm_clients.get_clients_stats.__wrapped__(
        _request=request, db_pool=pool, current_user=_OWNER
    )

    assert scoped_stats["silent_30d"] == 1  # G
    assert scoped_stats["passport_expired"] == 0
    assert scoped_stats["passport_expiring_soon"] == 0
