"""email_audit's three DB-failure warnings log the exception class, never its text."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest

from backend.services.notifications.email_audit import log_email_attempt, record_email_result

_NAME = "Zorblax Quenterfield"
_PASSPORT = "Q9X7741K2"
_ERROR_TEXT = f"duplicate key value violates unique constraint (to_email)=({_NAME} {_PASSPORT})"
_LOGGER = "backend.services.notifications.email_audit"


def _rendered(records) -> str:
    fmt = logging.Formatter()
    parts = []
    for rec in records:
        parts += [
            rec.getMessage(),
            fmt.format(rec),
            str(rec.exc_text),
            str(rec.stack_info),
            repr(rec.__dict__),
        ]
    return "\n".join(parts)


def _clean(records) -> None:
    out = _rendered(records)
    for needle in (_NAME, "Quenterfield", _PASSPORT, "duplicate key"):
        assert needle not in out, needle
    assert all(r.exc_info is None for r in records)


def _broken_pool(error):
    pool = MagicMock()
    pool.acquire = MagicMock(side_effect=error)
    return pool


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [RuntimeError(_ERROR_TEXT), ValueError(_ERROR_TEXT)])
async def test_log_email_attempt_failure_logs_no_client_data(error, caplog):
    with caplog.at_level(logging.DEBUG, logger=_LOGGER):
        got = await log_email_attempt(_broken_pool(error), email_type="x", to_email="a@example.com")
    assert got is None
    assert any("log_email_attempt failed" in r.getMessage() for r in caplog.records)
    assert any(type(error).__name__ in r.getMessage() for r in caplog.records)
    _clean(caplog.records)


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [RuntimeError(_ERROR_TEXT), ValueError(_ERROR_TEXT)])
async def test_record_email_result_failures_log_no_client_data(error, caplog):
    with caplog.at_level(logging.DEBUG, logger=_LOGGER):
        await record_email_result(_broken_pool(error), 7, status="failed", provider="brevo")
    msgs = " ".join(r.getMessage() for r in caplog.records)
    assert "record_email_result failed" in msgs
    _clean(caplog.records)
