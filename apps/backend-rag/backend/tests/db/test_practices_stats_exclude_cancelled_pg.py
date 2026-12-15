"""Cancelled practices stay out of CRM practice revenue, receivable and growth (real Postgres).

Owner decision Q20 (2026-12-15): total, residual and growth count only non-cancelled
practices (a NULL status keeps counting); money already collected on cancelled practices
is reported separately as ``revenue.collected_on_cancelled``, while ``by_status`` still
counts cancelled rows.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.app.routers import crm_practices

_SCHEMA_SQL = """
CREATE TABLE practice_types (
    id SERIAL PRIMARY KEY,
    code VARCHAR NOT NULL,
    name VARCHAR NOT NULL
);
CREATE TABLE practices (
    id SERIAL PRIMARY KEY,
    status VARCHAR,
    actual_price NUMERIC,
    payment_status VARCHAR DEFAULT 'unpaid',
    paid_amount NUMERIC DEFAULT 0,
    assigned_to VARCHAR,
    practice_type_id INTEGER REFERENCES practice_types(id),
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
"""

_STAFF = "synthetic.consultant@example.invalid"


@pytest_asyncio.fixture
async def pool(monkeypatch: pytest.MonkeyPatch):
    """A per-test schema on TEST_DATABASE_URL (the one the CI shard provides)."""
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "practices_stats_cancelled_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    db = None
    try:
        db = await asyncpg.create_pool(
            dsn, min_size=1, max_size=4, server_settings={"search_path": schema}
        )
        await db.execute(_SCHEMA_SQL)
        await db.execute(
            "INSERT INTO practice_types (code, name) VALUES ('synthetic_service', 'Synthetic Service')"
        )
        monkeypatch.setattr(crm_practices, "invalidate_cache", AsyncMock(return_value=0))
        yield db
    finally:
        if db is not None:
            await db.close()
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


async def _seed_practice(
    pool: asyncpg.Pool,
    *,
    status: str | None,
    actual_price: int,
    payment_status: str,
    paid_amount: int,
    created_at: datetime | None = None,
) -> int:
    return await pool.fetchval(
        """INSERT INTO practices (
               status, actual_price, payment_status, paid_amount, assigned_to,
               practice_type_id, created_at
           )
           SELECT $1, $2, $3, $4, $5, id, COALESCE($6, CURRENT_TIMESTAMP)
           FROM practice_types WHERE code = 'synthetic_service'
           RETURNING id""",
        status,
        actual_price,
        payment_status,
        paid_amount,
        _STAFF,
        created_at,
    )


@pytest.mark.asyncio
async def test_stats_exclude_cancelled_from_revenue_and_report_collected_apart(
    pool: asyncpg.Pool,
) -> None:
    await _seed_practice(
        pool, status="on_process", actual_price=1_000_000, payment_status="unpaid", paid_amount=0
    )
    await _seed_practice(
        pool,
        status="completed",
        actual_price=2_000_000,
        payment_status="paid",
        paid_amount=2_000_000,
    )
    await _seed_practice(
        pool,
        status="cancelled",
        actual_price=4_000_000,
        payment_status="paid",
        paid_amount=4_000_000,
    )
    await _seed_practice(
        pool,
        status="cancelled",
        actual_price=3_000_000,
        payment_status="partial",
        paid_amount=1_000_000,
    )
    await _seed_practice(
        pool, status=None, actual_price=500_000, payment_status="unpaid", paid_amount=0
    )

    stats = await crm_practices._scoped_practices_stats.__wrapped__(db_pool=pool, owners=None)

    assert stats["total_practices"] == 5
    assert stats["active_practices"] == 1
    assert stats["by_status"] == {
        "on_process": 1,
        "completed": 1,
        "cancelled": 2,
        None: 1,
    }
    assert stats["revenue"]["total_revenue"] == Decimal(3_500_000)
    assert stats["revenue"]["paid_revenue"] == Decimal(2_000_000)
    assert stats["revenue"]["outstanding_revenue"] == Decimal(1_500_000)
    assert stats["revenue"]["collected_on_cancelled"] == Decimal(5_000_000)


@pytest.mark.asyncio
async def test_stats_collected_on_cancelled_is_zero_when_there_are_none(
    pool: asyncpg.Pool,
) -> None:
    await _seed_practice(
        pool, status="on_process", actual_price=1_000_000, payment_status="unpaid", paid_amount=0
    )
    await _seed_practice(
        pool, status=None, actual_price=500_000, payment_status="unpaid", paid_amount=0
    )

    stats = await crm_practices._scoped_practices_stats.__wrapped__(db_pool=pool, owners=None)

    assert stats["revenue"]["total_revenue"] == Decimal(1_500_000)
    assert stats["revenue"]["collected_on_cancelled"] == 0


@pytest.mark.asyncio
async def test_revenue_growth_ignores_cancelled_practices_created_this_month(
    pool: asyncpg.Pool,
) -> None:
    now = datetime.now(UTC)
    current_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    prev_start = (current_start - timedelta(days=1)).replace(day=1)

    await _seed_practice(
        pool,
        status="completed",
        actual_price=1_000_000,
        payment_status="paid",
        paid_amount=1_000_000,
        created_at=prev_start,
    )
    await _seed_practice(
        pool,
        status="completed",
        actual_price=1_500_000,
        payment_status="paid",
        paid_amount=1_500_000,
        created_at=current_start,
    )
    await _seed_practice(
        pool,
        status="cancelled",
        actual_price=8_000_000,
        payment_status="paid",
        paid_amount=8_000_000,
        created_at=prev_start,
    )
    await _seed_practice(
        pool,
        status="cancelled",
        actual_price=9_000_000,
        payment_status="paid",
        paid_amount=9_000_000,
        created_at=current_start,
    )
    await _seed_practice(
        pool,
        status=None,
        actual_price=500_000,
        payment_status="unpaid",
        paid_amount=0,
        created_at=current_start,
    )

    growth = await crm_practices._scoped_revenue_growth.__wrapped__(db_pool=pool, owners=None)

    assert growth["current_month"] == {
        "total_revenue": 2_000_000.0,
        "paid_revenue": 1_500_000.0,
        "outstanding_revenue": 500_000.0,
    }
    assert growth["previous_month"] == {
        "total_revenue": 1_000_000.0,
        "paid_revenue": 1_000_000.0,
        "outstanding_revenue": 0.0,
    }
    assert growth["growth_percentage"] == 100.0
    assert [row["total_revenue"] for row in growth["monthly_breakdown"]] == [
        1_000_000.0,
        2_000_000.0,
    ]
    assert growth["monthly_breakdown"][0]["month"] < growth["monthly_breakdown"][1]["month"]

    # With only cancelled rows left in both months, neither current revenue nor growth moves.
    await pool.execute("DELETE FROM practices WHERE status IS DISTINCT FROM 'cancelled'")
    only_cancelled = await crm_practices._scoped_revenue_growth.__wrapped__(
        db_pool=pool, owners=None
    )
    assert only_cancelled["current_month"]["total_revenue"] == 0.0
    assert only_cancelled["previous_month"]["total_revenue"] == 0.0
    assert only_cancelled["growth_percentage"] == 0.0
    assert only_cancelled["monthly_breakdown"] == []
