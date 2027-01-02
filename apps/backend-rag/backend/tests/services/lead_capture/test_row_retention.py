"""The row cleaner needs an explicit table name before it can delete."""

import asyncio
from dataclasses import FrozenInstanceError, replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.core import row_retention as retention


def _period(table: str) -> retention.Period:
    return next(period for period in retention.PERIODS if period.table == table)


@pytest.fixture(autouse=True)
def disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ROW_RETENTION_TABLES", raising=False)


def test_periods_are_frozen_unique_and_exclude_conversations_and_messages() -> None:
    assert len({period.table for period in retention.PERIODS}) == len(retention.PERIODS)
    assert all(
        "conversation" not in period.table and "message" not in period.table
        for period in retention.PERIODS
    )
    with pytest.raises(FrozenInstanceError):
        retention.PERIODS[0].days = 1


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [None, "", " , ", "all"])
async def test_off_sends_no_statement(value, monkeypatch: pytest.MonkeyPatch) -> None:
    if value is not None:
        monkeypatch.setenv("ROW_RETENTION_TABLES", value)
    pool = MagicMock()
    assert retention.switched_on() == ()
    for period in retention.PERIODS:
        assert await retention.purge(pool, period, 10) == 0
    assert pool.mock_calls == []


@pytest.mark.asyncio
async def test_only_the_named_table_and_switch_is_read_again(monkeypatch) -> None:
    pool = SimpleNamespace(fetchval=AsyncMock(return_value=1))
    email = _period("email_send_log")
    audit = _period("security_audit_log")
    monkeypatch.setenv("ROW_RETENTION_TABLES", " email_send_log, email_send_log, ")
    assert retention.switched_on() == (email,)
    assert await retention.purge(pool, audit, 2) == 0
    pool.fetchval.assert_not_awaited()
    assert await retention.purge(pool, email, 2) == 1
    monkeypatch.delenv("ROW_RETENTION_TABLES")
    assert await retention.purge(pool, email, 2) == 0
    pool.fetchval.assert_awaited_once()


def test_unknown_name_is_warned_and_ignored(monkeypatch, caplog) -> None:
    monkeypatch.setenv("ROW_RETENTION_TABLES", "unknown_table,all,email_send_log")
    assert retention.switched_on() == (_period("email_send_log"),)
    assert "unknown_table" in caplog.text
    assert "'all'" in caplog.text


@pytest.mark.asyncio
async def test_due_is_read_only_even_when_off() -> None:
    pool = SimpleNamespace(fetchval=AsyncMock(return_value=1))
    assert await retention.due(pool, _period("email_send_log")) == 1
    sql, window = pool.fetchval.call_args.args
    assert sql.startswith('SELECT COUNT(*) FROM "email_send_log"')
    assert '"created_at" < NOW() - $1::interval' in sql
    assert "DELETE" not in sql and "FOR UPDATE" not in sql
    assert window == timedelta(days=365)


@pytest.mark.asyncio
async def test_only_registered_identifiers_and_periods_are_accepted(monkeypatch) -> None:
    pool = MagicMock()
    email = _period("email_send_log")
    monkeypatch.setenv("ROW_RETENTION_TABLES", email.table)
    for period in (replace(email, days=1), replace(email, timestamp_column="other")):
        assert await retention.purge(pool, period, 10) == 0
        with pytest.raises(ValueError, match="Unknown row retention period"):
            await retention.due(pool, period)
    assert pool.mock_calls == []


@pytest.mark.asyncio
async def test_delete_is_bounded_oldest_first_and_skips_locked_rows(monkeypatch) -> None:
    pool = SimpleNamespace(fetchval=AsyncMock(return_value=2))
    monkeypatch.setenv("ROW_RETENTION_TABLES", "email_send_log")
    assert await retention.purge(pool, _period("email_send_log"), 2) == 2
    sql, window, limit = pool.fetchval.call_args.args
    assert 'ORDER BY "created_at", ctid' in sql
    assert "LIMIT $2" in sql and limit == 2
    assert "FOR UPDATE SKIP LOCKED" in sql
    assert "target.ctid = picked.ctid" in sql
    assert window == timedelta(days=365)
    assert '"created_at" < NOW() - $1::interval' in sql


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [0, -1])
async def test_nonpositive_limit_sends_no_statement(limit, monkeypatch) -> None:
    monkeypatch.setenv("ROW_RETENTION_TABLES", "email_send_log")
    pool = MagicMock()
    assert await retention.purge(pool, _period("email_send_log"), limit) == 0
    assert pool.mock_calls == []


@pytest.mark.asyncio
async def test_memory_filter_and_idempotency_expiry_apply_to_due_and_purge(monkeypatch) -> None:
    monkeypatch.setenv("ROW_RETENTION_TABLES", "memory_facts,garuda_voa_check_idempotency")
    for table, clause, days in (
        ("memory_facts", "AND source = 'system'", 365),
        ("garuda_voa_check_idempotency", "AND expires_at <= NOW()", 90),
    ):
        pool = SimpleNamespace(fetchval=AsyncMock(return_value=0))
        period = _period(table)
        await retention.due(pool, period)
        await retention.purge(pool, period, 2)
        for call in pool.fetchval.call_args_list:
            assert clause in call.args[0]
            assert call.args[1] == timedelta(days=days)


@pytest.mark.asyncio
async def test_scheduler_rebuilds_table_choices_each_tick(monkeypatch) -> None:
    from backend.app import main_api
    from backend.services.integrations import wa_broker
    from backend.services.lead_capture import attribution
    from backend.services.lead_capture.repository import LeadIntentRepository

    monkeypatch.setattr(LeadIntentRepository, "purge_expired", AsyncMock(return_value=0))
    monkeypatch.setattr(attribution, "purge_old_sessions", AsyncMock(return_value=0))
    monkeypatch.setattr(wa_broker, "expire_stale_jobs", AsyncMock())
    monkeypatch.setattr(wa_broker, "sweep_terminal_rows", AsyncMock(return_value=0))
    cleaner = AsyncMock(return_value=0)
    monkeypatch.setattr(retention, "purge", cleaner)
    sleeps = 0

    async def sleep(_seconds: float) -> None:
        nonlocal sleeps
        sleeps += 1
        if sleeps == 2:
            monkeypatch.setenv("ROW_RETENTION_TABLES", "email_send_log,memory_facts")
        elif sleeps == 3:
            monkeypatch.setenv("ROW_RETENTION_TABLES", "security_audit_log")
        elif sleeps == 4:
            monkeypatch.delenv("ROW_RETENTION_TABLES")
        elif sleeps == 5:
            raise asyncio.CancelledError

    monkeypatch.setattr(main_api.asyncio, "sleep", sleep)
    pool = object()
    with pytest.raises(asyncio.CancelledError):
        await main_api._run_lead_intents_purge_scheduler(
            SimpleNamespace(state=SimpleNamespace(db_pool=pool))
        )
    assert [call.args for call in cleaner.call_args_list] == [
        (pool, _period("email_send_log"), main_api._LEAD_INTENTS_PURGE_LIMIT),
        (pool, _period("memory_facts"), main_api._LEAD_INTENTS_PURGE_LIMIT),
        (pool, _period("security_audit_log"), main_api._LEAD_INTENTS_PURGE_LIMIT),
    ]


@pytest.mark.asyncio
async def test_preview_uses_a_read_only_pool_and_prints_each_period(monkeypatch, capsys) -> None:
    from scripts import row_retention_due as preview

    pool = SimpleNamespace(fetchval=AsyncMock(return_value=0))
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=pool)
    context.__aexit__ = AsyncMock(return_value=False)
    create_pool = MagicMock(return_value=context)
    monkeypatch.setattr(preview.asyncpg, "create_pool", create_pool)
    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/test")
    monkeypatch.setenv("ROW_RETENTION_TABLES", "email_send_log")
    assert await preview.main() == 0
    assert create_pool.call_args.kwargs["server_settings"] == {
        "default_transaction_read_only": "on"
    }
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        f"{period.table} {period.days} {'on' if period.table == 'email_send_log' else 'off'} 0"
        for period in retention.PERIODS
    ]
    assert all(call.args[0].startswith("SELECT") for call in pool.fetchval.call_args_list)
