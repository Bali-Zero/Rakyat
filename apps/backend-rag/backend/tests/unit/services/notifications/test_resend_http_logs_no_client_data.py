"""The Resend fallback logs no subject, name, passport-like value, response body or exception text."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from backend.services.notifications.resend_http import send_via_resend

_LOGGER = "backend.services.notifications.resend_http"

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


def _resp(status: int, text: str = "{}") -> MagicMock:
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status
    resp.text = text
    return resp


_OUTCOMES = [
    pytest.param(AsyncMock(return_value=_resp(202)), True, id="sent"),
    pytest.param(AsyncMock(return_value=_resp(422, _ERROR_TEXT)), False, id="http-422"),
    pytest.param(AsyncMock(side_effect=httpx.ConnectError(_ERROR_TEXT)), False, id="exception"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("post", "expected"), _OUTCOMES)
async def test_no_outcome_logs_client_data(post, expected, monkeypatch, caplog):
    monkeypatch.setenv("RESEND_API_KEY", "re_probe")
    fake = MagicMock()
    fake.post = post
    with (
        patch(f"{_LOGGER}.get_email_client", new=AsyncMock(return_value=fake)),
        caplog.at_level(logging.DEBUG, logger=_LOGGER),
    ):
        got = await send_via_resend(to_email="client.probe@example.com", subject=_SUBJECT, body="b")
    assert got is expected
    assert caplog.records
    _assert_clean(caplog.records)
