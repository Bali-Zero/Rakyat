"""Real-PostgreSQL tests of migration 484: the lookup indexes of the accounting page.

The queries planned here are the ones the service runs. Sequential scans are switched off for
the plan, so a table of a few rows still shows whether an index CAN answer the lookup.
"""

from __future__ import annotations

from pathlib import Path

from backend.db.migration_base import split_migration_sql
from backend.services.accounting.reconcile_service import TRANSFER_APPLIED_SQL
from backend.tests.services.test_accounting_lights_actions_integration import (
    db,  # noqa: F401  (pytest fixture)
)

BACKEND = Path(__file__).resolve().parents[2]
MIGRATION = BACKEND / "db" / "migrations_v2" / "484_reconciliation_lookup_indexes.sql"
INDEXES = {
    "idx_recon_log_bank_txn",
    "idx_recon_log_reversal_of",
    "idx_cashout_bank_txn",
    "idx_cashout_invoice",
}


async def _run(conn, *, rollback: bool = False) -> None:
    forward, back = split_migration_sql(MIGRATION.read_text())
    assert back
    async with conn.transaction():
        await conn.execute(back if rollback else forward)


async def _present(conn) -> set[str]:
    rows = await conn.fetch(
        "SELECT c.relname FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid"
        " WHERE i.indrelid IN ('reconciliation_log'::regclass, 'weekly_cashout'::regclass)"
    )
    return {r["relname"] for r in rows} & INDEXES


async def _plan(conn, query: str) -> str:
    async with conn.transaction():
        await conn.execute("SET LOCAL enable_seqscan = off")
        return "\n".join(r[0] for r in await conn.fetch(f"EXPLAIN {query}"))


async def test_forward_creates_the_indexes_twice_is_safe_and_rollback_drops_them(db) -> None:
    conn, _ = db
    await _run(conn, rollback=True)
    assert await _present(conn) == set()
    await _run(conn)
    await _run(conn)
    assert await _present(conn) == INDEXES
    await _run(conn, rollback=True)
    assert await _present(conn) == set()


async def test_the_inbox_lookup_of_a_transfer_is_answered_by_the_indexes(db) -> None:
    conn, _ = db
    query = f"SELECT bt.id, {TRANSFER_APPLIED_SQL} FROM bank_transactions bt"
    await _run(conn, rollback=True)
    before = await _plan(conn, query)
    assert "idx_recon_log_bank_txn" not in before
    await _run(conn)
    plan = await _plan(conn, query)
    assert "idx_recon_log_bank_txn" in plan
    assert "idx_recon_log_reversal_of" in plan


async def test_the_linked_cash_out_lookups_are_answered_by_the_indexes(db) -> None:
    conn, _ = db
    await _run(conn)
    by_transfer = (
        "SELECT id FROM weekly_cashout"
        " WHERE linked_bank_txn_id = 1 AND type = 'invoice_payment' AND reversed_by_id IS NULL"
    )
    by_invoice = (
        "SELECT id FROM weekly_cashout WHERE linked_invoice_id = 1 AND type = 'invoice_payment'"
    )
    assert "idx_cashout_bank_txn" in await _plan(conn, by_transfer)
    assert "idx_cashout_invoice" in await _plan(conn, by_invoice)
