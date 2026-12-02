"""On a case already paid a confirmation obeys the ceiling a link obeys.

Real PostgreSQL (the reconcile stubs plus migrations 238, 239, 355 and 363); skipped when none is
reachable. Every value is invented. A refusal leaves every row of every table as it was.
"""

from __future__ import annotations

import re
from datetime import date

import pytest

from backend.services.accounting.reconcile_service import (
    INVOICE_ALREADY_PAID,
    confirm_payment,
    link_recorded,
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


async def test_an_invoice_paid_net_of_withholding_takes_no_second_payment(db) -> None:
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
