"""The backlog lock release (F1) on a real PostgreSQL. Synthetic data only.

Skips without a local disposable test database (``TEST_DATABASE_URL`` or the
``NUZ_UNIVERSAL_PG_DSN`` cluster of ``pgrun.sh``).
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.services.crm import drive_poll_backlog as bl

pytestmark = pytest.mark.asyncio

_SCHEMA_SQL = "CREATE TABLE system_settings (key VARCHAR(100) PRIMARY KEY, value TEXT NOT NULL);"


class Env:
    def __init__(self, admin: asyncpg.Connection, dsn: str, schema: str) -> None:
        self.admin, self.dsn, self.schema, self.pids = admin, dsn, schema, []

    async def connect(self, _url: str, **kw: Any) -> asyncpg.Connection:
        conn = await asyncpg.connect(self.dsn, server_settings={"search_path": self.schema}, **kw)
        self.pids.append(conn.get_server_pid())
        return conn

    async def lock_free(self) -> bool:
        conn = await asyncpg.connect(self.dsn)
        try:
            got = await conn.fetchval("SELECT pg_try_advisory_lock($1)", bl.BACKLOG_LOCK_ID)
            await conn.execute("SELECT pg_advisory_unlock_all()")
            return bool(got)
        finally:
            await conn.close()


@pytest_asyncio.fixture
async def env() -> AsyncIterator[Env]:
    expected_system = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    universal_dsn = os.environ.get("NUZ_UNIVERSAL_PG_DSN")
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    local_test_dsn = url.hostname in ("localhost", "127.0.0.1", "::1") and "test" in url.path
    if not (expected_system and universal_dsn) and not local_test_dsn:
        pytest.skip("Requires a local disposable test database")
    connect_dsn = universal_dsn if (expected_system and universal_dsn) else dsn
    schema = "drive_backlog_" + uuid4().hex
    admin = await asyncpg.connect(connect_dsn)
    try:
        if expected_system and universal_dsn:
            identity = await admin.fetchrow(
                "SELECT current_database() AS db, system_identifier::text AS system_id "
                "FROM pg_control_system()"
            )
            if dict(identity) != {"db": "universal_db_test", "system_id": expected_system}:
                pytest.fail("Refusing a database outside this disposable test cluster")
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        await admin.execute(f'SET search_path TO "{schema}"')
        await admin.execute(_SCHEMA_SQL)
        yield Env(admin, connect_dsn, schema)
    finally:
        await admin.execute("RESET search_path")
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


class Relay:
    """A TCP relay in front of PostgreSQL that can stop passing the server's answers back."""

    def __init__(self, host: str, port: int) -> None:
        self.target, self.stall = (host, port), False
        self.server: asyncio.AbstractServer | None = None

    async def start(self) -> int:
        self.server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        return self.server.sockets[0].getsockname()[1]

    async def _handle(self, cr: asyncio.StreamReader, cw: asyncio.StreamWriter) -> None:
        host, port = self.target
        if host.startswith("/"):  # a unix socket directory, as the throwaway cluster uses
            ur, uw = await asyncio.open_unix_connection(f"{host}/.s.PGSQL.{port}")
        else:
            ur, uw = await asyncio.open_connection(host, port)

        async def up() -> None:
            while data := await cr.read(65536):
                uw.write(data)
            uw.close()  # the client's side closed: close the server's too

        async def down() -> None:
            while data := await ur.read(65536):
                if not self.stall:
                    cw.write(data)

        await asyncio.gather(up(), down(), return_exceptions=True)

    async def stop(self) -> None:
        if self.server:
            self.server.close()


async def test_release_frees_the_lock_when_the_server_stops_answering(env: Env):
    # F1: close() waits for the unanswered query and has begun closing, so the terminate() after
    # it did nothing: the session, and its advisory lock, stayed. Now the socket is dropped at once.
    url = urlsplit(env.dsn)
    query = parse_qs(url.query)
    host = query.get("host", [url.hostname or "127.0.0.1"])[0]
    relay = Relay(host, int(query.get("port", [url.port or 5432])[0]))
    port = await relay.start()
    conn = await asyncpg.connect(
        host="127.0.0.1",
        port=port,
        user=url.username,
        password=url.password,
        database=url.path.lstrip("/"),
    )
    try:
        assert await conn.fetchval("SELECT pg_try_advisory_lock($1)", bl.BACKLOG_LOCK_ID)
        relay.stall = True
        pending = asyncio.create_task(conn.fetchval("SELECT 1"))  # a query never answered
        await asyncio.sleep(0.05)
        await bl._release(conn)
        for _ in range(500):  # a hang is the only way to fail; the loop is not a timer
            if await env.lock_free():
                break
            await asyncio.sleep(0.01)
        assert await env.lock_free()
        pending.cancel()
    finally:
        await relay.stop()
