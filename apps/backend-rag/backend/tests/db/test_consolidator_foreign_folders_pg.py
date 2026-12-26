"""The ownership query of the consolidator on the production-shaped clients table
(real PostgreSQL). Requires the disposable test database; skipped otherwise.
Synthetic data only."""

from __future__ import annotations

import asyncpg
import pytest

from backend.services.crm_guardian.consolidator import _folders_owned_by_other_clients
from backend.tests.db.test_invoice_company_production_shape_pg import pool  # noqa: F401

pytestmark = pytest.mark.integration


async def _client(pool: asyncpg.Pool, folder: str | None, deleted: bool = False) -> int:
    return await pool.fetchval(
        "INSERT INTO clients (full_name, google_drive_folder_id, deleted_at)"
        " VALUES ('Synthetic Person', $1, CASE WHEN $2 THEN now() END) RETURNING id",
        folder,
        deleted,
    )


@pytest.mark.asyncio
async def test_query_returns_only_folders_of_other_clients(pool) -> None:
    me = await _client(pool, "folder-own")
    await _client(pool, "folder-theirs")
    await _client(pool, None)

    async with pool.acquire() as conn:
        found = await _folders_owned_by_other_clients(
            conn, me, ["folder-own", "folder-theirs", "folder-nobody"]
        )

    assert found == {"folder-theirs"}


@pytest.mark.asyncio
async def test_folder_of_a_soft_deleted_client_still_counts_as_owned(pool) -> None:
    me = await _client(pool, None)
    await _client(pool, "folder-of-deleted", deleted=True)

    async with pool.acquire() as conn:
        found = await _folders_owned_by_other_clients(conn, me, ["folder-of-deleted"])

    assert found == {"folder-of-deleted"}


@pytest.mark.asyncio
async def test_no_ids_means_no_query_and_no_result(pool) -> None:
    async with pool.acquire() as conn:
        assert await _folders_owned_by_other_clients(conn, 1, []) == set()
        assert await _folders_owned_by_other_clients(conn, 1, [None, ""]) == set()  # type: ignore[list-item]
