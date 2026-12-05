"""Two staff members open the same extension at the same moment (V5): one practice is created.

The other tests of the clock run inside one rolled-back transaction on one connection, so they cannot
show that the practice's row lock serialises two openings. Here a scratch schema is committed, two
connections each run ``answer_extension``, and the creation core waits up to a second for the other
opening to reach it: without the lock both reach it and two practices are created. The schema is
dropped at the end. Invented names and ``example.test`` addresses only.
"""

from __future__ import annotations

import asyncio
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


@pytest_asyncio.fixture
async def two(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "zz_stay_race_" + uuid4().hex
    setup = await asyncpg.connect(dsn)
    await setup.execute(f"CREATE SCHEMA {schema}")
    opened: list[asyncpg.Connection] = []
    try:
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
        for _ in range(2):
            opened.append(
                await asyncpg.connect(dsn, server_settings={"search_path": f"{schema},public"})
            )
        monkeypatch.setattr(module, "business_today", lambda: TODAY)
        monkeypatch.setattr(settings, "service_cards_seeding_codes", "")

        async def no_cache(*_args: object, **_kwargs: object) -> int:
            return 0

        monkeypatch.setattr(crm_practices, "invalidate_cache", no_cache)
        yield opened[0], opened[1], setup
    finally:
        for conn in opened:
            await conn.close()
        await setup.execute(f"DROP SCHEMA {schema} CASCADE")
        await setup.close()


@pytest.mark.asyncio
async def test_two_openings_at_the_same_moment_create_one_practice(two, monkeypatch):
    first, second, setup = two
    real = crm_practices.create_practice_on
    arrived: list[int] = []
    both = asyncio.Event()

    async def meet_then_create(*args, **kwargs):
        arrived.append(1)
        if len(arrived) == 2:
            both.set()
        try:
            await asyncio.wait_for(both.wait(), 1.0)
        except TimeoutError:
            pass
        return await real(*args, **kwargs)

    monkeypatch.setattr(crm_practices, "create_practice_on", meet_then_create)

    got = await asyncio.gather(
        module.answer_extension(PoolDouble(first), 101, STAFF, "open"),
        module.answer_extension(PoolDouble(second), 101, STAFF, "open"),
    )

    created = [g["created"] for g in got if g["created"] is not None]
    assert len(created) == 1
    assert len(arrived) == 1
    assert await setup.fetchval("SELECT count(*) FROM practices WHERE id <> 101") == 1
    assert (
        await setup.fetchval("SELECT extension_practice_id FROM practice_stay_dates") == created[0]
    )
    assert {g["stay"]["extension"]["practice_id"] for g in got} == {created[0]}
