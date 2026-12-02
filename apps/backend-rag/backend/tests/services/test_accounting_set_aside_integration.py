"""Real-PostgreSQL tests of the set-aside status: the writer, reopen, the list and Done today.

Fixtures and helpers are those of test_accounting_lights_actions_integration. All names and
amounts are invented.
"""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from backend.services.accounting.cashout_service import list_bank_transactions
from backend.services.accounting.done_today_service import load_done_today
from backend.services.accounting.reconcile_service import (
    REASON_REFUSAL,
    REOPEN_NOTE,
    ReconcileError,
    confirm_payment,
    ignore_transaction,
    reopen_transaction,
    set_aside_transaction,
)
from backend.tests.services.test_accounting_lights_actions_integration import (
    _bank,
    _forbid_money_writes,
    _full,
    _practice,
    db,  # noqa: F401  (pytest fixture)
)

WHO = "accountant@example.test"
REASON = "transfer of a client of the agent"


def _aside(conn, tx, reason=REASON):
    return set_aside_transaction(conn, bank_txn_id=tx, reason=reason, set_by=WHO)


async def _status(conn, tx) -> str:
    return await conn.fetchval("SELECT reconciled_status FROM bank_transactions WHERE id = $1", tx)


async def test_an_unmatched_credit_is_set_aside_with_one_log_row_and_no_money_written(db) -> None:
    conn, _ = db
    await _practice(conn, "paid")
    txid = await _bank(conn)
    await _forbid_money_writes(conn)
    before = await _full(conn)

    res = await _aside(conn, txid, "  transfer   of a client of the agent ")

    after = await _full(conn)
    for t in ("practices", "invoices", "weekly_cashout", "clients", "bank_statements"):
        assert after[t] == before[t], t
    expected = dict(before["bank_transactions"][0])
    expected.update(
        reconciled_status="set_aside", matched_practice_id=None, matched_invoice_id=None
    )
    assert after["bank_transactions"] == [expected]
    assert len(after["reconciliation_log"]) == 1
    log = after["reconciliation_log"][0]
    assert res.reconciled_status == "set_aside" and res.reconciliation_log_id == log["id"]
    assert {k: v for k, v in log.items() if k not in ("id", "confirmed_at")} == {
        "bank_txn_id": txid,
        "invoice_ids": None,
        "practice_id": None,
        "cashout_id": None,
        "confirmed_by": WHO,
        "status_before": "unmatched",
        "status_after": "set_aside",
        "amount_applied_idr": 0,
        "pph_delta_idr": 0,
        "bank_fee_delta_idr": 0,
        "reversal_of_id": None,
        "note": REASON,
        "before_state": None,
    }


async def test_an_ignored_credit_moves_to_set_aside_in_one_step(db) -> None:
    conn, _ = db
    txid = await _bank(conn)
    await ignore_transaction(conn, bank_txn_id=txid, reason="parked by hand", ignored_by=WHO)

    res = await _aside(conn, txid)

    assert res.reconciled_status == "set_aside" and await _status(conn, txid) == "set_aside"
    log = await conn.fetchrow(
        "SELECT * FROM reconciliation_log WHERE id = $1", res.reconciliation_log_id
    )
    assert (log["status_before"], log["status_after"], log["note"]) == (
        "ignored",
        "set_aside",
        REASON,
    )


async def test_every_refusal_changes_nothing(db) -> None:
    conn, _ = db
    pid, iid = await _practice(conn, "paid")
    matched = await _bank(conn, status="matched", practice=pid, invoice=iid)
    manual = await _bank(conn, status="manual", practice=pid, invoice=iid)
    aside = await _bank(conn, status="set_aside")
    debit = await _bank(conn, direction="debit")
    ok = await _bank(conn)
    before = await _full(conn)

    for tx in (matched, manual, aside, debit):
        with pytest.raises(ReconcileError) as exc:
            await _aside(conn, tx)
        assert exc.value.code == "not_set_asideable"
    with pytest.raises(ReconcileError) as exc:
        await _aside(conn, 999_001)
    assert exc.value.code == "not_found"
    for bad in ("ab", "x" * 201, "bad\x00text"):
        with pytest.raises(ReconcileError, match=REASON_REFUSAL):
            await _aside(conn, ok, bad)

    assert await _full(conn) == before
    await _aside(conn, ok, "abc")
    other = await _bank(conn)
    await _aside(conn, other, "x" * 200)


async def test_a_credit_with_money_applied_is_refused(db) -> None:
    conn, _ = db
    pid, iid = await _practice(conn, "unpaid")
    txid = await _bank(conn)
    await confirm_payment(
        conn,
        bank_txn_id=txid,
        practice_id=pid,
        invoice_id=iid,
        amount_applied_idr=1_000_000,
        new_status="partial",
        confirmed_by=WHO,
    )
    assert await _status(conn, txid) == "unmatched"  # partly applied
    before = await _full(conn)

    with pytest.raises(ReconcileError):
        await _aside(conn, txid)

    assert await _full(conn) == before


async def test_reopen_brings_a_set_aside_credit_back_without_touching_money(db) -> None:
    conn, _ = db
    txid = await _bank(conn)
    await _aside(conn, txid)
    await _forbid_money_writes(conn)

    res = await reopen_transaction(conn, bank_txn_id=txid, reopened_by=WHO)

    assert res.reconciled_status == "unmatched" and await _status(conn, txid) == "unmatched"
    log = await conn.fetchrow(
        "SELECT * FROM reconciliation_log WHERE id = $1", res.reconciliation_log_id
    )
    assert log["note"] == REOPEN_NOTE and log["cashout_id"] is None


async def test_the_list_filter_returns_set_aside_rows_with_the_reason_in_ignore_note(db) -> None:
    conn, _ = db
    aside = await _bank(conn)
    ignored = await _bank(conn)
    unmatched = await _bank(conn)
    await _aside(conn, aside, "reason of the set aside")
    await ignore_transaction(
        conn, bank_txn_id=ignored, reason="reason of the ignore", ignored_by=WHO
    )

    rows = await list_bank_transactions(conn, reconciled_status="set_aside")
    assert [(r["id"], r["ignore_note"]) for r in rows] == [(aside, "reason of the set aside")]

    everything = {r["id"]: r for r in await list_bank_transactions(conn)}
    assert everything[ignored]["ignore_note"] == "reason of the ignore"
    assert everything[unmatched]["ignore_note"] is None

    await reopen_transaction(conn, bank_txn_id=aside, reopened_by=WHO)
    again = {r["id"]: r for r in await list_bank_transactions(conn)}
    assert again[aside]["ignore_note"] is None  # the newest note is the reopen's constant


async def test_the_unmatched_inbox_queries_do_not_show_a_set_aside_row(db) -> None:
    conn, _ = db
    kept = await _bank(conn)
    gone = await _bank(conn)
    await _aside(conn, gone)

    rows = await list_bank_transactions(conn, reconciled_status="unmatched")

    assert [r["id"] for r in rows] == [kept]
    assert (
        await conn.fetchval(
            "SELECT count(*) FROM bank_transactions WHERE reconciled_status = 'unmatched'"
        )
        == 1
    )


NOW = datetime(2026, 11, 18, 12, 0, tzinfo=ZoneInfo("Asia/Makassar"))
IN_WINDOW = datetime(2026, 11, 18, 3, tzinfo=timezone.utc)


async def test_done_today_lists_the_action_not_handled_and_counts_it(db) -> None:
    conn, _ = db
    txid = await _bank(conn)
    res = await _aside(conn, txid)
    await conn.execute(
        "UPDATE reconciliation_log SET confirmed_at = $1 WHERE id = $2",
        IN_WINDOW,
        res.reconciliation_log_id,
    )

    body = await load_done_today(conn, NOW)

    assert body["counts"] == {"confirmed": 0, "linked": 0, "ignored": 0, "set_aside": 1, "total": 1}
    [item] = body["items"]
    assert item["action"] == "set_aside" and item["txn_id"] == txid
    assert item["invoice_number"] is None and item["client_name"] is None
