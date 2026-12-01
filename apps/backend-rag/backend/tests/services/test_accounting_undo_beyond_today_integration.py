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


async def _started_case_confirmed(db, days: int):
    pid, iid, txid = await _case(db, "sending_invoice", summary="Visa contoh")
    confirm = await _confirm(db, pid, iid, txid)
    await _backdate(db, confirm.reconciliation_log_id, days)
    return pid, iid, txid, confirm


async def _partial_confirmed(db, days: int):
    """A confirmation that does not start the case (it was already on process)."""
    pid, iid, txid = await _case(db, "on_process", start=date(2026, 6, 1))
    confirm = await _confirm(db, pid, iid, txid, status="partial", amount=1_000_000)
    if days:
        await _backdate(db, confirm.reconciliation_log_id, days)
    return pid, iid, txid, confirm


@pytest.mark.parametrize("days", [1, 10])
async def test_an_older_confirmation_that_did_not_start_the_case_reverts_money_only(db, days) -> None:
    pid, iid, txid, confirm = await _partial_confirmed(db, days)
    case_before = await db.fetchrow(
        "SELECT status, start_date, client_summary FROM practices WHERE id = $1", pid
    )
    assert (await undo_position(db, log_id=confirm.reconciliation_log_id)).allowed is True

    result = await undo_confirmation(db, bank_txn_id=txid, undone_by=UNDOER)

    bank = await db.fetchrow("SELECT * FROM bank_transactions WHERE id = $1", txid)
    assert (bank["reconciled_status"], bank["matched_practice_id"]) == ("unmatched", None)
    prac = await db.fetchrow("SELECT * FROM practices WHERE id = $1", pid)
    assert (prac["payment_status"], prac["paid_amount"]) == ("unpaid", 0)
    assert dict(
        await db.fetchrow("SELECT status, start_date, client_summary FROM practices WHERE id = $1", pid)
    ) == dict(case_before)  # the case's status is never touched
    inv = await db.fetchrow("SELECT paid_amount_idr, paid_date FROM invoices WHERE id = $1", iid)
    assert (inv["paid_amount_idr"], inv["paid_date"]) == (0, None)
    original, reversal = await db.fetch("SELECT * FROM weekly_cashout ORDER BY id")
    assert original["reversed_by_id"] == reversal["id"]
    assert await _standing_cashout(db) == 0
    log = await db.fetchrow("SELECT * FROM reconciliation_log WHERE id = $1", result.reconciliation_log_id)
    assert (log["reversal_of_id"], log["note"]) == (confirm.reconciliation_log_id, UNDO_NOTE)
    assert await db.fetchval("SELECT count(*) FROM reconciliation_log") == 2  # append-only


@pytest.mark.parametrize("days", [1, 10])
async def test_an_older_confirmation_that_started_the_case_is_refused(db, days) -> None:
    pid, _iid, txid, confirm = await _started_case_confirmed(db, days)
    before = await _snapshot(db)

    position = await undo_position(db, log_id=confirm.reconciliation_log_id)
    assert (position.allowed, position.code) == (False, "started_case")
    day = await db.fetchval(
        "SELECT to_char(confirmed_at AT TIME ZONE 'Asia/Makassar', 'YYYY-MM-DD')"
        " FROM reconciliation_log WHERE id = $1",
        confirm.reconciliation_log_id,
    )
    assert position.reason == (
        f"this payment started the case on {day}: the team has been working on it since,"
        " so it cannot be undone here"
    )
    with pytest.raises(ReconcileError) as err:
        await undo_confirmation(db, bank_txn_id=txid, undone_by=UNDOER)
    assert (err.value.code, str(err.value)) == ("started_case", position.reason)
    assert await _snapshot(db) == before
    assert (await db.fetchval("SELECT status FROM practices WHERE id = $1", pid)) == "on_process"


async def test_an_older_cash_receipt_that_started_the_case_is_refused(db) -> None:
    _pid, _iid, _r, log_id = await _cash(db, days=3, amount=4_000_000)
    with pytest.raises(ReconcileError) as err:
        await undo_confirmation(db, log_id=log_id, undone_by=UNDOER)
    assert err.value.code == "started_case"


async def test_a_confirmation_of_today_that_started_the_case_is_undone_as_on_base(db) -> None:
    pid, iid, txid = await _case(db, "sending_invoice", summary="Visa contoh")
    await _confirm(db, pid, iid, txid)
    assert (await db.fetchval("SELECT status FROM practices WHERE id = $1", pid)) == "on_process"
    await undo_confirmation(db, bank_txn_id=txid, undone_by=UNDOER)
    prac = await db.fetchrow("SELECT status, start_date, payment_status FROM practices WHERE id = $1", pid)
    assert (prac["status"], prac["start_date"], prac["payment_status"]) == (
        "sending_invoice",
        None,
        "unpaid",
    )


class _PoolOver:
    """The one connection of a test, shaped like the pool the automation service takes."""

    def __init__(self, conn) -> None:
        self._conn = conn

    def acquire(self):
        conn = self._conn

        class _Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *exc):
                return False

        return _Ctx()

    def __getattr__(self, name):
        return getattr(self._conn, name)


async def test_the_automation_row_after_a_start_does_not_block_todays_undo(db) -> None:
    """Sol r1 FIX 2's path: after the commit the listener runs the process automation, which
    writes its own activity row for the start. Today's undo does not read that row."""
    from backend.services.crm.automation import ProcessAutomationService, _log_activity

    pid, iid, txid = await _case(db, "sending_invoice", summary="Visa contoh")
    await _confirm(db, pid, iid, txid)
    pool = _PoolOver(db)
    try:
        # the real service as the listener calls it (needs the full CRM schema to read the case)
        await ProcessAutomationService(pool).trigger_on_process_start(pid, WHO)
    except Exception:  # the bare test schema has none of the client/practice columns it reads
        pass
    if not await db.fetchval("SELECT count(*) FROM activity_log WHERE action = 'process_started'"):
        # Measured: on this bare schema the service logs an error and returns without writing
        # (its practice-with-client read needs the production columns). So the real writer it
        # ends on, automation._log_activity, is called directly: the same row, the same table.
        await _log_activity(pool, pid, WHO, "process_started", "Process started - no start emails")
    assert await db.fetchval("SELECT count(*) FROM activity_log WHERE action = 'process_started'") == 1

    assert (await undo_position(db, log_id=await _log_of(db, txid))).allowed is True
    await undo_confirmation(db, bank_txn_id=txid, undone_by=UNDOER)
    assert (await db.fetchval("SELECT status FROM practices WHERE id = $1", pid)) == "sending_invoice"


async def _log_of(db, txid) -> int:
    return await db.fetchval(
        "SELECT id FROM reconciliation_log WHERE bank_txn_id = $1 AND reversal_of_id IS NULL"
        " ORDER BY id DESC LIMIT 1",
        txid,
    )


async def _cash(db, *, days: int = 0, amount: int = 1_000_000, status="sending_invoice"):
    pid, iid, _txid = await _case(db, status, summary="Visa contoh")
    receipt = await record_cash(
        db, company_key=_default_company(), invoice_id=iid, amount_idr=amount,
        movement_date=DAY, reference="Cash slip", request_id=uuid4(), confirmed_by=WHO,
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


async def test_a_cash_receipt_of_today_is_undone_by_its_log_id(db) -> None:
    pid, iid, receipt, log_id = await _cash(db, amount=4_000_000)
    assert await db.fetchval("SELECT bank_txn_id FROM reconciliation_log WHERE id = $1", log_id) is None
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
    assert await _standing_cashout(db) == 0
    log = await db.fetchrow("SELECT * FROM reconciliation_log WHERE id = $1", result.reconciliation_log_id)
    assert (log["bank_txn_id"], log["reversal_of_id"], log["note"], log["practice_id"]) == (
        None,
        log_id,
        UNDO_NOTE,
        pid,
    )
    stamp = await db.fetchval(
        "SELECT extract(epoch FROM confirmed_at)::text FROM reconciliation_log WHERE id = $1",
        result.reconciliation_log_id,
    )
    assert await recorded_without_notifications(db, pid, stamp, "paid", "unpaid") is True
    with pytest.raises(ReconcileError) as err:
        await undo_confirmation(db, log_id=log_id, undone_by=UNDOER)
    assert err.value.code == "not_confirmed"


async def test_an_older_cash_receipt_that_did_not_start_the_case_is_undone(db) -> None:
    pid, iid, _r, log_id = await _cash(db, days=6, status="on_process")
    await undo_confirmation(db, log_id=log_id, undone_by=UNDOER)
    assert (await db.fetchval("SELECT status FROM practices WHERE id = $1", pid)) == "on_process"
    assert await _standing_cashout(db) == 0


@pytest.mark.parametrize("which", ["invoice_ahead", "practice_ahead"])
async def test_a_cash_undo_puts_back_both_prior_amounts_exactly(db, which) -> None:
    """The receipt normalises both amounts to the larger; the undo restores each as it was."""
    pid, iid, _txid = await _case(db, "on_process", start=date(2026, 6, 1))
    if which == "invoice_ahead":
        await db.execute("UPDATE invoices SET paid_amount_idr = 1000000 WHERE id = $1", iid)
    else:
        await db.execute("UPDATE practices SET paid_amount = 1000000 WHERE id = $1", pid)
    receipt = await record_cash(
        db, company_key=_default_company(), invoice_id=iid, amount_idr=1_000_000,
        movement_date=DAY, reference="Cash slip", request_id=uuid4(), confirmed_by=WHO,
    )  # fmt: skip
    assert (await db.fetchval("SELECT paid_amount FROM practices WHERE id = $1", pid)) == 2_000_000
    assert (await db.fetchval("SELECT paid_amount_idr FROM invoices WHERE id = $1", iid)) == 2_000_000
    log_id = await db.fetchval(
        "SELECT id FROM reconciliation_log WHERE cashout_id = $1", receipt["cashout_id"]
    )

    await undo_confirmation(db, log_id=log_id, undone_by=UNDOER)

    practice_paid = await db.fetchval("SELECT paid_amount FROM practices WHERE id = $1", pid)
    invoice_paid = await db.fetchval("SELECT paid_amount_idr FROM invoices WHERE id = $1", iid)
    assert (invoice_paid, practice_paid) == (
        (1_000_000, 0) if which == "invoice_ahead" else (0, 1_000_000)
    )


async def test_a_cash_row_recorded_before_both_prior_amounts_were_kept_is_not_undoable(db) -> None:
    pid, iid, _txid = await _case(db, "on_process", start=date(2026, 6, 1))
    receipt = await record_cash(
        db, company_key=_default_company(), invoice_id=iid, amount_idr=1_000_000,
        movement_date=DAY, reference="Cash slip", request_id=uuid4(), confirmed_by=WHO,
    )  # fmt: skip
    log_id = await db.fetchval(
        "SELECT id FROM reconciliation_log WHERE cashout_id = $1", receipt["cashout_id"]
    )
    await db.execute(
        "UPDATE reconciliation_log SET before_state = before_state - 'invoice_paid_amount_idr'"
        " - 'practice_paid_amount' WHERE id = $1",
        log_id,
    )
    before = await _snapshot(db)
    position = await undo_position(db, log_id=log_id)
    assert (position.allowed, position.code) == (False, "undo_not_recordable")
    with pytest.raises(ReconcileError) as err:
        await undo_confirmation(db, log_id=log_id, undone_by=UNDOER)
    assert err.value.code == "undo_not_recordable"
    assert await _snapshot(db) == before


async def test_a_bank_confirmation_keeps_no_cash_prior_keys(db) -> None:
    _pid, _iid, _txid, confirm = await _partial_confirmed(db, 0)
    state = await db.fetchval(
        "SELECT before_state FROM reconciliation_log WHERE id = $1", confirm.reconciliation_log_id
    )
    assert set(state) == {"invoice_paid_date", "start_date"}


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


async def test_an_undo_and_a_confirmation_on_the_same_case_serialise(db) -> None:
    """An undo of the older part races a confirmation of another part on the case: either the
    undo wins (and the confirmation then stands) or the confirmation wins (and the undo is
    refused, a newer entry standing). Never a case that disagrees with its cash-out."""
    import asyncio

    from backend.tests.services.test_accounting_reconcile_integration import _connect

    dbname = await db.fetchval("SELECT current_database()")
    other = await _connect(dbname)
    try:
        for _ in range(8):
            pid, iid, first = await _case(db, "on_process")
            await db.execute("UPDATE bank_transactions SET amount_idr = 1000000 WHERE id = $1", first)
            second = await _another_transfer(db, 1_000_000, date(2026, 6, 28))
            await confirm_payment(
                db, bank_txn_id=first, practice_id=pid, invoice_id=iid, amount_applied_idr=1_000_000,
                new_status="partial", confirmed_by=WHO, movement_date=DAY,
            )  # fmt: skip
            results = await asyncio.gather(
                undo_confirmation(db, bank_txn_id=first, undone_by=UNDOER),
                confirm_payment(
                    other, bank_txn_id=second, practice_id=pid, invoice_id=iid,
                    amount_applied_idr=1_000_000, new_status="partial", confirmed_by=WHO,
                    movement_date=DAY,
                ),
                return_exceptions=True,
            )  # fmt: skip
            undo_result, confirm_result = results
            assert not isinstance(confirm_result, Exception)
            if isinstance(undo_result, ReconcileError):
                assert undo_result.code == "newer_entry_first"
            else:
                assert not isinstance(undo_result, Exception)
            paid = await db.fetchval("SELECT paid_amount FROM practices WHERE id = $1", pid)
            invoice_paid = await db.fetchval("SELECT paid_amount_idr FROM invoices WHERE id = $1", iid)
            standing = await db.fetchval(
                "SELECT COALESCE(sum(amount_idr), 0) FROM weekly_cashout"
                " WHERE linked_practice_id = $1 AND reversed_by_id IS NULL AND type = 'invoice_payment'"
                " AND NOT EXISTS (SELECT 1 FROM weekly_cashout o WHERE o.reversed_by_id = weekly_cashout.id)",
                pid,
            )
            assert paid == invoice_paid == standing
    finally:
        await other.close()


async def _s_today(db):
    pid, iid, txid, c = await _partial_confirmed(db, 0)
    return c.reconciliation_log_id, {"bank_txn_id": txid}


async def _s_yesterday(db):
    _pid, _iid, txid, c = await _partial_confirmed(db, 1)
    return c.reconciliation_log_id, {"bank_txn_id": txid}


async def _s_today_started(db):
    pid, iid, txid = await _case(db, "sending_invoice")
    c = await _confirm(db, pid, iid, txid)
    return c.reconciliation_log_id, {"bank_txn_id": txid}


async def _s_ten_days_cash(db):
    _pid, _iid, _r, log_id = await _cash(db, days=10, status="on_process")
    return log_id, {"log_id": log_id}


async def _s_older_started(db):
    _pid, _iid, txid, c = await _started_case_confirmed(db, 2)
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
        (_s_today_started, None),
        (_s_ten_days_cash, None),
        (_s_older_started, "started_case"),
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
