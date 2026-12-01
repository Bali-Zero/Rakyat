"""Real-PostgreSQL tests of the undo beyond today (owner decision 2026-12-01, Gear 2: payment path).

A confirmation, a bank transfer's or a cash receipt's, is taken back on ANY day while nothing
changed after it on its payment or its case; the same decision is readable without locks
(undo_position). Every refusal carries a stable code. All names and amounts are invented.
"""

from __future__ import annotations

from datetime import date, timedelta
from uuid import uuid4

import pytest

from backend.services.accounting.cash_receipts import record_cash
from backend.services.accounting.reconcile_service import (
    UNDO_NOTE,
    ReconcileError,
    confirm_payment,
    link_recorded,
    recorded_without_notifications,
    reopen_transaction,
    undo_confirmation,
    undo_position,
)
from backend.tests.services.test_accounting_confirm_starts_case_integration import (
    DAY,
    WHO,
    _case,
    _confirm,
)
from backend.tests.services.test_accounting_reconcile_integration import _drop_db, _fresh_db
from backend.tests.services.test_accounting_undo_confirmation_integration import (
    UNDOER,
    _another_transfer,
    _snapshot,
    _standing_cashout,
)


@pytest.fixture
async def db():
    conn, dbname, user = await _fresh_db()
    try:
        yield conn
    finally:
        await _drop_db(conn, dbname, user)


async def _backdate(db, log_id: int, days: int) -> None:
    """Move a confirmation, and the start row it wrote with it, `days` into the past."""
    at = await db.fetchval("SELECT confirmed_at FROM reconciliation_log WHERE id = $1", log_id)
    then = at - timedelta(days=days)
    await db.execute("UPDATE reconciliation_log SET confirmed_at = $2 WHERE id = $1", log_id, then)
    await db.execute("UPDATE activity_log SET performed_at = $2 WHERE performed_at = $1", at, then)
    await db.execute("UPDATE timeline_events SET event_date = $2 WHERE event_date = $1", at, then)
    await db.execute(
        "UPDATE practices SET start_date = $2::timestamptz::date WHERE start_date = $1::timestamptz::date"
        " AND id = (SELECT practice_id FROM reconciliation_log WHERE id = $3)",
        at,
        then,
        log_id,
    )


async def _worked_on(db, pid: int) -> None:
    """What the CRM PATCH writes when someone changes the case: an activity row of its own moment."""
    await db.execute(
        "INSERT INTO activity_log (entity_type, entity_id, action, performed_by, description,"
        " changes, performed_at) VALUES ('practice', $1, 'updated', 'staff@example.test',"
        " 'Updated: status', '{\"status\": \"submitted\"}', clock_timestamp())",
        pid,
    )


async def _started_case_confirmed(db, days: int):
    pid, iid, txid = await _case(db, "sending_invoice", summary="Visa contoh")
    confirm = await _confirm(db, pid, iid, txid)
    await _backdate(db, confirm.reconciliation_log_id, days)
    return pid, iid, txid, confirm


@pytest.mark.parametrize("days", [1, 10])
async def test_a_confirmation_of_an_earlier_day_is_undone_when_nothing_changed_after_it(
    db, days
) -> None:
    pid, iid, txid, confirm = await _started_case_confirmed(db, days)
    assert (await undo_position(db, log_id=confirm.reconciliation_log_id)).allowed is True

    result = await undo_confirmation(db, bank_txn_id=txid, undone_by=UNDOER)

    assert result.reconciled_status == "unmatched"
    bank = await db.fetchrow("SELECT * FROM bank_transactions WHERE id = $1", txid)
    assert (bank["reconciled_status"], bank["matched_practice_id"]) == ("unmatched", None)
    prac = await db.fetchrow("SELECT * FROM practices WHERE id = $1", pid)
    assert (prac["status"], prac["start_date"], prac["payment_status"], prac["paid_amount"]) == (
        "sending_invoice",
        None,
        "unpaid",
        0,
    )  # the started case is back to sending_invoice
    inv = await db.fetchrow("SELECT paid_amount_idr, paid_date FROM invoices WHERE id = $1", iid)
    assert (inv["paid_amount_idr"], inv["paid_date"]) == (0, None)
    original, reversal = await db.fetch("SELECT * FROM weekly_cashout ORDER BY id")
    assert original["reversed_by_id"] == reversal["id"]
    assert await _standing_cashout(db) == 0
    log = await db.fetchrow("SELECT * FROM reconciliation_log WHERE id = $1", result.reconciliation_log_id)
    assert (log["reversal_of_id"], log["note"]) == (confirm.reconciliation_log_id, UNDO_NOTE)
    # append-only: the confirmation's own log row is still there
    assert await db.fetchval("SELECT count(*) FROM reconciliation_log") == 2


async def test_a_later_activity_on_the_case_refuses_an_earlier_days_undo_with_case_moved_on(db) -> None:
    pid, _iid, txid, confirm = await _started_case_confirmed(db, 3)
    await _worked_on(db, pid)
    before = await _snapshot(db)

    position = await undo_position(db, log_id=confirm.reconciliation_log_id)
    assert (position.allowed, position.code) == (False, "case_moved_on")
    with pytest.raises(ReconcileError, match="has been worked on since") as err:
        await undo_confirmation(db, bank_txn_id=txid, undone_by=UNDOER)
    assert err.value.code == "case_moved_on"
    assert await _snapshot(db) == before


async def test_a_document_filed_on_the_case_after_it_also_refuses_the_undo(db) -> None:
    await db.execute(
        "CREATE TABLE documents (id SERIAL PRIMARY KEY, practice_id INT,"
        " created_at TIMESTAMPTZ NOT NULL DEFAULT now())"
    )
    pid, iid, txid = await _case(db, "on_process")
    confirm = await _confirm(db, pid, iid, txid, status="partial", amount=1_000_000)
    await _backdate(db, confirm.reconciliation_log_id, 2)
    assert (await undo_position(db, log_id=confirm.reconciliation_log_id)).allowed is True
    await db.execute("INSERT INTO documents (practice_id) VALUES ($1)", pid)
    position = await undo_position(db, log_id=confirm.reconciliation_log_id)
    assert (position.allowed, position.code) == (False, "case_moved_on")


async def test_the_confirmations_own_start_row_is_not_a_move_on(db) -> None:
    """The start row and the client timeline entry of the confirmation share its instant."""
    _pid, _iid, _txid, confirm = await _started_case_confirmed(db, 5)
    assert await db.fetchval("SELECT count(*) FROM activity_log") == 1
    assert (await undo_position(db, log_id=confirm.reconciliation_log_id)).allowed is True


async def test_an_earlier_part_can_be_undone_once_the_newer_one_was_undone(db) -> None:
    """The undo of the newer part writes a status row of its own: it is reconciliation, not work."""
    pid, iid, first = await _case(db, "sending_invoice")
    await db.execute("UPDATE bank_transactions SET amount_idr = 1000000 WHERE id = $1", first)
    second = await _another_transfer(db, 3_000_000, date(2026, 6, 28))
    one = await confirm_payment(
        db, bank_txn_id=first, practice_id=pid, invoice_id=iid, amount_applied_idr=1_000_000,
        new_status="partial", confirmed_by=WHO, movement_date=DAY,
    )  # fmt: skip
    two = await confirm_payment(
        db, bank_txn_id=second, practice_id=pid, invoice_id=iid, amount_applied_idr=3_000_000,
        new_status="paid", confirmed_by=WHO, movement_date=DAY,
    )  # fmt: skip
    await _backdate(db, one.reconciliation_log_id, 4)
    await _backdate(db, two.reconciliation_log_id, 3)
    await undo_confirmation(db, bank_txn_id=second, undone_by=UNDOER)  # starts and undoes: a unstart row
    await undo_confirmation(db, bank_txn_id=first, undone_by=UNDOER)
    assert (
        await db.fetchval("SELECT payment_status FROM practices WHERE id = $1", pid)
    ) == "unpaid"


async def test_a_confirmation_of_today_keeps_todays_rules(db) -> None:
    """Later activity does not refuse a confirmation of today (it never did)."""
    pid, iid, txid = await _case(db, "on_process")
    await _confirm(db, pid, iid, txid, status="partial", amount=1_000_000)
    await _worked_on(db, pid)
    await undo_confirmation(db, bank_txn_id=txid, undone_by=UNDOER)
    assert (
        await db.fetchval("SELECT payment_status FROM practices WHERE id = $1", pid)
    ) == "unpaid"


async def _cash(db, *, days: int = 0, amount: int = 1_000_000, request_id=None):
    pid, iid, _txid = await _case(db, "sending_invoice", summary="Visa contoh")
    receipt = await record_cash(
        db, company_key=_default_company(), invoice_id=iid, amount_idr=amount,
        movement_date=DAY, reference="Cash slip", request_id=request_id or uuid4(),
        confirmed_by=WHO,
    )  # fmt: skip
    log_id = await db.fetchval(
        "SELECT id FROM reconciliation_log WHERE cashout_id = $1", receipt["cashout_id"]
    )
    if days:
        await _backdate(db, log_id, days)
    return pid, iid, receipt, log_id


def _default_company() -> str:
    from backend.services.invoicing.entities import DEFAULT_ENTITY_KEY

    return DEFAULT_ENTITY_KEY


@pytest.mark.parametrize("days", [0, 6])
async def test_a_cash_receipt_is_undone_by_its_log_id(db, days) -> None:
    pid, iid, receipt, log_id = await _cash(db, days=days, amount=4_000_000)
    assert await db.fetchval("SELECT bank_txn_id FROM reconciliation_log WHERE id = $1", log_id) is None
    assert (await db.fetchval("SELECT status FROM practices WHERE id = $1", pid)) == "on_process"
    assert (await undo_position(db, log_id=log_id)).allowed is True

    result = await undo_confirmation(db, log_id=log_id, undone_by=UNDOER)

    assert (result.bank_txn_id, result.reconciled_status) == (None, "unmatched")
    prac = await db.fetchrow("SELECT * FROM practices WHERE id = $1", pid)
    assert (prac["status"], prac["payment_status"], prac["paid_amount"], prac["start_date"]) == (
        "sending_invoice",
        "unpaid",
        0,
        None,
    )
    inv = await db.fetchrow("SELECT paid_amount_idr, paid_date FROM invoices WHERE id = $1", iid)
    assert (inv["paid_amount_idr"], inv["paid_date"]) == (0, None)
    original, reversal = await db.fetch("SELECT * FROM weekly_cashout ORDER BY id")
    assert original["id"] == receipt["cashout_id"] and original["reversed_by_id"] == reversal["id"]
    assert reversal["recorded_by"] == UNDOER
    assert await _standing_cashout(db) == 0
    log = await db.fetchrow("SELECT * FROM reconciliation_log WHERE id = $1", result.reconciliation_log_id)
    assert (log["bank_txn_id"], log["reversal_of_id"], log["note"], log["practice_id"]) == (
        None,
        log_id,
        UNDO_NOTE,
        pid,
    )
    # the listener stays silent on it, as on a bank undo
    stamp = await db.fetchval(
        "SELECT extract(epoch FROM confirmed_at)::text FROM reconciliation_log WHERE id = $1",
        result.reconciliation_log_id,
    )
    assert await recorded_without_notifications(db, pid, stamp, "paid", "unpaid") is True
    # the receipt cannot be undone twice
    with pytest.raises(ReconcileError) as err:
        await undo_confirmation(db, log_id=log_id, undone_by=UNDOER)
    assert err.value.code == "not_confirmed"


async def test_a_cash_receipt_of_a_case_that_moved_on_is_refused(db) -> None:
    pid, _iid, _receipt, log_id = await _cash(db, days=2)
    await _worked_on(db, pid)
    with pytest.raises(ReconcileError) as err:
        await undo_confirmation(db, log_id=log_id, undone_by=UNDOER)
    assert err.value.code == "case_moved_on"


async def test_undo_by_log_id_of_a_bank_confirmation_equals_undo_by_transfer(db) -> None:
    by_transfer = await _case(db, "sending_invoice", summary="Visa contoh")
    by_log = await _case(db, "sending_invoice", summary="Visa contoh")
    await _confirm(db, by_transfer[0], by_transfer[1], by_transfer[2])
    c2 = await _confirm(db, by_log[0], by_log[1], by_log[2])
    await undo_confirmation(db, bank_txn_id=by_transfer[2], undone_by=UNDOER)
    await undo_confirmation(db, log_id=c2.reconciliation_log_id, undone_by=UNDOER)

    async def state(pid, iid, txid):
        prac = await db.fetchrow(
            "SELECT status, start_date, payment_status, paid_amount FROM practices WHERE id = $1", pid
        )
        inv = await db.fetchrow("SELECT paid_amount_idr, paid_date FROM invoices WHERE id = $1", iid)
        bank = await db.fetchrow(
            "SELECT reconciled_status, matched_practice_id, matched_invoice_id"
            " FROM bank_transactions WHERE id = $1",
            txid,
        )
        return dict(prac), dict(inv), dict(bank)

    assert await state(*by_transfer) == await state(*by_log)
    notes = [
        tuple(r.values())
        for r in await db.fetch(
            "SELECT status_before, status_after, amount_applied_idr, note FROM reconciliation_log"
            " WHERE reversal_of_id IS NOT NULL ORDER BY id"
        )
    ]
    assert notes[0] == notes[1]


async def test_the_request_names_one_thing(db) -> None:
    for kwargs in ({}, {"bank_txn_id": 1, "log_id": 2}):
        with pytest.raises(ReconcileError) as err:
            await undo_confirmation(db, undone_by=UNDOER, **kwargs)
        assert err.value.code == "bad_request"
    with pytest.raises(ReconcileError) as err:
        await undo_confirmation(db, log_id=999_999, undone_by=UNDOER)
    assert err.value.code == "not_found"


async def test_only_the_newest_confirmation_of_a_transfer_is_undone_by_its_log_id(db) -> None:
    pid, iid, first = await _case(db, "on_process")
    await db.execute("UPDATE bank_transactions SET amount_idr = 4000000 WHERE id = $1", first)
    one = await confirm_payment(
        db, bank_txn_id=first, practice_id=pid, invoice_id=iid, amount_applied_idr=1_000_000,
        new_status="partial", confirmed_by=WHO, movement_date=DAY,
    )  # fmt: skip
    two = await confirm_payment(
        db, bank_txn_id=first, practice_id=pid, invoice_id=iid, amount_applied_idr=1_000_000,
        new_status="partial", confirmed_by=WHO, movement_date=DAY,
    )  # fmt: skip
    with pytest.raises(ReconcileError) as err:
        await undo_confirmation(db, log_id=one.reconciliation_log_id, undone_by=UNDOER)
    assert err.value.code == "newer_entry_first"
    await undo_confirmation(db, log_id=two.reconciliation_log_id, undone_by=UNDOER)
    await undo_confirmation(db, log_id=one.reconciliation_log_id, undone_by=UNDOER)


async def _s_today(db):
    pid, iid, txid = await _case(db, "on_process")
    c = await _confirm(db, pid, iid, txid, status="partial", amount=1_000_000)
    return c.reconciliation_log_id, {"bank_txn_id": txid}


async def _s_yesterday(db):
    _pid, _iid, txid, c = await _started_case_confirmed(db, 1)
    return c.reconciliation_log_id, {"bank_txn_id": txid}


async def _s_ten_days_cash(db):
    _pid, _iid, _r, log_id = await _cash(db, days=10)
    return log_id, {"log_id": log_id}


async def _s_moved_on(db):
    pid, _iid, txid, c = await _started_case_confirmed(db, 2)
    await _worked_on(db, pid)
    return c.reconciliation_log_id, {"bank_txn_id": txid}


async def _s_undone(db):
    pid, iid, txid = await _case(db, "on_process")
    c = await _confirm(db, pid, iid, txid, status="partial", amount=1_000_000)
    await undo_confirmation(db, bank_txn_id=txid, undone_by=UNDOER)
    return c.reconciliation_log_id, {"log_id": c.reconciliation_log_id}


async def _s_older_part(db):
    pid, iid, first = await _case(db, "on_process")
    await db.execute("UPDATE bank_transactions SET amount_idr = 1000000 WHERE id = $1", first)
    second = await _another_transfer(db, 1_000_000, date(2026, 6, 28))
    one = None
    for txid in (first, second):
        c = await confirm_payment(
            db, bank_txn_id=txid, practice_id=pid, invoice_id=iid, amount_applied_idr=1_000_000,
            new_status="partial", confirmed_by=WHO, movement_date=DAY,
        )  # fmt: skip
        one = one or c
    return one.reconciliation_log_id, {"bank_txn_id": first}


async def _s_link_reopened(db):
    pid, iid, txid = await _case(db, "on_process")
    await db.execute("UPDATE bank_transactions SET amount_idr = 1000000 WHERE id = $1", txid)
    c = await confirm_payment(
        db, bank_txn_id=txid, practice_id=pid, invoice_id=iid, amount_applied_idr=1_000_000,
        new_status="paid", confirmed_by=WHO, movement_date=date(2026, 6, 25),
    )  # fmt: skip
    linked = await _another_transfer(db, 1_000_000, date(2026, 6, 28))
    await link_recorded(db, bank_txn_id=linked, practice_id=pid, invoice_id=iid, linked_by=WHO)
    await reopen_transaction(db, bank_txn_id=linked, reopened_by=WHO)
    return c.reconciliation_log_id, {"bank_txn_id": txid}


async def _s_not_recordable(db):
    pid, iid, txid = await _case(db, "on_process")
    c = await _confirm(db, pid, iid, txid, status="partial", amount=1_000_000)
    await db.execute(
        "UPDATE reconciliation_log SET before_state = NULL WHERE id = $1", c.reconciliation_log_id
    )
    return c.reconciliation_log_id, {"bank_txn_id": txid}


async def _s_started_moved_on(db):
    pid, iid, txid = await _case(db, "sending_invoice")
    c = await _confirm(db, pid, iid, txid)
    await db.execute("UPDATE practices SET status = 'submitted' WHERE id = $1", pid)
    return c.reconciliation_log_id, {"bank_txn_id": txid}


@pytest.mark.parametrize(
    ("make", "code"),
    [
        (_s_today, None),
        (_s_yesterday, None),
        (_s_ten_days_cash, None),
        (_s_moved_on, "case_moved_on"),
        (_s_undone, "not_confirmed"),
        (_s_older_part, "newer_entry_first"),
        (_s_link_reopened, "link_reopened_since"),
        (_s_not_recordable, "undo_not_recordable"),
        (_s_started_moved_on, "started_case_moved_on"),
    ],
)
async def test_the_read_only_position_gives_the_verdict_the_undo_gives_under_its_locks(
    db, make, code
) -> None:
    log_id, target = await make(db)
    before = await _snapshot(db)
    position = await undo_position(db, log_id=log_id)  # no lock, no write
    assert await _snapshot(db) == before
    assert (position.allowed, position.code) == (code is None, code)
    assert (position.reason is None) == (code is None)

    if code is None:
        await undo_confirmation(db, undone_by=UNDOER, **target)
        assert (await undo_position(db, log_id=log_id)).code == "not_confirmed"
    else:
        with pytest.raises(ReconcileError) as err:
            await undo_confirmation(db, undone_by=UNDOER, **target)
        assert (err.value.code, str(err.value)) == (position.code, position.reason)
        assert await _snapshot(db) == before
