"""The read side of `ops_alarm`: two bounded, read-only SELECTs.

Reads nothing but ids, states and timestamps (no applicant column is touched).
Mutates nothing and must stay that way. No migration.

1. `max(occurred_at)` of `payment.paid` order events in `garuda_order_journal`.
   Index: `idx_garuda_order_journal_aggregate (aggregate_type, aggregate_id,
   occurred_at)` serves the `aggregate_type = 'order'` prefix only; there is no
   index on `event_name`, so the aggregate scans the order rows of the journal.
   That is a handful of rows per order (not per request), the result is ONE row,
   and the per-call timeout below bounds it.
2. Practices in a non-terminal state, `ORDER BY updated_at LIMIT n`, with
   `updated_at` as the time the practice entered its state (migration 287's
   trigger bumps it only on a state change). There is no index on `state` or
   `updated_at`; the table has one row per PAID order, and the LIMIT and the
   timeout bound the read.

`PRACTICE_READ_LIMIT` rows is a ceiling on one read, not a claim that more do
not exist: if it is reached the oldest are read first, which are exactly the
ones that matter.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import asyncpg

from backend.services.garuda_ops.ops_alarm import OpsSnapshot
from backend.services.garuda_ops.ports import PracticeSnapshot

#: Ceiling on practices read in one pass.
PRACTICE_READ_LIMIT = 200

#: Per-statement bound, passed to asyncpg's `timeout=`: a slow query is cancelled
#: client-side and raises, instead of holding the tick (and the drain behind it).
READ_TIMEOUT_SECONDS = 5.0

#: Practices younger than this cannot be OVERDUE in any monitored state (the
#: shortest limit is `Received`, 4h), so the reader does not fetch them.
_MIN_OVERDUE_AGE = timedelta(hours=4)

#: States with no work-item SLA; never read.
_TERMINAL_STATES = ("Approved", "Rejected", "Delivered")


async def read_ops_snapshot(
    conn: asyncpg.Connection,
    *,
    now: datetime,
    limit: int = PRACTICE_READ_LIMIT,
    timeout: float = READ_TIMEOUT_SECONDS,
) -> OpsSnapshot:
    """Read-only. Raises on a database error: the caller logs it and pages nothing."""
    if limit < 1:
        raise ValueError("limit must be >= 1")
    last_paid_at = await conn.fetchval(
        """
        SELECT max(occurred_at)
          FROM garuda_order_journal
         WHERE aggregate_type = 'order'
           AND event_name = 'payment.paid'
        """,
        timeout=timeout,
    )
    rows = await conn.fetch(
        """
        SELECT practice_id, state, updated_at
          FROM garuda_practices
         WHERE state <> ALL($1::text[])
           AND updated_at <= $2
         ORDER BY updated_at
         LIMIT $3
        """,
        list(_TERMINAL_STATES),
        now - _MIN_OVERDUE_AGE,
        limit,
        timeout=timeout,
    )
    practices = tuple(
        PracticeSnapshot(
            practice_aggregate_id=r["practice_id"],
            state=r["state"],
            state_entered_at=r["updated_at"],
            filing_deadline=None,
        )
        for r in rows
    )
    return OpsSnapshot(last_paid_at=last_paid_at, practices=practices)


__all__ = ["PRACTICE_READ_LIMIT", "READ_TIMEOUT_SECONDS", "read_ops_snapshot"]
