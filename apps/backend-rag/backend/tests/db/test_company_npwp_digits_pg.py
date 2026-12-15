"""The same NPWP in another format is refused, against Postgres.

The real ``regexp_replace`` comparison, the real unique keys and the real
route: creating a company with ``000000000000001`` while ``00.000.000.0-000.001``
exists answers 409 and writes nothing; the stored value stays as typed (no
canonical form, no backfill); the plain unique key stays as the safety net
for values the digit check does not cover.

Skips without a local disposable test database (TEST_DATABASE_URL), same gate
as ``test_company_detail_scope_pg.py``; on the ``pgrun.sh`` cluster it checks
the cluster identity first, like ``test_company_link_access_pg.py``.
Synthetic data only.
"""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.modules.crm.company_router import router
from backend.app.utils import client_pools

_SCHEMA_SQL = """
CREATE TABLE companies (
    id SERIAL PRIMARY KEY,
    uuid UUID DEFAULT gen_random_uuid(),
    company_name TEXT NOT NULL,
    company_type TEXT,
    kbli_code TEXT,
    nib TEXT UNIQUE,
    npwp_company TEXT UNIQUE,
    registered_address TEXT,
    city TEXT,
    province TEXT,
    company_email TEXT,
    company_phone TEXT,
    status TEXT DEFAULT 'active',
    created_by TEXT,
    updated_by TEXT,
    updated_at TIMESTAMPTZ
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
"""

_ADMIN = {"email": "admin@example.test", "role": "admin"}
DOTTED = "00.000.000.0-000.001"
PLAIN = "000000000000001"
OTHER = "00.000.000.0-000.002"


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
    schema = "company_npwp_digits_" + uuid4().hex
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


def _client_for(p: asyncpg.Pool, user: dict) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_database_pool] = lambda: p
    app.dependency_overrides[get_current_user] = lambda: user
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _create_body(name: str, npwp: str) -> dict:
    return {
        "company_name": name,
        "company_type": "PT",
        "npwp_company": npwp,
        "confirm_duplicate_name": True,
    }


@pytest.mark.asyncio
async def test_pg_the_same_npwp_in_another_format_is_refused_and_nothing_is_written(
    pool: asyncpg.Pool,
) -> None:
    async with _client_for(pool, _ADMIN) as tc:
        a = await tc.post("/api/crm/companies", json=_create_body("PT PG NPWP A", DOTTED))
        assert a.status_code == 200, a.text
        a_id = a.json()["id"]

        # The same taxpayer in another spelling: refused, and no second row exists.
        b = await tc.post("/api/crm/companies", json=_create_body("PT PG NPWP B", PLAIN))
        assert b.status_code == 409, b.text
        detail = b.json()["detail"]
        assert detail["error"] == "duplicate_npwp_company"
        assert detail["field"] == "npwp_company"
        assert detail["existing_company_id"] == a_id
        assert await pool.fetchval("SELECT count(*) FROM companies") == 1

        c = await tc.post("/api/crm/companies", json=_create_body("PT PG NPWP C", OTHER))
        assert c.status_code == 200, c.text
        c_id = c.json()["id"]

        # A PATCH taking C's NPWP to A's in another spelling: refused, C unchanged.
        r = await tc.patch(f"/api/crm/companies/{c_id}", json={"npwp_company": PLAIN})
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["error"] == "duplicate_npwp_company"
        assert r.json()["detail"]["existing_company_id"] == a_id
        kept = await pool.fetchval("SELECT npwp_company FROM companies WHERE id = $1", c_id)
        assert kept == OTHER

        # A company never conflicts with itself: A keeps its own NPWP retyped.
        r = await tc.patch(f"/api/crm/companies/{a_id}", json={"npwp_company": PLAIN})
        assert r.status_code == 200, r.text
        kept = await pool.fetchval("SELECT npwp_company FROM companies WHERE id = $1", a_id)
        assert kept == PLAIN

        # An identical spelling is still a 409 with the same body (the digit check
        # answers it; the unique key behind it stays as the safety net).
        d = await tc.post("/api/crm/companies", json=_create_body("PT PG NPWP D", PLAIN))
        assert d.status_code == 409, d.text
        assert d.json()["detail"]["error"] == "duplicate_npwp_company"
        assert d.json()["detail"]["existing_company_id"] == a_id


@pytest.mark.asyncio
async def test_pg_the_unique_key_still_answers_values_the_digit_check_does_not_cover(
    pool: asyncpg.Pool,
) -> None:
    """\"-\" holds no digits, so the digit check is skipped and the plain unique
    key on ``npwp_company`` produces the 409, on create and on update alike."""
    async with _client_for(pool, _ADMIN) as tc:
        one = await tc.post("/api/crm/companies", json=_create_body("PT PG DASH ONE", "-"))
        assert one.status_code == 200, one.text
        one_id = one.json()["id"]

        two = await tc.post("/api/crm/companies", json=_create_body("PT PG DASH TWO", "-"))
        assert two.status_code == 409, two.text
        detail = two.json()["detail"]
        assert detail["error"] == "duplicate_npwp_company"
        assert detail["field"] == "npwp_company"
        assert detail["existing_company_id"] == one_id

        three = await tc.post("/api/crm/companies", json=_create_body("PT PG DASH THREE", OTHER))
        assert three.status_code == 200, three.text
        three_id = three.json()["id"]

        r = await tc.patch(f"/api/crm/companies/{three_id}", json={"npwp_company": "-"})
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["existing_company_id"] == one_id
        kept = await pool.fetchval("SELECT npwp_company FROM companies WHERE id = $1", three_id)
        assert kept == OTHER
