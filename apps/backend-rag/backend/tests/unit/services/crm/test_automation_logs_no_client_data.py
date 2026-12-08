"""The process-start email path in crm/automation.py logs no client data: no subject, name,
passport-like value or exception text, only the class and the HTTP status."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from backend.services.crm.automation import ProcessAutomationService, _send_with_brevo_fallback

_LOGGER = "backend.services.crm.automation"

# Invented values only (this repo is public): a name and a passport-like number.
_NAME = "Zorblax Quenterfield"
_PASSPORT = "Q9X7741K2"
_SUBJECT = f"Welcome {_NAME} passport {_PASSPORT}"
_ERROR_TEXT = f"550 mailbox for {_NAME} ({_PASSPORT}) rejected"


def _rendered(records) -> str:
    """Everything a handler could emit for these records: message, exc_text, stack_info and
    the whole __dict__ (extra fields included)."""
    fmt = logging.Formatter()
    parts = []
    for rec in records:
        parts.append(rec.getMessage())
        parts.append(fmt.format(rec))  # fills exc_text from exc_info
        parts.append(str(rec.exc_text))
        parts.append(str(rec.stack_info))
        parts.append(repr(rec.__dict__))
    return "\n".join(parts)


def _assert_clean(records) -> None:
    out = _rendered(records)
    for needle in (_NAME, "Quenterfield", _PASSPORT, "mailbox for"):
        assert needle not in out, needle
    assert all(r.exc_info is None for r in records)


def _pool():
    pool = MagicMock()
    conn = AsyncMock()

    class _Ctx:
        async def __aenter__(self):
            return conn

        async def __aexit__(self, *a):
            pass

    pool.acquire = MagicMock(return_value=_Ctx())
    return pool


def _practice():
    return {
        "id": 1,
        "client_id": 10,
        "practice_type_name": "KITAS",
        "assigned_to": "lead.probe@example.com",
        "created_by": None,
    }


def _client():
    return {"id": 10, "full_name": _NAME, "email": "client.probe@example.com"}


_ERRORS = [
    pytest.param(RuntimeError(_ERROR_TEXT), id="runtime"),
    pytest.param(ValueError(_ERROR_TEXT), id="value"),
    pytest.param(
        httpx.HTTPStatusError(
            _ERROR_TEXT,
            request=httpx.Request("POST", "https://x.invalid/"),
            response=httpx.Response(502, text=_ERROR_TEXT),
        ),
        id="http-status",
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("error", _ERRORS)
async def test_the_brevo_send_failure_logs_no_client_data(error, caplog):
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.__aexit__.return_value = False
    client.post = AsyncMock(side_effect=error)
    with (
        patch("backend.services.crm.automation.httpx.AsyncClient", MagicMock(return_value=client)),
        patch("backend.services.crm.automation.log_email_attempt", new=AsyncMock(return_value=1)),
        patch("backend.services.crm.automation.record_email_result", new=AsyncMock()),
        patch("backend.services.crm.automation.notify_email_failure_critical", new=MagicMock()),
        caplog.at_level(logging.DEBUG, logger=_LOGGER),
        pytest.raises(type(error)),
    ):
        await _send_with_brevo_fallback(
            _pool(), "client.probe@example.com", _SUBJECT, f"dear {_NAME}", email_type="x"
        )
    assert any("Brevo failed for" in r.getMessage() for r in caplog.records)
    assert any(type(error).__name__ in r.getMessage() for r in caplog.records)
    _assert_clean(caplog.records)


@pytest.mark.asyncio
@pytest.mark.parametrize("error", _ERRORS)
@pytest.mark.parametrize("who", ["client", "team_leader"])
async def test_the_four_trigger_send_excepts_log_no_client_data(error, who, caplog):
    async def _send(*args, **kwargs):
        raise error

    svc = ProcessAutomationService(MagicMock())
    client = _client()
    if who == "client":
        practice = {**_practice(), "assigned_to": None}
    else:
        practice = _practice()
        client = {**client, "email": None}
    with (
        patch(
            "backend.services.crm.automation._fetch_practice_with_client",
            new=AsyncMock(return_value=(practice, client)),
        ),
        patch("backend.services.crm.automation._send_with_brevo_fallback", new=_send),
        patch("backend.services.crm.automation._log_activity", new=AsyncMock()),
        caplog.at_level(logging.DEBUG, logger=_LOGGER),
    ):
        result = await svc.trigger_on_process_start(1, "ops.probe@example.com")
    assert result["success"] is True
    assert any(r.levelno == logging.ERROR for r in caplog.records)
    _assert_clean(caplog.records)


@pytest.mark.asyncio
@pytest.mark.parametrize("error", _ERRORS)
async def test_the_outer_except_logs_no_client_data_and_still_returns_the_error(error, caplog):
    svc = ProcessAutomationService(MagicMock())
    with (
        patch(
            "backend.services.crm.automation._fetch_practice_with_client",
            new=AsyncMock(side_effect=error),
        ),
        caplog.at_level(logging.DEBUG, logger=_LOGGER),
    ):
        result = await svc.trigger_on_process_start(1, "ops.probe@example.com")
    assert result == {"success": False, "error": str(error)}  # the caller still gets it
    assert any("Process start automation failed" in r.getMessage() for r in caplog.records)
    _assert_clean(caplog.records)
