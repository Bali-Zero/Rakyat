"""Boundary, batch and writer-lock checks for an isolated test Postgres."""

import asyncio
import os
import re
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.core import row_retention as retention

_DSN = os.environ.get("TEST_DATABASE_URL", "")
_TARGET = urlparse(_DSN)
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        _TARGET.hostname not in {"localhost", "127.0.0.1"}
        or not re.fullmatch(r"/(?:test|\w+_test)(?:_gw\d+)?", _TARGET.path)
        or bool(_TARGET.query),
        reason="requires an isolated local test database",
    ),
]


@pytest_asyncio.fixture
async def pool():
    schema = f"rows_{uuid4().hex}"
    admin = await asyncpg.connect(_DSN)
    try:
        await admin.execute(f"CREATE SCHEMA {schema}")
        async with asyncpg.create_pool(
            _DSN, min_size=1, max_size=2, server_settings={"search_path": schema}
        ) as db:
            migration = (
                Path(__file__).parents[3] / "db/migrations_v2/126_email_send_log.sql"
            ).read_text()
            await db.execute(migration.split("-- Seed kill-switch")[0])
            garuda = (
                Path(__file__).parents[3] / "db/migrations_v2/286_garuda_voa_check_results.sql"
            ).read_text()
            start = garuda.index("CREATE TABLE public.garuda_voa_check_idempotency")
            end = garuda.index("-- (d) Widen", start)
            await db.execute(garuda[start:end].replace("public.", f"{schema}."))
            await db.execute(
                "CREATE TABLE memory_facts (id BIGSERIAL PRIMARY KEY, user_id TEXT NOT NULL DEFAULT 'a', source TEXT,"
                " created_at TIMESTAMPTZ NOT NULL)"
            )
            yield db
    finally:
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


def _period(table: str) -> retention.Period:
    return next(period for period in retention.PERIODS if period.table == table)


async def test_exact_boundary_and_default_off(pool, monkeypatch) -> None:
    period = _period("email_send_log")
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(
            "INSERT INTO email_send_log (email_type, to_email, status, created_at)"
            " SELECT 'synthetic', 'redacted@example.test', 'sent', NOW() - age"
            " FROM unnest(ARRAY[INTERVAL '364 days', INTERVAL '365 days',"
            " INTERVAL '366 days']) AS age"
        )
        monkeypatch.delenv("ROW_RETENTION_TABLES", raising=False)
        assert await retention.purge(conn, period, 10) == 0
        assert await retention.due(conn, period) == 1
        monkeypatch.setenv("ROW_RETENTION_TABLES", period.table)
        assert await retention.purge(conn, period, 10) == 1
        assert await conn.fetchval("SELECT COUNT(*) FROM email_send_log") == 2
        assert await retention.due(conn, period) == 0


async def test_memory_keeps_other_sources_and_limit_keeps_newer_rows(pool, monkeypatch) -> None:
    monkeypatch.setenv("ROW_RETENTION_TABLES", "memory_facts")
    await pool.execute(
        "INSERT INTO memory_facts (user_id, source, created_at) VALUES"
        " ('a', 'system', NOW() - INTERVAL '370 days'),"
        " ('a', 'system', NOW() - INTERVAL '366 days'),"
        " ('b', 'system', NOW() - INTERVAL '364 days'),"
        " ('a', 'team_database', NOW() - INTERVAL '400 days'),"
        " ('a', 'other', NOW() - INTERVAL '400 days'),"
        " ('a', NULL, NOW() - INTERVAL '400 days')"
    )
    period = _period("memory_facts")
    assert await retention.due(pool, period) == 2
    assert await retention.purge(pool, period, 1) == 1
    assert [row["id"] for row in await pool.fetch("SELECT id FROM memory_facts ORDER BY id")] == [
        2,
        3,
        4,
        5,
        6,
    ]


async def test_notes_about_an_active_person_stay(pool, monkeypatch) -> None:
    monkeypatch.setenv("ROW_RETENTION_TABLES", "memory_facts")
    await pool.execute(
        "INSERT INTO memory_facts (user_id, source, created_at) VALUES"
        " ('active', 'system', NOW() - INTERVAL '400 days'),"
        " ('active', 'team_database', NOW() - INTERVAL '10 days'),"
        " ('silent', 'system', NOW() - INTERVAL '400 days')"
    )
    period = _period("memory_facts")
    assert await retention.due(pool, period) == 1
    assert await retention.purge(pool, period, 10) == 1
    left = await pool.fetch("SELECT DISTINCT user_id FROM memory_facts")
    assert [row["user_id"] for row in left] == ["active"]


async def test_locked_oldest_row_does_not_hold_up_a_batch(pool, monkeypatch) -> None:
    monkeypatch.setenv("ROW_RETENTION_TABLES", "memory_facts")
    await pool.execute(
        "INSERT INTO memory_facts (source, created_at) VALUES"
        " ('system', NOW() - INTERVAL '370 days'),"
        " ('system', NOW() - INTERVAL '366 days')"
    )
    async with pool.acquire() as writer, writer.transaction():
        await writer.fetchrow("SELECT * FROM memory_facts WHERE id = 1 FOR UPDATE")
        assert await asyncio.wait_for(retention.purge(pool, _period("memory_facts"), 1), 2) == 1
        assert await writer.fetchval("SELECT COUNT(*) FROM memory_facts WHERE id = 1") == 1


async def test_idempotency_respects_the_migration_trigger_and_explicit_expiry(
    pool, monkeypatch
) -> None:
    period = _period("garuda_voa_check_idempotency")
    monkeypatch.setenv("ROW_RETENTION_TABLES", period.table)
    await pool.execute(
        "INSERT INTO garuda_voa_check_idempotency"
        " (key_sha256, canonical_payload_sha256, created_at, expires_at) VALUES"
        " ($1, $1, NOW() - INTERVAL '91 days', NOW() - INTERVAL '61 days'),"
        " ($2, $2, NOW() - INTERVAL '91 days', NOW() + INTERVAL '1 day'),"
        " ($3, $3, NOW() - INTERVAL '89 days', NOW() - INTERVAL '59 days')",
        b"a" * 32,
        b"b" * 32,
        b"c" * 32,
    )
    assert period.days > 30
    assert await retention.due(pool, period) == 1
    assert await retention.purge(pool, period, 10) == 1
    assert await pool.fetchval("SELECT COUNT(*) FROM garuda_voa_check_idempotency") == 2
