"""Payer evidence derived from the current reconciliation state."""

import asyncio
from collections.abc import Iterable

import asyncpg

from backend.services.accounting.matcher import payer_memory_key
from backend.services.accounting.reconcile_service import STANDING_CONFIRMATION_SQL


def build_payer_memory(rows: Iterable[tuple[int, str, int]]) -> dict[str, int]:
    """Remember only payers with multiple distinct transfers, all to the same client."""
    clients: dict[str, set[int]] = {}
    transfers: dict[str, set[int]] = {}
    for bank_txn_id, description, client_id in rows:
        key = payer_memory_key(description)
        if key:
            clients.setdefault(key, set()).add(client_id)
            transfers.setdefault(key, set()).add(bank_txn_id)
    return {
        key: next(iter(ids))
        for key, ids in clients.items()
        if len(ids) == 1 and len(transfers[key]) >= 2
    }


async def load_payer_memory(conn: asyncpg.Connection) -> dict[str, int]:
    # A client archived after payment still counts as a second client for this payer.
    # Keeping that ambiguity can only switch memory off.
    rows = await conn.fetch(
        f"""
        SELECT bt.id AS bank_txn_id, bt.description, p.client_id
        FROM bank_transactions bt
        JOIN practices p ON p.id = bt.matched_practice_id
        WHERE bt.direction = 'credit' AND bt.reconciled_status IN ('matched', 'manual')
          AND p.client_id IS NOT NULL
        UNION
        SELECT bt.id AS bank_txn_id, bt.description, p.client_id
        FROM bank_transactions bt
        JOIN reconciliation_log r ON r.bank_txn_id = bt.id
        JOIN practices p ON p.id = r.practice_id
        WHERE bt.direction = 'credit' AND bt.reconciled_status = 'matched'
          AND {STANDING_CONFIRMATION_SQL}
          AND p.client_id IS NOT NULL
        """
    )
    return await asyncio.to_thread(
        build_payer_memory,
        ((row["bank_txn_id"], row["description"] or "", row["client_id"]) for row in rows),
    )
