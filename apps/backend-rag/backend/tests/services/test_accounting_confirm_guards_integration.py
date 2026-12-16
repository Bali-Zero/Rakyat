"""The guards of confirm_payment on money it is given (be-garuda-finance-29, -37, -44).

Every refusal changes nothing; the valid transfer confirmation and the valid cash receipt keep
writing what they wrote before. Real Postgres, like the other accounting integration tests.
"""

from __future__ import annotations

from datetime import date
from uuid import uuid4

import pytest

from backend.services.accounting.cash_receipts import record_cash
from backend.services.accounting.reconcile_service import (
    MONEY_MAX_IDR,
    ReconcileError,
    confirm_payment,
)
from backend.services.invoicing.entities import DEFAULT_ENTITY_KEY
from backend.tests.services.test_accounting_reconcile_integration import (
    _drop_db,
    _fresh_db,
    _snapshot,
    _world,
)

WHO = "accountant@example.test"


def _call(conn, txid, pid, iid, **over):
    args = {
        "bank_txn_id": txid,
        "practice_id": pid,
        "invoice_id": iid,
        "amount_applied_idr": 4_000_000,
        "new_status": "paid",
        "confirmed_by": WHO,
        "movement_date": date(2026, 6, 25),
    }
    return confirm_payment(conn, **(args | over))


BAD_INPUTS = [
    pytest.param({"amount_applied_idr": 0}, id="amount-zero"),
    pytest.param({"amount_applied_idr": -5}, id="amount-negative"),
    pytest.param({"pph_withheld_idr": -1}, id="negative-pph"),
    pytest.param({"bank_fee_idr": -1}, id="negative-fee"),
    pytest.param({"margin_idr": -1}, id="negative-part"),
    pytest.param({"amount_applied_idr": MONEY_MAX_IDR + 1}, id="amount-above-ceiling"),
    pytest.param({"pph_withheld_idr": MONEY_MAX_IDR + 1}, id="pph-above-ceiling"),
    pytest.param({"payment_method": "crypto"}, id="unknown-method"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("with_transfer", [True, False])
@pytest.mark.parametrize("over", BAD_INPUTS)
async def test_a_bad_amount_or_method_is_refused_and_nothing_is_written(over, with_transfer):
    conn, dbname, user = await _fresh_db()
    try:
        (pid,), (iid,), txid = await _world(conn)
        before = await _snapshot(conn)
        with pytest.raises(ReconcileError):
            await _call(conn, txid if with_transfer else None, pid, iid, **over)
        assert await _snapshot(conn) == before
    finally:
        await _drop_db(conn, dbname, user)


@pytest.mark.asyncio
async def test_a_long_reference_is_cut_to_the_narrowest_column_and_recorded():
    conn, dbname, user = await _fresh_db()
    try:
        (pid,), (iid,), txid = await _world(conn)
        await _call(conn, txid, pid, iid, payment_reference="R" * 500)
        assert (
            await conn.fetchval("SELECT payment_reference FROM invoices WHERE id=$1", iid)
            == "R" * 120
        )
    finally:
        await _drop_db(conn, dbname, user)


@pytest.mark.asyncio
async def test_without_a_transfer_the_amount_cannot_pass_what_is_left_to_pay():
    conn, dbname, user = await _fresh_db()
    try:
        (pid,), (iid,), _ = await _world(conn)  # invoice of 4 000 000
        before = await _snapshot(conn)
        with pytest.raises(ReconcileError, match="exceeds the current invoice balance"):
            await _call(conn, None, pid, iid, amount_applied_idr=4_000_001)
        assert await _snapshot(conn) == before
        await _call(conn, None, pid, iid, amount_applied_idr=1_500_000, new_status="partial")
        with pytest.raises(ReconcileError, match="exceeds the current invoice balance"):
            await _call(conn, None, pid, iid, amount_applied_idr=2_500_001)
        await _call(conn, None, pid, iid, amount_applied_idr=2_500_000)  # exactly what is left
        assert (
            await conn.fetchval("SELECT paid_amount_idr FROM invoices WHERE id=$1", iid)
            == 4_000_000
        )
    finally:
        await _drop_db(conn, dbname, user)


@pytest.mark.asyncio
async def test_without_a_transfer_a_fully_paid_invoice_or_case_is_refused():
    conn, dbname, user = await _fresh_db()
    try:
        (pid,), (iid,), _ = await _world(conn)
        await _call(conn, None, pid, iid)
        before = await _snapshot(conn)
        with pytest.raises(ReconcileError, match="already paid"):
            await _call(conn, None, pid, iid, amount_applied_idr=1)
        with pytest.raises(ReconcileError, match="already paid"):
            await _call(conn, None, pid, None, amount_applied_idr=1)  # the case, no invoice named
        assert await _snapshot(conn) == before
    finally:
        await _drop_db(conn, dbname, user)


@pytest.mark.asyncio
async def test_the_same_no_transfer_confirmation_sent_twice_with_its_seen_balance_is_refused():
    """Service-level twin of the closed router action: the first confirmation changes the
    balance, so the identical second one is the 'balance changed' refusal."""
    conn, dbname, user = await _fresh_db()
    try:
        (pid,), (iid,), _ = await _world(conn)
        await _call(
            conn,
            None,
            pid,
            iid,
            amount_applied_idr=1_000_000,
            new_status="partial",
            seen_balance_idr=4_000_000,
        )
        before = await _snapshot(conn)
        with pytest.raises(ReconcileError) as refused:
            await _call(
                conn,
                None,
                pid,
                iid,
                amount_applied_idr=1_000_000,
                new_status="partial",
                seen_balance_idr=4_000_000,
            )
        assert refused.value.code == "invoice_changed"
        assert await _snapshot(conn) == before
    finally:
        await _drop_db(conn, dbname, user)


@pytest.mark.asyncio
async def test_a_valid_transfer_confirmation_is_unchanged():
    conn, dbname, user = await _fresh_db()
    try:
        (pid,), (iid,), txid = await _world(conn)
        result = await _call(
            conn,
            txid,
            pid,
            iid,
            pph_withheld_idr=80_000,
            bank_fee_idr=6_500,
            payment_reference="REF-1",
            margin_idr=4_000_000,
        )
        snap = await _snapshot(conn)
        assert snap[0] == [(pid, "paid", 4_000_000)]
        assert snap[1][0][2] == "REF-1" and snap[1][0][3] == 4_000_000
        assert snap[4] == [(txid, "matched", pid, iid)]
        row = await conn.fetchrow("SELECT * FROM weekly_cashout WHERE id=$1", result.cashout_id)
        assert (
            row["amount_idr"],
            row["pph_withheld_idr"],
            row["bank_fee_idr"],
            row["payment_method"],
        ) == (4_000_000, 80_000, 6_500, "bank_transfer")
    finally:
        await _drop_db(conn, dbname, user)


@pytest.mark.asyncio
async def test_a_valid_cash_receipt_is_still_recorded():
    conn, dbname, user = await _fresh_db()
    try:
        (pid,), (iid,), _ = await _world(conn)
        receipt = {
            "company_key": DEFAULT_ENTITY_KEY,
            "invoice_id": iid,
            "amount_idr": 1_500_000,
            "movement_date": date(2026, 10, 4),
            "reference": "Cash slip",
            "confirmed_by": WHO,
        }
        first = await record_cash(conn, **receipt, request_id=uuid4())
        assert first["status_after"] == "partial" and first["outstanding_idr"] == 2_500_000
        rest = await record_cash(conn, **(receipt | {"amount_idr": 2_500_000}), request_id=uuid4())
        assert rest["status_after"] == "paid" and rest["outstanding_idr"] == 0
        rows = await conn.fetch("SELECT amount_idr, payment_method FROM weekly_cashout ORDER BY id")
        assert [(r["amount_idr"], r["payment_method"]) for r in rows] == [
            (1_500_000, "cash"),
            (2_500_000, "cash"),
        ]
        assert (
            await conn.fetchval("SELECT payment_status FROM practices WHERE id=$1", pid) == "paid"
        )
        with pytest.raises(ReconcileError):  # and a receipt past the balance is still refused there
            await record_cash(conn, **(receipt | {"amount_idr": 1}), request_id=uuid4())
    finally:
        await _drop_db(conn, dbname, user)
