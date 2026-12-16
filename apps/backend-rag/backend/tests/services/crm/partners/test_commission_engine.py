# tests/services/crm/partners/test_commission_engine.py
"""
Commission engine integration tests.

All tests use the db_conn fixture (real asyncpg connection with partner
tables + system_settings + practices stub).
See conftest.py for fixture definitions — CATA-1 fix: practices is the real
production table. The 4 columns required by CommissionEngine are confirmed
from migration 075 trigger payload.

CRIT-7: _WITHHOLDING_RATES dict removed. Rates now resolved from system_settings
at accrual time via _get_withholding_rate() / _system_setting_decimal().
conftest _SCHEMA_SQL seeds the 3 new keys (pph21=2.5, pph23=2.0, surcharge=20).
"""

import asyncio
import logging
import os
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace

import asyncpg
import pytest

from backend.services.crm.partners.commission_engine import CommissionEngine


@pytest.fixture
async def engine(db_conn):
    return CommissionEngine(db_conn)


# ---------------------------------------------------------------------------
# 1. Accrual creates row with correct math and cooling-off timestamp
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_accrue_creates_accrued_row_with_cooling_off(
    engine, partner_factory, practice_factory, referral_factory, db_conn
):
    # CRIT-7: partner needs NPWP to avoid the no-NPWP surcharge.
    # Without NPWP: 2.0 + 0.4 = 2.4%. With NPWP: 2.0% as expected.
    p = await partner_factory(
        default_commission_value=Decimal("10.0"),
        tax_withholding_category="pph23",
    )
    await db_conn.execute("UPDATE partners SET npwp = '01.234.567.8-901.000' WHERE id = $1", p.id)
    proc = await practice_factory(
        actual_price=Decimal("10000000"),
        status="completed",
        payment_status="paid",
    )
    await referral_factory(partner_id=p.id, practice_id=proc.id)

    await engine.accrue_from_practice(proc.id, p.id)

    commissions = await engine.repo.list_commissions_for_partner(p.id)
    assert len(commissions) == 1
    c = commissions[0]
    assert c.status == "accrued"
    assert c.base_amount_idr == Decimal("10000000")
    assert c.gross_amount_idr == Decimal("1000000")
    assert c.withholding_category == "pph23"
    assert c.withholding_rate == Decimal("2.0")
    assert c.withholding_amount_idr == Decimal("20000")
    assert c.net_amount_idr == Decimal("980000")
    assert c.eligible_for_approval_at > c.accrued_at


# ---------------------------------------------------------------------------
# 2. Accrual is idempotent via idempotency_key
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_accrue_is_idempotent_via_key(
    engine, partner_factory, practice_factory, referral_factory
):
    p = await partner_factory()
    proc = await practice_factory(
        actual_price=Decimal("10000000"), status="completed", payment_status="paid"
    )
    await referral_factory(partner_id=p.id, practice_id=proc.id)

    await engine.accrue_from_practice(proc.id, p.id)
    await engine.accrue_from_practice(proc.id, p.id)  # second call: no-op

    commissions = await engine.repo.list_commissions_for_partner(p.id)
    assert len(commissions) == 1


# ---------------------------------------------------------------------------
# 3. approve() is blocked before cooling-off window expires
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_approve_blocked_before_cooling_off(
    engine, partner_factory, practice_factory, referral_factory, admin
):
    p = await partner_factory(tax_withholding_category="exempt")
    await engine.repo.activate_partner(p.id)
    proc = await practice_factory(
        actual_price=Decimal("10000000"), status="completed", payment_status="paid"
    )
    await referral_factory(partner_id=p.id, practice_id=proc.id)

    await engine.accrue_from_practice(proc.id, p.id)
    c = (await engine.repo.list_commissions_for_partner(p.id))[0]

    with pytest.raises(ValueError, match="cooling-off"):
        await engine.approve(c.id, actor=admin)


# ---------------------------------------------------------------------------
# 4. approve() is blocked when withholding_category is 'tbd'
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_approve_blocked_when_withholding_tbd(
    engine, partner_factory, practice_factory, referral_factory, admin, db_conn
):
    p = await partner_factory(tax_withholding_category="tbd")
    await engine.repo.activate_partner(p.id)
    proc = await practice_factory(
        actual_price=Decimal("10000000"), status="completed", payment_status="paid"
    )
    await referral_factory(partner_id=p.id, practice_id=proc.id)

    await engine.accrue_from_practice(proc.id, p.id)
    c = (await engine.repo.list_commissions_for_partner(p.id))[0]

    # Simulate cooling-off elapsed
    await db_conn.execute(
        "UPDATE partner_commissions SET eligible_for_approval_at = now() - interval '1 day' "
        "WHERE id = $1",
        c.id,
    )
    with pytest.raises(ValueError, match="withholding.*tbd"):
        await engine.approve(c.id, actor=admin)


# ---------------------------------------------------------------------------
# 5. Flat commission type: gross = fixed amount, no percentage of base
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_flat_commission_type(engine, partner_factory, practice_factory, referral_factory):
    p = await partner_factory(
        default_commission_type="flat",
        default_commission_value=Decimal("500000"),
        tax_withholding_category="exempt",
    )
    proc = await practice_factory(
        actual_price=Decimal("10000000"),
        status="completed",
        payment_status="paid",
    )
    await referral_factory(partner_id=p.id, practice_id=proc.id)

    await engine.accrue_from_practice(proc.id, p.id)
    c = (await engine.repo.list_commissions_for_partner(p.id))[0]

    assert c.gross_amount_idr == Decimal("500000")
    assert c.withholding_amount_idr == Decimal("0")
    assert c.net_amount_idr == Decimal("500000")


# ---------------------------------------------------------------------------
# 6. clawback() inserts negative row with FK to original
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_clawback_inserts_negative_row_with_fk(engine, partner_factory, admin):
    p = await partner_factory(tax_withholding_category="pph23")
    orig = await engine.repo.insert_commission(
        partner_id=p.id,
        entry_type="accrual",
        base_amount_idr=Decimal("10000000"),
        commission_type_snapshot="percentage",
        commission_value_snapshot=Decimal("10.0"),
        gross_amount_idr=Decimal("1000000"),
        net_amount_idr=Decimal("980000"),
        status="paid",
        idempotency_key="manual-1",
    )
    cb = await engine.clawback(orig, actor=admin, reason="client refunded 2026-05-01")
    cb_row = await engine.repo.get_commission(cb)

    assert cb_row.entry_type == "clawback"
    assert cb_row.net_amount_idr == Decimal("-980000")
    assert cb_row.related_commission_id == orig
    assert cb_row.status == "clawback_pending"


# ---------------------------------------------------------------------------
# 7. clawback() auto-waives when amount < auto-writeoff threshold
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_clawback_auto_writeoff_threshold(engine, partner_factory, admin, db_conn):
    # Set threshold to 1M IDR
    await db_conn.execute(
        "UPDATE system_settings SET value = '1000000' "
        "WHERE key = 'partner_clawback_auto_writeoff_idr'"
    )
    p = await partner_factory()
    orig = await engine.repo.insert_commission(
        partner_id=p.id,
        entry_type="accrual",
        base_amount_idr=Decimal("5000000"),
        commission_type_snapshot="percentage",
        commission_value_snapshot=Decimal("10.0"),
        gross_amount_idr=Decimal("500000"),
        net_amount_idr=Decimal("500000"),
        status="paid",
        idempotency_key="manual-wo",
    )
    cb = await engine.clawback(orig, actor=admin, reason="tiny")
    row = await engine.repo.get_commission(cb)
    assert row.status == "waived"  # auto-writeoff


# ---------------------------------------------------------------------------
# 8. approve() offsets oldest pending clawback and reduces net
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_approve_offsets_oldest_pending_clawback(engine, partner_factory, admin, db_conn):
    p = await partner_factory(tax_withholding_category="exempt")
    await engine.repo.activate_partner(p.id)

    # 1) Existing pending clawback: -300k
    cb = await engine.repo.insert_commission(
        partner_id=p.id,
        entry_type="clawback",
        base_amount_idr=Decimal("3000000"),
        commission_type_snapshot="percentage",
        commission_value_snapshot=Decimal("10.0"),
        gross_amount_idr=Decimal("-300000"),
        net_amount_idr=Decimal("-300000"),
        status="clawback_pending",
        idempotency_key="cb-1",
    )

    # 2) New accrual: 500k eligible now.
    # withholding_category must be 'exempt' (matching the partner) so that
    # approve() is not blocked by the 'tbd' gate.
    new = await engine.repo.insert_commission(
        partner_id=p.id,
        entry_type="accrual",
        base_amount_idr=Decimal("5000000"),
        commission_type_snapshot="percentage",
        commission_value_snapshot=Decimal("10.0"),
        gross_amount_idr=Decimal("500000"),
        net_amount_idr=Decimal("500000"),
        withholding_category="exempt",
        status="accrued",
        idempotency_key="new-1",
    )
    await db_conn.execute(
        "UPDATE partner_commissions SET eligible_for_approval_at = now() - interval '1 day' "
        "WHERE id = $1",
        new,
    )

    await engine.approve(new, actor=admin)

    cb_row = await engine.repo.get_commission(cb)
    new_row = await engine.repo.get_commission(new)

    assert cb_row.status == "offset_applied"
    assert new_row.status == "approved"
    assert new_row.net_amount_idr == Decimal("200000")  # 500k - 300k


# ---------------------------------------------------------------------------
# 9. update_commission_status detects concurrent change (CRIT-1)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_commission_status_detects_concurrent_change(engine, partner_factory, db_conn):
    """CRIT-1: update_commission_status raises RuntimeError when a concurrent
    writer transitions the commission between our read and our UPDATE.

    Simulates: repo reads status='accrued', then a concurrent process
    transitions the commission to 'approved' before our UPDATE fires.
    The WHERE status='accrued' clause returns 0 rows → RuntimeError.
    """
    p = await partner_factory(tax_withholding_category="exempt")
    cid = await engine.repo.insert_commission(
        partner_id=p.id,
        entry_type="accrual",
        base_amount_idr=Decimal("10000"),
        commission_type_snapshot="percentage",
        commission_value_snapshot=Decimal("10.0"),
        gross_amount_idr=Decimal("1000"),
        net_amount_idr=Decimal("1000"),
        idempotency_key="test-concurrent-guard",
    )
    # Simulate a concurrent writer that already transitioned to 'approved'.
    # We bypass update_commission_status to do a raw UPDATE (simulating another
    # connection that won the race).
    await db_conn.execute(
        "UPDATE partner_commissions SET status = 'approved', approved_at = now() WHERE id = $1",
        cid,
    )
    # Now call update_commission_status with the stale old status ('accrued').
    # The FSM check: 'approved' → 'approved' is NOT in _ALLOWED_TRANSITIONS,
    # so ValueError fires first. Either ValueError or RuntimeError is acceptable
    # — the point is that it must NOT silently succeed.
    with pytest.raises((ValueError, RuntimeError)):
        await engine.repo.update_commission_status(cid, "approved")


# ---------------------------------------------------------------------------
# CRIT-7: Withholding rates from system_settings + no-NPWP surcharge
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_accrue_uses_pph23_rate_from_system_settings(
    engine, partner_factory, practice_factory, referral_factory
):
    """Default pph23 rate in settings is 2.0%. Partner HAS NPWP — no surcharge."""
    p = await partner_factory(
        tax_withholding_category="pph23",
        default_commission_value=Decimal("10.0"),
    )
    # Give the partner an NPWP so no surcharge applies.
    await engine.repo.conn.execute(
        "UPDATE partners SET npwp = '01.234.567.8-901.000' WHERE id = $1", p.id
    )
    proc = await practice_factory(
        actual_price=Decimal("10000000"),
        status="completed",
        payment_status="paid",
    )
    await referral_factory(partner_id=p.id, practice_id=proc.id)

    cid = await engine.accrue_from_practice(proc.id, p.id)
    assert cid is not None
    c = await engine.repo.get_commission(cid)

    # gross = 10M * 10% = 1M; withholding rate = 2.0%; withholding = 20k; net = 980k
    assert c.withholding_rate == Decimal("2.0")
    assert c.withholding_amount_idr == Decimal("20000")
    assert c.net_amount_idr == Decimal("980000")


@pytest.mark.asyncio
async def test_accrue_applies_no_npwp_surcharge_on_pph21(
    engine, partner_factory, practice_factory, referral_factory
):
    """Partner pph21 WITHOUT NPWP → 2.5% + 20% surcharge of base = 3.0% effective."""
    p = await partner_factory(
        tax_withholding_category="pph21",
        default_commission_value=Decimal("10.0"),
    )
    # Explicitly ensure npwp is NULL (factory default; just making the intent clear).
    await engine.repo.conn.execute("UPDATE partners SET npwp = NULL WHERE id = $1", p.id)
    proc = await practice_factory(
        actual_price=Decimal("10000000"),
        status="completed",
        payment_status="paid",
    )
    await referral_factory(partner_id=p.id, practice_id=proc.id)

    cid = await engine.accrue_from_practice(proc.id, p.id)
    assert cid is not None
    c = await engine.repo.get_commission(cid)

    # effective = 2.5 + (2.5 * 20 / 100) = 2.5 + 0.5 = 3.0%
    # gross = 10M * 10% = 1M; withholding = 1M * 3% / 100 = 30k
    assert c.withholding_rate == Decimal("3.0")
    assert c.withholding_amount_idr == Decimal("30000")


@pytest.mark.asyncio
async def test_accrue_reads_rate_from_updated_system_setting(
    engine, partner_factory, practice_factory, referral_factory, db_conn
):
    """Admin changes pph23 rate mid-flight — next accrual picks up the new rate."""
    # Change pph23 rate from 2.0 to 1.5
    await db_conn.execute(
        "UPDATE system_settings SET value = '1.5' WHERE key = 'partner_withholding_rate_pph23'"
    )
    p = await partner_factory(
        tax_withholding_category="pph23",
        default_commission_value=Decimal("10.0"),
    )
    # Partner has NPWP → no surcharge
    await db_conn.execute("UPDATE partners SET npwp = '99.999.999.9-999.000' WHERE id = $1", p.id)
    proc = await practice_factory(
        actual_price=Decimal("10000000"),
        status="completed",
        payment_status="paid",
    )
    await referral_factory(partner_id=p.id, practice_id=proc.id)

    cid = await engine.accrue_from_practice(proc.id, p.id)
    assert cid is not None
    c = await engine.repo.get_commission(cid)

    # Rate should be 1.5% (the updated value, not the default 2.0%)
    assert c.withholding_rate == Decimal("1.5")
    # gross = 1M; withholding = 1M * 1.5 / 100 = 15k
    assert c.withholding_amount_idr == Decimal("15000")


# ---------------------------------------------------------------------------
# 10. Q7 (2026-12-15): approve() and mark_paid() require an active partner
# ---------------------------------------------------------------------------


class _GateConn:
    def __init__(self, events: list[str], partner_status: str) -> None:
        self.events = events
        self.partner_status = partner_status

    @asynccontextmanager
    async def transaction(self):
        self.events.append("begin")
        try:
            yield
        except BaseException:
            self.events.append("rollback")
            raise
        self.events.append("commit")

    async def fetchrow(self, sql, *args):
        assert "FROM partners WHERE id = $1 FOR UPDATE" in sql
        self.events.append("lock_partner")
        return {"onboarding_status": self.partner_status}


class _GateRepo:
    def __init__(self, events: list[str], status: str) -> None:
        self.events = events
        self.status_updates: list[tuple] = []
        self.row = SimpleNamespace(
            id=uuid.uuid4(),
            partner_id=uuid.uuid4(),
            status=status,
            eligible_for_approval_at=datetime.now(timezone.utc) - timedelta(days=1),
            withholding_category="pph23",
            net_amount_idr=Decimal("1000000"),
        )

    async def get_commission(self, commission_id):
        self.events.append("read_commission")
        return self.row

    async def get_commission_for_update(self, commission_id):
        self.events.append("lock_commission")
        return self.row

    async def list_pending_clawbacks(self, partner_id):
        self.events.append("list_clawbacks")
        return []

    async def update_commission_status(self, commission_id, new_status, **kwargs):
        self.events.append("update_status")
        self.status_updates.append((commission_id, new_status, kwargs))


def _gate_engine(partner_status: str, commission_status: str):
    events: list[str] = []
    engine = CommissionEngine(_GateConn(events, partner_status))
    repo = _GateRepo(events, commission_status)
    engine.repo = repo
    return engine, repo, events


@pytest.mark.asyncio
@pytest.mark.parametrize("partner_status", ["inactive", "pending_approval"])
@pytest.mark.parametrize("transition", ["approve", "mark_paid"])
async def test_non_active_partner_is_refused_inside_transaction_without_writes(
    partner_status, transition
):
    commission_status = "accrued" if transition == "approve" else "approved"
    engine, repo, events = _gate_engine(partner_status, commission_status)

    with pytest.raises(ValueError, match="partner_not_active"):
        if transition == "approve":
            await engine.approve(repo.row.id, actor="admin@test.invalid")
        else:
            await engine.mark_paid(
                repo.row.id,
                actor="admin@test.invalid",
                paid_via="BCA transfer",
                payment_reference="TX-Q7-UNIT",
            )

    assert repo.status_updates == []
    assert events == ["begin", "lock_commission", "lock_partner", "rollback"]


@pytest.mark.asyncio
@pytest.mark.parametrize("transition", ["approve", "mark_paid"])
async def test_active_partner_locks_commission_then_partner_inside_one_transaction(transition):
    commission_status = "accrued" if transition == "approve" else "approved"
    engine, repo, events = _gate_engine("active", commission_status)

    if transition == "approve":
        await engine.approve(repo.row.id, actor="admin@test.invalid")
    else:
        await engine.mark_paid(
            repo.row.id,
            actor="admin@test.invalid",
            paid_via="BCA transfer",
            payment_reference="TX-Q7-UNIT",
        )

    assert [u[1] for u in repo.status_updates] == [
        "approved" if transition == "approve" else "paid"
    ]
    expected = ["begin", "lock_commission", "lock_partner"]
    if transition == "approve":
        expected.append("list_clawbacks")
    expected += ["update_status", "commit"]
    assert events == expected


async def _accrued_for_partner(
    engine,
    partner_factory,
    practice_factory,
    referral_factory,
    db_conn,
    *,
    onboarding_status: str,
):
    p = await partner_factory(
        default_commission_value=Decimal("10.0"),
        tax_withholding_category="pph23",
    )
    await db_conn.execute(
        "UPDATE partners SET onboarding_status = $2, npwp = '01.234.567.8-901.000' WHERE id = $1",
        p.id,
        onboarding_status,
    )
    proc = await practice_factory(
        actual_price=Decimal("10000000"), status="completed", payment_status="paid"
    )
    await referral_factory(partner_id=p.id, practice_id=proc.id)
    cid = await engine.accrue_from_practice(proc.id, p.id)
    assert cid is not None
    await db_conn.execute(
        "UPDATE partner_commissions SET eligible_for_approval_at = now() - interval '1 day' "
        "WHERE id = $1",
        cid,
    )
    return p, cid


@pytest.mark.asyncio
@pytest.mark.parametrize("onboarding_status", ["inactive", "pending_approval"])
async def test_accrual_still_accrues_for_non_active_partner(
    engine, partner_factory, practice_factory, referral_factory, db_conn, onboarding_status
):
    _, cid = await _accrued_for_partner(
        engine,
        partner_factory,
        practice_factory,
        referral_factory,
        db_conn,
        onboarding_status=onboarding_status,
    )
    row = await engine.repo.get_commission(cid)
    assert row.status == "accrued"
    assert row.gross_amount_idr == Decimal("1000000")
    assert row.withholding_amount_idr == Decimal("20000")
    assert row.net_amount_idr == Decimal("980000")


@pytest.mark.asyncio
@pytest.mark.parametrize("onboarding_status", ["inactive", "pending_approval"])
async def test_approve_refuses_non_active_partner_and_leaves_row_unchanged(
    engine, partner_factory, practice_factory, referral_factory, db_conn, admin, onboarding_status
):
    _, cid = await _accrued_for_partner(
        engine,
        partner_factory,
        practice_factory,
        referral_factory,
        db_conn,
        onboarding_status=onboarding_status,
    )
    before = await engine.repo.get_commission(cid)

    with pytest.raises(ValueError, match="partner_not_active"):
        await engine.approve(cid, actor=admin)

    after = await engine.repo.get_commission(cid)
    assert after == before
    assert after.status == "accrued"
    assert after.approved_at is None
    assert after.approved_by is None


@pytest.mark.asyncio
@pytest.mark.parametrize("onboarding_status", ["inactive", "pending_approval"])
async def test_mark_paid_refuses_non_active_partner_and_leaves_row_unchanged(
    engine, partner_factory, practice_factory, referral_factory, db_conn, admin, onboarding_status
):
    p, cid = await _accrued_for_partner(
        engine,
        partner_factory,
        practice_factory,
        referral_factory,
        db_conn,
        onboarding_status="active",
    )
    await engine.approve(cid, actor=admin)
    await db_conn.execute(
        "UPDATE partners SET onboarding_status = $2 WHERE id = $1", p.id, onboarding_status
    )
    before = await engine.repo.get_commission(cid)
    assert before.status == "approved"

    with pytest.raises(ValueError, match="partner_not_active"):
        await engine.mark_paid(
            cid,
            actor=admin,
            paid_via="BCA transfer",
            payment_reference="TX-Q7-REFUSED",
        )

    after = await engine.repo.get_commission(cid)
    assert after == before
    assert after.status == "approved"
    assert after.paid_at is None
    assert after.paid_by is None
    assert after.paid_via is None
    assert after.payment_reference is None


@pytest.mark.asyncio
async def test_deactivated_partner_after_approval_cannot_be_paid(
    engine, partner_factory, practice_factory, referral_factory, db_conn, admin
):
    p, cid = await _accrued_for_partner(
        engine,
        partner_factory,
        practice_factory,
        referral_factory,
        db_conn,
        onboarding_status="active",
    )
    await engine.approve(cid, actor=admin)
    await engine.repo.deactivate_partner(p.id)
    assert (await engine.repo.get_partner(p.id)).onboarding_status == "inactive"
    before = await engine.repo.get_commission(cid)

    with pytest.raises(ValueError, match="partner_not_active"):
        await engine.mark_paid(
            cid,
            actor=admin,
            paid_via="BCA transfer",
            payment_reference="TX-Q7-DEACTIVATED",
        )

    after = await engine.repo.get_commission(cid)
    assert after == before
    assert after.status == "approved"


@pytest.mark.asyncio
async def test_active_partner_approve_then_mark_paid_succeeds(
    engine, partner_factory, practice_factory, referral_factory, db_conn, admin
):
    _, cid = await _accrued_for_partner(
        engine,
        partner_factory,
        practice_factory,
        referral_factory,
        db_conn,
        onboarding_status="active",
    )

    await engine.approve(cid, actor=admin)
    approved = await engine.repo.get_commission(cid)
    assert approved.status == "approved"
    assert approved.approved_by == admin
    assert approved.approved_at is not None
    assert approved.net_amount_idr == Decimal("980000")

    await engine.mark_paid(
        cid,
        actor=admin,
        paid_via="BCA transfer",
        payment_reference="TX-Q7-ACTIVE",
        payment_proof_url="https://example.invalid/proof.pdf",
        receipt_type="kwitansi",
        receipt_file_url="https://example.invalid/receipt.pdf",
    )
    paid = await engine.repo.get_commission(cid)
    assert paid.status == "paid"
    assert paid.paid_by == admin
    assert paid.paid_at is not None
    assert paid.paid_via == "BCA transfer"
    assert paid.payment_reference == "TX-Q7-ACTIVE"
    assert paid.payment_proof_url == "https://example.invalid/proof.pdf"
    assert paid.receipt_type == "kwitansi"
    assert paid.receipt_file_url == "https://example.invalid/receipt.pdf"
    assert paid.net_amount_idr == Decimal("980000")


@pytest.mark.asyncio
@pytest.mark.parametrize("transition", ["approve", "mark_paid"])
async def test_concurrent_deactivate_serializes_with_approve_and_mark_paid(
    engine, partner_factory, practice_factory, referral_factory, db_conn, admin, transition
):
    """An uncommitted partner UPDATE (deactivate) holds the partners row lock: the
    transition must wait on it (SELECT ... FOR UPDATE) and then refuse once it commits."""
    p, cid = await _accrued_for_partner(
        engine,
        partner_factory,
        practice_factory,
        referral_factory,
        db_conn,
        onboarding_status="active",
    )
    if transition == "mark_paid":
        await engine.approve(cid, actor=admin)

    search_path = await db_conn.fetchval("SHOW search_path")
    backend_pid = await db_conn.fetchval("SELECT pg_backend_pid()")
    other = await asyncpg.connect(
        os.environ.get("TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test")
    )
    await other.execute(f"SET search_path TO {search_path}")
    tx = other.transaction()
    await tx.start()
    committed = False
    task = None
    try:
        await other.execute(
            "UPDATE partners SET onboarding_status = 'inactive' WHERE id = $1", p.id
        )
        if transition == "approve":
            task = asyncio.create_task(engine.approve(cid, actor=admin))
        else:
            task = asyncio.create_task(
                engine.mark_paid(
                    cid,
                    actor=admin,
                    paid_via="BCA transfer",
                    payment_reference="TX-Q7-LOCK",
                )
            )
        waiting = 0
        for _ in range(500):  # bounded poll: 5 s
            waiting = await other.fetchval(
                "SELECT count(*) FROM pg_locks WHERE pid = $1 AND NOT granted", backend_pid
            )
            if waiting:
                break
            await asyncio.sleep(0.01)
        assert waiting, f"{transition} did not wait on the partner row lock"
        await tx.commit()
        committed = True
        with pytest.raises(ValueError, match="partner_not_active"):
            await asyncio.wait_for(task, timeout=10)
    finally:
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        if not committed:
            await tx.rollback()
        await other.close()

    row = await engine.repo.get_commission(cid)
    assert row.status == ("accrued" if transition == "approve" else "approved")
    assert row.approved_by == (None if transition == "approve" else admin)
    assert row.paid_at is None


# ---------------------------------------------------------------------------
# 11. Q8 (2026-12-15): a 'tbd' commission is recomputed at approval
# ---------------------------------------------------------------------------

_TBD_ERROR = "^withholding category is tbd — set pph21\\|pph23\\|exempt first$"


async def _tbd_accrued_for_partner(
    engine,
    partner_factory,
    practice_factory,
    referral_factory,
    db_conn,
    *,
    actual_price: Decimal = Decimal("10000500"),
    default_commission_type: str = "percentage",
    default_commission_value: Decimal = Decimal("10.0"),
):
    """Accrue a commission while the partner's withholding category is 'tbd'."""
    p = await partner_factory(
        default_commission_type=default_commission_type,
        default_commission_value=default_commission_value,
        tax_withholding_category="tbd",
    )
    await engine.repo.activate_partner(p.id)
    proc = await practice_factory(
        actual_price=actual_price, status="completed", payment_status="paid"
    )
    await referral_factory(partner_id=p.id, practice_id=proc.id)
    cid = await engine.accrue_from_practice(proc.id, p.id)
    assert cid is not None
    await db_conn.execute(
        "UPDATE partner_commissions SET eligible_for_approval_at = now() - interval '1 day' "
        "WHERE id = $1",
        cid,
    )
    return p, cid


@pytest.mark.asyncio
@pytest.mark.parametrize("new_category", ["pph21", "pph23", "exempt"])
@pytest.mark.parametrize("with_npwp", [True, False], ids=["with-npwp", "no-npwp"])
async def test_approve_recomputes_tbd_from_current_partner_tax_profile(
    engine,
    partner_factory,
    practice_factory,
    referral_factory,
    db_conn,
    admin,
    caplog,
    new_category,
    with_npwp,
):
    gross = Decimal("1000050")
    p, cid = await _tbd_accrued_for_partner(
        engine, partner_factory, practice_factory, referral_factory, db_conn
    )
    before = await engine.repo.get_commission(cid)
    assert before.withholding_category == "tbd"
    assert before.gross_amount_idr == gross
    assert before.withholding_amount_idr == Decimal("0")
    assert before.net_amount_idr == gross

    npwp = "01.234.567.8-901.000" if with_npwp else None
    await db_conn.execute(
        "UPDATE partners SET tax_withholding_category = $2, npwp = $3 WHERE id = $1",
        p.id,
        new_category,
        npwp,
    )

    # What accrual itself computes now for the same partner and the same gross.
    reference_proc = await practice_factory(
        actual_price=Decimal("10000500"), status="completed", payment_status="paid"
    )
    await referral_factory(partner_id=p.id, practice_id=reference_proc.id)
    reference_id = await engine.accrue_from_practice(reference_proc.id, p.id)
    reference = await engine.repo.get_commission(reference_id)
    assert reference.withholding_category == new_category
    assert reference.gross_amount_idr == gross

    caplog.clear()
    with caplog.at_level(logging.INFO, logger="backend.services.crm.partners.commission_engine"):
        await engine.approve(cid, actor=admin)

    after = await engine.repo.get_commission(cid)
    assert after.status == "approved"
    assert after.approved_by == admin
    assert after.withholding_category == new_category
    assert after.withholding_rate == reference.withholding_rate
    assert after.withholding_amount_idr == reference.withholding_amount_idr
    assert after.net_amount_idr == reference.net_amount_idr
    assert after.gross_amount_idr == gross

    expected_rate = {
        "pph21": Decimal("2.5") if with_npwp else Decimal("3.0"),
        "pph23": Decimal("2.0") if with_npwp else Decimal("2.4"),
        "exempt": Decimal("0"),
    }[new_category]
    expected_withholding = (gross * expected_rate / Decimal("100")).quantize(Decimal("1"))
    assert after.withholding_rate == expected_rate
    assert after.withholding_amount_idr == expected_withholding
    assert after.net_amount_idr == gross - expected_withholding

    audits = await engine.repo.list_audit_for_partner(p.id)
    assert len(audits) == 1
    entry = audits[0]
    assert entry.action == "commission_withholding_recomputed"
    assert entry.actor_user_id == admin
    assert entry.reason == "recomputed at approval (tbd)"
    assert entry.before_json == {
        "commission_id": str(cid),
        "withholding_category": "tbd",
        "withholding_rate": str(before.withholding_rate),
        "withholding_amount_idr": str(before.withholding_amount_idr),
        "net_amount_idr": str(before.net_amount_idr),
    }
    assert entry.after_json["commission_id"] == str(cid)
    assert entry.after_json["withholding_category"] == new_category
    assert Decimal(entry.after_json["withholding_rate"]) == expected_rate
    assert Decimal(entry.after_json["withholding_amount_idr"]) == expected_withholding
    assert Decimal(entry.after_json["net_amount_idr"]) == gross - expected_withholding

    recompute_lines = [r.getMessage() for r in caplog.records if "recomputed" in r.getMessage()]
    assert len(recompute_lines) == 1
    assert str(cid) in recompute_lines[0]
    assert str(p.id) in recompute_lines[0]
    assert "1000050" not in recompute_lines[0]
    assert "@" not in recompute_lines[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "commission_type,commission_value,actual_price,new_category,expected_rate,"
    "expected_gross,expected_withholding,expected_net",
    [
        pytest.param(
            "percentage",
            Decimal("10"),
            Decimal("10000200.04"),
            "pph21",
            Decimal("2.5"),
            Decimal("1000020.00"),
            Decimal("25001.00"),
            Decimal("975019.00"),
            id="reviewer-10pct-pph21-npwp",
        ),
        pytest.param(
            "flat",
            Decimal("1000020.0040"),
            Decimal("5000000"),
            "pph21",
            Decimal("2.5"),
            Decimal("1000020.00"),
            Decimal("25001.00"),
            Decimal("975019.00"),
            id="flat-sub-cent-pph21-npwp",
        ),
        pytest.param(
            "percentage",
            Decimal("10"),
            Decimal("10000250.01"),
            "pph23",
            Decimal("2.0"),
            Decimal("1000025.00"),
            Decimal("20001.00"),
            Decimal("980024.00"),
            id="10pct-pph23-npwp-half-even-boundary",
        ),
    ],
)
async def test_approve_tbd_recompute_matches_accrual_on_fractional_gross(
    engine,
    partner_factory,
    practice_factory,
    referral_factory,
    db_conn,
    admin,
    commission_type,
    commission_value,
    actual_price,
    new_category,
    expected_rate,
    expected_gross,
    expected_withholding,
    expected_net,
):
    p, cid = await _tbd_accrued_for_partner(
        engine,
        partner_factory,
        practice_factory,
        referral_factory,
        db_conn,
        actual_price=actual_price,
        default_commission_type=commission_type,
        default_commission_value=commission_value,
    )
    before = await engine.repo.get_commission(cid)
    assert before.withholding_category == "tbd"
    assert before.base_amount_idr == actual_price
    assert before.commission_type_snapshot == commission_type
    assert before.commission_value_snapshot == commission_value
    assert before.gross_amount_idr == expected_gross
    assert before.withholding_amount_idr == Decimal("0")

    await db_conn.execute(
        "UPDATE partners SET tax_withholding_category = $2, npwp = $3 WHERE id = $1",
        p.id,
        new_category,
        "01.234.567.8-901.000",
    )

    reference_proc = await practice_factory(
        actual_price=actual_price, status="completed", payment_status="paid"
    )
    await referral_factory(partner_id=p.id, practice_id=reference_proc.id)
    reference_id = await engine.accrue_from_practice(reference_proc.id, p.id)
    reference = await engine.repo.get_commission(reference_id)
    assert reference.gross_amount_idr == expected_gross
    assert reference.withholding_rate == expected_rate
    assert reference.withholding_amount_idr == expected_withholding
    assert reference.net_amount_idr == expected_net

    await engine.approve(cid, actor=admin)

    after = await engine.repo.get_commission(cid)
    assert after.status == "approved"
    assert after.withholding_category == new_category
    assert after.withholding_rate == reference.withholding_rate
    assert after.withholding_amount_idr == reference.withholding_amount_idr
    assert after.net_amount_idr == reference.net_amount_idr
    assert after.gross_amount_idr == expected_gross

    audits = await engine.repo.list_audit_for_partner(p.id)
    assert len(audits) == 1
    entry = audits[0]
    assert entry.action == "commission_withholding_recomputed"
    assert entry.after_json == {
        "commission_id": str(cid),
        "withholding_category": new_category,
        "withholding_rate": f"{expected_rate:.4f}",
        "withholding_amount_idr": f"{expected_withholding:.2f}",
        "net_amount_idr": f"{expected_net:.2f}",
    }


@pytest.mark.asyncio
async def test_approve_refuses_tbd_when_partner_profile_is_still_undeterminable(
    engine, partner_factory, practice_factory, referral_factory, db_conn, admin
):
    p, cid = await _tbd_accrued_for_partner(
        engine, partner_factory, practice_factory, referral_factory, db_conn
    )
    before = await engine.repo.get_commission(cid)

    with pytest.raises(ValueError, match=_TBD_ERROR):
        await engine.approve(cid, actor=admin)

    after = await engine.repo.get_commission(cid)
    assert after == before
    assert await engine.repo.list_audit_for_partner(p.id) == []


@pytest.mark.asyncio
async def test_approve_does_not_recompute_a_non_tbd_row(
    engine, partner_factory, practice_factory, referral_factory, db_conn, admin
):
    p = await partner_factory(
        default_commission_value=Decimal("10.0"),
        tax_withholding_category="pph23",
    )
    await engine.repo.activate_partner(p.id)
    proc = await practice_factory(
        actual_price=Decimal("10000000"), status="completed", payment_status="paid"
    )
    await referral_factory(partner_id=p.id, practice_id=proc.id)
    cid = await engine.accrue_from_practice(proc.id, p.id)
    await db_conn.execute(
        "UPDATE partner_commissions SET eligible_for_approval_at = now() - interval '1 day' "
        "WHERE id = $1",
        cid,
    )
    # Profile changes after accrual: a non-'tbd' row keeps its accrual snapshot.
    await db_conn.execute(
        "UPDATE partners SET tax_withholding_category = 'pph21', npwp = '01.234.567.8-901.000' "
        "WHERE id = $1",
        p.id,
    )
    before = await engine.repo.get_commission(cid)
    assert before.withholding_category == "pph23"
    assert before.withholding_amount_idr == Decimal("24000")
    assert before.net_amount_idr == Decimal("976000")

    await engine.approve(cid, actor=admin)

    after = await engine.repo.get_commission(cid)
    assert after.status == "approved"
    assert after.withholding_category == "pph23"
    assert after.withholding_rate == before.withholding_rate
    assert after.withholding_amount_idr == before.withholding_amount_idr
    assert after.net_amount_idr == before.net_amount_idr
    assert after.gross_amount_idr == before.gross_amount_idr
    assert await engine.repo.list_audit_for_partner(p.id) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("onboarding_status", ["inactive", "pending_approval"])
async def test_approve_tbd_with_non_active_partner_refuses_partner_not_active_first(
    engine, partner_factory, practice_factory, referral_factory, db_conn, admin, onboarding_status
):
    p, cid = await _tbd_accrued_for_partner(
        engine, partner_factory, practice_factory, referral_factory, db_conn
    )
    await db_conn.execute(
        "UPDATE partners SET tax_withholding_category = 'pph23', onboarding_status = $2 "
        "WHERE id = $1",
        p.id,
        onboarding_status,
    )
    before = await engine.repo.get_commission(cid)

    with pytest.raises(ValueError, match="partner_not_active"):
        await engine.approve(cid, actor=admin)

    after = await engine.repo.get_commission(cid)
    assert after == before
    assert after.withholding_category == "tbd"
    assert await engine.repo.list_audit_for_partner(p.id) == []


@pytest.mark.asyncio
async def test_approve_recomputed_tbd_offsets_clawback_against_recomputed_net(
    engine, partner_factory, practice_factory, referral_factory, db_conn, admin
):
    p, cid = await _tbd_accrued_for_partner(
        engine, partner_factory, practice_factory, referral_factory, db_conn
    )
    await db_conn.execute(
        "UPDATE partners SET tax_withholding_category = 'pph23', npwp = '01.234.567.8-901.000' "
        "WHERE id = $1",
        p.id,
    )
    cb = await engine.repo.insert_commission(
        partner_id=p.id,
        entry_type="clawback",
        base_amount_idr=Decimal("3000000"),
        commission_type_snapshot="percentage",
        commission_value_snapshot=Decimal("10.0"),
        gross_amount_idr=Decimal("-300000"),
        net_amount_idr=Decimal("-300000"),
        status="clawback_pending",
        idempotency_key=f"cb-q8-{uuid.uuid4().hex}",
    )

    await engine.approve(cid, actor=admin)

    row = await engine.repo.get_commission(cid)
    assert row.status == "approved"
    assert row.withholding_category == "pph23"
    assert row.withholding_amount_idr == Decimal("20001")
    # 1,000,050 gross - 20,001 recomputed withholding - 300,000 clawback offset
    assert row.net_amount_idr == Decimal("680049")
    assert (await engine.repo.get_commission(cb)).status == "offset_applied"


async def _accrue_eligible_with_clawback(
    engine,
    partner_factory,
    practice_factory,
    referral_factory,
    db_conn,
    *,
    commission_type: str,
    commission_value: Decimal,
    actual_price: Decimal,
    category_at_accrual: str,
    resolved_category: str,
    with_npwp: bool,
    clawback_magnitude: Decimal | None,
):
    p = await partner_factory(
        default_commission_type=commission_type,
        default_commission_value=commission_value,
        tax_withholding_category=category_at_accrual,
    )
    await engine.repo.activate_partner(p.id)
    npwp = "01.234.567.8-901.000" if with_npwp else None
    await db_conn.execute("UPDATE partners SET npwp = $2 WHERE id = $1", p.id, npwp)
    proc = await practice_factory(
        actual_price=actual_price, status="completed", payment_status="paid"
    )
    await referral_factory(partner_id=p.id, practice_id=proc.id)
    cid = await engine.accrue_from_practice(proc.id, p.id)
    assert cid is not None
    await db_conn.execute(
        "UPDATE partner_commissions SET eligible_for_approval_at = now() - interval '1 day' "
        "WHERE id = $1",
        cid,
    )
    if category_at_accrual == "tbd":
        await db_conn.execute(
            "UPDATE partners SET tax_withholding_category = $2 WHERE id = $1",
            p.id,
            resolved_category,
        )
    accrued = await engine.repo.get_commission(cid)
    cb_id = None
    if clawback_magnitude is not None:
        cb_id = await engine.repo.insert_commission(
            partner_id=p.id,
            entry_type="clawback",
            base_amount_idr=Decimal("10000000"),
            commission_type_snapshot="percentage",
            commission_value_snapshot=Decimal("10"),
            gross_amount_idr=-clawback_magnitude,
            net_amount_idr=-clawback_magnitude,
            withholding_category=resolved_category,
            status="clawback_pending",
            idempotency_key=f"cb-q8-parity-{uuid.uuid4().hex}",
        )
    return p, cid, accrued, cb_id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "clawback_magnitude,expected_net,expected_cb_status",
    [
        pytest.param(
            Decimal("975019.00"),
            Decimal("975019.00"),
            "clawback_pending",
            id="equal-net-deferred",
        ),
        pytest.param(
            Decimal("975018.99"),
            Decimal("0.01"),
            "offset_applied",
            id="one-cent-less-applied",
        ),
    ],
)
async def test_approve_tbd_recompute_clawback_boundary_matches_ordinary_accrual(
    engine,
    partner_factory,
    practice_factory,
    referral_factory,
    db_conn,
    admin,
    clawback_magnitude,
    expected_net,
    expected_cb_status,
):
    outcomes = {}
    for path, category_at_accrual in (("ordinary", "pph21"), ("tbd", "tbd")):
        p, cid, accrued, cb_id = await _accrue_eligible_with_clawback(
            engine,
            partner_factory,
            practice_factory,
            referral_factory,
            db_conn,
            commission_type="percentage",
            commission_value=Decimal("10"),
            actual_price=Decimal("10000200.04"),
            category_at_accrual=category_at_accrual,
            resolved_category="pph21",
            with_npwp=True,
            clawback_magnitude=clawback_magnitude,
        )
        assert accrued.gross_amount_idr == Decimal("1000020.00")
        assert accrued.withholding_amount_idr == (
            Decimal("0") if path == "tbd" else Decimal("25001.00")
        )
        assert accrued.net_amount_idr == (
            Decimal("1000020.00") if path == "tbd" else Decimal("975019.00")
        )

        await engine.approve(cid, actor=admin)

        row = await engine.repo.get_commission(cid)
        cb_row = await engine.repo.get_commission(cb_id)
        assert row.status == "approved"
        assert row.withholding_category == "pph21"
        assert row.withholding_rate == Decimal("2.5000")
        assert row.withholding_amount_idr == Decimal("25001.00")
        assert row.gross_amount_idr == Decimal("1000020.00")
        assert row.net_amount_idr == expected_net
        assert cb_row.status == expected_cb_status
        outcomes[path] = (row, cb_row)

        if path == "tbd":
            audits = await engine.repo.list_audit_for_partner(p.id)
            assert len(audits) == 1
            assert audits[0].after_json == {
                "commission_id": str(cid),
                "withholding_category": "pph21",
                "withholding_rate": "2.5000",
                "withholding_amount_idr": "25001.00",
                "net_amount_idr": "975019.00",
            }
        else:
            assert await engine.repo.list_audit_for_partner(p.id) == []

    assert outcomes["tbd"][0].net_amount_idr == outcomes["ordinary"][0].net_amount_idr
    assert outcomes["tbd"][1].status == outcomes["ordinary"][1].status


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "commission_type,commission_value,actual_price",
    [
        pytest.param(
            "percentage", Decimal("10"), Decimal("10000200.04"), id="pct-10-sub-cent-gross"
        ),
        pytest.param(
            "percentage", Decimal("7.5"), Decimal("333333.33"), id="pct-7.5-half-cent-gross"
        ),
        pytest.param("flat", Decimal("1000020.0040"), Decimal("5000000"), id="flat-sub-cent"),
        pytest.param("flat", Decimal("500000.5555"), Decimal("1000000"), id="flat-half-cent"),
    ],
)
@pytest.mark.parametrize("resolved_category", ["pph21", "pph23", "exempt"])
@pytest.mark.parametrize("with_npwp", [True, False], ids=["npwp", "no-npwp"])
@pytest.mark.parametrize(
    "clawback_delta",
    [None, Decimal("0"), Decimal("0.01")],
    ids=["no-clawback", "equal-net-clawback", "net-minus-cent-clawback"],
)
async def test_tbd_recompute_then_approve_matches_resolved_accrual_end_to_end(
    engine,
    partner_factory,
    practice_factory,
    referral_factory,
    db_conn,
    admin,
    commission_type,
    commission_value,
    actual_price,
    resolved_category,
    with_npwp,
    clawback_delta,
):
    (
        ordinary_p,
        ordinary_id,
        ordinary_accrued,
        ordinary_cb_id,
    ) = await _accrue_eligible_with_clawback(
        engine,
        partner_factory,
        practice_factory,
        referral_factory,
        db_conn,
        commission_type=commission_type,
        commission_value=commission_value,
        actual_price=actual_price,
        category_at_accrual=resolved_category,
        resolved_category=resolved_category,
        with_npwp=with_npwp,
        clawback_magnitude=None,
    )
    # The tbd row's net before approval is still the gross; size its clawback from the
    # ordinary row's stored net so both paths face the same offset boundary.
    clawback_magnitude = (
        ordinary_accrued.net_amount_idr - clawback_delta if clawback_delta is not None else None
    )
    if clawback_magnitude is not None:
        ordinary_cb_id = await engine.repo.insert_commission(
            partner_id=ordinary_p.id,
            entry_type="clawback",
            base_amount_idr=Decimal("10000000"),
            commission_type_snapshot="percentage",
            commission_value_snapshot=Decimal("10"),
            gross_amount_idr=-clawback_magnitude,
            net_amount_idr=-clawback_magnitude,
            withholding_category=resolved_category,
            status="clawback_pending",
            idempotency_key=f"cb-q8-parity-{uuid.uuid4().hex}",
        )
    await engine.approve(ordinary_id, actor=admin)
    ordinary = await engine.repo.get_commission(ordinary_id)
    ordinary_cb = await engine.repo.get_commission(ordinary_cb_id) if ordinary_cb_id else None
    assert await engine.repo.list_audit_for_partner(ordinary_p.id) == []

    tbd_p, tbd_id, _, tbd_cb_id = await _accrue_eligible_with_clawback(
        engine,
        partner_factory,
        practice_factory,
        referral_factory,
        db_conn,
        commission_type=commission_type,
        commission_value=commission_value,
        actual_price=actual_price,
        category_at_accrual="tbd",
        resolved_category=resolved_category,
        with_npwp=with_npwp,
        clawback_magnitude=clawback_magnitude,
    )
    await engine.approve(tbd_id, actor=admin)
    recomputed = await engine.repo.get_commission(tbd_id)
    recomputed_cb = await engine.repo.get_commission(tbd_cb_id) if tbd_cb_id else None

    for row in (ordinary, recomputed):
        assert row.status == "approved"
        assert row.withholding_category == resolved_category
    assert recomputed.gross_amount_idr == ordinary.gross_amount_idr
    assert recomputed.withholding_rate == ordinary.withholding_rate
    assert recomputed.withholding_amount_idr == ordinary.withholding_amount_idr
    assert recomputed.net_amount_idr == ordinary.net_amount_idr
    assert (recomputed_cb.status if recomputed_cb else None) == (
        ordinary_cb.status if ordinary_cb else None
    )

    audits = await engine.repo.list_audit_for_partner(tbd_p.id)
    assert len(audits) == 1
    assert audits[0].action == "commission_withholding_recomputed"
    assert audits[0].after_json == {
        "commission_id": str(tbd_id),
        "withholding_category": ordinary_accrued.withholding_category,
        "withholding_rate": str(ordinary_accrued.withholding_rate),
        "withholding_amount_idr": str(ordinary_accrued.withholding_amount_idr),
        "net_amount_idr": str(ordinary_accrued.net_amount_idr),
    }


class _RecomputeConn:
    def __init__(
        self, events: list[str], *, partner_row: dict, update_matches: bool = True
    ) -> None:
        self.events = events
        self.partner_row = partner_row
        self.update_matches = update_matches
        self.updates: list[tuple[str, tuple]] = []
        self.offset_updates: list[tuple] = []

    @asynccontextmanager
    async def transaction(self):
        self.events.append("begin")
        try:
            yield
        except BaseException:
            self.events.append("rollback")
            raise
        self.events.append("commit")

    async def fetchrow(self, sql, *args):
        if "FROM partners WHERE id = $1 FOR UPDATE" in sql:
            self.events.append("lock_partner")
            return self.partner_row
        if "FROM system_settings WHERE key = $1" in sql:
            self.events.append("read_setting")
            return {"value": "2.0"} if args[0] == "partner_withholding_rate_pph23" else None
        if "UPDATE partner_commissions" in sql and "RETURNING" in sql:
            self.events.append("update_recompute")
            self.updates.append((sql, args))
            if not self.update_matches:
                return None
            # Migration 345: withholding_rate NUMERIC(6,4), amounts NUMERIC(16,2).
            # PostgreSQL NUMERIC rounds half away from zero on storage.
            return {
                "withholding_category": args[1],
                "withholding_rate": args[2].quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
                "withholding_amount_idr": args[3].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                "net_amount_idr": args[4].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            }
        raise AssertionError(f"unexpected fetchrow: {sql}")

    async def execute(self, sql, *args):
        if "UPDATE partner_commissions SET net_amount_idr = $2 WHERE id = $1" in sql:
            self.events.append("update_offset")
            self.offset_updates.append(args)
            return "UPDATE 1"
        raise AssertionError(f"unexpected execute: {sql}")


class _RecomputeRepo:
    def __init__(self, events: list[str], commission) -> None:
        self.events = events
        self.row = commission
        self.pending_clawbacks: list = []
        self.audits: list[dict] = []
        self.status_updates: list[tuple] = []

    async def get_commission_for_update(self, commission_id):
        self.events.append("lock_commission")
        return self.row

    async def get_commission(self, commission_id):
        return self.row

    async def list_pending_clawbacks(self, partner_id):
        self.events.append("list_clawbacks")
        return self.pending_clawbacks

    async def insert_audit(self, **kwargs):
        self.events.append("audit")
        self.audits.append(kwargs)

    async def update_commission_status(self, commission_id, new_status, **kwargs):
        self.events.append("update_status")
        self.status_updates.append((commission_id, new_status, kwargs))


def _recompute_engine(
    *,
    partner_category: str = "pph23",
    partner_status: str = "active",
    update_matches: bool = True,
):
    now = datetime.now(timezone.utc)
    partner_id = uuid.uuid4()
    commission = SimpleNamespace(
        id=uuid.uuid4(),
        partner_id=partner_id,
        status="accrued",
        eligible_for_approval_at=now - timedelta(days=1),
        base_amount_idr=Decimal("10000000.00"),
        commission_type_snapshot="percentage",
        commission_value_snapshot=Decimal("10.0"),
        withholding_category="tbd",
        withholding_rate=Decimal("0.0000"),
        withholding_amount_idr=Decimal("0.00"),
        gross_amount_idr=Decimal("1000000.00"),
        net_amount_idr=Decimal("1000000.00"),
    )
    partner_row = {
        "id": partner_id,
        "full_name": "Synthetic Partner",
        "email": "synthetic@example.test",
        "entity_type": "individual",
        "tax_withholding_category": partner_category,
        "default_commission_type": "percentage",
        "default_commission_value": Decimal("10.0"),
        "onboarding_status": partner_status,
        "payment_currency": "IDR",
        "preferred_language": "en",
        "created_at": now,
        "updated_at": now,
        "npwp": "01.234.567.8-901.000",
    }
    events: list[str] = []
    conn = _RecomputeConn(events, partner_row=partner_row, update_matches=update_matches)
    engine = CommissionEngine(conn)
    repo = _RecomputeRepo(events, commission)
    engine.repo = repo
    return engine, conn, repo, events


@pytest.mark.asyncio
async def test_unit_recompute_locks_commission_then_partner_then_updates_and_audits():
    engine, conn, repo, events = _recompute_engine()

    await engine.approve(repo.row.id, actor="admin@test.invalid")

    assert events == [
        "begin",
        "lock_commission",
        "lock_partner",
        "read_setting",
        "update_recompute",
        "audit",
        "list_clawbacks",
        "update_status",
        "commit",
    ]
    assert len(conn.updates) == 1
    sql, args = conn.updates[0]
    normalized = " ".join(sql.split())
    assert "WHERE id = $1 AND status = 'accrued' AND withholding_category = 'tbd'" in normalized
    assert (
        "RETURNING withholding_category, withholding_rate, "
        "withholding_amount_idr, net_amount_idr" in normalized
    )
    assert "gross_amount_idr" not in normalized
    assert args[0] == repo.row.id
    assert args[1] == "pph23"
    assert args[3:] == (Decimal("20000"), Decimal("980000.00"))
    assert repo.row.withholding_rate == Decimal("2.0000")
    assert repo.row.withholding_amount_idr == Decimal("20000.00")
    assert repo.row.net_amount_idr == Decimal("980000.00")
    assert len(repo.audits) == 1
    audit = repo.audits[0]
    assert audit["partner_id"] == repo.row.partner_id
    assert audit["actor_user_id"] == "admin@test.invalid"
    assert audit["reason"] == "recomputed at approval (tbd)"
    assert audit["before"]["withholding_category"] == "tbd"
    assert audit["after"] == {
        "commission_id": str(repo.row.id),
        "withholding_category": "pph23",
        "withholding_rate": Decimal("2.0000"),
        "withholding_amount_idr": Decimal("20000.00"),
        "net_amount_idr": Decimal("980000.00"),
    }
    assert [u[1] for u in repo.status_updates] == ["approved"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "clawback_net,expected_transitions,expected_offset",
    [
        pytest.param(Decimal("-975019.00"), ["approved"], None, id="equal-net-deferred"),
        pytest.param(
            Decimal("-975018.99"),
            ["offset_applied", "approved"],
            Decimal("0.01"),
            id="one-cent-less-applied",
        ),
    ],
)
async def test_unit_recompute_uses_returned_stored_values_for_audit_and_offset(
    clawback_net, expected_transitions, expected_offset
):
    engine, conn, repo, _ = _recompute_engine(partner_category="pph21")
    repo.row.base_amount_idr = Decimal("10000200.04")
    repo.row.commission_value_snapshot = Decimal("10")
    repo.row.gross_amount_idr = Decimal("1000020.00")
    repo.row.net_amount_idr = Decimal("1000020.00")
    clawback_id = uuid.uuid4()
    repo.pending_clawbacks.append(SimpleNamespace(id=clawback_id, net_amount_idr=clawback_net))

    await engine.approve(repo.row.id, actor="admin@test.invalid")

    _, args = conn.updates[0]
    assert args[4] == Decimal("975019.004")
    assert repo.row.withholding_rate == Decimal("2.5000")
    assert repo.row.withholding_amount_idr == Decimal("25001.00")
    assert repo.audits[0]["after"] == {
        "commission_id": str(repo.row.id),
        "withholding_category": "pph21",
        "withholding_rate": Decimal("2.5000"),
        "withholding_amount_idr": Decimal("25001.00"),
        "net_amount_idr": Decimal("975019.00"),
    }
    assert [u[1] for u in repo.status_updates] == expected_transitions
    assert repo.row.net_amount_idr == Decimal("975019.00")
    if expected_offset is None:
        assert conn.offset_updates == []
    else:
        assert conn.offset_updates == [(repo.row.id, expected_offset)]


@pytest.mark.asyncio
async def test_unit_recompute_guarded_update_losing_race_rolls_back_without_audit():
    engine, _, repo, events = _recompute_engine(update_matches=False)

    with pytest.raises(RuntimeError, match="Concurrent"):
        await engine.approve(repo.row.id, actor="admin@test.invalid")

    assert "audit" not in events
    assert "update_status" not in events
    assert events[-1] == "rollback"


@pytest.mark.asyncio
async def test_unit_recompute_still_tbd_rolls_back_without_writes():
    engine, conn, repo, events = _recompute_engine(partner_category="tbd")

    with pytest.raises(ValueError, match=_TBD_ERROR):
        await engine.approve(repo.row.id, actor="admin@test.invalid")

    assert conn.updates == []
    assert repo.audits == []
    assert repo.status_updates == []
    assert events == [
        "begin",
        "lock_commission",
        "lock_partner",
        "rollback",
    ]


@pytest.mark.asyncio
async def test_unit_recompute_inactive_partner_refused_before_any_tax_read():
    engine, conn, repo, events = _recompute_engine(partner_status="inactive")

    with pytest.raises(ValueError, match="partner_not_active"):
        await engine.approve(repo.row.id, actor="admin@test.invalid")

    assert conn.updates == []
    assert repo.audits == []
    assert repo.status_updates == []
    assert events == ["begin", "lock_commission", "lock_partner", "rollback"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field,value",
    [
        ("base_amount_idr", None),
        ("commission_type_snapshot", None),
        ("commission_value_snapshot", None),
        ("commission_type_snapshot", "unknown"),
        ("base_amount_idr", Decimal("5000000.00")),
    ],
)
async def test_unit_recompute_refuses_unusable_snapshots_without_writes(field, value):
    engine, conn, repo, events = _recompute_engine()
    setattr(repo.row, field, value)

    with pytest.raises(ValueError, match=_TBD_ERROR):
        await engine.approve(repo.row.id, actor="admin@test.invalid")

    assert conn.updates == []
    assert repo.audits == []
    assert repo.status_updates == []
    assert events == [
        "begin",
        "lock_commission",
        "lock_partner",
        "rollback",
    ]
