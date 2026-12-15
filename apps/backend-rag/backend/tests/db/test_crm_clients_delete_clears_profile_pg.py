"""Soft-deleting a client clears its AI profile and strategic recap on real PostgreSQL.

Uses the standard ``db_tx`` fixture with a per-test scratch schema: DDL, synthetic rows
and the audit insert all roll back at teardown, so no existing row is ever read or written.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import HTTPException

from backend.app.routers.crm_clients import delete_client
from backend.app.services.crm.audit_logger import audit_logger

pytestmark = pytest.mark.integration

ADMIN = {"email": "admin@example.test", "role": "admin"}

AI_AND_RECAP_COLUMNS = (
    "ai_summary",
    "ai_summary_generated_at",
    "ai_summary_file_hash",
    "ai_summary_schema_version",
    "strategic_recap",
    "strategic_recap_updated_at",
    "strategic_recap_source",
)

SCHEMA_SQL = """
CREATE TABLE clients (
    id SERIAL PRIMARY KEY,
    full_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    assigned_to TEXT,
    created_by TEXT,
    ai_summary JSONB,
    ai_summary_generated_at TIMESTAMPTZ,
    ai_summary_file_hash TEXT,
    ai_summary_schema_version TEXT,
    strategic_recap TEXT,
    strategic_recap_updated_at TIMESTAMPTZ,
    strategic_recap_source TEXT CHECK (
        strategic_recap_source IN ('manual', 'ollama_local', 'wa_auto', 'human_curated')
        OR strategic_recap_source IS NULL
    ),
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
    schema = "zz_del_clears_profile_" + uuid4().hex[:8]
    await db_tx.execute(f'CREATE SCHEMA "{schema}"')
    await db_tx.execute(f'SET LOCAL search_path = "{schema}"')
    await db_tx.execute(SCHEMA_SQL)
    return db_tx


async def _insert_client(conn: asyncpg.Connection, name: str, *, deleted: bool = False) -> int:
    return await conn.fetchval(
        """
        INSERT INTO clients (
            full_name, status, ai_summary, ai_summary_generated_at,
            ai_summary_file_hash, ai_summary_schema_version,
            strategic_recap, strategic_recap_updated_at, strategic_recap_source,
            deleted_at
        ) VALUES (
            $1, $2, $3::jsonb, NOW() - INTERVAL '2 days',
            'synthetic-file-hash-0001', 'v1',
            'Synthetic strategic recap', NOW() - INTERVAL '1 day', 'manual',
            CASE WHEN $4 THEN NOW() - INTERVAL '1 hour' ELSE NULL END
        )
        RETURNING id
        """,
        name,
        "inactive" if deleted else "active",
        '{"headline": "Synthetic AI profile", "open_items": []}',
        deleted,
    )


async def _snapshot(conn: asyncpg.Connection, client_id: int) -> dict[str, Any]:
    columns = ", ".join(AI_AND_RECAP_COLUMNS)
    row = await conn.fetchrow(
        f"SELECT status, deleted_at, {columns} FROM clients WHERE id = $1",
        client_id,
    )
    assert row is not None
    return dict(row)


@pytest.mark.asyncio
async def test_delete_client_clears_ai_profile_and_strategic_recap_in_postgres(
    conn: asyncpg.Connection,
) -> None:
    client_id = await _insert_client(conn, "Synthetic Delete Target")
    before = await _snapshot(conn, client_id)
    assert before["deleted_at"] is None
    for column in AI_AND_RECAP_COLUMNS:
        assert before[column] is not None, column

    with (
        patch("backend.app.routers.crm_clients.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_clients.invalidate_cache", new=AsyncMock()),
        patch.object(audit_logger, "pool", _Pool(conn)),
    ):
        result = await delete_client(client_id=client_id, db_pool=_Pool(conn), current_user=ADMIN)

    assert result == {"success": True, "message": "Client marked as inactive"}
    after = await _snapshot(conn, client_id)
    assert after["status"] == "inactive"
    assert after["deleted_at"] is not None
    for column in AI_AND_RECAP_COLUMNS:
        assert after[column] is None, f"{column} was not cleared"

    deleted_logs = await conn.fetchval(
        "SELECT count(*) FROM activity_log "
        "WHERE entity_type = 'client' AND entity_id = $1 AND action = 'deleted'",
        client_id,
    )
    assert deleted_logs == 1


@pytest.mark.asyncio
async def test_repeat_delete_of_already_deleted_client_returns_404_and_leaves_row_unchanged(
    conn: asyncpg.Connection,
) -> None:
    client_id = await _insert_client(conn, "Synthetic Already Deleted", deleted=True)
    before = await _snapshot(conn, client_id)

    with (
        patch("backend.app.routers.crm_clients.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_clients.invalidate_cache", new=AsyncMock()),
        patch.object(audit_logger, "pool", _Pool(conn)),
        pytest.raises(HTTPException) as exc_info,
    ):
        await delete_client(client_id=client_id, db_pool=_Pool(conn), current_user=ADMIN)

    assert exc_info.value.status_code == 404
    assert await _snapshot(conn, client_id) == before
    log_count = await conn.fetchval(
        "SELECT count(*) FROM activity_log WHERE entity_id = $1", client_id
    )
    assert log_count == 0
