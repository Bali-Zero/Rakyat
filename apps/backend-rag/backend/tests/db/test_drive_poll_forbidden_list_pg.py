"""be-crm-h38 against Postgres: concurrent permanent-403 skips never lose an entry.

Synthetic data only (``zz-...`` ids). Exercises the row lock (``SELECT ... FOR
UPDATE``) and upsert of ``record_forbidden_file`` in a disposable schema, and
reads the stored list back through ``GET /api/admin/drive/poll/forbidden-files``.

Skips without a local disposable test database (``TEST_DATABASE_URL`` or the
mandate-owned ``NUZ_UNIVERSAL_PG_DSN`` cluster from ``pgrun.sh``).
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from backend.app.dependencies import get_current_user
from backend.app.routers.admin_drive_health import router
from backend.services.crm.drive_poll_forbidden import (
    FORBIDDEN_KEY,
    forget_forbidden_file,
    read_forbidden_files,
    record_forbidden_file,
)

_SCHEMA_SQL = """
CREATE TABLE system_settings (
    key VARCHAR(100) PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
"""

_ADMIN = {"email": "admin@example.test", "role": "admin"}


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[asyncpg.Pool]:
    expected_system = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    universal_dsn = os.environ.get("NUZ_UNIVERSAL_PG_DSN")
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    local_test_dsn = url.hostname in ("localhost", "127.0.0.1", "::1") and "test" in url.path
    if not (expected_system and universal_dsn) and not local_test_dsn:
        pytest.skip("Requires a local disposable test database")
    connect_dsn = universal_dsn if (expected_system and universal_dsn) else dsn
    schema = "drive_poll_forbidden_" + uuid4().hex
    admin = await asyncpg.connect(connect_dsn)
    p = None
    try:
        if expected_system and universal_dsn:
            identity = await admin.fetchrow(
                "SELECT current_database() AS db, system_identifier::text AS system_id "
                "FROM pg_control_system()"
            )
            if dict(identity) != {"db": "universal_db_test", "system_id": expected_system}:
                pytest.fail("Refusing a database outside this disposable test cluster")
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        p = await asyncpg.create_pool(
            connect_dsn, min_size=1, max_size=4, server_settings={"search_path": schema}
        )
        await p.execute(_SCHEMA_SQL)
        yield p
    finally:
        if p:
            await p.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


@pytest.mark.asyncio
async def test_pg_concurrent_records_for_two_files_keep_both_entries(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as seed_conn:
        await record_forbidden_file(
            seed_conn,
            file_id="zz-file-seed",
            folder_id="zz-folder-seed",
            client_id=41,
            reason="appNotAuthorizedToFile",
        )

    conns = [await pool.acquire() for _ in range(4)]
    try:
        await asyncio.gather(
            *(
                record_forbidden_file(
                    conn,
                    file_id=file_id,
                    folder_id=folder_id,
                    client_id=client_id,
                    reason=reason,
                )
                for conn, (file_id, folder_id, client_id, reason) in zip(
                    conns,
                    [
                        ("zz-file-a", "zz-folder-a", 42, "forbidden"),
                        ("zz-file-b", "zz-folder-b", 43, "insufficientFilePermissions"),
                        ("zz-file-a", "zz-folder-a", 42, "forbidden"),
                        ("zz-file-b", "zz-folder-b", 43, "insufficientFilePermissions"),
                    ],
                    strict=True,
                )
            )
        )
    finally:
        for conn in conns:
            await pool.release(conn)

    state = await read_forbidden_files(pool)
    assert state["dropped"] == 0
    by_id = {entry["file_id"]: entry for entry in state["files"]}
    assert set(by_id) == {"zz-file-seed", "zz-file-a", "zz-file-b"}
    assert by_id["zz-file-seed"]["folder_id"] == "zz-folder-seed"
    assert by_id["zz-file-a"]["folder_id"] == "zz-folder-a"
    assert by_id["zz-file-a"]["times"] == 2
    assert by_id["zz-file-b"]["reason"] == "insufficientFilePermissions"
    assert by_id["zz-file-b"]["times"] == 2


@pytest.mark.asyncio
async def test_pg_same_file_recorded_twice_ends_with_one_entry_and_times_two(
    pool: asyncpg.Pool,
) -> None:
    for _ in range(2):
        async with pool.acquire() as conn:
            await record_forbidden_file(
                conn,
                file_id="zz-file-twice",
                folder_id="zz-folder",
                client_id=42,
                reason="appNotAuthorizedToFile",
            )

    state = await read_forbidden_files(pool)
    assert state["dropped"] == 0
    assert len(state["files"]) == 1
    assert state["files"][0]["file_id"] == "zz-file-twice"
    assert state["files"][0]["times"] == 2
    assert (
        await pool.fetchval("SELECT count(*) FROM system_settings WHERE key = $1", FORBIDDEN_KEY)
        == 1
    )


@pytest.mark.asyncio
async def test_pg_admin_route_returns_recorded_entries(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        await record_forbidden_file(
            conn,
            file_id="zz-file-route",
            folder_id="zz-folder-route",
            client_id=42,
            reason="forbidden",
        )

    app = FastAPI()
    app.include_router(router)
    app.state.db_pool = pool
    app.dependency_overrides[get_current_user] = lambda: _ADMIN
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as tc:
        resp = await tc.get("/api/admin/drive/poll/forbidden-files")

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["count"] == 1
    assert body["dropped"] == 0
    assert body["files"][0]["file_id"] == "zz-file-route"
    assert body["files"][0]["folder_id"] == "zz-folder-route"


@pytest.mark.asyncio
async def test_pg_forget_forbidden_file_removes_registered_file_and_keeps_dropped(
    pool: asyncpg.Pool,
) -> None:
    for file_id in ("zz-file-registered", "zz-file-still-refused"):
        async with pool.acquire() as conn:
            await record_forbidden_file(
                conn,
                file_id=file_id,
                folder_id="zz-folder",
                client_id=42,
                reason="forbidden",
            )
    await pool.execute(
        """UPDATE system_settings
           SET value = jsonb_set(value::jsonb, '{dropped}', '2'::jsonb)::text
           WHERE key = $1""",
        FORBIDDEN_KEY,
    )

    async with pool.acquire() as conn:
        await forget_forbidden_file(conn, file_id="zz-file-registered")
        await forget_forbidden_file(conn, file_id="zz-file-absent")

    state = await read_forbidden_files(pool)
    assert state["dropped"] == 2
    assert [entry["file_id"] for entry in state["files"]] == ["zz-file-still-refused"]
