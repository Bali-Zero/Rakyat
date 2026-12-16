"""The models of a required-document slot against the real table (real Postgres).

``practice_required_documents`` is created from the forward DDL of migration_054. What is pinned:
the model widths and the status Literal equal what the table says; the real routes accept a value
exactly at each width and refuse one more with a 422; and, on the table itself, a status of 21
characters raises a string truncation and a status outside the CHECK raises a CheckViolation: the
two errors the model must stop first (the first one used to be answered as a 503 outage).
Invented data only.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, get_args
from unittest.mock import AsyncMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import crm_practices
from backend.app.routers.crm_practices import RequiredDocumentCreate, RequiredDocumentUpdate

MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "migrations"
    / "migration_054_practice_required_documents.sql"
)
STAFF = {"id": "id-boss", "email": "boss@example.test", "role": "team", "full_name": "Fixture"}
STUBS = """
CREATE TABLE practices (
    id SERIAL PRIMARY KEY,
    status VARCHAR(50) DEFAULT 'in_progress',
    client_notification_sent BOOLEAN DEFAULT FALSE,
    created_by VARCHAR(255),
    assigned_to VARCHAR(255),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE documents (id SERIAL PRIMARY KEY);
"""


def _forward_ddl() -> str:
    """The table, its indexes and trigger, without the pieces that need other objects."""
    return MIGRATION.read_text(encoding="utf-8")


@pytest_asyncio.fixture
async def pool(monkeypatch: pytest.MonkeyPatch):
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    local = url.hostname in {"localhost", "127.0.0.1", "::1"} or "host=/" in url.query
    if not dsn or not local or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "required_document_limits_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    db = None
    try:
        db = await asyncpg.create_pool(
            dsn, min_size=1, max_size=4, server_settings={"search_path": schema}
        )
        await db.execute(STUBS)
        await db.execute(_forward_ddl())
        await db.execute(
            "INSERT INTO practices (created_by, assigned_to) VALUES ($1, $1)",
            STAFF["email"],
        )
        monkeypatch.setattr(crm_practices, "invalidate_cache", AsyncMock(return_value=0))
        yield db
    finally:
        if db is not None:
            await db.close()
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


def _client(pool: asyncpg.Pool) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(crm_practices.router)
    app.dependency_overrides[get_current_user] = lambda: STAFF
    app.dependency_overrides[get_database_pool] = lambda: pool
    # In the pool's own event loop: a TestClient runs the app in another loop.
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _max_length(model: Any, field: str) -> int:
    for meta in model.model_fields[field].metadata:
        if hasattr(meta, "max_length"):
            return meta.max_length
    raise AssertionError(f"{model.__name__}.{field} has no max_length")


async def _width(pool: asyncpg.Pool, column: str) -> int:
    return await pool.fetchval(
        "SELECT character_maximum_length FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND table_name = 'practice_required_documents' "
        "AND column_name = $1",
        column,
    )


@pytest.mark.asyncio
async def test_the_models_say_what_the_table_says(pool: asyncpg.Pool) -> None:
    assert _max_length(RequiredDocumentCreate, "document_type") == await _width(
        pool, "document_type"
    )
    assert _max_length(RequiredDocumentCreate, "document_label") == await _width(
        pool, "document_label"
    )
    status_width = await _width(pool, "status")
    members = set(get_args(get_args(RequiredDocumentUpdate.model_fields["status"].annotation)[0]))
    assert members and all(len(m) <= status_width for m in members)
    check = await pool.fetchval(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conname = 'valid_status' AND conrelid = 'practice_required_documents'::regclass"
    )
    assert set(re.findall(r"'([a-z]+)'::", check)) == members


@pytest.mark.asyncio
async def test_the_real_add_route_accepts_the_widths_and_refuses_one_more(
    pool: asyncpg.Pool,
) -> None:
    client = _client(pool)
    url = "/api/crm/practices/1/required-documents"
    ok = await client.post(url, json={"document_type": "t" * 50, "document_label": "l" * 100})
    assert ok.status_code == 200, ok.text
    stored = await pool.fetchrow(
        "SELECT length(document_type) AS t, length(document_label) AS l "
        "FROM practice_required_documents"
    )
    assert (stored["t"], stored["l"]) == (50, 100)
    for body in (
        {"document_type": "u" * 51, "document_label": "x"},
        {"document_type": "u", "document_label": "l" * 101},
    ):
        assert (await client.post(url, json=body)).status_code == 422
    assert await pool.fetchval("SELECT count(*) FROM practice_required_documents") == 1


@pytest.mark.asyncio
async def test_the_real_update_route_takes_the_four_statuses_and_refuses_the_rest(
    pool: asyncpg.Pool,
) -> None:
    client = _client(pool)
    slot = await pool.fetchval(
        "INSERT INTO practice_required_documents (practice_id, document_type, document_label) "
        "VALUES (1, 'zz_doc', 'Zz Label') RETURNING id"
    )
    url = f"/api/crm/practices/1/required-documents/{slot}"
    for status in ("uploaded", "verified", "rejected", "pending"):
        response = await client.patch(url, json={"status": status})
        assert response.status_code == 200, response.text
        assert (
            await pool.fetchval(
                "SELECT status FROM practice_required_documents WHERE id = $1", slot
            )
            == status
        )
    for status in ("Verified", "done", "", "x" * 21):
        assert (await client.patch(url, json={"status": status})).status_code == 422
    assert (
        await pool.fetchval("SELECT status FROM practice_required_documents WHERE id = $1", slot)
        == "pending"
    )


@pytest.mark.asyncio
async def test_on_the_table_a_long_status_truncates_and_a_wrong_one_breaks_the_check(
    pool: asyncpg.Pool,
) -> None:
    slot = await pool.fetchval(
        "INSERT INTO practice_required_documents (practice_id, document_type, document_label) "
        "VALUES (1, 'zz_doc', 'Zz Label') RETURNING id"
    )
    with pytest.raises(asyncpg.StringDataRightTruncationError):
        await pool.execute(
            "UPDATE practice_required_documents SET status = $1 WHERE id = $2", "x" * 21, slot
        )
    with pytest.raises(asyncpg.CheckViolationError):
        await pool.execute(
            "UPDATE practice_required_documents SET status = $1 WHERE id = $2", "done", slot
        )
