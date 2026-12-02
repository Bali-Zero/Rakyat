"""Real-PostgreSQL tests of the open period `since` on the accounting reads.

`since` keeps movements dated on or after that day with no upper bound: December and November
rows are in, an October row is out, and `month` alone keeps its one-calendar-month meaning.
All amounts and names are invented.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from backend.services.accounting.agent_channel_service import load_agent_channel
from backend.services.accounting.cashout_service import list_bank_transactions, list_cashout
from backend.services.accounting.companies import load_companies
from backend.services.accounting.done_today_service import load_done_today
from backend.tests.services.test_accounting_agent_channel_integration import (
    _client,
    _invoice,
    _prepare,
)
from backend.tests.services.test_accounting_lights_actions_integration import (
    _bank,
    db,  # noqa: F401  (pytest fixture)
)

SINCE = date(2026, 11, 1)
OCT, NOV, DEC = date(2026, 10, 31), date(2026, 11, 1), date(2026, 12, 1)
TEAM = frozenset({"team-a@example.test"})


async def _dated(conn, when: date, **kw) -> int:
    txid = await _bank(conn, **kw)
    await conn.execute("UPDATE bank_transactions SET txn_date = $2 WHERE id = $1", txid, when)
    return txid


async def test_bank_transactions_since_includes_dec_and_nov_and_excludes_oct(db) -> None:
    conn, _ = db
    ids = {d: await _dated(conn, d) for d in (OCT, NOV, DEC)}
    rows = await list_bank_transactions(conn, since=SINCE)
    assert {r["id"] for r in rows} == {ids[NOV], ids[DEC]}
    month = await list_bank_transactions(conn, month=date(2026, 11, 1))
    assert {r["id"] for r in month} == {ids[NOV]}
    assert len(await list_bank_transactions(conn)) == 3


async def test_cashout_since_includes_dec_and_nov_and_excludes_oct(db) -> None:
    conn, _ = db
    for when in (OCT, NOV, DEC):
        await conn.execute(
            "INSERT INTO weekly_cashout (movement_date, direction, type, amount_idr)"
            " VALUES ($1, 'in', 'invoice_payment', 1000)",
            when,
        )
    rows = await list_cashout(conn, since=SINCE)
    assert {r["movement_date"] for r in rows} == {NOV, DEC}
    assert {r["movement_date"] for r in await list_cashout(conn, month=DEC)} == {DEC}
    assert len(await list_cashout(conn)) == 3


async def test_companies_since_counts_waiting_transfers_and_statements(db) -> None:
    conn, _ = db
    for when in (OCT, NOV, DEC):
        await _dated(conn, when)
    await conn.execute("UPDATE bank_statements SET period_end = '2026-10-31'")
    waiting = lambda rows: sum(r["to_reconcile"] for r in rows)  # noqa: E731
    assert waiting(await load_companies(conn, since=SINCE)) == 2
    assert waiting(await load_companies(conn, month=NOV)) == 1
    assert waiting(await load_companies(conn)) == 3
    # a statement that ended in October does not reach into the open period
    assert sum(r["statements"] for r in await load_companies(conn, since=SINCE)) == 0
    await conn.execute("UPDATE bank_statements SET period_end = '2026-12-01'")
    assert sum(r["statements"] for r in await load_companies(conn, since=SINCE)) == 1


async def test_done_today_since_keeps_nov_and_dec_rows_only(db) -> None:
    conn, _ = db
    now = datetime(2026, 12, 2, 12, 0, tzinfo=ZoneInfo("Asia/Makassar"))
    confirmed = datetime(2026, 12, 2, 3, 0, tzinfo=UTC)
    ids = {}
    for when in (OCT, NOV, DEC):
        ids[when] = await _dated(conn, when, status="ignored")
        await conn.execute(
            "INSERT INTO reconciliation_log (bank_txn_id, confirmed_at, status_after)"
            " VALUES ($1, $2, 'ignored')",
            ids[when],
            confirmed,
        )
    res = await load_done_today(conn, now, since=SINCE)
    assert res["counts"]["total"] == 2
    assert {i["txn_id"] for i in res["items"]} == {ids[NOV], ids[DEC]}
    assert (await load_done_today(conn, now, month=NOV))["counts"]["total"] == 1
    assert (await load_done_today(conn, now))["counts"]["total"] == 3


async def test_agent_channel_since_covers_invoices_and_set_aside_from_the_day_on(db) -> None:
    conn, _ = db
    await _prepare(conn)
    cid = await _client(conn, "Client Contoh", created_by="team-a@example.test")
    tz = ZoneInfo("Asia/Makassar")
    for number, issued in (("INV-O", datetime(2026, 10, 31, 12, tzinfo=tz)),
                           ("INV-N", datetime(2026, 11, 1, 12, tzinfo=tz)),
                           ("INV-D", datetime(2026, 12, 1, 12, tzinfo=tz))):
        await _invoice(conn, cid, number, 1_000_000, issued=issued)
    for when in (OCT, NOV, DEC):
        await _dated(conn, when, status="set_aside")
    res = await load_agent_channel(conn, team=TEAM, month=None, since=SINCE)
    assert sorted(i["invoice_number"] for i in res["invoices"]) == ["INV-D", "INV-N"]
    assert res["totals"]["set_aside_count"] == 2
    month = await load_agent_channel(conn, team=TEAM, month=NOV)
    assert [i["invoice_number"] for i in month["invoices"]] == ["INV-N"]
    assert month["totals"]["set_aside_count"] == 1
    every = await load_agent_channel(conn, team=TEAM, month=None)
    assert len(every["invoices"]) == 3 and every["totals"]["set_aside_count"] == 3
