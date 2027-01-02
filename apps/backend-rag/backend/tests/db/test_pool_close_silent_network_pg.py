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


def _through(wire: _Wire) -> str:
    there = urlsplit(DSN)
    login = there.netloc.rpartition("@")[0]
    netloc = f"{login}@127.0.0.1:{wire.port}" if login else f"127.0.0.1:{wire.port}"
    return there._replace(netloc=netloc).geturl()


async def _pool(wire: _Wire) -> asyncpg.Pool:
    return await database.create_database_pool(dsn=_through(wire), policy=POLICY)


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


async def _free_soon(work) -> None:
    """The one who does the work gets out of it, and nothing of it is left running."""
    task = asyncio.create_task(work)
    try:
        done, _ = await asyncio.wait({task}, timeout=10)
        assert done, "still waiting for an answer that does not come"
        task.result()
    finally:
        task.cancel()
        await asyncio.wait({task}, timeout=5)


async def _cut_short(connection, query: str, sent=None) -> None:
    """The query is cancelled when `sent` says so; without it, after a second of silence."""
    asked = asyncio.create_task(connection.fetchval(query))
    try:
        await (sent() if sent is not None else asyncio.sleep(1))
        assert not asked.done(), "the query ended before it was cancelled"
    finally:
        asked.cancel()
        await asyncio.wait({asked}, timeout=5)
    assert asked.cancelled()


async def _borrow_and_cut_short(pool: asyncpg.Pool, query: str, before=None, sent=None) -> None:
    async with pool.acquire(timeout=5) as connection:
        if before is not None:
            await before()
        await _cut_short(connection, query, sent)


async def _active_on_the_server(connection, query: str) -> int:
    running = "SELECT count(*) FROM pg_stat_activity WHERE state = 'active' AND query = $1"
    return await connection.fetchval(running, query)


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

            await _free_soon(_borrow_and_cut_short(pool, "SELECT 1", silent))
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

            await _free_soon(_borrow_and_cut_short(pool, "SELECT 1", silent))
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

        async def borrow() -> None:
            async with pool.acquire(timeout=1):
                pass

        try:
            await pool.expire_connections()  # the next acquire() opens a new connection
            with pytest.raises(TimeoutError):
                await _free_soon(borrow())
            assert database.init_asyncpg_connection is real, "no new connection was opened"
            await _its_place_came_back(pool)
        finally:
            pool.terminate()


@pytest.mark.asyncio
async def test_a_close_cut_while_it_waits_drops_the_connection(monkeypatch):
    monkeypatch.setattr(database, "_CANCEL_WAIT_S", 60)
    async with _Wire() as wire:
        connection = await asyncpg.connect(
            _through(wire), connection_class=database._PoolConnection
        )
        try:
            wire.cut()
            await _cut_short(connection, "SELECT 1")
            closing = asyncio.create_task(connection.close())
            await asyncio.sleep(0.5)
            assert not closing.done()
            closing.cancel()
            await asyncio.wait({closing}, timeout=5)
            assert closing.cancelled()
            assert connection.is_closed()
        finally:
            connection.terminate()


@pytest.mark.asyncio
async def test_on_a_working_network_the_cancelled_query_has_ended_on_the_server(one_query):
    """The server was running the query and was told: it is over when the place comes back."""
    query = f"SELECT pg_sleep(25) AS probe_{uuid4().hex}"
    watcher = await asyncpg.connect(DSN)

    async def running() -> None:
        async with asyncio.timeout(5):
            while not await _active_on_the_server(watcher, query):
                await asyncio.sleep(0.05)

    try:
        async with _Wire() as wire:
            pool = await _pool(wire)
            try:
                await _free_soon(_borrow_and_cut_short(pool, query, sent=running))
                async with asyncio.timeout(10), pool.acquire():
                    assert await _active_on_the_server(watcher, query) == 0
            finally:
                pool.terminate()
    finally:
        watcher.terminate()
