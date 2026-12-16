"""be-crm-h21 against Postgres: the Drive poll and the staff archive route share one lock.

Synthetic data only (``zz-...`` ids). On the base code the poll only ran an unlocked
``SELECT id FROM documents WHERE file_id = $1`` before downloading the file and then
inserted unconditionally: while a staff registration held
``pg_advisory_xact_lock(742021, hashtext('7:zz-file-1'))`` and inserted ``zz-file-1``,
the poll would not wait on that lock and would insert a second ``documents`` row for
the same Drive file (two rows for ``zz-file-1``).

Skips without a local disposable test database (``TEST_DATABASE_URL`` or the
mandate-owned ``NUZ_UNIVERSAL_PG_DSN`` cluster from ``pgrun.sh``).
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.services.crm.drive_poll_service import _register_polled_document

_SCHEMA_SQL = """
CREATE TABLE system_settings (
    key VARCHAR(100) PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE documents (
    id SERIAL PRIMARY KEY,
    client_id INTEGER NOT NULL,
    document_type TEXT,
    document_category TEXT,
    file_name TEXT,
    file_id TEXT,
    status TEXT,
    storage_type TEXT,
    ocr_status TEXT,
    expiry_date DATE,
    subfolder TEXT,
    content_hash TEXT,
    client_visible BOOLEAN,
    is_archived BOOLEAN,
    deleted_at TIMESTAMPTZ,
    family_member_id INTEGER,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ
);
"""


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[asyncpg.Pool]:
    expected_system = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    universal_dsn = os.environ.get("NUZ_UNIVERSAL_PG_DSN")
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    local_test_dsn = url.hostname in ("localhost", "127.0.0.1", "::1") and "test" in url.path
    if not (expected_system and universal_dsn) and not local_test_dsn:
        pytest.skip("Requires a local disposable test database")
    connect_dsn = universal_dsn if (expected_system and universal_dsn) else dsn
    schema = "drive_poll_reg_lock_" + uuid4().hex
    admin = await asyncpg.connect(connect_dsn)
    p = None
    try:
        if expected_system and universal_dsn:
            identity = await admin.fetchrow(
                "SELECT current_database() AS db, system_identifier::text AS system_id "
                "FROM pg_control_system()"
            )
            if dict(identity) != {"db": "universal_db_test", "system_id": expected_system}:
                pytest.fail("Refusing a database outside this disposable test cluster")
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        p = await asyncpg.create_pool(
            connect_dsn, min_size=1, max_size=4, server_settings={"search_path": schema}
        )
        await p.execute(_SCHEMA_SQL)
        yield p
    finally:
        if p:
            await p.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


async def _call_register(
    conn: asyncpg.Connection | asyncpg.Pool,
    client_id: int | None,
    file_id: str,
    *,
    subfolder_value: str | None = None,
) -> int | None:
    if isinstance(conn, asyncpg.Pool):
        async with conn.acquire() as acquired:
            return await _call_register(
                acquired, client_id, file_id, subfolder_value=subfolder_value
            )
    return await _register_polled_document(
        conn,
        client_id=client_id,
        file_id=file_id,
        file_name=f"{file_id}.pdf",
        document_type="visa" if subfolder_value else "passport",
        doc_category="immigration" if subfolder_value else "profile",
        subfolder_value=subfolder_value,
        content_hash=None,
        client_visible=True,
    )


@pytest.mark.asyncio
async def test_pg_poll_waits_for_archive_lock_then_skips_committed_row(pool: asyncpg.Pool) -> None:
    staff_conn = await pool.acquire()
    poll_conn = await pool.acquire()
    try:
        staff_tx = staff_conn.transaction()
        await staff_tx.start()
        finished = False
        try:
            await staff_conn.execute(
                "SELECT pg_advisory_xact_lock(742021, hashtext($1))",
                "7:zz-file-1",
            )
            await staff_conn.execute(
                "INSERT INTO documents (client_id, file_id, status) VALUES (7, 'zz-file-1', 'active')"
            )
            task = asyncio.create_task(_call_register(poll_conn, 7, "zz-file-1"))
            await asyncio.sleep(0.3)
            assert not task.done(), "poll must wait on the archive route's advisory lock"

            await staff_tx.commit()
            finished = True
            assert await asyncio.wait_for(task, timeout=2.0) is None
        finally:
            if not finished:
                await staff_tx.rollback()

        count = await pool.fetchval("SELECT count(*) FROM documents WHERE file_id = 'zz-file-1'")
        assert count == 1
    finally:
        await pool.release(staff_conn)
        await pool.release(poll_conn)


@pytest.mark.asyncio
async def test_pg_register_without_contention_inserts_pending_google_drive_row(
    pool: asyncpg.Pool,
) -> None:
    doc_id = await _call_register(pool, 7, "zz-file-solo")
    assert isinstance(doc_id, int)
    row = await pool.fetchrow("SELECT * FROM documents WHERE id = $1", doc_id)
    assert row is not None
    assert row["client_id"] == 7
    assert row["file_id"] == "zz-file-solo"
    assert row["status"] == "active"
    assert row["storage_type"] == "google_drive"
    assert row["ocr_status"] == "pending"


@pytest.mark.asyncio
async def test_pg_other_file_or_other_client_is_not_blocked_by_archive_lock(
    pool: asyncpg.Pool,
) -> None:
    staff_conn = await pool.acquire()
    try:
        staff_tx = staff_conn.transaction()
        await staff_tx.start()
        finished = False
        try:
            await staff_conn.execute(
                "SELECT pg_advisory_xact_lock(742021, hashtext($1))",
                "7:zz-file-1",
            )
            other_file_id = await asyncio.wait_for(
                _call_register(pool, 7, "zz-file-2"),
                timeout=1.0,
            )
            other_client_id = await asyncio.wait_for(
                _call_register(pool, 8, "zz-file-1"),
                timeout=1.0,
            )
            assert isinstance(other_file_id, int)
            assert isinstance(other_client_id, int)
        finally:
            if not finished:
                await staff_tx.rollback()
    finally:
        await pool.release(staff_conn)


@pytest.mark.asyncio
async def test_pg_actual_visa_rotation_and_insert_are_one_transaction(pool: asyncpg.Pool) -> None:
    old_id = await pool.fetchval(
        """INSERT INTO documents (client_id, file_id, subfolder, is_archived, created_at)
           VALUES (7, 'zz-old-visa', 'Actual Visa', false, NOW() - INTERVAL '1 day')
           RETURNING id"""
    )
    new_id = await _call_register(pool, 7, "zz-new-visa", subfolder_value="Actual Visa")
    assert isinstance(new_id, int)
    assert await pool.fetchval("SELECT subfolder FROM documents WHERE id = $1", old_id) == (
        "Previous Visa"
    )
    assert await pool.fetchval("SELECT subfolder FROM documents WHERE id = $1", new_id) == (
        "Actual Visa"
    )

    with pytest.raises(asyncpg.NotNullViolationError):
        await _call_register(pool, None, "zz-null-client-visa", subfolder_value="Actual Visa")
    assert await pool.fetchval("SELECT subfolder FROM documents WHERE id = $1", new_id) == (
        "Actual Visa"
    )

    await pool.execute(
        "ALTER TABLE documents ADD CONSTRAINT chk_zz_reject_visa CHECK (file_id <> 'zz-rejected-visa')"
    )
    with pytest.raises(asyncpg.CheckViolationError):
        await _call_register(pool, 7, "zz-rejected-visa", subfolder_value="Actual Visa")
    assert await pool.fetchval("SELECT subfolder FROM documents WHERE id = $1", new_id) == (
        "Actual Visa"
    )
    assert (
        await pool.fetchval("SELECT count(*) FROM documents WHERE file_id = 'zz-rejected-visa'")
        == 0
    )


@pytest.mark.asyncio
async def test_pg_a_failed_list_cleanup_leaves_no_registered_document(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file leaves the refused list in the transaction that registers it."""

    async def boom(_conn: object, *, file_id: str) -> None:
        raise asyncpg.PostgresConnectionError(f"synthetic, {file_id}")

    # the globals of the function under test: other tests replace the module in sys.modules
    monkeypatch.setitem(_register_polled_document.__globals__, "forget_forbidden_file", boom)
    with pytest.raises(asyncpg.PostgresConnectionError):
        await _call_register(pool, 7, "zz-file-cleanup")
    assert await pool.fetchval("SELECT COUNT(*) FROM documents") == 0
