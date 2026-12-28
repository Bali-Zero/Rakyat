"""The one write of the match order trial, on a real Postgres with the production jsonb codec:
one row per transfer, whatever is shown later, holding a JSON object. Invented ids only.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import asyncpg
import pytest

from backend.core.pg_json_codec import init_asyncpg_connection
from backend.services.accounting import order_trial
from backend.tests.services.test_accounting_reconcile_integration import (
    _base_dsn,
    _drop_db,
    _fresh_db,
)

# As in production (\\d crm_audit_log, 28 December 2026).
AUDIT_TABLE = """
CREATE TABLE crm_audit_log (
    id SERIAL PRIMARY KEY,
    entity_type VARCHAR(50) NOT NULL,
    entity_id INTEGER NOT NULL,
    change_type VARCHAR(50) NOT NULL,
    user_email VARCHAR(255) NOT NULL,
    old_state JSONB,
    new_state JSONB,
    changes JSONB,
    metadata JSONB,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


@asynccontextmanager
async def _pool(max_size: int = 8):
    """A fresh database with the audit table, and a pool shaped like production's."""
    conn, dbname, user = await _fresh_db()
    await conn.execute(AUDIT_TABLE)
    pool = await asyncpg.create_pool(
        _base_dsn(), database=dbname, min_size=1, max_size=max_size, init=init_asyncpg_connection
    )
    try:
        yield pool, conn
    finally:
        await pool.close()
        await _drop_db(conn, dbname, user)


async def _record(pool, txn_id: int, before: int = 11, by_date: int = 12) -> None:
    await order_trial.record_heads(
        pool,
        txn_id=txn_id,
        order=order_trial.NEAREST_DATE,
        heads={order_trial.AS_BEFORE: before, order_trial.NEAREST_DATE: by_date},
    )


@pytest.mark.asyncio
async def test_a_transfer_is_written_once_with_the_two_heads(caplog) -> None:
    async with _pool() as (pool, conn):
        for txn_id, before, by_date in [(7, 11, 12), (7, 13, 14), (8, 11, 12)]:
            await _record(pool, txn_id, before, by_date)
        rows = await conn.fetch(
            "SELECT entity_type, entity_id, change_type, user_email, jsonb_typeof(new_state) AS kind,"
            " new_state->>'order' AS shown, (new_state->>'as_before')::int AS before,"
            " (new_state->>'nearest_date')::int AS by_date FROM crm_audit_log ORDER BY id"
        )
    assert "not recorded" not in caplog.text
    written = ("bank_transaction", "match_order_shown", "system", "object", "nearest_date", 11, 12)
    assert [tuple(r) for r in rows] == [
        (written[0], 7, *written[1:]),
        (written[0], 8, *written[1:]),
    ]


@pytest.mark.asyncio
async def test_two_requests_at_once_write_one_row() -> None:
    async with _pool() as (pool, conn):
        for txn_id in range(1, 21):
            await asyncio.gather(*(_record(pool, txn_id) for _ in range(6)))
        written = await conn.fetch(
            "SELECT entity_id, count(*) AS n FROM crm_audit_log GROUP BY entity_id ORDER BY 1"
        )
    assert [tuple(r) for r in written] == [(n, 1) for n in range(1, 21)]


@pytest.mark.asyncio
async def test_a_write_that_waits_too_long_is_dropped_and_gives_its_connection_back(
    monkeypatch, caplog
) -> None:
    monkeypatch.setattr(order_trial, "WRITE_SECONDS", 0.5)
    async with _pool(max_size=1) as (pool, conn):
        async with conn.transaction():
            await conn.execute("LOCK TABLE crm_audit_log IN SHARE MODE")
            await asyncio.wait_for(_record(pool, 7), 5)
        assert "not recorded (TimeoutError)" in caplog.text
        assert await pool.fetchval("SELECT count(*) FROM crm_audit_log") == 0
        await _record(pool, 7)
        assert await pool.fetchval("SELECT count(*) FROM crm_audit_log") == 1
