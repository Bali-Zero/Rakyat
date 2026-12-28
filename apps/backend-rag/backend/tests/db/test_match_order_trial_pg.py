"""The one write of the match order trial, on a real Postgres with the production jsonb codec:
one row per transfer, whatever is shown later, holding a JSON object. Invented ids only.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from backend.services.accounting import order_trial
from backend.tests.services.test_accounting_reconcile_integration import (
    _connect,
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


def _first(invoice_id: int) -> list:
    return [SimpleNamespace(invoice_id=invoice_id, reasons=["exact amount match"])]


async def _record(conn, txn_id: int, before: int = 11, by_date: int = 12) -> None:
    await order_trial.record_shown(
        conn,
        txn_id=txn_id,
        order=order_trial.NEAREST_DATE,
        as_before=_first(before),
        nearest_date=_first(by_date),
        paid=[],
    )


@pytest.mark.asyncio
async def test_a_transfer_is_written_once_with_what_it_showed_first(monkeypatch, caplog) -> None:
    monkeypatch.setattr(order_trial, "today", lambda: order_trial.LAST_DAY)
    conn, dbname, user = await _fresh_db()
    try:
        await conn.execute(AUDIT_TABLE)
        for txn_id, before, by_date in [(7, 11, 12), (7, 13, 14), (8, 11, 12)]:
            await _record(conn, txn_id, before, by_date)
        rows = await conn.fetch(
            "SELECT entity_type, entity_id, change_type, user_email, jsonb_typeof(new_state) AS kind,"
            " new_state->>'order' AS shown, (new_state->>'as_before')::int AS before,"
            " (new_state->>'nearest_date')::int AS by_date FROM crm_audit_log ORDER BY id"
        )
    finally:
        await _drop_db(conn, dbname, user)
    assert "not recorded" not in caplog.text
    written = ("bank_transaction", "match_order_shown", "system", "object", "nearest_date", 11, 12)
    assert [tuple(r) for r in rows] == [
        (written[0], 7, *written[1:]),
        (written[0], 8, *written[1:]),
    ]


@pytest.mark.asyncio
async def test_two_requests_at_once_write_one_row(monkeypatch) -> None:
    monkeypatch.setattr(order_trial, "today", lambda: order_trial.LAST_DAY)
    conn, dbname, user = await _fresh_db()
    others = [await _connect(dbname) for _ in range(6)]
    try:
        await conn.execute(AUDIT_TABLE)
        for txn_id in range(1, 21):
            await asyncio.gather(*(_record(c, txn_id) for c in others))
        written = await conn.fetch(
            "SELECT entity_id, count(*) AS n FROM crm_audit_log GROUP BY entity_id ORDER BY 1"
        )
    finally:
        for c in others:
            await c.close()
        await _drop_db(conn, dbname, user)
    assert [tuple(r) for r in written] == [(n, 1) for n in range(1, 21)]


@pytest.mark.asyncio
async def test_a_write_that_must_wait_is_dropped_and_the_connection_still_works(
    monkeypatch, caplog
) -> None:
    monkeypatch.setattr(order_trial, "today", lambda: order_trial.LAST_DAY)
    conn, dbname, user = await _fresh_db()
    blocker = await _connect(dbname)
    try:
        await conn.execute(AUDIT_TABLE)
        async with blocker.transaction():
            await blocker.execute("LOCK TABLE crm_audit_log IN SHARE MODE")
            start = time.monotonic()
            await _record(conn, 7)
            waited = time.monotonic() - start
        rows = await conn.fetchval("SELECT count(*) FROM crm_audit_log")
        timeout = await conn.fetchval("SHOW statement_timeout")
    finally:
        await blocker.close()
        await _drop_db(conn, dbname, user)
    assert waited < 3 and rows == 0 and timeout != order_trial.WRITE_TIMEOUT
    assert "not recorded (QueryCanceledError)" in caplog.text
