"""Run with backend/tests/db/run_disposable_conversation_pg.py and synthetic rows only."""

import asyncio
import os
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.services.memory.memory_service_postgres import MemoryServicePostgres

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def workers():
    dsn = os.environ.get("NUZ_UNIVERSAL_PG_DSN")
    expected = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    if not dsn or not expected:
        pytest.skip("Requires a disposable PostgreSQL cluster")
    admin = await asyncpg.connect(dsn)
    services = []
    try:
        identity = await admin.fetchrow(
            "SELECT current_user, current_database(), system_identifier::text "
            "FROM pg_control_system()"
        )
        assert tuple(identity) == ("universal_db_test_owner", "universal_db_test", expected)
        schema = "memory_" + uuid4().hex
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        await admin.execute(f'SET search_path TO "{schema}"')
        await admin.execute("""
            CREATE TABLE user_stats (
                user_id text PRIMARY KEY, conversations_count int, searches_count int,
                summary text, updated_at timestamptz, last_activity timestamptz
            );
            CREATE TABLE memory_facts (
                id serial PRIMARY KEY, user_id text, content text, fact_type text,
                confidence double precision, source text, metadata jsonb, created_at timestamptz
            );
        """)
        for _ in range(2):
            service = MemoryServicePostgres(dsn)
            service.pool = await asyncpg.create_pool(
                dsn, min_size=1, max_size=4, server_settings={"search_path": schema}
            )
            services.append(service)
        await asyncio.gather(*(worker.get_memory("subject") for worker in services))
        yield services[0], services[1], admin
    finally:
        for worker in services:
            await worker.close()
        await admin.close()


async def test_concurrent_increments_and_stale_summary_writer(workers):
    a, b, db = workers
    for counter in ("conversations", "searches"):
        assert all(
            await asyncio.gather(
                *(worker.increment_counter("subject", counter) for worker in [a, b] * 4)
            )
        )
    assert await a.update_summary("subject", "current")
    assert await b.increment_counter("subject", "searches")
    row = await db.fetchrow("SELECT conversations_count, searches_count, summary FROM user_stats")
    assert tuple(row) == (8, 9, "current")


async def test_stale_worker_cannot_erase_an_unrelated_field(workers):
    a, b, db = workers
    assert await a.increment_counter("subject", "conversations")
    assert await b.update_summary("subject", "second")
    assert await a.increment_counter("subject", "searches")
    row = await db.fetchrow("SELECT conversations_count, searches_count, summary FROM user_stats")
    assert tuple(row) == (1, 1, "second")


async def test_duplicate_fact_writers_share_one_owner_boundary(workers):
    a, b, db = workers
    results = await asyncio.gather(
        a.add_fact("subject", "  Prefer   Italian  "),
        b.add_fact("subject", "prefer Italian"),
        a.save_fact("subject", "prefer\tITALIAN"),
        b.add_fact("other", "prefer Italian"),
    )
    assert sum(results[:3]) == 1
    assert results[-1]
    assert await db.fetchval("SELECT count(*) FROM memory_facts") == 2


async def test_recent_facts_after_a_cold_load_and_append(workers):
    a, b, _ = workers
    cap = a.MAX_FACTS
    for i in range(cap):
        assert await a.add_fact("subject", f"fact {i}")
    await b.get_memory("subject", force_refresh=True)
    assert await b.add_fact("subject", f"fact {cap}")
    warm = (await b.get_memory("subject")).profile_facts
    cold = (await b.get_memory("subject", force_refresh=True)).profile_facts
    assert warm == cold == [f"fact {i}" for i in range(cap, 0, -1)]
    assert not await a.add_fact("subject", "FACT 0")


async def test_failed_write_does_not_publish_an_increment_to_cache(workers):
    a, _, db = workers
    await db.execute(
        "ALTER TABLE user_stats ADD CONSTRAINT only_one CHECK (conversations_count < 2)"
    )
    assert await a.increment_counter("subject", "conversations")
    assert not await a.increment_counter("subject", "conversations")
    assert (await a.get_memory("subject")).counters["conversations"] == 1
    assert await db.fetchval("SELECT conversations_count FROM user_stats") == 1
