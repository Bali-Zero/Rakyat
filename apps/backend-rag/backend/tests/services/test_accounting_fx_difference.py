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
    _STANDING_FX_SQL,
    ReconcileError,
    confirm_payment,
    link_outcome,
    link_recorded,
    reopen_transaction,
    undo_confirmation,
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
        " VALUES ($1, 'in', 'invoice_payment', 1000000, $2, $3, 'cash', $4)",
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

# ── withholding wins over FX, on the server too ──────────────────────────────────────────


async def _with_pph(db, pph: int | None):
    await db.execute("ALTER TABLE invoices ADD COLUMN IF NOT EXISTS pph_expected_idr BIGINT")
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    if pph is not None:
        await db.execute("UPDATE invoices SET pph_expected_idr = $2 WHERE id = $1", iid, pph)
    return pid, iid


@pytest.mark.parametrize(
    ("pph", "transfer", "delta"),
    [
        (46_000, 2_254_000, 0),  # the invoice's own withholding: PPh23, never an FX fee
        (46_000, 2_254_999, 0),  # inside the matcher's rounding zone of the net amount
        (None, 2_254_000, 0),  # no withholding recorded: the matcher assumes 2%
        (30_000, 2_270_000, 0),  # a recorded 30_000 withholding
        (30_000, 2_254_000, 46_000),  # not the net of THIS invoice: short by 46_000
    ],
)
async def test_link_gives_withholding_precedence_over_an_fx_fee(db, pph, transfer, delta) -> None:
    pid, iid = await _with_pph(db, pph)
    tx = await _bank(db, amount=transfer)
    await _link(db, tx, pid, iid)
    assert await _fee_deltas(db, tx) == [delta]


# ── the adjustment is cumulative: the standing sum always equals the target ──────────────


async def _standing(db, iid, pid) -> int:
    return int(await db.fetchval(_STANDING_FX_SQL, iid, pid))


async def test_a_link_after_a_confirmation_records_only_the_new_part(db) -> None:
    pid, iid = await _practice(db, "unpaid", amount=INVOICE)
    first = await _bank(db, amount=INVOICE + 1_459)
    await _confirm(db, first, pid, iid, INVOICE + 1_459)
    second = await _bank(db, amount=2_000)
    await _link(db, second, pid, iid)
    assert await _fee_deltas(db, first) == [-1_459]
    assert await _fee_deltas(db, second) == [-2_000]
    assert await _standing(db, iid, pid) == -3_459  # the real excess, once


async def test_two_short_links_leave_the_final_shortfall_only(db) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    first = await _bank(db, amount=2_280_000)
    second = await _bank(db, amount=10_000)
    await _link(db, first, pid, iid)
    await _link(db, second, pid, iid)
    assert await _fee_deltas(db, first) == [20_000]
    assert await _fee_deltas(db, second) == [-10_000]
    assert await _standing(db, iid, pid) == 10_000


async def test_a_receipt_that_closes_the_gap_writes_the_reversing_amount(db) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    await _link(db, await _bank(db, amount=2_280_000), pid, iid)
    last = await _bank(db, amount=20_000)
    await _link(db, last, pid, iid)
    assert await _fee_deltas(db, last) == [-20_000]
    assert await _standing(db, iid, pid) == 0


async def test_a_confirmation_after_a_link_is_cumulative_too(db) -> None:
    pid, iid = await _practice(db, "unpaid", amount=INVOICE)
    await db.execute("UPDATE practices SET payment_status = 'paid' WHERE id = $1", pid)
    await _link(db, await _bank(db, amount=INVOICE + 1_459), pid, iid)
    again = await _bank(db, amount=2_000)
    await _confirm(db, again, pid, iid, 2_000)
    assert await _fee_deltas(db, again) == [-2_000]
    assert await _standing(db, iid, pid) == -3_459


async def test_a_reopened_link_stops_counting_and_the_next_link_starts_again(db) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    tx = await _bank(db, amount=INVOICE + 1_459)
    await _link(db, tx, pid, iid)
    assert await _standing(db, iid, pid) == -1_459
    await reopen_transaction(db, bank_txn_id=tx, reopened_by=WHO)
    assert await _standing(db, iid, pid) == 0
    await _link(db, tx, pid, iid)
    assert await _fee_deltas(db, tx) == [-1_459, 0, -1_459]  # link, reopen, link again
    assert await _standing(db, iid, pid) == -1_459


async def test_an_undone_confirmation_stops_counting(db) -> None:
    pid, iid = await _practice(db, "unpaid", amount=INVOICE)
    tx = await _bank(db, amount=INVOICE + 1_459)
    await _confirm(db, tx, pid, iid, INVOICE + 1_459)
    assert await _standing(db, iid, pid) == -1_459
    await undo_confirmation(db, bank_txn_id=tx, undone_by=WHO)
    assert await _standing(db, iid, pid) == 0
    await db.execute("UPDATE practices SET payment_status = 'paid' WHERE id = $1", pid)
    other = await _bank(db, amount=INVOICE + 2_000)
    await _link(db, other, pid, iid)
    assert await _fee_deltas(db, other) == [-2_000]
    assert await _standing(db, iid, pid) == -2_000


# ── the outcome the candidate list shows is the one link_recorded applies ────────────────


@pytest.mark.parametrize(
    ("transfer", "allowed", "gap"),
    [
        (2_301_459, False, -1_001_459),  # 1_000_000 already attached: above the band
        (1_301_459, True, -1_459),  # an accepted aggregate difference
        (1_300_000, True, 0),
        (1_346_000, True, -46_000),  # the edge of the band
        (1_346_001, False, -46_001),
    ],
)
async def test_the_candidate_outcome_counts_what_is_already_attached(
    db, transfer, allowed, gap
) -> None:
    pid, iid = await _practice(db, "paid", amount=INVOICE)
    await _link(db, await _bank(db, amount=1_000_000), pid, iid)
    outcome = await link_outcome(db, invoice_id=iid, practice_id=pid, transfer_idr=transfer)
    assert (outcome.allowed, outcome.gap_idr) == (allowed, gap)
    tx = await _bank(db, amount=transfer)
    if allowed:
        await _link(db, tx, pid, iid)
    else:
        with pytest.raises(ReconcileError, match="would exceed"):
            await _link(db, tx, pid, iid)
