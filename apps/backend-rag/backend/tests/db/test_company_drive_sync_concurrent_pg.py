"""Two syncs of one company's Drive folder at once, against Postgres.

Without a guard, both requests check ``company_documents`` before either
writes, and every Drive file is registered twice (a second OCR dispatch
follows). The handler serialises its write loop per company with a
transaction-scoped advisory lock, so the second sync waits, then finds every
file tracked and skips it. Here two handler runs race on a real pool; a thin
proxy forces both to pass their tracked-check before either writes on the
unguarded code, so the duplicate is deterministic, not a race to win.

Skips without a local disposable test database (TEST_DATABASE_URL), same gate
as ``test_company_detail_scope_pg.py``; on the ``pgrun.sh`` cluster it checks
the cluster identity first, like ``test_company_link_access_pg.py``.
Synthetic data only.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.app.modules.crm import company_router
from backend.app.utils import client_pools

_SCHEMA_SQL = """
CREATE TABLE companies (
    id SERIAL PRIMARY KEY,
    uuid UUID DEFAULT gen_random_uuid(),
    company_name TEXT NOT NULL,
    company_type TEXT,
    brand_name TEXT,
    kbli_code TEXT,
    kbli_description TEXT,
    nib TEXT,
    npwp_company TEXT,
    registered_address TEXT,
    city TEXT,
    province TEXT,
    company_phone TEXT,
    company_email TEXT,
    status TEXT,
    setup_progress INTEGER,
    google_drive_folder_id TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    created_by TEXT
);
CREATE TABLE clients (
    id SERIAL PRIMARY KEY,
    full_name TEXT NOT NULL,
    assigned_to TEXT,
    deleted_at TIMESTAMPTZ
);
CREATE TABLE client_company_links (
    id SERIAL PRIMARY KEY,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    company_id INTEGER NOT NULL REFERENCES companies(id),
    role TEXT,
    is_primary BOOLEAN DEFAULT false,
    ownership_percentage NUMERIC(5, 2),
    shares_count INTEGER,
    start_date DATE,
    status TEXT DEFAULT 'active',
    end_date DATE
);
CREATE TABLE team_members (
    email TEXT, department TEXT, active BOOLEAN, role TEXT
);
CREATE TABLE company_documents (
    id SERIAL PRIMARY KEY,
    uuid UUID DEFAULT gen_random_uuid(),
    company_id INTEGER NOT NULL REFERENCES companies(id),
    document_type TEXT,
    document_subtype TEXT,
    document_number TEXT,
    document_title TEXT,
    issue_date DATE,
    expiry_date DATE,
    status TEXT,
    is_verified BOOLEAN DEFAULT false,
    google_drive_file_id TEXT,
    google_drive_file_url TEXT,
    file_name TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
"""

_FILES = [
    {"id": f"zz-file-{i:02d}", "name": f"zz notes {i:02d}.pdf", "mimeType": "application/pdf"}
    for i in range(1, 21)
]


class _Drive:
    """A stand-in Drive client listing the 20 synthetic files, no folders."""

    def files(self) -> _Drive:
        return self

    def list(self, **kwargs: Any) -> MagicMock:
        request = MagicMock()
        request.execute = lambda: {"files": _FILES, "nextPageToken": None}
        return request


class _Barrier:
    """Pairs the two requests at their first tracked-check: on the unguarded
    code both read before either writes; with the lock the second request is
    still waiting for it, its partner never arrives, and the wait times out."""

    def __init__(self) -> None:
        self._events = [asyncio.Event(), asyncio.Event()]
        self._assigned = 0

    async def arrive_and_wait(self) -> None:
        idx = min(self._assigned, 1)
        self._assigned += 1
        self._events[idx].set()
        try:
            await asyncio.wait_for(self._events[1 - idx].wait(), 0.5)
        except asyncio.TimeoutError:
            pass


class _Conn:
    """A connection proxy: the first tracked-check of a request meets the barrier."""

    def __init__(self, conn: Any, barrier: _Barrier) -> None:
        self._conn = conn
        self._barrier = barrier
        self._checked = False

    async def fetchval(self, sql: str, *args: Any) -> Any:
        if "SELECT id FROM company_documents" in sql and not self._checked:
            self._checked = True
            await self._barrier.arrive_and_wait()
        return await self._conn.fetchval(sql, *args)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)


class _Acquire:
    def __init__(self, pool: asyncpg.Pool, barrier: _Barrier) -> None:
        self._pool = pool
        self._barrier = barrier

    async def __aenter__(self) -> _Conn:
        self._conn = await self._pool.acquire()
        return _Conn(self._conn, self._barrier)

    async def __aexit__(self, *exc: object) -> bool:
        await self._pool.release(self._conn)
        return False


class _Pool:
    """A pool proxy handing proxied connections to the handler."""

    def __init__(self, pool: asyncpg.Pool, barrier: _Barrier) -> None:
        self._pool = pool
        self._barrier = barrier

    def acquire(self) -> _Acquire:
        return _Acquire(self._pool, self._barrier)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._pool, name)


@pytest_asyncio.fixture
async def pool(monkeypatch) -> Any:
    dsn = os.environ.get("NUZ_UNIVERSAL_PG_DSN") or os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    expected = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    if not expected and (
        url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path
    ):
        pytest.skip("Requires a local disposable test database")
    monkeypatch.setattr(client_pools, "_VALIDATED", ())
    schema = "company_drive_sync_concurrent_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    if expected:
        identity = await admin.fetchrow(
            "SELECT current_database() AS db, system_identifier::text AS system_id "
            "FROM pg_control_system()"
        )
        if dict(identity) != {"db": "universal_db_test", "system_id": expected}:
            pytest.fail("Refusing a database outside this disposable test cluster")
    p = None
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        p = await asyncpg.create_pool(
            dsn, min_size=1, max_size=4, server_settings={"search_path": schema}
        )
        await p.execute(_SCHEMA_SQL)
        yield p
    finally:
        if p:
            await p.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


@pytest.mark.asyncio
async def test_two_concurrent_syncs_register_each_file_once(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    from google.oauth2 import service_account
    from googleapiclient import discovery

    company_id = await pool.fetchval(
        "INSERT INTO companies (company_name, status, google_drive_folder_id, created_by)"
        " VALUES ('PT PG SYNC SYNTHETIC', 'active', 'zz-folder-pg', 'owner@example.test')"
        " RETURNING id"
    )

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("GOOGLE_CREDENTIALS_JSON", '{"type": "service_account"}')
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setattr(
        service_account.Credentials,
        "from_service_account_info",
        lambda *_a, **_k: MagicMock(name="credentials"),
    )
    monkeypatch.setattr(discovery, "build", lambda *_a, **_k: _Drive())
    monkeypatch.setattr(company_router, "_require_company_editor", AsyncMock())

    proxied = _Pool(pool, _Barrier())

    async def one() -> dict[str, Any]:
        return await company_router.sync_company_drive_folder(
            company_id=company_id,
            db=proxied,
            current_user={"email": "staff@example.test"},
        )

    first, second = await asyncio.gather(one(), one())

    row = await pool.fetchrow(
        "SELECT count(*) AS n, count(DISTINCT google_drive_file_id) AS distinct_ids"
        " FROM company_documents WHERE company_id = $1",
        company_id,
    )
    assert (row["n"], row["distinct_ids"]) == (20, 20)
    assert first["added"] + second["added"] == 20
    assert first["skipped"] + second["skipped"] == 20
    assert list(tmp_path.iterdir()) == []
