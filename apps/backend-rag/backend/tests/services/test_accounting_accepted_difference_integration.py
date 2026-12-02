"""Real-PostgreSQL proof that the service already does what the accountant's choice asks (owner
decision 2026-12-02): when a transfer and its invoice differ past the automatic tolerance the
dialog sends one of four requests, and each is recorded as asked and taken back by undo.

short accepted: the transfer, new_status "paid" (the invoice closes on less than it asked);
extra kept: the whole transfer on the invoice, nothing of it left to apply;
extra left: only the invoice's balance, the rest stays unmatched in the inbox (today's request).
All names and amounts are invented.
"""

from __future__ import annotations

from backend.services.accounting.reconcile_service import undo_confirmation
from backend.tests.services.test_accounting_partial_transfer_integration import (
    WHO,
    _apply,
    _bank,
    _state,
    _world,
    db,  # noqa: F401  (the fixture, used by name)
)

INVOICE = 1_470_000


async def _case_waiting_for_payment(conn, pid) -> None:
    await conn.execute("UPDATE practices SET status = 'sending_invoice' WHERE id = $1", pid)


async def _one_application(conn, transfer: int, amount: int, status: str):
    """One invoice of INVOICE, a transfer of `transfer`, a case waiting for payment, one confirm."""
    (pid,), (iid,), txid = await _world(conn, invoices=(INVOICE,), transfer=transfer)
    await _case_waiting_for_payment(conn, pid)
    before = await _state(conn)
    result = await _apply(conn, txid, pid, iid, amount, status=status)
    return pid, iid, txid, before, result


async def _records(conn, pid, iid, txid, amount: int) -> None:
    """The confirmation left exactly one cash-out row and one audit row, both of `amount`."""
    co = await conn.fetch("SELECT amount_idr, direction, linked_practice_id FROM weekly_cashout")
    assert [(int(r["amount_idr"]), r["direction"], r["linked_practice_id"]) for r in co] == [
        (amount, "in", pid)
    ]
    rl = await conn.fetch(
        "SELECT amount_applied_idr, status_after, invoice_ids FROM reconciliation_log"
    )
    assert [(int(r["amount_applied_idr"]), r["status_after"], r["invoice_ids"]) for r in rl] == [
        (amount, "paid", [iid])
    ]


async def test_a_short_transfer_accepted_as_paid_closes_the_invoice_on_less(db) -> None:  # noqa: F811
    pid, iid, txid, before, _ = await _one_application(db, 1_400_000, 1_400_000, "paid")

    prac = await db.fetchrow(
        "SELECT payment_status, paid_amount, status FROM practices WHERE id = $1", pid
    )
    assert (prac["payment_status"], int(prac["paid_amount"])) == ("paid", 1_400_000)
    assert prac["status"] == "on_process"  # a case waiting for payment starts
    assert (
        int(await db.fetchval("SELECT paid_amount_idr FROM invoices WHERE id = $1", iid))
        == 1_400_000
    )
    bank = await _bank(db, txid)
    assert (bank["reconciled_status"], bank["matched_practice_id"], bank["matched_invoice_id"]) == (
        "matched",
        pid,
        iid,
    )
    assert bank["applied"] == 1_400_000
    await _records(db, pid, iid, txid, 1_400_000)

    await undo_confirmation(db, bank_txn_id=txid, undone_by=WHO)
    after = await _bank(db, txid)
    assert (
        after["reconciled_status"],
        after["matched_practice_id"],
        after["matched_invoice_id"],
    ) == ("unmatched", None, None)
    assert after["applied"] == 0
    prac = await db.fetchrow(
        "SELECT payment_status, paid_amount, status FROM practices WHERE id = $1", pid
    )
    assert (prac["payment_status"], int(prac["paid_amount"] or 0), prac["status"]) == (
        "unpaid",
        0,
        "sending_invoice",
    )
    assert (
        int(await db.fetchval("SELECT paid_amount_idr FROM invoices WHERE id = $1", iid) or 0) == 0
    )
    # practices and bank transactions are exactly as before the confirmation
    assert (await _state(db))[0] == before[0]
    assert (await _state(db))[4] == before[4]


async def test_a_transfer_kept_whole_with_its_invoice_leaves_nothing_in_the_inbox(db) -> None:  # noqa: F811
    pid, iid, txid, before, _ = await _one_application(db, 1_600_000, 1_600_000, "paid")

    assert (
        int(await db.fetchval("SELECT paid_amount_idr FROM invoices WHERE id = $1", iid))
        == 1_600_000
    )
    prac = await db.fetchrow("SELECT payment_status, paid_amount FROM practices WHERE id = $1", pid)
    assert (prac["payment_status"], int(prac["paid_amount"])) == ("paid", 1_600_000)
    bank = await _bank(db, txid)
    assert (bank["reconciled_status"], bank["matched_invoice_id"]) == ("matched", iid)
    assert bank["applied"] == 1_600_000  # nothing of it is left to apply
    await _records(db, pid, iid, txid, 1_600_000)

    await undo_confirmation(db, bank_txn_id=txid, undone_by=WHO)
    after = await _bank(db, txid)
    assert (after["reconciled_status"], after["matched_practice_id"], after["applied"]) == (
        "unmatched",
        None,
        0,
    )
    assert (
        int(await db.fetchval("SELECT paid_amount_idr FROM invoices WHERE id = $1", iid) or 0) == 0
    )
    assert (await _state(db))[0] == before[0]
    assert (await _state(db))[4] == before[4]


async def test_the_extra_left_for_another_invoice_stays_unmatched_in_the_inbox(db) -> None:  # noqa: F811
    pid, iid, txid, _, _ = await _one_application(db, 1_600_000, INVOICE, "paid")

    assert (
        int(await db.fetchval("SELECT paid_amount_idr FROM invoices WHERE id = $1", iid)) == INVOICE
    )
    prac = await db.fetchrow("SELECT payment_status FROM practices WHERE id = $1", pid)
    assert prac["payment_status"] == "paid"
    bank = await _bank(db, txid)
    assert bank["reconciled_status"] == "unmatched"
    assert bank["applied"] == INVOICE
    assert 1_600_000 - bank["applied"] == 130_000  # what waits in the inbox
