"""On a case already paid a confirmation obeys the ceiling a link obeys.

Real PostgreSQL (the reconcile stubs and the migrations _fresh_db applies); skipped when none is
reachable. Every value is invented. A refusal leaves unchanged every row of the tables _full
compares: clients, cases, invoices, statements, bank transactions, cash-out, reconciliation log.
"""

from __future__ import annotations

import re
from datetime import date

import pytest

from backend.services.accounting.matcher import fx_tolerance_idr
from backend.services.accounting.reconcile_service import (
    INVOICE_ALREADY_PAID,
    confirm_payment,
    link_recorded,
    reopen_transaction,
    undo_confirmation,
)
from backend.services.invoicing.entities import DEFAULT_ENTITY_KEY
from backend.tests.services.test_accounting_one_company_integration import (
    OTHER_KEY,
    WHO,
    _account,
    _refused,
)
from backend.tests.services.test_accounting_reconcile_integration import _drop_db, _fresh_db

ALREADY_PAID = re.escape(INVOICE_ALREADY_PAID)
DAY = date(2026, 11, 17)


@pytest.fixture
async def db():
    conn, dbname, user = await _fresh_db()
    try:
        yield conn
    finally:
        await _drop_db(conn, dbname, user)


async def _case(conn, *, amount=4_000_000, status="unpaid", issuer=DEFAULT_ENTITY_KEY):
    cid = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ('Contoh Klien') RETURNING id"
    )
    pid = await conn.fetchval(
        "INSERT INTO practices (client_id, payment_status) VALUES ($1, $2) RETURNING id",
        cid,
        status,
    )
    iid = await conn.fetchval(
        "INSERT INTO invoices (practice_id, invoice_number, amount_idr, issuer_entity_key)"
        " VALUES ($1, 'INV-P', $2, $3) RETURNING id",
        pid,
        amount,
        issuer,
    )
    return pid, iid


async def _transfer(conn, amount=4_000_000, key=DEFAULT_ENTITY_KEY) -> int:
    sid = await conn.fetchval(
        "INSERT INTO bank_statements (source_format, account_number) VALUES ('csv', $1) RETURNING id",
        _account(key),
    )
    return await conn.fetchval(
        "INSERT INTO bank_transactions (statement_id, txn_date, description, amount_idr, direction)"
        " VALUES ($1, $2, 'TRF Contoh Klien', $3, 'credit') RETURNING id",
        sid,
        DAY,
        amount,
    )


async def _confirm(conn, txid, pid, iid, amount=4_000_000, status="paid", **options):
    return await confirm_payment(
        conn,
        bank_txn_id=txid,
        practice_id=pid,
        invoice_id=iid,
        amount_applied_idr=amount,
        new_status=status,
        confirmed_by=WHO,
        movement_date=DAY,
        **options,
    )


async def _link(conn, txid, pid, iid):
    return await link_recorded(
        conn, bank_txn_id=txid, practice_id=pid, invoice_id=iid, linked_by=WHO
    )


async def _paid(conn, pid, iid):
    return (
        await conn.fetchval("SELECT payment_status FROM practices WHERE id = $1", pid),
        await conn.fetchval("SELECT paid_amount_idr FROM invoices WHERE id = $1", iid),
        await conn.fetchval("SELECT count(*) FROM weekly_cashout"),
    )


async def _status(conn, txid):
    return await conn.fetchval(
        "SELECT reconciled_status FROM bank_transactions WHERE id = $1", txid
    )


@pytest.mark.parametrize("historical", [False, True])
async def test_a_second_transfer_never_confirms_an_invoice_already_paid_in_full(db, historical):
    pid, iid = await _case(db)
    first, second = await _transfer(db), await _transfer(db)
    await _confirm(db, first, pid, iid)
    await _refused(db, lambda: _confirm(db, second, pid, iid, historical=historical), ALREADY_PAID)
    assert await _paid(db, pid, iid) == ("paid", 4_000_000, 1)
    assert await _status(db, second) == "unmatched"


async def test_a_paid_invoice_of_another_company_is_refused_like_ones_own(db) -> None:
    pid, iid = await _case(db, issuer=OTHER_KEY)
    own = await _transfer(db, key=OTHER_KEY)
    elsewhere = await _transfer(db)
    await _confirm(db, own, pid, iid)
    await _refused(db, lambda: _confirm(db, elsewhere, pid, iid, other_company=True), ALREADY_PAID)
    assert await _status(db, elsewhere) == "unmatched"


async def test_an_invoice_paid_net_of_withholding_takes_no_second_full_payment(db) -> None:
    pid, iid = await _case(db)
    net, again = await _transfer(db, 3_920_000), await _transfer(db)
    await _confirm(db, net, pid, iid, 3_920_000)
    await _refused(db, lambda: _confirm(db, again, pid, iid), ALREADY_PAID)


async def test_the_parts_of_one_invoice_are_confirmed_and_then_nothing_more(db) -> None:
    pid, iid = await _case(db, amount=8_000_000)
    half, rest, extra = await _transfer(db), await _transfer(db), await _transfer(db)
    await _confirm(db, half, pid, iid, status="partial")
    await _confirm(db, rest, pid, iid)
    assert await _paid(db, pid, iid) == ("paid", 8_000_000, 2)
    await _refused(db, lambda: _confirm(db, extra, pid, iid), ALREADY_PAID)


async def test_a_transfer_larger_than_the_rest_stays_the_accountants_choice(db) -> None:
    """The case is not paid yet: keeping the extra with the payment is hers to choose on the page."""
    pid, iid = await _case(db, amount=8_000_000)
    half, larger = await _transfer(db), await _transfer(db, 6_000_000)
    await _confirm(db, half, pid, iid, status="partial")
    await _confirm(db, larger, pid, iid, 6_000_000)
    assert await _paid(db, pid, iid) == ("paid", 10_000_000, 2)


async def test_a_case_marked_paid_by_hand_takes_the_transfer_that_proves_it_and_no_second(
    db,
) -> None:
    pid, iid = await _case(db, status="paid")
    proof, second = await _transfer(db), await _transfer(db)
    await _confirm(db, proof, pid, iid)
    await _refused(db, lambda: _confirm(db, second, pid, iid), ALREADY_PAID)
    assert await _status(db, second) == "unmatched"


@pytest.mark.parametrize("linked", [4_000_000, 2_000_000])
async def test_a_confirmation_after_a_link_obeys_the_links_ceiling(db, linked) -> None:
    """Whole or in part, what a link attached counts: the full amount again would pass the invoice."""
    pid, iid = await _case(db, status="paid")
    first, second = await _transfer(db, linked), await _transfer(db)
    await _link(db, first, pid, iid)
    await _refused(db, lambda: _confirm(db, second, pid, iid), ALREADY_PAID)
    if linked < 4_000_000:
        rest = await _transfer(db, 4_000_000 - linked)
        await _confirm(db, rest, pid, iid, 4_000_000 - linked)
        assert await _status(db, rest) == "matched"


async def test_after_an_undo_the_invoice_takes_a_confirmation_again(db) -> None:
    pid, iid = await _case(db)
    first, second = await _transfer(db), await _transfer(db)
    await _confirm(db, first, pid, iid)
    await _refused(db, lambda: _confirm(db, second, pid, iid), ALREADY_PAID)
    await undo_confirmation(db, bank_txn_id=first, undone_by=WHO)
    await _confirm(db, second, pid, iid)
    assert (await _paid(db, pid, iid))[:2] == ("paid", 4_000_000)
    assert (await _status(db, first), await _status(db, second)) == ("unmatched", "matched")


@pytest.mark.parametrize(("over", "accepted"), [(0, True), (1, False)])
async def test_the_ceiling_is_the_invoice_plus_its_fx_band_to_the_rupiah(db, over, accepted):
    """An invoice of 4,000,000 has a band of 80,000: the transfer that proves a case marked paid
    by hand may be 4,080,000, and not one rupiah more."""
    band = fx_tolerance_idr(4_000_000)
    assert band == 80_000
    pid, iid = await _case(db, status="paid")
    amount = 4_000_000 + band + over
    txid = await _transfer(db, amount)
    if accepted:
        await _confirm(db, txid, pid, iid, amount)
        assert await _status(db, txid) == "matched"
    else:
        await _refused(db, lambda: _confirm(db, txid, pid, iid, amount), ALREADY_PAID)
        assert await _status(db, txid) == "unmatched"


@pytest.mark.parametrize("extra", [1, 80_000, 80_001])
async def test_attached_money_and_the_payment_reach_the_ceiling_together(db, extra):
    """What a first transfer paid counts in full: once 4,000,000 cover an invoice of 4,000,000 the
    room above it is closed, the band included (W13-C): nothing more is accepted."""
    pid, iid = await _case(db)
    first, second = await _transfer(db), await _transfer(db, extra)
    await _confirm(db, first, pid, iid)
    await _refused(db, lambda: _confirm(db, second, pid, iid, extra), ALREADY_PAID)
    assert await _status(db, second) == "unmatched"


async def test_a_paid_case_with_room_left_still_takes_the_band_on_a_confirmation(db):
    """Innocence: 2,000,000 of 4,000,000 attached leaves room: 2,080,000 is still accepted."""
    pid, iid = await _case(db, status="paid")
    await _link(db, await _transfer(db, 2_000_000), pid, iid)
    last = await _transfer(db, 2_080_000)
    await _confirm(db, last, pid, iid, 2_080_000)
    assert await _status(db, last) == "matched"


async def test_the_ceiling_keeps_the_invoices_cents(db) -> None:
    """An invoice of 4,000,049.60: the band is 80,000 and the ceiling 4,080,049.60, so 4,080,049
    passes and 4,080,050 does not (it would, were the amount rounded up)."""
    await db.execute("ALTER TABLE invoices ALTER COLUMN amount_idr TYPE NUMERIC(15, 2)")
    pid, iid = await _case(db, status="paid")
    await db.execute("UPDATE invoices SET amount_idr = 4000049.60 WHERE id = $1", iid)
    over, within = await _transfer(db, 4_080_050), await _transfer(db, 4_080_049)
    await _refused(db, lambda: _confirm(db, over, pid, iid, 4_080_050), ALREADY_PAID)
    await _confirm(db, within, pid, iid, 4_080_049)
    assert await _status(db, within) == "matched"


async def test_a_lump_sum_partly_applied_counts_on_the_invoice_it_paid(db) -> None:
    """A transfer of 10,000,000 pays an invoice of 4,000,000 and keeps 6,000,000 to match: it is
    still unmatched, yet its payment stands on the invoice. Neither another transfer nor the rest
    of the same one confirms that invoice again."""
    pid, iid = await _case(db)
    lump, other = await _transfer(db, 10_000_000), await _transfer(db)
    await _confirm(db, lump, pid, iid)
    assert await _status(db, lump) == "unmatched"
    await _refused(db, lambda: _confirm(db, other, pid, iid), ALREADY_PAID)
    await _refused(db, lambda: _confirm(db, lump, pid, iid), ALREADY_PAID)
    assert await _paid(db, pid, iid) == ("paid", 4_000_000, 1)


async def test_a_reopened_link_gives_the_invoice_its_room_back(db) -> None:
    pid, iid = await _case(db, status="paid")
    linked, second = await _transfer(db), await _transfer(db)
    await _link(db, linked, pid, iid)
    await _refused(db, lambda: _confirm(db, second, pid, iid), ALREADY_PAID)
    await reopen_transaction(db, bank_txn_id=linked, reopened_by=WHO)
    await _confirm(db, second, pid, iid)
    assert (await _status(db, linked), await _status(db, second)) == ("unmatched", "matched")


async def test_cash_on_a_paid_case_is_refused_in_its_own_words_first(db) -> None:
    """The cash check comes before the ceiling: the accountant reads about the cash."""
    pid, iid = await _case(db, status="paid")
    await db.execute(
        "INSERT INTO weekly_cashout (movement_date, direction, type, amount_idr, payment_method,"
        " linked_practice_id) VALUES ($1, 'in', 'invoice_payment', 4000000, 'cash', $2)",
        DAY,
        pid,
    )
    txid = await _transfer(db)
    await _refused(db, lambda: _confirm(db, txid, pid, iid), "Cash is already recorded")


async def test_a_second_full_transfer_called_a_part_payment_is_refused_too(db) -> None:
    """The ceiling judges the money, not the word the request uses for it."""
    pid, iid = await _case(db)
    first, second = await _transfer(db), await _transfer(db)
    await _confirm(db, first, pid, iid)
    await _refused(db, lambda: _confirm(db, second, pid, iid, status="partial"), ALREADY_PAID)
    assert await _status(db, second) == "unmatched"


async def test_the_ceiling_measures_the_part_applied_not_the_whole_transfer(db) -> None:
    """A case marked paid by hand takes 4,000,000 of a 10,000,000 transfer; the rest stays to match."""
    pid, iid = await _case(db, status="paid")
    large = await _transfer(db, 10_000_000)
    await _confirm(db, large, pid, iid, 4_000_000)
    assert await _paid(db, pid, iid) == ("paid", 4_000_000, 1)
    assert await _status(db, large) == "unmatched"


async def test_an_invoice_expecting_withholding_and_paid_net_takes_no_second_full_payment(
    db,
) -> None:
    pid, iid = await _case(db)
    await db.execute("UPDATE invoices SET pph_expected_idr = 80000 WHERE id = $1", iid)
    net, again = await _transfer(db, 3_920_000), await _transfer(db)
    await _confirm(db, net, pid, iid, 3_920_000, pph_withheld_idr=80_000)
    await _refused(db, lambda: _confirm(db, again, pid, iid), ALREADY_PAID)
