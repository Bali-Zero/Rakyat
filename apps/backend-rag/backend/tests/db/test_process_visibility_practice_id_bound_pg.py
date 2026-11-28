"""PostgreSQL proof that the practice-id guard precedes statement binding."""

import asyncpg
import pytest
from fastapi import HTTPException

from backend.app.deps import process_access

pytestmark = pytest.mark.asyncio
OWNER = "owner@example.test"


async def test_asyncpg_rejects_an_int32_overflow_before_statement(db_tx) -> None:
    """The driver refuses the value while encoding it, so the guard must run first.

    Measured on asyncpg 0.31.0: the class is the package's top-level ``DataError`` (a
    ``PostgresError``, which the routes' error handler answers with 503), the server sees no
    error and the transaction stays usable.
    """
    await db_tx.execute("CREATE TEMP TABLE practices(id int)")

    with pytest.raises(asyncpg.DataError) as exc_info:
        await db_tx.fetchval("SELECT 1 FROM practices p WHERE p.id=$1", 2**31)

    assert "out of int32 range" in str(exc_info.value)
    assert not isinstance(exc_info.value, asyncpg.InterfaceError)
    assert await db_tx.fetchval("SELECT 41 + 1") == 42


async def test_out_of_range_practice_id_is_not_found_before_binding(db_tx, monkeypatch) -> None:
    monkeypatch.setattr(process_access, "OWNER_EMAILS", {OWNER})
    await db_tx.execute("CREATE TEMP TABLE practices(id int)")

    with pytest.raises(HTTPException) as exc_info:
        await process_access.require_visible_process(
            db_tx, 2**31, {"email": OWNER, "role": "consultant"}
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Practice not found"


async def test_existing_in_range_practice_remains_visible(db_tx, monkeypatch) -> None:
    monkeypatch.setattr(process_access, "OWNER_EMAILS", {OWNER})
    await db_tx.execute("CREATE TEMP TABLE practices(id int)")
    await db_tx.execute("INSERT INTO practices(id) VALUES (1)")

    await process_access.require_visible_process(db_tx, 1, {"email": OWNER, "role": "consultant"})
