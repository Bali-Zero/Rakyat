"""The far-name confirmation row of /extract-passport-enhanced, on a real PostgreSQL.

Each test builds a throwaway schema in the TEST database with the minimal ``clients`` and
``activity_log`` tables, seeds an invented client and calls the real route function through a
pool shaped like production (jsonb codec). Only the OCR, the permission check and the cache
invalidation are doubles. Synthetic names only.
"""

from __future__ import annotations

import os
import re
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

import backend.app.routers.crm_clients_documents as ccd
from backend.tests.fixtures.prod_shaped_pool import init_prod_shaped_connection

RECORD = "Maria Ivanova"
FAR_READ = "Elena Petrova"
USER = {"id": "u", "role": "admin", "email": "Zz-Staff@Example.com"}

SCHEMA_SQL = """
CREATE TABLE clients (
    id SERIAL PRIMARY KEY,
    full_name TEXT NOT NULL,
    passport_number TEXT,
    passport_expiry DATE,
    gender TEXT,
    date_of_birth DATE,
    birthplace TEXT,
    nationality TEXT,
    passport_ocr_data JSONB,
    updated_at TIMESTAMPTZ
);
CREATE TABLE activity_log (
    id SERIAL PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    action TEXT NOT NULL,
    performed_by TEXT,
    description TEXT,
    changes JSONB,
    performed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


@pytest_asyncio.fixture
async def pool():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL required for the real PostgreSQL proof")
    admin = await asyncpg.connect(dsn)
    name = await admin.fetchval("SELECT current_database()")
    if not re.search(r"_test(?:_run_[0-9]+_[0-9]+)?(?:_gw[0-9]+)?$", name) and name != "test":
        await admin.close()
        pytest.fail("A test database or isolated test worker is required")
    schema = "passport_gate_" + uuid4().hex
    await admin.execute(f'CREATE SCHEMA "{schema}"')
    created = await asyncpg.create_pool(
        dsn,
        min_size=1,
        max_size=2,
        init=init_prod_shaped_connection,
        server_settings={"search_path": schema},
    )
    try:
        async with created.acquire() as conn:
            await conn.execute(SCHEMA_SQL)
        yield created
    finally:
        await created.close()
        await admin.execute(f'DROP SCHEMA "{schema}" CASCADE')
        await admin.close()


async def _seed(pool: asyncpg.Pool) -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "INSERT INTO clients (full_name, passport_number) VALUES ($1, 'OLD0000') RETURNING id",
            RECORD,
        )


async def _read(pool: asyncpg.Pool, name: str, client_id: int, **flags: Any) -> Any:
    reply = MagicMock(status_code=200)
    reply.json.return_value = {"response": "{}"}
    http = AsyncMock()
    http.post = AsyncMock(return_value=reply)
    http.__aenter__ = AsyncMock(return_value=http)
    http.__aexit__ = AsyncMock(return_value=False)
    extracted = {
        "full_name": name,
        "passport_number": "ZZ0000001",
        "date_of_birth": "1990-05-17",
        "gender": "F",
        "confidence": 0.9,
    }
    request = ccd.PassportPreviewRequest(image_base64="aGk=", client_id=client_id, **flags)
    with (
        patch("httpx.AsyncClient", return_value=http),
        patch.object(ccd, "extract_json_from_llm_response", return_value=extracted),
        patch.object(ccd, "verify_client_access", new=AsyncMock(return_value=(True, None))),
        patch.object(ccd, "invalidate_cache", new=AsyncMock()),
    ):
        return await ccd.extract_passport_enhanced(request=request, current_user=USER, db_pool=pool)


async def _rows(pool: asyncpg.Pool) -> list[asyncpg.Record]:
    async with pool.acquire() as conn:
        return await conn.fetch("SELECT * FROM activity_log ORDER BY id")


async def _passport(pool: asyncpg.Pool, client_id: int) -> str | None:
    async with pool.acquire() as conn:
        return await conn.fetchval("SELECT passport_number FROM clients WHERE id = $1", client_id)


async def test_a_confirmed_far_save_leaves_one_row_and_a_second_reading_keeps_it(pool) -> None:
    client_id = await _seed(pool)
    out = await _read(pool, FAR_READ, client_id, confirm_name_mismatch=True)
    assert out.success is True
    assert await _passport(pool, client_id) == "ZZ0000001"
    rows = await _rows(pool)
    assert len(rows) == 1
    row = rows[0]
    assert (row["entity_type"], row["entity_id"]) == ("client", client_id)
    assert row["action"] == "passport_name_mismatch_confirmed"
    assert row["performed_by"] == "zz-staff@example.com"
    assert row["changes"]["name_check"] == "far"
    assert "passport_number" in row["changes"]["fields_written"]
    for name in ("Maria", "Ivanova", "Elena", "Petrova"):
        assert name not in (row["description"] or "")
        assert name not in str(row["changes"])
    # a second reading (a near name, ordinary save) overwrites passport_ocr_data, not the row
    again = await _read(pool, "Ivanova Maria", client_id)
    assert again.success is True
    assert len(await _rows(pool)) == 1


async def test_an_ordinary_save_leaves_no_row(pool) -> None:
    client_id = await _seed(pool)
    out = await _read(pool, "Maria Elena Ivanova", client_id)
    assert out.success is True
    assert await _rows(pool) == []


async def test_an_unconfirmed_far_reading_writes_nothing(pool) -> None:
    client_id = await _seed(pool)
    out = await _read(pool, FAR_READ, client_id)
    assert out.name_confirmation_required is True
    assert await _passport(pool, client_id) == "OLD0000"
    assert await _rows(pool) == []


async def test_a_failing_confirmation_row_leaves_the_client_unchanged(pool) -> None:
    client_id = await _seed(pool)
    async with pool.acquire() as conn:
        await conn.execute("DROP TABLE activity_log")
    out = await _read(pool, FAR_READ, client_id, confirm_name_mismatch=True)
    assert out.success is False
    assert await _passport(pool, client_id) == "OLD0000"
    async with pool.acquire() as conn:
        assert (
            await conn.fetchval("SELECT passport_ocr_data FROM clients WHERE id=$1", client_id)
            is None
        )
