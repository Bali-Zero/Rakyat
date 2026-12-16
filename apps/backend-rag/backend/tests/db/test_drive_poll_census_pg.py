"""The Drive census and the F1 cure on a real PostgreSQL. Synthetic data only.

Skips without a local disposable test database (``TEST_DATABASE_URL`` or the
``NUZ_UNIVERSAL_PG_DSN`` cluster of ``pgrun.sh``).
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.services.crm import drive_poll_census as dc

pytestmark = pytest.mark.asyncio

ROOT, SUB = "root-folder-0001", "sub-folder-00001"
_SCHEMA_SQL = f"""
CREATE TABLE system_settings (key VARCHAR(100) PRIMARY KEY, value TEXT NOT NULL,
                              updated_at TIMESTAMPTZ DEFAULT NOW());
CREATE TABLE client_drive_subfolders (client_id INT, subfolder_name TEXT, subfolder_id TEXT);
CREATE TABLE clients (id INT, google_drive_folder_id TEXT, drive_folder_id TEXT,
                      client_type TEXT, deleted_at TIMESTAMPTZ, status TEXT);
CREATE TABLE companies (google_drive_folder_id TEXT, tax_dept_folder_id TEXT);
CREATE TABLE documents (id SERIAL, client_id INT, subfolder TEXT, storage_type TEXT,
                        file_id TEXT, status TEXT, deleted_at TIMESTAMPTZ);
INSERT INTO clients VALUES (1, '{ROOT}', NULL, 'individual', NULL, 'active');
INSERT INTO client_drive_subfolders VALUES (1, 'Docs', '{SUB}');
"""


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
            got = await conn.fetchval("SELECT pg_try_advisory_lock($1)", dc.CENSUS_LOCK_ID)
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
    schema = "drive_census_" + uuid4().hex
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


def drive(files: dict[str, list[dict[str, Any]]]) -> Any:
    class Svc:
        def __init__(self) -> None:
            self.release = threading.Event()
            self.release.set()
            self.entered = threading.Event()

        def close(self) -> None:
            pass

        def files(self) -> Any:
            self.entered.set()
            self.release.wait()

            class Req:
                def list(self, **kw: Any) -> Any:
                    ids = [p for p in files if f"'{p}' in parents" in kw["q"]]

                    class E:
                        def execute(self, num_retries: int = 0) -> dict[str, Any]:
                            return {"files": [f for i in ids for f in files[i]]}

                    return E()

            return Req()

    return Svc()


def f(n: int) -> dict[str, Any]:
    return {"id": f"file-{n:010d}", "mimeType": "application/pdf", "parents": [SUB],
            "createdTime": "2029-01-01T00:00:00Z"}  # fmt: skip


async def test_in_the_crm_means_any_row_of_any_status(env: Env):
    # a live row, an archived row, a deleted row, a duplicated id: all count as in the CRM
    await env.admin.execute(
        "INSERT INTO documents (client_id, subfolder, storage_type, file_id, status, deleted_at)"
        " VALUES (1,'Docs','google_drive','file-0000000001','active',NULL),"
        " (1,'Docs','google_drive','file-0000000002','archived',NULL),"
        " (1,'Docs','google_drive','file-0000000003','active',NOW()),"
        " (1,'Docs','google_drive','file-0000000004','active',NULL),"
        " (2,'Other','google_drive','file-0000000004','active',NULL)"
    )
    census = dc.Census(
        "x", connect=env.connect, make_service=lambda: drive({SUB: [f(i) for i in range(1, 6)]})
    )
    assert await census.measure() == "saved"
    row = json.loads(
        await env.admin.fetchval("SELECT value FROM system_settings WHERE key=$1", dc.CENSUS_KEY)
    )
    assert (row["files_observed"], row["in_crm"], row["missing_observed"]) == (5, 4, 1)
    assert row["enumeration"] == "complete" and row["folders_read"] == 2


async def until(ready: Any, *tasks: Any, bound: float = 60) -> None:
    """Wake on the event (or the task) itself, never on a poll; ``bound`` only ends a failure."""
    thread = isinstance(ready, threading.Event)
    waiter = (
        asyncio.get_running_loop().run_in_executor(None, ready.wait, bound) if thread else ready
    )
    await asyncio.wait({waiter, *tasks}, timeout=bound, return_when=asyncio.FIRST_COMPLETED)
    if not (ready.is_set() if thread else ready.done()):
        raise AssertionError("the awaited moment did not come")


async def test_a_second_census_at_the_same_moment_does_not_walk(env: Env):
    svc = drive({SUB: [f(1)]})
    svc.release.clear()
    first = dc.Census("x", connect=env.connect, make_service=lambda: svc, ping_seconds=0.01)
    task = asyncio.create_task(first.measure())
    try:
        await until(svc.entered, task)
        second = dc.Census("x", connect=env.connect, make_service=lambda: drive({}))
        assert await second.measure() == "locked"
    finally:
        svc.release.set()
    assert await task == "saved"


async def test_a_connection_killed_during_the_walk_saves_nothing_and_frees_the_lock(env: Env):
    svc = drive({SUB: [f(1)]})
    svc.release.clear()
    census = dc.Census("x", connect=env.connect, make_service=lambda: svc, ping_seconds=0.01)
    task = asyncio.create_task(census.measure())
    try:
        await until(svc.entered, task)
        await env.admin.execute("SELECT pg_terminate_backend($1)", env.pids[-1])
        with pytest.raises(Exception):  # noqa: B017 - the ping meets the dead link
            await task
    finally:
        svc.release.set()
    rows = await env.admin.fetch("SELECT key, value FROM system_settings")
    assert {r["key"] for r in rows} == {dc.ATTEMPT_KEY}
    assert json.loads(rows[0]["value"])["state"] == "running"  # a real cut stays running
    assert await env.lock_free()


async def test_an_ordinary_failure_closes_the_attempt_in_the_database(env: Env):
    def boom() -> Any:
        raise RuntimeError("no client")

    census = dc.Census("x", connect=env.connect, make_service=boom, ping_seconds=0.01)
    with pytest.raises(RuntimeError):
        await census.measure()
    row = await env.admin.fetchrow(
        "SELECT value, updated_at, NOW() AS now FROM system_settings WHERE key = $1", dc.ATTEMPT_KEY
    )
    assert json.loads(row["value"])["state"] == "done"
    rows = {dc.ATTEMPT_KEY: (row["value"], row["updated_at"])}
    assert not dc.census_due(rows, row["now"] + timedelta(minutes=70))  # not the restart rule
    assert dc.census_due(rows, row["now"] + timedelta(hours=25))
    assert await env.lock_free()


async def _saved(env: Env) -> dict[str, Any]:
    rows = await env.admin.fetch("SELECT key, value FROM system_settings")
    return {r["key"]: json.loads(r["value"]) for r in rows}


async def test_production_shape_no_document_names_a_folder_and_the_client_is_judged(env: Env):
    # documents.subfolder is NULL (or matches nothing): the guard judges the client, not the folder
    await env.admin.execute(
        "INSERT INTO documents (client_id, subfolder, storage_type, file_id, status, deleted_at)"
        " VALUES (1, NULL, 'google_drive', 'file-0000000001', 'active', NULL),"
        " (1, 'Unknown', 'google_drive', 'file-0000000002', 'active', NULL)"
    )
    census = dc.Census("x", connect=env.connect, make_service=lambda: drive({SUB: [f(1), f(2)]}))
    assert await census.measure() == "saved"
    row = (await _saved(env))[dc.CENSUS_KEY]
    assert (row["enumeration"], row["clients_judged"], row["clients_listing_nothing"]) == (
        "complete", 1, 0)  # fmt: skip


async def test_a_deleted_or_not_drive_document_gives_nobody_to_judge(env: Env):
    await env.admin.execute(
        "INSERT INTO documents (client_id, subfolder, storage_type, file_id, status, deleted_at)"
        " VALUES (1, NULL, 'google_drive', 'file-0000000001', 'active', NOW()),"
        " (1, NULL, 'local', 'file-0000000002', 'active', NULL)"
    )
    census = dc.Census("x", connect=env.connect, make_service=lambda: drive({SUB: [f(1)]}))
    assert await census.measure() == "saved"
    last = (await _saved(env))[dc.LAST_KEY]
    assert (last["enumeration"], last["reason"], last["clients_judged"]) == (
        "incomplete",
        "no_reference",
        0,
    )


async def test_the_final_save_is_one_transaction_a_failure_inside_it_leaves_no_row(env: Env):
    await env.admin.execute(
        "INSERT INTO documents (client_id, storage_type, file_id, status)"
        " VALUES (1, 'google_drive', 'file-0000000001', 'active')"
    )
    await env.admin.execute(  # the last statement of the save fails, after the other two ran
        "CREATE FUNCTION fail_on_done() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
        "IF NEW.key = 'drive_poll_census_attempt' AND NEW.value LIKE '%done%' THEN "
        "RAISE EXCEPTION 'save broke'; END IF; RETURN NEW; END $$"
    )
    await env.admin.execute(
        "CREATE TRIGGER t BEFORE INSERT OR UPDATE ON system_settings"
        " FOR EACH ROW EXECUTE FUNCTION fail_on_done()"
    )
    census = dc.Census("x", connect=env.connect, make_service=lambda: drive({SUB: [f(1)]}))
    with pytest.raises(asyncpg.PostgresError):
        await census.measure()
    assert set(await _saved(env)) == {dc.ATTEMPT_KEY}  # no last, no complete row
