"""Real-PostgreSQL tests of paging the bank transactions and the cash book by `offset`.

Pages of one filter are disjoint and contiguous while the rows do not change, and the count
routes' services agree with the filtered total. A write between pages is not covered: offset
paging can skip a row then. All amounts and names are invented.
"""

from __future__ import annotations

from datetime import date

from backend.services.accounting.cashout_service import (
    count_bank_transactions,
    count_cashout,
    list_bank_transactions,
    list_cashout,
)
from backend.tests.services.test_accounting_lights_actions_integration import (
    _bank,
    db,  # noqa: F401  (pytest fixture)
)

DAYS = [
    date(2026, 11, 3),
    date(2026, 11, 3),
    date(2026, 11, 3),
    date(2026, 12, 1),
    date(2026, 10, 30),
]


async def _six_transfers(conn) -> None:
    for i, day in enumerate(DAYS + [date(2026, 12, 1)]):
        txid = await _bank(conn, status="ignored" if i % 2 else "unmatched")
        await conn.execute("UPDATE bank_transactions SET txn_date = $2 WHERE id = $1", txid, day)


async def _pages(fetch, size: int) -> list[list[int]]:
    pages, offset = [], 0
    while True:
        rows = await fetch(size, offset)
        if not rows:
            return pages
        pages.append([r["id"] for r in rows])
        assert len(pages) < 20, "a page repeats forever: the offset is not applied"
        offset += size


async def test_bank_pages_are_disjoint_and_contiguous_in_the_total_order(db) -> None:
    conn, _ = db
    await _six_transfers(conn)
    whole = [r["id"] for r in await list_bank_transactions(conn, limit=100)]
    pages = await _pages(lambda n, o: list_bank_transactions(conn, limit=n, offset=o), 4)
    assert [len(p) for p in pages] == [4, 2]
    assert [i for p in pages for i in p] == whole
    assert len(set(whole)) == 6


async def test_bank_pages_keep_the_status_and_the_period(db) -> None:
    conn, _ = db
    await _six_transfers(conn)
    kw = {"reconciled_status": "ignored", "since": date(2026, 11, 1)}
    whole = [r["id"] for r in await list_bank_transactions(conn, limit=100, **kw)]
    pages = await _pages(lambda n, o: list_bank_transactions(conn, limit=n, offset=o, **kw), 1)
    assert [i for p in pages for i in p] == whole and len(whole) == 3
    assert await count_bank_transactions(conn, **kw) == 3
    assert await count_bank_transactions(conn, month=date(2026, 11, 1)) == 3
    assert await count_bank_transactions(conn) == 6
    assert await count_bank_transactions(conn, reconciled_status="set_aside") == 0


async def test_cashout_pages_and_count_skip_reversed_rows_and_follow_the_filters(db) -> None:
    conn, _ = db
    ids = []
    for i in range(5):
        ids.append(
            await conn.fetchval(
                "INSERT INTO weekly_cashout (movement_date, direction, type, amount_idr, week_label)"
                " VALUES ($1, 'in', $2, 1000, $3) RETURNING id",
                date(2026, 11, 3) if i < 3 else date(2026, 12, 2),
                "invoice_payment" if i != 1 else "expense",
                "W1" if i < 4 else "W2",
            )
        )
    await conn.execute(
        "UPDATE weekly_cashout SET reversed_by_id = $1 WHERE id = $2", ids[0], ids[3]
    )
    whole = [r["id"] for r in await list_cashout(conn, limit=100)]
    assert len(whole) == 4 and ids[3] not in whole
    pages = await _pages(lambda n, o: list_cashout(conn, limit=n, offset=o), 3)
    assert [i for p in pages for i in p] == whole
    assert await count_cashout(conn) == 4
    assert await count_cashout(conn, type_filter="expense") == 1
    assert await count_cashout(conn, week_label="W1") == 3
    assert await count_cashout(conn, since=date(2026, 12, 1)) == 1
    assert await count_cashout(conn, month=date(2026, 11, 1)) == 3
