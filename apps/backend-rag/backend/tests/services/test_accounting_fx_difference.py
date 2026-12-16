"""FX / bank difference allowance: a transfer within 2% of its invoice (max Rp 100.000) counts.

The formula lives once, in matcher.fx_tolerance_idr. link_recorded accepts a transfer that differs
from the invoice by the exchange rate or bank charges, more or less, within it; the difference is
never stored (every audit delta stays 0), it is derived by link_position each time. confirm_payment
is untouched: the dialog applies an excess within the band whole and marks a shortfall paid.
Above the band nothing changes. Pure tests, then real PostgreSQL. All names and amounts are invented.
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
    link_outcome,
    link_recorded,
    reopen_transaction,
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


# ── link_recorded and link_position on real PostgreSQL ───────────────────────────────────


@pytest.fixture
async def db():
    conn, dbname, user = await _fresh_db()
    try:
        yield conn
    finally:
        await _drop_db(conn, dbname, user)


async def _link(conn, tx, p, i):
    return await link_recorded(conn, bank_txn_id=tx, practice_id=p, invoice_id=i, linked_by=WHO)


async def _outcome(conn, pid, iid, transfer):
    out = await link_outcome(conn, invoice_id=iid, practice_id=pid, transfer_idr=transfer)
    assert out is not None
    return out


async def _no_delta_anywhere(conn) -> None:
    """The FX difference is derived, never stored: no audit row carries one."""
    assert await conn.fetchval("SELECT count(*) FROM reconciliation_log WHERE bank_fee_delta_idr <> 0") == 0
    assert await conn.fetchval("SELECT count(*) FROM weekly_cashout WHERE bank_fee_idr <> 0") == 0


@pytest.mark.parametrize(
    ("extra", "fx"),
    [
        (1_459, 1_459),  # received more
        (46_000, 46_000),  # the edge of the band
        (1_000, None),  # the rounding zone is exact
        (0, None),
        (-12_000, -12_000),  # received less
        (-44_000, -44_000),
        (-46_000, None),  # the PPh23 net of this invoice: withholding, not FX
    ],
)
async def test_link_accepts_a_difference_inside_the_band(db, extra, fx) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    out = await _outcome(db, pid, iid, INVOICE + extra)
    assert (out.allowed, out.fx_idr, out.excess_idr) == (True, fx, None)
    tx = await _bank(db, amount=INVOICE + extra)
    assert (await _link(db, tx, pid, iid)).reconciled_status == "manual"
    cash = await db.fetchrow(
        "SELECT amount_idr, bank_fee_idr FROM weekly_cashout WHERE linked_bank_txn_id = $1", tx
    )
    # rounded down: credited at most the invoice; the difference is the FX difference, not stored
    assert (cash["amount_idr"], cash["bank_fee_idr"]) == (min(INVOICE + extra, INVOICE), 0)
    await _no_delta_anywhere(db)


async def test_link_refuses_one_rupiah_above_the_band(db) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    out = await _outcome(db, pid, iid, INVOICE + 46_001)
    assert (out.allowed, out.excess_idr, out.fx_idr) == (False, 1, None)
    tx = await _bank(db, amount=INVOICE + 46_001)
    with pytest.raises(ReconcileError, match=f"bank transaction {tx} would exceed"):
        await _link(db, tx, pid, iid)
    assert await db.fetchval("SELECT count(*) FROM reconciliation_log") == 0


async def _cashouts(db):
    return [
        r["amount_idr"]
        for r in await db.fetch(
            "SELECT amount_idr FROM weekly_cashout WHERE reversed_by_id IS NULL ORDER BY id"
        )
    ]


async def test_link_above_the_invoice_is_credited_at_most_the_invoice_and_closes_the_transfer(db):
    """Nothing attached, 1,459 above: no dead end, the cash-out takes the invoice amount, the
    difference is the FX difference and the transfer leaves the inbox."""
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    tx = await _bank(db, amount=INVOICE + 1_459)
    assert (await _link(db, tx, pid, iid)).reconciled_status == "manual"
    assert await _cashouts(db) == [INVOICE]
    assert await db.fetchval("SELECT reconciled_status FROM bank_transactions WHERE id=$1", tx) == "manual"
    await _no_delta_anywhere(db)


async def test_link_credits_only_what_is_left_after_a_part(db):
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    await _link(db, await _bank(db, amount=1_000_000), pid, iid)
    await _link(db, await _bank(db, amount=1_301_459), pid, iid)
    assert await _cashouts(db) == [1_000_000, 1_300_000]


async def test_link_short_of_the_invoice_is_credited_whole(db):
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    await _link(db, await _bank(db, amount=INVOICE - 12_000), pid, iid)
    assert await _cashouts(db) == [INVOICE - 12_000]


@pytest.mark.parametrize("reopen_first", [True, False])
async def test_reopening_a_part_does_not_deduct_the_discarded_fx_twice(db, reopen_first):
    """A (1,000,000) and B (1,301,459, credited 1,300,000). Reopening either and linking it again
    gives back exactly what was written: the standing credits come back to the invoice amount."""
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    a, b = await _bank(db, amount=1_000_000), await _bank(db, amount=1_301_459)
    await _link(db, a, pid, iid)
    await _link(db, b, pid, iid)
    assert sum(await _cashouts(db)) == INVOICE
    first, second = (a, b) if reopen_first else (b, a)
    await reopen_transaction(db, bank_txn_id=first, reopened_by=WHO)
    await _link(db, first, pid, iid)
    assert sum(await _cashouts(db)) == INVOICE
    # still covered: one more rupiah is refused
    out = await _outcome(db, pid, iid, 1)
    assert out.allowed is False
    await reopen_transaction(db, bank_txn_id=second, reopened_by=WHO)
    await _link(db, second, pid, iid)
    assert sum(await _cashouts(db)) == INVOICE


async def test_a_fractional_balance_left_under_one_rupiah_is_covered_not_a_zero_credit(db):
    """Invoice 4,000,000.99 with 4,000,000 credited: 0.99 is left, which rounds down to nothing.
    A positive transfer is refused as covered, never closed with a zero credit."""
    await db.execute("ALTER TABLE invoices ALTER COLUMN amount_idr TYPE NUMERIC(15, 2)")
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    await db.execute("UPDATE invoices SET amount_idr = 4000000.99 WHERE id = $1", iid)
    await _link(db, await _bank(db, amount=4_000_000), pid, iid)
    out = await _outcome(db, pid, iid, 1_459)
    assert (out.allowed, out.excess_idr) == (False, 1_459)
    tx = await _bank(db, amount=1_459)
    with pytest.raises(ReconcileError, match="would exceed"):
        await _link(db, tx, pid, iid)
    assert await _cashouts(db) == [4_000_000]
    assert await db.fetchval("SELECT reconciled_status FROM bank_transactions WHERE id=$1", tx) == "unmatched"


async def test_a_fractional_invoice_first_link_over_face_credits_the_whole_rupiahs(db):
    await db.execute("ALTER TABLE invoices ALTER COLUMN amount_idr TYPE NUMERIC(15, 2)")
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    await db.execute("UPDATE invoices SET amount_idr = 4000000.99 WHERE id = $1", iid)
    await _link(db, await _bank(db, amount=4_001_459), pid, iid)
    assert await _cashouts(db) == [4_000_000]


@pytest.mark.parametrize("more", [1, 1_459, 80_000])
async def test_a_covered_invoice_takes_no_second_link_even_inside_the_band(db, more):
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    await _link(db, await _bank(db, amount=INVOICE), pid, iid)
    out = await _outcome(db, pid, iid, more)
    assert (out.allowed, out.excess_idr) == (False, more)
    tx = await _bank(db, amount=more)
    with pytest.raises(ReconcileError, match="would exceed"):
        await _link(db, tx, pid, iid)
    assert await _cashouts(db) == [INVOICE]


@pytest.mark.parametrize(("over", "allowed"), [(46_000, True), (46_001, False)])
async def test_an_open_invoice_keeps_its_band_above(db, over, allowed) -> None:
    """Innocence: an invoice whose case is not paid keeps the band as before."""
    pid, iid = await _practice(db, "unpaid", amount=INVOICE)
    out = await _outcome(db, pid, iid, INVOICE + over)
    assert out.allowed is allowed


async def test_link_a_short_transfer_beyond_the_band_is_a_part_payment_not_fx(db) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    out = await _outcome(db, pid, iid, INVOICE - 60_000)
    assert (out.allowed, out.fx_idr) == (True, None)


async def test_candidates_count_what_is_already_attached(db) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    await _link(db, await _bank(db, amount=1_000_000), pid, iid)
    # 3_301_459 in all: above the band, refused; the whole-invoice view would have said accepted
    refused = await _outcome(db, pid, iid, 2_301_459)
    assert (refused.allowed, refused.excess_idr, refused.fx_idr) == (False, 955_459, None)
    tx = await _bank(db, amount=2_301_459)
    with pytest.raises(ReconcileError, match="would exceed"):
        await _link(db, tx, pid, iid)
    # 2_301_459 in all: an accepted aggregate difference
    accepted = await _outcome(db, pid, iid, 1_301_459)
    assert (accepted.allowed, accepted.fx_idr, accepted.excess_idr) == (True, 1_459, None)
    await _link(db, await _bank(db, amount=1_301_459), pid, iid)
    await _no_delta_anywhere(db)


@pytest.mark.parametrize(("transfer", "allowed"), [(1_346_000, True), (1_346_001, False)])
async def test_the_aggregate_band_edge(db, transfer, allowed) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    await _link(db, await _bank(db, amount=1_000_000), pid, iid)
    assert (await _outcome(db, pid, iid, transfer)).allowed is allowed


async def test_link_cash_branch_keeps_its_ceiling_and_the_candidate_says_so(db) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    await db.execute(
        "INSERT INTO weekly_cashout (movement_date, direction, type, amount_idr, linked_practice_id,"
        " linked_invoice_id, payment_method, recorded_by)"
        " VALUES ($1, 'in', 'invoice_payment', 1000000, $2, $3, 'cash', $4)",
        date(2026, 6, 20),
        pid,
        iid,
        WHO,
    )
    out = await _outcome(db, pid, iid, 1_301_459)  # the ceiling is 1_300_000: refused
    assert (out.allowed, out.excess_idr, out.fx_idr) == (False, 1_459, None)
    tx = await _bank(db, amount=1_301_459)
    with pytest.raises(ReconcileError, match=f"bank transaction {tx} would exceed"):
        await _link(db, tx, pid, iid)  # the same decision, one helper
    ok = await _outcome(db, pid, iid, 1_300_000)
    assert (ok.allowed, ok.fx_idr) == (True, None)  # no FX in the cash branch


async def _with_pph(db, pph):
    await db.execute("ALTER TABLE invoices ADD COLUMN IF NOT EXISTS pph_expected_idr BIGINT")
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    await db.execute("UPDATE invoices SET pph_expected_idr = $2 WHERE id = $1", iid, pph)
    return pid, iid


@pytest.mark.parametrize(
    ("pph", "transfer", "fx"),
    [
        (46_000, 2_254_000, None),  # the invoice's own withholding: allowed, shown as PPh not FX
        (46_000, 2_254_999, None),  # inside the rounding zone of the net amount
        (30_000, 2_270_000, None),  # a recorded 30_000 withholding
        (30_000, 2_254_000, -46_000),  # not the net of THIS invoice: an FX shortfall
    ],
)
async def test_withholding_is_never_shown_as_fx(db, pph, transfer, fx) -> None:
    pid, iid = await _with_pph(db, pph)
    out = await _outcome(db, pid, iid, transfer)
    assert (out.allowed, out.fx_idr) == (True, fx)
    await _link(db, await _bank(db, amount=transfer), pid, iid)
    await _no_delta_anywhere(db)


async def test_an_aggregate_net_of_withholding_is_not_fx(db) -> None:
    pid, iid = await _with_pph(db, 46_000)
    await _link(db, await _bank(db, amount=1_000_000), pid, iid)
    assert (await _outcome(db, pid, iid, 1_254_000)).fx_idr is None


async def test_a_reopened_link_changes_the_candidate_outcome(db) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    first = await _bank(db, amount=1_000_000)
    await _link(db, first, pid, iid)
    assert (await _outcome(db, pid, iid, 1_301_459)).fx_idr == 1_459
    await reopen_transaction(db, bank_txn_id=first, reopened_by=WHO)
    after = await _outcome(db, pid, iid, 1_301_459)
    assert (after.allowed, after.fx_idr) == (True, None)  # 1_301_459 alone: a part payment
    await _no_delta_anywhere(db)


# ── confirm_payment is untouched: the dialog does the FX work ────────────────────────────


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


async def test_confirm_an_excess_inside_the_band_applied_whole_closes_the_transfer(db) -> None:
    pid, iid = await _practice(db, "unpaid", amount=INVOICE)
    tx = await _bank(db, amount=INVOICE + 1_459)
    result = await _confirm(db, tx, pid, iid, INVOICE + 1_459)
    assert result.status_after == "paid"
    row = await db.fetchval("SELECT reconciled_status FROM bank_transactions WHERE id = $1", tx)
    assert row == "matched"  # nothing stays in the inbox
    await _no_delta_anywhere(db)


async def test_confirm_a_shortfall_inside_the_band_is_paid(db) -> None:
    pid, iid = await _practice(db, "unpaid", amount=INVOICE)
    tx = await _bank(db, amount=INVOICE - 12_000)
    result = await _confirm(db, tx, pid, iid, INVOICE - 12_000)
    assert result.status_after == "paid"
    await _no_delta_anywhere(db)


async def test_confirm_beyond_the_band_is_unchanged(db) -> None:
    pid, iid = await _practice(db, "unpaid", amount=INVOICE)
    short = await _bank(db, amount=INVOICE - 46_001)
    result = await _confirm(db, short, pid, iid, INVOICE - 46_001, status="partial")
    assert result.status_after == "partial"
    pid2, iid2 = await _practice(db, "unpaid", amount=INVOICE)
    over = await _bank(db, amount=INVOICE + 46_001)
    await _confirm(db, over, pid2, iid2, INVOICE)  # only the balance is applied
    status = await db.fetchval("SELECT reconciled_status FROM bank_transactions WHERE id = $1", over)
    assert status == "unmatched"  # the remainder stays in the inbox
    await _no_delta_anywhere(db)
