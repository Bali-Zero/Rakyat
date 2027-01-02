"""Payer evidence derived from the current reconciliation state."""

import asyncio
from collections.abc import Iterable

import asyncpg

from backend.services.accounting.matcher import payer_memory_key
from backend.services.accounting.reconcile_service import STANDING_CONFIRMATION_SQL

SenderReviews = dict[str, dict[str, str | int]]


def build_payer_memory(
    rows: Iterable[tuple[int, str, int | None]], *, review: SenderReviews | None = None
) -> dict[str, int]:
    """Remember only payers with multiple distinct transfers, all to the same client."""
    clients: dict[str, set[int]] = {}
    transfers: dict[str, set[int]] = {}
    aside: dict[str, set[int]] = {}
    for bank_txn_id, description, client_id in rows:
        key = payer_memory_key(description)
        if not key:
            continue
        if client_id is None:
            aside.setdefault(key, set()).add(bank_txn_id)
        else:
            clients.setdefault(key, set()).add(client_id)
            transfers.setdefault(key, set()).add(bank_txn_id)
    # Same text is not proof of identity. Never train the matcher on a set-aside.
    if review is not None:
        for key in clients.keys() | aside.keys():
            count = len(clients.get(key, ()))
            parked = len(aside.get(key, ()))
            if count > 1 or parked > 1:
                review[key] = {"reason": "sender", "clients": count, "set_aside": parked}
    return {
        key: next(iter(ids))
        for key, ids in clients.items()
        if len(ids) == 1 and len(transfers[key]) >= 2
    }


async def load_payer_memory(
    conn: asyncpg.Connection, *, review: SenderReviews | None = None
) -> dict[str, int]:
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
        UNION ALL
        SELECT bt.id, bt.description, NULL::bigint
        FROM bank_transactions bt
        WHERE $1::boolean AND bt.direction = 'credit' AND bt.reconciled_status = 'set_aside'
        """,
        review is not None,
    )
    return await asyncio.to_thread(
        build_payer_memory,
        ((row["bank_txn_id"], row["description"] or "", row["client_id"]) for row in rows),
        review=review,
    )
