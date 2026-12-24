from unittest.mock import AsyncMock

import pytest

from backend.scripts.visa_engine import referral_retention


@pytest.fixture
def executor(monkeypatch):
    monkeypatch.setattr(referral_retention, "_assert_operator_boundary", AsyncMock())
    pool = AsyncMock()
    pool.fetchval.return_value = True
    return pool


@pytest.mark.asyncio
async def test_check_proves_execute_without_purging(executor):
    assert await referral_retention.run_cycle(executor, apply=False) == 0
    assert "has_function_privilege" in executor.fetchval.call_args.args[0]
    executor.fetchrow.assert_not_called()


@pytest.mark.asyncio
async def test_missing_capability_stops_before_purge(executor):
    executor.fetchval.return_value = False
    with pytest.raises(RuntimeError, match="lacks the referral expiry capability"):
        await referral_retention.run_cycle(executor, apply=True)
    executor.fetchrow.assert_not_called()


@pytest.mark.asyncio
async def test_full_dedup_only_batch_keeps_the_cycle_draining(executor):
    executor.fetchrow.side_effect = [
        {"deleted_dedup": referral_retention.BATCH_SIZE, "deleted_buckets": 0},
        {"deleted_dedup": 0, "deleted_buckets": 0},
    ]
    assert await referral_retention.run_cycle(executor, apply=True) == 0
    assert executor.fetchrow.await_count == 2


@pytest.mark.asyncio
async def test_drains_each_table_and_signals_remaining_work(executor, monkeypatch):
    full = {"deleted_dedup": 0, "deleted_buckets": 1000}
    executor.fetchrow.side_effect = [full, {"deleted_dedup": 3, "deleted_buckets": 1}]
    assert await referral_retention.run_cycle(executor, apply=True) == 0
    assert executor.fetchrow.await_count == 2
    monkeypatch.setattr(referral_retention, "MAX_BATCHES", 1)
    executor.fetchrow.side_effect = [full]
    assert await referral_retention.run_cycle(executor, apply=True) == 2
