"""A confirmation is for the whole-rupiah balance the accountant reviewed."""

from decimal import Decimal

import pytest

from backend.app.routers.accounting import _fetch_invoice_pool
from backend.services.accounting.matcher import rank_candidates
from backend.services.accounting.reconcile_service import ReconcileError, undo_confirmation
from backend.services.invoicing.entities import DEFAULT_ENTITY_KEY
from backend.tests.services.test_accounting_one_company_integration import OTHER_KEY, WHO, _full
from backend.tests.services.test_accounting_paid_invoice_integration import (
    DAY,
    _case,
    _confirm,
    _paid,
    _transfer,
    db,  # noqa: F401 (pytest fixture)
)


async def _changed(conn, transfer, practice, invoice, amount, **options):
    before = await _full(conn)
    with pytest.raises(ReconcileError) as error:
        await _confirm(conn, transfer, practice, invoice, amount, **options)
    assert error.value.code == "invoice_changed"
    assert await _full(conn) == before


@pytest.mark.parametrize("historical,other_company", [(False, False), (True, False), (False, True)])
async def test_stale_full_amount_refused_then_the_same_payment_can_keep_the_extra(
    db, historical, other_company
):
    issuer = OTHER_KEY if other_company else DEFAULT_ENTITY_KEY
    pid, iid = await _case(db, amount=8_000_000, issuer=issuer)
    half = await _transfer(db, key=issuer)
    await _confirm(db, half, pid, iid, status="partial", seen_balance_idr=8_000_000)
    larger = await _transfer(db, 8_000_000)
    options = {"historical": historical, "other_company": other_company}
    await _changed(db, larger, pid, iid, 8_000_000, seen_balance_idr=8_000_000, **options)
    await _confirm(db, larger, pid, iid, 8_000_000, seen_balance_idr=4_000_000, **options)
    assert await _paid(db, pid, iid) == ("paid", 12_000_000, 2)


async def test_each_part_can_use_its_current_balance(db):
    pid, iid = await _case(db, amount=8_000_000)
    half, rest = await _transfer(db), await _transfer(db)
    await _confirm(db, half, pid, iid, status="partial", seen_balance_idr=8_000_000)
    await _confirm(db, rest, pid, iid, seen_balance_idr=4_000_000)
    assert await _paid(db, pid, iid) == ("paid", 8_000_000, 2)


async def test_undo_between_review_and_confirm_restores_a_different_balance(db):
    pid, iid = await _case(db, amount=8_000_000)
    half, rest = await _transfer(db), await _transfer(db)
    await _confirm(db, half, pid, iid, status="partial", seen_balance_idr=8_000_000)
    await undo_confirmation(db, bank_txn_id=half, undone_by=WHO)
    await _changed(db, rest, pid, iid, 4_000_000, seen_balance_idr=4_000_000)


async def test_legacy_caller_without_seen_balance_can_still_confirm_the_reproduction(db):
    pid, iid = await _case(db, amount=8_000_000)
    half, larger = await _transfer(db), await _transfer(db, 8_000_000)
    await _confirm(db, half, pid, iid, status="partial")
    await _confirm(db, larger, pid, iid, 8_000_000)
    assert await _paid(db, pid, iid) == ("paid", 12_000_000, 2)


async def test_paid_case_refuses_stale_part_payment_even_with_room_under_the_link_ceiling(db):
    pid, iid = await _case(db)
    first, small = await _transfer(db), await _transfer(db, 1)
    await _confirm(db, first, pid, iid, seen_balance_idr=4_000_000)
    await _changed(db, small, pid, iid, 1, status="partial", seen_balance_idr=4_000_000)


async def test_a_stale_full_confirmation_on_a_paid_invoice_is_told_it_changed_not_already_paid(db):
    """The balance comes before the ceiling of a paid case: she reads that it changed, and the
    page refreshes; "already paid" would leave her at a refusal with nothing new on screen."""
    pid, iid = await _case(db)
    first, second = await _transfer(db), await _transfer(db)
    await _confirm(db, first, pid, iid, seen_balance_idr=4_000_000)
    await _changed(db, second, pid, iid, 4_000_000, seen_balance_idr=4_000_000)


async def test_a_stale_confirmation_after_cash_is_told_it_changed_before_the_cash_refusal(db):
    pid, iid = await _case(db)
    await db.execute(
        "INSERT INTO weekly_cashout (movement_date, direction, type, amount_idr, payment_method,"
        " linked_practice_id) VALUES ($1, 'in', 'invoice_payment', 4000000, 'cash', $2)",
        DAY,
        pid,
    )
    await db.execute("UPDATE invoices SET paid_amount_idr = 4000000 WHERE id = $1", iid)
    await db.execute(
        "UPDATE practices SET payment_status = 'paid', paid_amount = 4000000 WHERE id = $1", pid
    )
    transfer = await _transfer(db)
    await _changed(db, transfer, pid, iid, 4_000_000, seen_balance_idr=4_000_000)


async def test_a_named_invoice_is_checked_even_without_a_transfer(db):
    pid, iid = await _case(db)
    await _changed(db, None, pid, iid, 4_000_000, seen_balance_idr=0)


async def test_without_an_invoice_the_seen_balance_is_ignored(db):
    pid, _ = await _case(db)
    transfer = await _transfer(db)
    result = await _confirm(db, transfer, pid, None, seen_balance_idr=1)
    assert result.invoice_id is None
    assert result.status_after == "paid"


@pytest.mark.parametrize(
    "amount,invoice_paid,case_paid,expected",
    [
        ("9000", None, None, 9000),
        ("9000.90", 3400, None, 5600),
        ("9000.10", 1000, Decimal("3400.90"), 5600),
        ("9000.90", 3400, Decimal("1000.10"), 5600),
        ("9000", None, Decimal("2600.50"), 6400),
        ("9000", -500, None, 9000),
    ],
)
async def test_the_ranked_pool_balance_matches_the_locked_check(
    db, amount, invoice_paid, case_paid, expected
):
    await db.execute("ALTER TABLE invoices ALTER COLUMN amount_idr TYPE NUMERIC")
    pid, iid = await _case(db, amount=Decimal(amount))
    await db.execute(
        "UPDATE invoices SET paid_amount_idr=$1, pph_expected_idr=135 WHERE id=$2",
        invoice_paid,
        iid,
    )
    await db.execute("UPDATE practices SET paid_amount=$1 WHERE id=$2", case_paid, pid)
    pool = await _fetch_invoice_pool(db, recorded=False)
    (candidate,) = rank_candidates(
        transfer_amount_idr=expected,
        transfer_date=DAY,
        payer_memo="",
        open_invoices=pool,
    )
    assert candidate.invoice_id == iid
    assert candidate.balance_idr == expected
    transfer = await _transfer(db, expected)
    await _changed(db, transfer, pid, iid, expected, seen_balance_idr=candidate.balance_idr - 1)
    assert (
        await _confirm(db, transfer, pid, iid, expected, seen_balance_idr=candidate.balance_idr)
    ).status_after == "paid"
