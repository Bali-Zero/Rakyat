"""The application's pool closes a connection whose network went silent in the middle of a query.

Real database, through a TCP proxy that stops passing bytes. The pool has one place: the next
acquire() works only if the place came back.
"""

from __future__ import annotations

import asyncio
import functools
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest

from backend.app.core import database
from backend.tests.db.test_auto_practice_creator_pg import _is_local_test_dsn
from backend.tests.db.test_listener_silent_network_pg import DSN, _Wire

POLICY = database.DatabasePoolPolicy(
    min_size=1,
    max_size=1,
    command_timeout=60,
    max_inactive_connection_lifetime=30,
    statement_timeout_seconds=30,
    validate_on_connect=True,
)


async def _pool(wire: _Wire) -> asyncpg.Pool:
    there = urlsplit(DSN)
    login = there.netloc.rpartition("@")[0]
    netloc = f"{login}@127.0.0.1:{wire.port}" if login else f"127.0.0.1:{wire.port}"
    return await database.create_database_pool(
        dsn=there._replace(netloc=netloc).geturl(), policy=POLICY
    )


@pytest.fixture(autouse=True)
def _local(monkeypatch):
    if not _is_local_test_dsn(DSN):
        pytest.skip("Requires a local test database (CI shard or pgrun.sh)")
    monkeypatch.setattr(database, "_CANCEL_WAIT_S", 1)


@pytest.fixture
def one_query(monkeypatch):
    """Pools whose connections are closed after their first query, as at max_queries."""
    create_pool = functools.partial(asyncpg.create_pool, max_queries=1)
    monkeypatch.setattr(database.asyncpg, "create_pool", create_pool)


async def _cut_short(pool: asyncpg.Pool, query: str, before=None) -> None:
    """A query cancelled after a second: the one who asked for it is free soon after."""

    async def use() -> None:
        async with pool.acquire(timeout=1) as connection:
            if before is not None:
                await before()
            async with asyncio.timeout(1):
                await connection.fetchval(query)

    task = asyncio.create_task(use())
    done, _ = await asyncio.wait({task}, timeout=10)
    task.cancel()
    assert done, "still waiting for an answer that does not come"
    with pytest.raises(TimeoutError):
        task.result()


async def _its_place_came_back(pool: asyncpg.Pool) -> None:
    async with asyncio.timeout(10), pool.acquire() as connection:
        assert await connection.fetchval("SELECT 1") == 1


@pytest.mark.asyncio
async def test_a_silent_connection_at_its_max_queries_gives_its_place_back(one_query):
    async with _Wire() as wire:
        pool = await _pool(wire)
        try:

            async def silent() -> None:
                wire.cut()

            await _cut_short(pool, "SELECT 1", silent)
            await _its_place_came_back(pool)
        finally:
            pool.terminate()


@pytest.mark.asyncio
async def test_a_silent_connection_expired_in_hand_gives_its_place_back():
    async with _Wire() as wire:
        pool = await _pool(wire)
        try:

            async def silent() -> None:
                wire.cut()
                await pool.expire_connections()  # as the app does when it loses the database

            await _cut_short(pool, "SELECT 1", silent)
            await _its_place_came_back(pool)
        finally:
            pool.terminate()


@pytest.mark.asyncio
async def test_a_connection_silent_while_it_is_initialised_gives_its_place_back(monkeypatch):
    async with _Wire() as wire:
        pool = await _pool(wire)
        real = database.init_asyncpg_connection

        async def silent_once(connection) -> None:
            monkeypatch.setattr(database, "init_asyncpg_connection", real)
            wire.cut()
            await real(connection)

        monkeypatch.setattr(database, "init_asyncpg_connection", silent_once)
        try:
            await pool.expire_connections()  # the next acquire() opens a new connection
            await _cut_short(pool, "SELECT 1")
            await _its_place_came_back(pool)
        finally:
            pool.terminate()


@pytest.mark.asyncio
async def test_on_a_working_network_the_cancelled_query_still_ends_on_the_server(one_query):
    """The connection is not dropped before the server was told: a write cut short is cancelled."""
    async with _Wire() as wire:
        pool = await _pool(wire)
        try:
            query = f"SELECT pg_sleep(25) AS probe_{uuid4().hex}"
            await _cut_short(pool, query)
            running = "SELECT count(*) FROM pg_stat_activity WHERE state = 'active' AND query = $1"
            async with asyncio.timeout(10), pool.acquire() as connection:
                assert await connection.fetchval(running, query) == 0
        finally:
            pool.terminate()
