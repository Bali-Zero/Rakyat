"""Bounds checks for the shared practice-visibility dependency."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

import asyncpg
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps import process_access
from backend.app.routers import crm_interactions, crm_practices

USER = {"email": "viewer@example.test", "role": "consultant"}
OUT_OF_RANGE_IDS = (2**31, 2**31 + 1, 2**63, 0, -1)


class NoStatementConn:
    """A connection double that makes accidental database work visible."""

    def __init__(self, result: Any = None) -> None:
        self.result = result
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    async def fetchval(self, statement: str, *params: Any) -> Any:
        self.calls.append((statement, params))
        if self.result is None:
            # What the driver raises for an id that does not fit the column (see the Postgres case).
            raise asyncpg.DataError(
                "invalid input for query argument $1 (value out of int32 range)"
            )
        return self.result


class FakePool:
    def __init__(self, conn: NoStatementConn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


@pytest.mark.asyncio
@pytest.mark.parametrize("practice_id", OUT_OF_RANGE_IDS)
async def test_out_of_range_practice_ids_do_not_use_connection(practice_id: int) -> None:
    conn = NoStatementConn()

    with pytest.raises(HTTPException) as exc_info:
        await process_access.require_visible_process(conn, practice_id, USER)

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Practice not found"
    assert conn.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("practice_id", (1, 2**31 - 1))
async def test_in_range_missing_practice_keeps_existing_statement(practice_id: int) -> None:
    conn = NoStatementConn(result=False)

    with pytest.raises(HTTPException) as exc_info:
        await process_access.require_visible_process(conn, practice_id, USER)

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Practice not found"
    assert len(conn.calls) == 1
    assert conn.calls[0][1][0] == practice_id


@pytest.mark.asyncio
async def test_in_range_visible_practice_keeps_existing_statement() -> None:
    conn = NoStatementConn(result=True)

    await process_access.require_visible_process(conn, 1, USER)

    assert len(conn.calls) == 1
    assert conn.calls[0][1][0] == 1


def test_max_practice_id_is_postgres_integer_limit() -> None:
    assert process_access.MAX_PRACTICE_ID == 2**31 - 1


@pytest.mark.parametrize(
    ("method", "path"),
    (
        ("get", "/api/crm/practices/2147483648/required-documents"),
        ("get", "/api/crm/practices/2147483648/document-requests"),
        ("delete", "/api/crm/practices/2147483648/required-documents/1"),
        ("get", "/api/crm/interactions/practice/2147483648/history"),
    ),
)
def test_out_of_range_routes_return_not_found_without_statement(method: str, path: str) -> None:
    conn = NoStatementConn()
    app = FastAPI()
    app.include_router(crm_practices.router)
    app.include_router(crm_interactions.router)
    app.dependency_overrides[get_current_user] = lambda: USER
    app.dependency_overrides[get_database_pool] = lambda: FakePool(conn)

    response = getattr(TestClient(app), method)(path)

    assert response.status_code == 404
    assert response.json() == {"detail": "Practice not found"}
    assert conn.calls == []
