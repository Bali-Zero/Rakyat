"""Two staff members open the same extension at the same moment (V5): one practice is created.

The other tests of the clock run inside one rolled-back transaction on one connection, so they cannot
show that the practice's row lock serialises two openings. Here a scratch schema is committed and two
connections each run ``answer_extension``. The first opening to reach the creation core holds there
until the other opening either reaches it too, or is seen by PostgreSQL waiting on the first one's
backend (``pg_blocking_pids``); after five seconds with neither, the test fails. Without the row lock
both reach the creation and two practices are created; with it, the second waits, then replays. The
schema is dropped at the end. Invented names and ``example.test`` addresses only.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from datetime import date
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.app.core.config import settings
from backend.app.routers import crm_practices
from backend.db.migration_base import split_migration_sql
from backend.services.crm import practice_stay as module
from backend.tests.db.test_create_practice_on_pg import DDL, PoolDouble
from backend.tests.db.test_practice_stay_pg import CLOCK_DDL, MIGRATION, STAFF, TODAY

pytestmark = pytest.mark.integration

WAIT_SECONDS = 5.0


async def _build(setup: asyncpg.Connection, schema: str) -> None:
    await setup.execute(f"SET search_path TO {schema}, public")
    await setup.execute(DDL)
    await setup.execute(CLOCK_DDL)
    await setup.execute(split_migration_sql(MIGRATION.read_text(encoding="utf-8"))[0])
    await setup.execute(
        "INSERT INTO practices (id, client_id, assigned_to, status, practice_type_id,"
        " created_at) VALUES (101, 1, $1, 'completed', 1, '2026-11-20 02:00+00')",
        STAFF["email"],
    )
    await setup.execute("INSERT INTO practice_delivery_completions VALUES (101)")
    await setup.execute(
        "INSERT INTO practice_stay_dates (practice_id, entry_date, entry_source, written_by,"
        " confirmed_by, confirmed_at) VALUES (101, $1, 'confirmed', $2, $2, now())",
        date(2026, 12, 12),
        STAFF["email"],
    )


@pytest_asyncio.fixture
async def two(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "zz_stay_race_" + uuid4().hex
    setup = await asyncpg.connect(dsn)
    workers: list[asyncpg.Connection] = []
    created_schema = False
    try:
        await setup.execute(f"CREATE SCHEMA {schema}")
        created_schema = True
        await _build(setup, schema)
        for _ in range(2):
            workers.append(
                await asyncpg.connect(dsn, server_settings={"search_path": f"{schema},public"})
            )
        monkeypatch.setattr(module, "business_today", lambda: TODAY)
        monkeypatch.setattr(settings, "service_cards_seeding_codes", "")

        async def no_cache(*_args: object, **_kwargs: object) -> int:
            return 0

        monkeypatch.setattr(crm_practices, "invalidate_cache", no_cache)
        yield workers[0], workers[1], setup
    finally:
        try:
            for conn in workers:
                with contextlib.suppress(Exception):
                    await conn.close()
        finally:
            try:
                if created_schema:
                    await setup.execute(f"DROP SCHEMA {schema} CASCADE")
            finally:
                await setup.close()


@pytest.mark.asyncio
async def test_two_openings_at_the_same_moment_create_one_practice(two, monkeypatch):
    first, second, setup = two
    real = crm_practices.create_practice_on
    reached: list[asyncpg.Connection] = []
    both = asyncio.Event()

    async def hold_until_the_other_reaches_or_waits(conn, *args, **kwargs):
        reached.append(conn)
        if len(reached) == 2:
            both.set()
            return await real(conn, *args, **kwargs)
        other = second if conn is first else first
        loop = asyncio.get_running_loop()
        deadline = loop.time() + WAIT_SECONDS
        while not both.is_set():
            blockers = await setup.fetchval("SELECT pg_blocking_pids($1)", other.get_server_pid())
            if conn.get_server_pid() in blockers:
                break
            if loop.time() > deadline:
                raise AssertionError("the other opening neither reached the creation nor waited")
            await asyncio.sleep(0.05)
        return await real(conn, *args, **kwargs)

    monkeypatch.setattr(crm_practices, "create_practice_on", hold_until_the_other_reaches_or_waits)

    tasks = [
        asyncio.ensure_future(module.answer_extension(PoolDouble(conn), 101, STAFF, "open"))
        for conn in (first, second)
    ]
    try:
        got = await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    created = [g["created"] for g in got if g["created"] is not None]
    assert len(created) == 1
    assert len(reached) == 1
    assert await setup.fetchval("SELECT count(*) FROM practices WHERE id <> 101") == 1
    assert (
        await setup.fetchval("SELECT extension_practice_id FROM practice_stay_dates") == created[0]
    )
    assert {g["stay"]["extension"]["practice_id"] for g in got} == {created[0]}
