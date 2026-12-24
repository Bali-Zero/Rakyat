"""A connection of the pool really dropped by the server while a route holds it.

The words are the driver's own, on a real Postgres: the pool takes the connection back
as soon as it ends, so the next call says "released", not "closed".
"""

from __future__ import annotations

import asyncio
import os

import asyncpg
import pytest

from backend.app.utils.error_handlers import handle_database_error, is_lost_connection

DB_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test")


async def _between_two_queries(conn, drop) -> None:
    await conn.fetchval("SELECT 1")
    await drop()
    await conn.fetchval("SELECT 1")


async def _before_a_transaction(conn, drop) -> None:
    await drop()
    async with conn.transaction():
        await conn.fetchval("SELECT 1")


async def _inside_a_transaction(conn, drop) -> None:
    async with conn.transaction():
        await drop()
        await conn.fetchval("SELECT 1")


async def _during_a_query(conn, _drop) -> None:
    await conn.fetchval("SELECT pg_terminate_backend(pg_backend_pid())")


@pytest.mark.parametrize(
    "route",
    [_between_two_queries, _before_a_transaction, _inside_a_transaction, _during_a_query],
)
async def test_a_connection_dropped_under_a_route_is_503(route) -> None:
    try:
        pool = await asyncpg.create_pool(DB_URL, min_size=1, max_size=2)
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"no test database ({type(exc).__name__})")

    async with asyncio.timeout(10), pool, pool.acquire() as conn:
        pid = conn.get_server_pid()
        ended = asyncio.Event()
        conn.add_termination_listener(lambda *_: ended.set())

        async def drop() -> None:
            await pool.execute("SELECT pg_terminate_backend($1)", pid)
            await ended.wait()

        with pytest.raises((asyncpg.PostgresError, asyncpg.InterfaceError)) as lost:
            await route(conn, drop)

        assert handle_database_error(lost.value).status_code == 503
        assert is_lost_connection(lost.value)  # the rule of the middleware
