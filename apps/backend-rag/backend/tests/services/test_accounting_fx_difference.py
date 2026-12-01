"""FX / bank difference allowance: a transfer within 2% of its invoice (max Rp 100.000) counts.

The formula lives once, in matcher.fx_tolerance_idr; link_recorded and confirm_payment accept a
transfer that differs from the invoice by the exchange rate or bank charges, more or less, within
it. Above it nothing changes. Pure tests, then real PostgreSQL. All names and amounts are invented.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from backend.services.accounting.matcher import (
    EXACT_TOLERANCE_IDR,
    FX_TOLERANCE_CAP_IDR,
    MatchCandidate,
    OpenInvoice,
    fx_tolerance_idr,
    rank_candidates,
)
from backend.services.accounting.reconcile_service import (
    ReconcileError,
    confirm_payment,
    link_recorded,
)
from backend.tests.services.test_accounting_lights_actions_integration import (
    _bank,
    _practice,
)
from backend.tests.services.test_accounting_reconcile_integration import _drop_db, _fresh_db

WHO = "accountant@example.test"
INVOICE = 2_300_000  # band: floor(2%) = 46_000


# ── the formula ──────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("amount", "band"),
    [
        (30_000, 1_000),  # floor
        (50_000, 1_000),  # 2% = 1_000 exactly
        (50_049, 1_000),  # floor(1_000.98)
        (2_300_000, 46_000),
        (5_000_000, 100_000),  # reaches the cap exactly
        (5_000_049, 100_000),
        (10_000_000, 100_000),  # capped
        (0, 1_000),
        (-5, 1_000),
        (None, 1_000),
        (Decimal("2300000.99"), 46_000),
        (Decimal("NaN"), 1_000),
    ],
)
def test_the_formula(amount, band) -> None:
    assert fx_tolerance_idr(amount) == band
    assert isinstance(fx_tolerance_idr(amount), int)


def test_the_constants_keep_their_meaning() -> None:
    assert EXACT_TOLERANCE_IDR == 1_000
    assert FX_TOLERANCE_CAP_IDR == 100_000


# ── the matcher: reasons change, classification does not ─────────────────────────────────


def _rank(transfer: int, amount: int = INVOICE, pph: int = 0) -> MatchCandidate:
    inv = OpenInvoice(
        invoice_id=1,
        practice_id=10,
        client_name="Contoh Klien",
        amount_idr=amount,
        generated_at=date(2026, 11, 1),
        pph_expected_idr=pph,
    )
    found = rank_candidates(
        transfer_amount_idr=transfer,
        transfer_date=date(2026, 11, 13),
        payer_memo="TRF Contoh Klien",
        open_invoices=[inv],
    )
    assert len(found) == 1
    return found[0]


@pytest.mark.parametrize(
    ("delta", "reason", "relation"),
    [
        (1_459, "FX difference +1.459", "over"),
        (46_000, "FX difference +46.000", "over"),
        (-12_000, "FX difference \u221212.000", "partial"),
        (-44_000, "FX difference \u221244.000", "partial"),
    ],
)
def test_a_difference_inside_the_band_is_named_fx(delta, reason, relation) -> None:
    c = _rank(INVOICE + delta)
    assert reason in c.reasons
    assert not any("exceeds" in r or "partial payment" in r for r in c.reasons)
    assert (c.amount_relation, c.amount_delta_idr) == (relation, delta)
    assert c.fx_tolerance_idr == 46_000


@pytest.mark.parametrize(
    ("delta", "needle", "relation"),
    [
        (46_001, "transfer exceeds this invoice", "over"),
        (-60_000, "possible partial payment", "partial"),  # -46_000 +-1_000 is the PPh23 net
        (1_001 + 46_000, "transfer exceeds this invoice", "over"),
    ],
)
def test_a_difference_beyond_the_band_keeps_the_old_reason(delta, needle, relation) -> None:
    c = _rank(INVOICE + delta)
    assert any(needle in r for r in c.reasons)
    assert not any(r.startswith("FX difference") for r in c.reasons)
    assert c.amount_relation == relation


@pytest.mark.parametrize("delta", [0, 1_000, -1_000])
def test_the_exact_zone_has_no_fx_reason(delta) -> None:
    c = _rank(INVOICE + delta)
    assert c.amount_relation == "exact"
    assert not any(r.startswith("FX difference") for r in c.reasons)


def test_the_withholding_net_wins_over_fx() -> None:
    # 2% of 2_300_000 is 46_000: the net-of-PPh amount sits exactly on the FX band's edge
    c = _rank(INVOICE - 46_000)
    assert c.likely_withheld and c.amount_relation == "net"
    assert not any(r.startswith("FX difference") for r in c.reasons)


# ── link_recorded on real PostgreSQL ─────────────────────────────────────────────────────


@pytest.fixture
async def db():
    conn, dbname, user = await _fresh_db()
    try:
        yield conn
    finally:
        await _drop_db(conn, dbname, user)


async def _link(conn, tx, p, i):
    return await link_recorded(conn, bank_txn_id=tx, practice_id=p, invoice_id=i, linked_by=WHO)


async def _fee_deltas(conn, tx) -> list[int]:
    rows = await conn.fetch(
        "SELECT bank_fee_delta_idr FROM reconciliation_log WHERE bank_txn_id = $1 ORDER BY id", tx
    )
    return [r["bank_fee_delta_idr"] for r in rows]


@pytest.mark.parametrize(
    ("extra", "delta"),
    [
        (1_459, -1_459),  # received more: negative
        (46_000, -46_000),  # the edge
        (1_000, 0),  # exact zone: no difference recorded
        (0, 0),
        (-12_000, 12_000),  # received less: positive
        (-46_000, 46_000),
    ],
)
async def test_link_accepts_a_difference_inside_the_band(db, extra, delta) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    tx = await _bank(db, amount=INVOICE + extra)
    assert (await _link(db, tx, pid, iid)).reconciled_status == "manual"
    assert await _fee_deltas(db, tx) == [delta]
    # the cash-out row keeps what landed and never takes a negative fee
    row = await db.fetchrow(
        "SELECT amount_idr, bank_fee_idr FROM weekly_cashout WHERE linked_bank_txn_id = $1", tx
    )
    assert (row["amount_idr"], row["bank_fee_idr"]) == (INVOICE + extra, 0)


async def test_link_refuses_one_rupiah_above_the_band(db) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    tx = await _bank(db, amount=INVOICE + 46_001)
    with pytest.raises(ReconcileError, match=f"bank transaction {tx} would exceed"):
        await _link(db, tx, pid, iid)
    assert await db.fetchval("SELECT count(*) FROM reconciliation_log") == 0


async def test_link_a_short_transfer_beyond_the_band_records_no_difference(db) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    tx = await _bank(db, amount=INVOICE - 46_001)  # a real part payment
    await _link(db, tx, pid, iid)
    assert await _fee_deltas(db, tx) == [0]


async def test_link_two_transfers_adding_up_inside_the_band(db) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    first = await _bank(db, amount=1_000_000)
    second = await _bank(db, amount=1_301_459)  # 2_301_459 in all: +1_459
    await _link(db, first, pid, iid)
    await _link(db, second, pid, iid)
    assert await _fee_deltas(db, first) == [0]
    assert await _fee_deltas(db, second) == [-1_459]
    third = await _bank(db, amount=44_542)  # 2_346_001: one above the band
    with pytest.raises(ReconcileError, match=f"bank transaction {third} would exceed"):
        await _link(db, third, pid, iid)


async def test_link_cash_branch_keeps_its_ceiling(db) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    await db.execute(
        "INSERT INTO weekly_cashout (movement_date, direction, type, amount_idr, linked_practice_id,"
        " linked_invoice_id, payment_method, recorded_by)"
        " VALUES ($1, 'in', 'invoice_payment', 1_000_000, $2, $3, 'cash', $4)",
        date(2026, 6, 20),
        pid,
        iid,
        WHO,
    )
    tx = await _bank(db, amount=1_301_000)  # 1_000_000 cash + 1_301_000 = 1_000 over: still refused
    with pytest.raises(ReconcileError, match=f"bank transaction {tx} would exceed"):
        await _link(db, tx, pid, iid)


# ── confirm_payment on real PostgreSQL ───────────────────────────────────────────────────


async def _confirm(conn, tx, pid, iid, applied, status="paid", **kw):
    return await confirm_payment(
        conn,
        bank_txn_id=tx,
        practice_id=pid,
        invoice_id=iid,
        amount_applied_idr=applied,
        new_status=status,
        confirmed_by=WHO,
        movement_date=date(2026, 6, 25),
        **kw,
    )


async def test_confirm_an_excess_inside_the_band_applies_the_whole_transfer(db) -> None:
    pid, iid = await _practice(db, "unpaid", amount=INVOICE)
    tx = await _bank(db, amount=INVOICE + 1_459)
    result = await _confirm(db, tx, pid, iid, INVOICE + 1_459)
    assert result.status_after == "paid"
    bank = await db.fetchrow("SELECT reconciled_status FROM bank_transactions WHERE id = $1", tx)
    assert bank["reconciled_status"] == "matched"  # nothing stays in the inbox
    assert await _fee_deltas(db, tx) == [-1_459]  # derived server side, negative = gain
    cash = await db.fetchrow(
        "SELECT amount_idr, bank_fee_idr FROM weekly_cashout WHERE linked_bank_txn_id = $1", tx
    )
    assert (cash["amount_idr"], cash["bank_fee_idr"]) == (INVOICE + 1_459, 0)


async def test_confirm_an_excess_inside_the_exact_zone_records_no_difference(db) -> None:
    pid, iid = await _practice(db, "unpaid", amount=INVOICE)
    tx = await _bank(db, amount=INVOICE + 1_000)
    await _confirm(db, tx, pid, iid, INVOICE + 1_000)
    assert await _fee_deltas(db, tx) == [0]


async def test_confirm_an_exact_payment_records_no_difference(db) -> None:
    pid, iid = await _practice(db, "unpaid", amount=INVOICE)
    tx = await _bank(db, amount=INVOICE)
    await _confirm(db, tx, pid, iid, INVOICE)
    assert await _fee_deltas(db, tx) == [0]


async def test_confirm_a_shortfall_inside_the_band_with_a_fee_is_paid(db) -> None:
    pid, iid = await _practice(db, "unpaid", amount=INVOICE)
    tx = await _bank(db, amount=INVOICE - 12_000)
    result = await _confirm(db, tx, pid, iid, INVOICE - 12_000, bank_fee_idr=12_000)
    assert result.status_after == "paid"
    assert await _fee_deltas(db, tx) == [12_000]
    cash = await db.fetchrow(
        "SELECT bank_fee_idr FROM weekly_cashout WHERE linked_bank_txn_id = $1", tx
    )
    assert cash["bank_fee_idr"] == 12_000


async def test_confirm_beyond_the_band_is_unchanged_partial_and_the_excess_stays(db) -> None:
    pid, iid = await _practice(db, "unpaid", amount=INVOICE)
    short = await _bank(db, amount=INVOICE - 46_001)
    result = await _confirm(db, short, pid, iid, INVOICE - 46_001, status="partial")
    assert result.status_after == "partial"
    assert await _fee_deltas(db, short) == [0]
    # an overpayment above the band: only the balance is applied, the remainder stays unmatched
    pid2, iid2 = await _practice(db, "unpaid", amount=INVOICE)
    over = await _bank(db, amount=INVOICE + 46_001)
    await _confirm(db, over, pid2, iid2, INVOICE)
    assert (
        await db.fetchval("SELECT reconciled_status FROM bank_transactions WHERE id = $1", over)
    ) == "unmatched"
    assert await _fee_deltas(db, over) == [0]
