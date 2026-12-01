"""Real-PostgreSQL tests of migration 440: bank_transactions.reconciled_status gets 'set_aside'.

Forward admits the fifth value and still rejects an unknown one; applying it twice is safe;
rollback turns set-aside rows back into ignored (their log row keeps the reason) and restores
the four-value check. Built on the fixtures of test_accounting_lights_actions_integration.
"""

from __future__ import annotations

from pathlib import Path

import asyncpg
import pytest

from backend.db.migration_base import split_migration_sql
from backend.tests.services.test_accounting_lights_actions_integration import (
    _bank,
    db,  # noqa: F401  (pytest fixture)
)

BACKEND = Path(__file__).resolve().parents[2]
MIGRATION = BACKEND / "db" / "migrations_v2" / "440_bank_txn_set_aside.sql"


def _sql() -> tuple[str, str]:
    forward, rollback = split_migration_sql(MIGRATION.read_text())
    assert rollback
    return forward, rollback


async def _set_status(conn, txid: int, status: str) -> None:
    await conn.execute(
        "UPDATE bank_transactions SET reconciled_status = $1 WHERE id = $2", status, txid
    )


async def _constraint(conn) -> str:
    return await conn.fetchval(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
        " WHERE conname = 'ck_bank_txn_reconciled_status'"
    )


async def _forward(conn) -> None:
    async with conn.transaction():
        await conn.execute(_sql()[0])


async def _rollback(conn) -> None:
    async with conn.transaction():
        await conn.execute(_sql()[1])


async def test_forward_accepts_set_aside_and_still_rejects_an_unknown_value(db) -> None:
    conn, _ = db
    txid = await _bank(conn)
    await _set_status(conn, txid, "set_aside")
    assert (
        await conn.fetchval("SELECT reconciled_status FROM bank_transactions WHERE id = $1", txid)
        == "set_aside"
    )
    for status in ("unmatched", "matched", "manual", "ignored"):
        await _set_status(conn, txid, status)
    with pytest.raises(asyncpg.CheckViolationError):
        await _set_status(conn, txid, "set-aside")
    with pytest.raises(asyncpg.CheckViolationError):
        await _set_status(conn, txid, "placeholder_status")


async def test_applying_the_forward_twice_is_safe(db) -> None:
    conn, _ = db
    txid = await _bank(conn)
    await _set_status(conn, txid, "set_aside")
    await _forward(conn)
    await _forward(conn)
    assert "set_aside" in await _constraint(conn)
    assert (
        await conn.fetchval("SELECT reconciled_status FROM bank_transactions WHERE id = $1", txid)
        == "set_aside"
    )


async def test_rollback_turns_set_aside_into_ignored_keeps_the_log_and_restores_the_check(
    db,
) -> None:
    conn, _ = db
    aside = await _bank(conn, status="set_aside")
    other = await _bank(conn, status="unmatched")
    await conn.execute(
        "INSERT INTO reconciliation_log (bank_txn_id, confirmed_by, amount_applied_idr, note)"
        " VALUES ($1, 'accountant@example.test', 0, 'transfer of a placeholder client')",
        aside,
    )

    await _rollback(conn)

    rows = {
        r["id"]: r["reconciled_status"]
        for r in await conn.fetch("SELECT id, reconciled_status FROM bank_transactions")
    }
    assert rows == {aside: "ignored", other: "unmatched"}
    assert (
        await conn.fetchval("SELECT note FROM reconciliation_log WHERE bank_txn_id = $1", aside)
        == "transfer of a placeholder client"
    )
    assert "set_aside" not in await _constraint(conn)
    with pytest.raises(asyncpg.CheckViolationError):
        await _set_status(conn, other, "set_aside")


async def test_forward_after_rollback_restores_the_fifth_value(db) -> None:
    conn, _ = db
    await _rollback(conn)
    await _forward(conn)
    txid = await _bank(conn)
    await _set_status(conn, txid, "set_aside")
