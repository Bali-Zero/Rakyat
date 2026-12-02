"""Payer evidence derived from the current reconciliation state."""

from collections.abc import Iterable

import asyncpg

from backend.services.accounting.matcher import extract_payer_name


def build_payer_memory(rows: Iterable[tuple[str, int]]) -> dict[str, frozenset[int]]:
    """Group distinct client IDs per payer. The bank extractor already collapses whitespace."""
    clients: dict[str, set[int]] = {}
    for description, client_id in rows:
        key = extract_payer_name(description).casefold()
        if key:
            clients.setdefault(key, set()).add(client_id)
    return {key: frozenset(ids) for key, ids in clients.items()}


async def load_payer_memory(conn: asyncpg.Connection) -> dict[str, frozenset[int]]:
    rows = await conn.fetch(
        """
        SELECT bt.description, p.client_id
        FROM bank_transactions bt
        JOIN practices p ON p.id = bt.matched_practice_id
        WHERE bt.direction = 'credit' AND bt.reconciled_status IN ('matched', 'manual')
          AND p.client_id IS NOT NULL
        """
    )
    return build_payer_memory((row["description"] or "", row["client_id"]) for row in rows)
