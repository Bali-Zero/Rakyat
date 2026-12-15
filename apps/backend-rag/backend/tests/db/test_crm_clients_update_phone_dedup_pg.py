"""PATCH /clients/{id} changed-number duplicate-phone check on real PostgreSQL.

Uses the standard ``db_tx`` fixture with a per-test scratch schema: DDL, synthetic
rows and the activity insert all roll back at teardown, so no existing row is
ever read or written.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import HTTPException

from backend.app.routers.crm_clients import ClientUpdate, update_client
from backend.app.services.crm.audit_logger import audit_logger

pytestmark = pytest.mark.integration

ADMIN = {"email": "admin@example.test", "role": "admin"}

SCHEMA_SQL = """
CREATE TABLE clients (
    id SERIAL PRIMARY KEY,
    uuid UUID NOT NULL DEFAULT gen_random_uuid(),
    full_name TEXT NOT NULL,
    phone TEXT,
    phone_normalized TEXT,
    whatsapp TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    client_type TEXT NOT NULL DEFAULT 'individual',
    assigned_to TEXT,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE activity_log (
    id SERIAL PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    performed_by TEXT,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE crm_audit_log (
    id SERIAL PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    change_type TEXT NOT NULL,
    user_email TEXT,
    old_state JSONB,
    new_state JSONB,
    changes JSONB,
    metadata JSONB,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


class _Pool:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


@pytest_asyncio.fixture
async def conn(db_tx: asyncpg.Connection) -> asyncpg.Connection:
    schema = "zz_upd_phone_dedup_" + uuid4().hex[:8]
    await db_tx.execute(f'CREATE SCHEMA "{schema}"')
    await db_tx.execute(f'SET LOCAL search_path = "{schema}"')
    await db_tx.execute(SCHEMA_SQL)
    return db_tx


@pytest.mark.asyncio
async def test_update_client_changed_number_checks_only_new_cores_in_postgres(
    conn: asyncpg.Connection,
) -> None:
    owner_id = await conn.fetchval(
        "INSERT INTO clients (full_name, whatsapp, assigned_to) "
        "VALUES ('Zz Synthetic Owner', '+62 812-0000-0002', 'owner@example.test') RETURNING id"
    )
    target_id = await conn.fetchval(
        "INSERT INTO clients (full_name, phone, phone_normalized) "
        "VALUES ('Zz Synthetic Target', '081200000001', '81200000001') RETURNING id"
    )
    pool = _Pool(conn)

    with (
        patch("backend.app.routers.crm_clients.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_clients.invalidate_cache", new=AsyncMock()),
        patch.object(audit_logger, "pool", pool),
    ):
        with pytest.raises(HTTPException) as exc_info:
            await update_client(
                updates=ClientUpdate(phone="+6281200000002"),
                client_id=target_id,
                db_pool=pool,
                current_user=ADMIN,
            )
        assert exc_info.value.status_code == 409
        assert exc_info.value.detail["error"] == "duplicate_phone"
        assert exc_info.value.detail["existing_client_id"] == owner_id
        assert (
            await conn.fetchval("SELECT phone FROM clients WHERE id = $1", target_id)
            == "081200000001"
        )

        unchanged = await update_client(
            updates=ClientUpdate(phone="+62 812-0000-0001"),
            client_id=target_id,
            db_pool=pool,
            current_user=ADMIN,
        )
        assert unchanged.phone == "+62 812-0000-0001"

        confirmed = await update_client(
            updates=ClientUpdate(phone="081200000002", allow_duplicate_phone=True),
            client_id=target_id,
            db_pool=pool,
            current_user=ADMIN,
        )
        assert confirmed.phone == "081200000002"
