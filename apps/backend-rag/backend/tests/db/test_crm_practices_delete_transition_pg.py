"""Deleting a practice runs the same status rule as editing it, on real PostgreSQL.

A delete is a soft delete to 'cancelled', so completed -> cancelled must be
admin-only here too (the 400 PATCH gives), every open status stays cancelable
by its owner, a repeat delete writes nothing, and two concurrent deletes of one
practice record exactly one transition. Real router on a per-test schema built
like test_practice_status_history_pg.py builds its own. Invented people and
example.test addresses only.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import HTTPException

from backend.app.routers import crm_practices
from backend.db.migration_base import split_migration_sql
from backend.tests.db.test_invoice_company_production_shape_pg import _SCHEMA_SQL

MIGRATIONS = Path(__file__).resolve().parents[2] / "db/migrations_v2"
MIGRATION_310 = MIGRATIONS / "310_practice_status_log.sql"

ADMIN = {"email": "admin@example.test", "role": "admin"}
STAFF = {"email": "consultant@example.test", "role": "consultant"}
LEAD_EMAIL = "lead@example.test"


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    return dsn


async def _build_schema(db: asyncpg.Pool) -> None:
    await db.execute(_SCHEMA_SQL)
    up, _ = split_migration_sql(MIGRATION_310.read_text(encoding="utf-8"))
    await db.execute(up)
    await db.execute(
        "INSERT INTO practice_types (code, name, category, base_price)"
        " VALUES ('ext_b1_voa','Extension','visa_extension',1000000)"
    )
    for who, name in ((ADMIN, "Ada Admin"), (STAFF, "Sam Consultant")):
        await db.execute(
            "INSERT INTO team_members (email, active, role, full_name) VALUES ($1, true, $2, $3)",
            who["email"],
            who["role"],
            name,
        )


@pytest_asyncio.fixture
async def schema_name(monkeypatch: pytest.MonkeyPatch):
    dsn = _dsn()
    schema = "delete_transition_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({ADMIN["email"]: "all"}))
    monkeypatch.setattr(crm_practices, "invalidate_cache", AsyncMock(return_value=0))
    monkeypatch.setattr(crm_practices, "spawn", MagicMock())
    try:
        yield schema
    finally:
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


@pytest_asyncio.fixture
async def pool(schema_name: str):
    db = await asyncpg.create_pool(
        _dsn(), min_size=1, max_size=4, server_settings={"search_path": schema_name}
    )
    try:
        await _build_schema(db)
        yield db
    finally:
        await db.close()


async def make_practice(
    pool: asyncpg.Pool,
    *,
    status: str = "on_process",
    assigned: str = STAFF["email"],
    created_by: str = STAFF["email"],
) -> int:
    person = await pool.fetchval(
        "INSERT INTO clients (full_name, email, assigned_to)"
        " VALUES ('Synthetic Person','p@example.test',$1) RETURNING id",
        LEAD_EMAIL,
    )
    return await pool.fetchval(
        """INSERT INTO practices (client_id, practice_type_id, practice_type_code, status,
               assigned_to, created_by, quoted_price)
           SELECT $1, id, code, $2, $3, $4, 1000000 FROM practice_types WHERE code = 'ext_b1_voa'
           RETURNING id""",
        person,
        status,
        assigned,
        created_by,
    )


async def delete(pool: Any, practice_id: int, *, user: dict) -> Any:
    return await crm_practices.delete_practice(
        request=None,
        practice_id=practice_id,
        db_pool=pool,
        current_user=user,
    )


async def log_rows(pool: asyncpg.Pool, practice_id: int) -> list[asyncpg.Record]:
    return await pool.fetch(
        "SELECT old_status, new_status, changed_by FROM practice_status_log"
        " WHERE practice_id = $1 ORDER BY id",
        practice_id,
    )


async def deleted_activity_count(pool: asyncpg.Pool, practice_id: int) -> int:
    return await pool.fetchval(
        "SELECT count(*) FROM activity_log WHERE entity_type='practice' AND entity_id=$1"
        " AND action='deleted'",
        practice_id,
    )


# --- the rule ------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_non_admin_owner_cannot_cancel_a_completed_practice(pool) -> None:
    practice_id = await make_practice(pool, status="completed")
    with pytest.raises(HTTPException) as caught:
        await delete(pool, practice_id, user=STAFF)
    assert caught.value.status_code == 400
    assert caught.value.detail.startswith("Invalid status transition: ")
    assert "Admin-only" in caught.value.detail
    assert (
        await pool.fetchval("SELECT status FROM practices WHERE id=$1", practice_id) == "completed"
    )
    assert [r["new_status"] for r in await log_rows(pool, practice_id)] == []
    assert await deleted_activity_count(pool, practice_id) == 0


@pytest.mark.asyncio
async def test_an_admin_cancels_a_completed_practice_and_is_named_as_the_actor(pool) -> None:
    practice_id = await make_practice(pool, status="completed")
    result = await delete(pool, practice_id, user=ADMIN)
    assert result["success"] is True
    assert (
        await pool.fetchval("SELECT status FROM practices WHERE id=$1", practice_id) == "cancelled"
    )
    rows = await log_rows(pool, practice_id)
    assert [(r["old_status"], r["new_status"], r["changed_by"]) for r in rows] == [
        ("completed", "cancelled", ADMIN["email"])
    ]
    assert await deleted_activity_count(pool, practice_id) == 1


@pytest.mark.asyncio
async def test_a_non_admin_owner_keeps_cancelling_an_open_practice(pool) -> None:
    practice_id = await make_practice(pool, status="on_process")
    result = await delete(pool, practice_id, user=STAFF)
    assert result["success"] is True
    assert (
        await pool.fetchval("SELECT status FROM practices WHERE id=$1", practice_id) == "cancelled"
    )
    rows = await log_rows(pool, practice_id)
    assert [(r["old_status"], r["new_status"], r["changed_by"]) for r in rows] == [
        ("on_process", "cancelled", STAFF["email"])
    ]
    assert await deleted_activity_count(pool, practice_id) == 1


# --- idempotence and concurrency -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_second_delete_of_the_cancelled_practice_writes_nothing(pool) -> None:
    practice_id = await make_practice(pool, status="on_process")
    first = await delete(pool, practice_id, user=STAFF)
    assert first["success"] is True
    second = await delete(pool, practice_id, user=STAFF)
    assert second == {"success": True, "message": "Practice marked as cancelled"}
    assert len(await log_rows(pool, practice_id)) == 1
    assert await deleted_activity_count(pool, practice_id) == 1


@pytest.mark.asyncio
async def test_two_concurrent_admin_deletes_record_exactly_one_transition(pool) -> None:
    practice_id = await make_practice(pool, status="completed")
    results = await asyncio.gather(
        delete(pool, practice_id, user=ADMIN),
        delete(pool, practice_id, user=ADMIN),
    )
    assert all(r["success"] is True for r in results)
    assert (
        await pool.fetchval("SELECT status FROM practices WHERE id=$1", practice_id) == "cancelled"
    )
    assert len(await log_rows(pool, practice_id)) == 1
    assert await deleted_activity_count(pool, practice_id) == 1
