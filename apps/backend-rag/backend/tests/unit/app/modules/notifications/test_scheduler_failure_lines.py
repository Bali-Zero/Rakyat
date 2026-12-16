"""The scheduler's failure lines name the failure kind and where it was raised, never the exception
text or a traceback (a database error of the daily check can echo bound values)."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

try:  # the venv of a seat may lack apscheduler: the log lines do not need the real one
    import apscheduler  # noqa: F401
except ImportError:  # pragma: no cover
    import sys
    import types

    for _name in (
        "apscheduler",
        "apscheduler.schedulers",
        "apscheduler.schedulers.asyncio",
        "apscheduler.triggers",
        "apscheduler.triggers.cron",
        "apscheduler.triggers.date",
        "apscheduler.events",
    ):
        sys.modules.setdefault(_name, types.ModuleType(_name))
    sys.modules["apscheduler.schedulers.asyncio"].AsyncIOScheduler = object
    sys.modules["apscheduler.triggers.cron"].CronTrigger = object
    sys.modules["apscheduler.triggers.date"].DateTrigger = object
    sys.modules["apscheduler.events"].EVENT_JOB_MISSED = 1 << 7

from backend.app.modules.notifications import scheduler as sched  # noqa: E402
from backend.app.setup.logging_config import StructuredFormatter

_NAME = "Zorblax Quenterfield"
_PASSPORT = "Q9X7741K2"
_LEAK = f"insert failed for {_NAME} ({_PASSPORT})"


def _render(records) -> str:
    fmt = StructuredFormatter()
    return "\n".join(fmt.format(r) + "\n" + repr(vars(r)) for r in records)


def _assert_clean(records) -> None:
    assert records
    out = _render(records)
    for needle in (_NAME, "Quenterfield", _PASSPORT, "insert failed"):
        assert needle not in out, needle
    assert all(r.exc_info is None for r in records)


@pytest.mark.asyncio
async def test_the_daily_check_failure_logs_no_exception_text(caplog):
    scheduler = sched.NotificationScheduler(db_pool=MagicMock())
    with (
        patch.object(sched, "get_clients_from_db", AsyncMock(side_effect=ValueError(_LEAK))),
        caplog.at_level(logging.DEBUG, logger=sched.logger.name),
    ):
        await scheduler._daily_check()
    assert "Daily check failed: ValueError at " in _render(caplog.records)
    _assert_clean([r for r in caplog.records if r.levelno >= logging.ERROR])


@pytest.mark.asyncio
async def test_the_send_pending_failure_logs_no_exception_text(caplog):
    scheduler = sched.NotificationScheduler(db_pool=MagicMock())
    service = MagicMock()
    service.get_pending_alerts = AsyncMock(side_effect=RuntimeError(_LEAK))
    with (
        patch.object(sched, "NotificationService", return_value=service),
        caplog.at_level(logging.DEBUG, logger=sched.logger.name),
    ):
        await scheduler._send_pending_alerts()
    assert "Failed to send pending alerts: RuntimeError at " in _render(caplog.records)
    _assert_clean([r for r in caplog.records if r.levelno >= logging.ERROR])
