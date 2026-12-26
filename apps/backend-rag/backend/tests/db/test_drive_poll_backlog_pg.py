"""The Drive backlog measure on a real PostgreSQL: the lock, the due rule, the save.

Synthetic data only. Skips without a local disposable test database (``TEST_DATABASE_URL`` or
the ``NUZ_UNIVERSAL_PG_DSN`` cluster of ``pgrun.sh``).
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
from collections.abc import AsyncIterator, Callable
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.services.crm import drive_poll_backlog as bl

pytestmark = pytest.mark.asyncio

_SCHEMA_SQL = """
CREATE TABLE system_settings (
    key VARCHAR(100) PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
INSERT INTO system_settings (key, value) VALUES ('drive_poll_page_token', 'zz-token');
"""


class Env:
    def __init__(self, admin: asyncpg.Connection, dsn: str, schema: str) -> None:
        self.admin, self.dsn, self.schema = admin, dsn, schema
        self.pids: list[int] = []
        self.built = 0

    async def connect(self, _url: str, **kw: Any) -> asyncpg.Connection:
        conn = await asyncpg.connect(self.dsn, server_settings={"search_path": self.schema}, **kw)
        self.pids.append(conn.get_server_pid())
        return conn

    def measure(self, drive: Any) -> bl.BacklogMeasure:
        def make_client() -> Any:
            self.built += 1
            return drive

        return bl.BacklogMeasure("x", connect=self.connect, make_client=make_client)

    async def set_age(self, key: str, age: str | None) -> None:
        stamp = "NULL" if age is None else f"NOW() - interval '{age}'"
        await self.admin.execute(
            f"UPDATE system_settings SET updated_at = {stamp} WHERE key = '{key}'"
        )

    async def keys(self) -> set[str]:
        rows = await self.admin.fetch("SELECT key FROM system_settings")
        return {r["key"] for r in rows}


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


class Drive:
    def __init__(self, gate: threading.Event | None = None) -> None:
        self.gate = gate or threading.Event()
        self.gate.set() if gate is None else None
        self.entered = threading.Event()
        self.service = self

    def changes(self) -> Drive:
        return self

    def list(self, **_kw: Any) -> Drive:
        return self

    def execute(self) -> dict[str, Any]:
        self.entered.set()
        assert self.gate.wait(20)
        return {"changes": [{"time": "2026-12-16T01:00:00Z"}] * 3}


async def until(check: Callable[[], bool]) -> None:
    for _ in range(2000):
        if check():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("never happened")


async def test_two_processes_at_the_same_moment_make_one_walk(env: Env) -> None:
    gate = threading.Event()
    drive = Drive(gate)
    first, second = env.measure(drive), env.measure(drive)
    running = asyncio.create_task(first.measure())
    await until(drive.entered.is_set)
    assert await asyncio.wait_for(second.measure(), 20) == "locked"
    assert env.built == 1
    gate.set()
    assert await asyncio.wait_for(running, 30) == "saved"
    assert env.built == 1


async def test_not_due_within_the_hour_and_within_six_hours(env: Env) -> None:
    await env.admin.execute(
        "INSERT INTO system_settings (key, value) VALUES ($1, '1')", bl.ATTEMPT_KEY
    )
    assert await env.measure(Drive()).measure() == "not_due"
    await env.set_age(bl.ATTEMPT_KEY, "61 minutes")
    assert await env.measure(Drive()).measure() == "saved"
    await env.set_age(bl.ATTEMPT_KEY, "61 minutes")  # the attempt is old, the record is 0 s old
    assert await env.measure(Drive()).measure() == "not_due"
    await env.set_age(bl.BACKLOG_KEY, "361 minutes")
    assert await env.measure(Drive()).measure() == "saved"


@pytest.mark.parametrize("stamp", [None, "-1 day"])
async def test_a_null_or_future_updated_at_is_due(env: Env, stamp: str | None) -> None:
    await env.admin.execute(
        "INSERT INTO system_settings (key, value) VALUES ($1, '1'), ($2, '{}')",
        bl.ATTEMPT_KEY,
        bl.BACKLOG_KEY,
    )
    for key in (bl.ATTEMPT_KEY, bl.BACKLOG_KEY):
        if stamp is None:
            await env.set_age(key, None)
        else:
            await env.admin.execute(
                "UPDATE system_settings SET updated_at = NOW() + interval '1 day' WHERE key = $1",
                key,
            )
    assert await env.measure(Drive()).measure() == "saved"


async def test_a_killed_connection_saves_nothing_and_frees_the_lock(
    env: Env, monkeypatch: Any
) -> None:
    monkeypatch.setattr(bl, "PING_SECONDS", 0.05)
    gate = threading.Event()
    drive = Drive(gate)
    measurer = env.measure(drive)
    running = asyncio.create_task(measurer.measure())
    await until(drive.entered.is_set)
    await env.admin.execute("SELECT pg_terminate_backend($1)", env.pids[0])
    with pytest.raises(Exception):  # noqa: B017, PT011 - any lost-connection error
        await asyncio.wait_for(running, 30)
    assert measurer.stop.is_set()
    assert await env.keys() == {"drive_poll_page_token", bl.ATTEMPT_KEY}
    assert await env.admin.fetchval("SELECT pg_try_advisory_lock($1)", bl.BACKLOG_LOCK_ID)
    gate.set()


async def test_the_first_save_has_no_row_and_the_history_is_kept_to_five(env: Env) -> None:
    for expected in (1, 2, 3, 4, 5, 5):
        assert await env.measure(Drive()).measure() == "saved"
        record = json.loads(
            await env.admin.fetchval(
                "SELECT value FROM system_settings WHERE key = $1", bl.BACKLOG_KEY
            )
        )
        assert len(record["rounds"]) == expected
        assert record["rounds"][-1]["waiting"] == 3
        await env.set_age(bl.ATTEMPT_KEY, "2 hours")
        await env.set_age(bl.BACKLOG_KEY, "7 hours")
    now = await env.admin.fetchval("SELECT NOW()")
    stored = await env.admin.fetchval(
        "SELECT value FROM system_settings WHERE key = $1", bl.BACKLOG_KEY
    )
    assert bl.read_record(stored, now) is not None


async def test_the_polls_own_lock_does_not_stop_the_measure(env: Env) -> None:
    from backend.services.crm.drive_poll_service import _DRIVE_POLL_ADVISORY_LOCK_ID

    assert bl.BACKLOG_LOCK_ID != _DRIVE_POLL_ADVISORY_LOCK_ID
    await env.admin.fetchval("SELECT pg_advisory_lock($1)", _DRIVE_POLL_ADVISORY_LOCK_ID)
    try:
        assert await env.measure(Drive()).measure() == "saved"
    finally:
        await env.admin.fetchval("SELECT pg_advisory_unlock($1)", _DRIVE_POLL_ADVISORY_LOCK_ID)
