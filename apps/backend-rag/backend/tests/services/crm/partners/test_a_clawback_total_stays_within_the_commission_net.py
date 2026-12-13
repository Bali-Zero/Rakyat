"""The clawbacks of one commission add up to at most its net, whatever the call pattern.

Part 1 runs on recording fakes (no database): it proves the lock-then-sum-then-insert order
inside one transaction, and the refusal. Part 2 runs on the real test database. Invented
rows only.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from decimal import Decimal
from types import SimpleNamespace

import pytest

from backend.services.crm.partners.commission_engine import CommissionEngine

_NET = Decimal("1000000.00")


class _Conn:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    @asynccontextmanager
    async def transaction(self):
        self.events.append("begin")
        try:
            yield
        except BaseException:
            self.events.append("rollback")
            raise
        self.events.append("commit")


class _Repo:
    def __init__(
        self, events: list[str], already: Decimal, isolation: str = "read committed"
    ) -> None:
        self.events = events
        self.already = already
        self.isolation = isolation
        self.inserted: list[dict] = []
        self.orig = SimpleNamespace(
            id=uuid.uuid4(),
            partner_id=uuid.uuid4(),
            status="paid",
            net_amount_idr=_NET,
            referral_id=None,
            practice_id=None,
            base_amount_idr=Decimal("10000000"),
            commission_type_snapshot="percentage",
            commission_value_snapshot=Decimal("10.0"),
            assigned_to_snapshot=None,
            withholding_category="exempt",
            withholding_rate=Decimal("0"),
        )

    async def get_commission(self, commission_id):
        self.events.append("read")
        return self.orig

    async def get_commission_for_update(self, commission_id):
        self.events.append("lock")
        return self.orig

    async def transaction_isolation(self):
        self.events.append("isolation")
        return self.isolation

    async def sum_active_clawbacks(self, commission_id):
        self.events.append("sum")
        return self.already

    async def insert_commission(self, **kwargs):
        self.events.append("insert")
        self.inserted.append(kwargs)
        return uuid.uuid4()


def _engine(already: Decimal, isolation: str = "read committed"):
    events: list[str] = []
    engine = CommissionEngine(_Conn(events))
    repo = _Repo(events, already, isolation)
    engine.repo = repo

    async def _no_threshold(key, default):
        return 0

    engine._system_setting_int = _no_threshold
    return engine, repo, events


@pytest.mark.asyncio
async def test_the_row_is_locked_then_summed_then_inserted_inside_one_transaction():
    engine, repo, events = _engine(Decimal("0"))
    await engine.clawback(repo.orig.id, actor="a", reason="refund", amount_idr=Decimal("400000"))
    assert events == ["begin", "lock", "isolation", "sum", "insert", "commit"]


@pytest.mark.asyncio
@pytest.mark.parametrize("level", ["repeatable read", "serializable"])
async def test_a_stricter_isolation_level_is_refused_as_misuse_and_nothing_is_inserted(level):
    engine, repo, events = _engine(Decimal("0"), level)
    with pytest.raises(RuntimeError) as exc:
        await engine.clawback(
            repo.orig.id, actor="a", reason="refund", amount_idr=Decimal("400000")
        )
    assert not isinstance(exc.value, ValueError)
    assert repo.inserted == []
    assert events == ["begin", "lock", "isolation", "rollback"]


@pytest.mark.asyncio
async def test_a_second_partial_that_overshoots_the_net_is_refused_and_nothing_is_inserted():
    engine, repo, events = _engine(Decimal("700000.00"))
    with pytest.raises(ValueError) as exc:
        await engine.clawback(
            repo.orig.id, actor="a", reason="refund", amount_idr=Decimal("400000")
        )
    assert "already clawed back" in str(exc.value)
    assert "300000.00" in str(exc.value)
    assert repo.inserted == []
    assert "insert" not in events
    assert events[-1] == "rollback"


@pytest.mark.asyncio
async def test_a_full_default_clawback_is_refused_once_part_of_the_net_is_gone():
    engine, repo, _ = _engine(Decimal("0.01"))
    with pytest.raises(ValueError):
        await engine.clawback(repo.orig.id, actor="a", reason="refund")
    assert repo.inserted == []


@pytest.mark.asyncio
async def test_partials_that_fill_the_net_exactly_are_accepted():
    engine, repo, _ = _engine(Decimal("600000.00"))
    await engine.clawback(repo.orig.id, actor="a", reason="refund", amount_idr=Decimal("400000"))
    assert [r["net_amount_idr"] for r in repo.inserted] == [Decimal("-400000.00")]


@pytest.mark.asyncio
async def test_a_first_clawback_behaves_as_before():
    engine, repo, _ = _engine(Decimal("0"))
    await engine.clawback(repo.orig.id, actor="a", reason="refund")
    assert repo.inserted[0]["net_amount_idr"] == -_NET
    assert repo.inserted[0]["status"] == "clawback_pending"


# --- real database ---------------------------------------------------------


@pytest.fixture
async def engine(db_conn):
    return CommissionEngine(db_conn)


async def _paid(engine, partner_factory) -> uuid.UUID:
    partner = await partner_factory()
    return await engine.repo.insert_commission(
        partner_id=partner.id,
        entry_type="accrual",
        base_amount_idr=Decimal("10000000"),
        commission_type_snapshot="percentage",
        commission_value_snapshot=Decimal("10.0"),
        gross_amount_idr=Decimal("1000000"),
        net_amount_idr=_NET,
        status="paid",
        idempotency_key=f"clawback-total-{uuid.uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_on_the_database_the_total_is_capped_and_a_waived_clawback_does_not_count(
    engine, partner_factory, admin, db_conn
):
    original = await _paid(engine, partner_factory)
    first = await engine.clawback(original, actor=admin, reason="r", amount_idr=Decimal("600000"))
    with pytest.raises(ValueError):
        await engine.clawback(original, actor=admin, reason="r", amount_idr=Decimal("500000"))
    await engine.waive_clawback(first, actor=admin, reason="undo")
    await engine.clawback(original, actor=admin, reason="r", amount_idr=Decimal("500000"))
    await engine.clawback(original, actor=admin, reason="r", amount_idr=Decimal("500000"))
    with pytest.raises(ValueError):
        await engine.clawback(original, actor=admin, reason="r", amount_idr=Decimal("0.01"))
    live = await db_conn.fetchval(
        "SELECT count(*) FROM partner_commissions "
        "WHERE related_commission_id = $1 AND status <> 'waived'",
        original,
    )
    assert live == 2


@pytest.mark.asyncio
async def test_on_the_database_a_repeatable_read_transaction_is_refused(
    engine, partner_factory, admin, db_conn
):
    original = await _paid(engine, partner_factory)
    with pytest.raises(RuntimeError):
        async with db_conn.transaction(isolation="repeatable_read"):
            await engine.clawback(original, actor=admin, reason="r", amount_idr=Decimal("1"))
    count = await db_conn.fetchval(
        "SELECT count(*) FROM partner_commissions WHERE related_commission_id = $1", original
    )
    assert count == 0
