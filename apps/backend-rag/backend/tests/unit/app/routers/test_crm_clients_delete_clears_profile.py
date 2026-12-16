"""Behavioural tests: soft-deleting a client also clears its AI profile and strategic recap."""

from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from backend.app.routers.crm_clients import delete_client

AI_AND_RECAP_COLUMNS = (
    "ai_summary",
    "ai_summary_generated_at",
    "ai_summary_file_hash",
    "ai_summary_schema_version",
    "strategic_recap",
    "strategic_recap_updated_at",
    "strategic_recap_source",
)


class _FakeConnection:
    """Captures every statement sent by the delete handler."""

    def __init__(self, deleted_id: int | None = 1) -> None:
        self.deleted_id = deleted_id
        self.fetchrow_calls: list[tuple[str, tuple[Any, ...]]] = []
        self.execute_calls: list[tuple[str, tuple[Any, ...]]] = []

    async def fetchrow(self, sql: str, *args: Any) -> dict[str, Any] | None:
        self.fetchrow_calls.append((sql, args))
        if "UPDATE clients" in sql or "SELECT * FROM clients" in sql:
            return {"id": self.deleted_id} if self.deleted_id is not None else None
        raise AssertionError(f"Unexpected fetchrow SQL: {sql}")

    async def execute(self, sql: str, *args: Any) -> str:
        self.execute_calls.append((sql, args))
        return "INSERT 0 1"


class _FakePool:
    def __init__(self, conn: _FakeConnection) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


def _soft_delete_set_clause(calls: list[tuple[str, tuple[Any, ...]]]) -> str:
    updates = [(sql, args) for sql, args in calls if "UPDATE clients" in sql]
    assert len(updates) == 1, f"Expected exactly one UPDATE clients, got {len(updates)}"
    normalized = " ".join(updates[0][0].split())
    assert ";" not in normalized, "Soft delete must be a single atomic statement"
    _, after_set = normalized.split("SET", 1)
    set_clause, where_clause = after_set.split("WHERE", 1)
    assert "id = $1 AND deleted_at IS NULL" in where_clause
    return set_clause


@pytest.mark.asyncio
async def test_delete_client_nulls_seven_ai_and_recap_columns_in_same_statement() -> None:
    conn = _FakeConnection(deleted_id=42)
    admin = {"email": "admin@example.test", "role": "admin"}

    with (
        patch("backend.app.routers.crm_clients.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_clients.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.services.crm.audit_logger.audit_logger.log_state_change",
            new=AsyncMock(return_value=True),
        ),
    ):
        result = await delete_client(client_id=42, db_pool=_FakePool(conn), current_user=admin)

    assert result == {"success": True, "message": "Client marked as inactive"}
    set_clause = _soft_delete_set_clause(conn.fetchrow_calls)
    assert "status = 'inactive'" in set_clause
    assert "updated_at = NOW()" in set_clause
    assert "deleted_at = NOW()" in set_clause
    for column in AI_AND_RECAP_COLUMNS:
        assert f"{column} = NULL" in set_clause, f"{column} not cleared in soft-delete UPDATE"

    assert len(conn.execute_calls) == 1
    audit_sql, audit_args = conn.execute_calls[0]
    assert "INSERT INTO activity_log" in audit_sql
    assert audit_args[:4] == ("client", 42, "deleted", "admin@example.test")


@pytest.mark.asyncio
async def test_delete_client_already_deleted_returns_404_without_audit_insert() -> None:
    conn = _FakeConnection(deleted_id=None)
    admin = {"email": "admin@example.test", "role": "admin"}

    with (
        patch("backend.app.routers.crm_clients.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_clients.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.services.crm.audit_logger.audit_logger.log_state_change",
            new=AsyncMock(return_value=True),
        ),
        pytest.raises(HTTPException) as exc_info,
    ):
        await delete_client(client_id=42, db_pool=_FakePool(conn), current_user=admin)

    assert exc_info.value.status_code == 404
    updates = [sql for sql, _ in conn.fetchrow_calls if "UPDATE clients" in sql]
    assert len(updates) == 1
    assert "id = $1 AND deleted_at IS NULL" in " ".join(updates[0].split())
    assert conn.execute_calls == []
