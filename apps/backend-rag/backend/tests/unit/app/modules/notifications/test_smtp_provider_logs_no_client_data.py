"""SMTPProvider and SendGridProvider log no subject, recipient, name, passport-like value or
exception text, and attach no traceback."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.modules.notifications.service import SendGridProvider, SMTPProvider

_LOGGER = "backend.app.modules.notifications.service"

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


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [RuntimeError(_ERROR_TEXT), OSError(_ERROR_TEXT)])
async def test_the_smtp_failure_logs_the_class_only(error, monkeypatch, caplog):
    monkeypatch.setenv("SMTP_USER", "u")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    provider = SMTPProvider()
    monkeypatch.setattr(f"{_LOGGER}.aiosmtplib.send", AsyncMock(side_effect=error))
    with caplog.at_level(logging.DEBUG, logger=_LOGGER):
        ok = await provider.send_email(
            to_email="client.probe@example.com", subject=_SUBJECT, html_body=f"<p>{_NAME}</p>"
        )
    assert ok is False
    assert any(type(error).__name__ in r.getMessage() for r in caplog.records)
    _assert_clean(caplog.records)


@pytest.mark.asyncio
async def test_the_smtp_success_log_carries_no_subject_or_recipient(monkeypatch, caplog):
    monkeypatch.setenv("SMTP_USER", "u")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    provider = SMTPProvider()
    monkeypatch.setattr(f"{_LOGGER}.aiosmtplib.send", AsyncMock(return_value=None))
    with caplog.at_level(logging.DEBUG, logger=_LOGGER):
        ok = await provider.send_email(
            to_email="client.probe@example.com", subject=_SUBJECT, html_body="<p>x</p>"
        )
    assert ok is True
    assert "Email sent via SMTP" in _rendered(caplog.records)
    assert "client.probe" not in _rendered(caplog.records)
    _assert_clean(caplog.records)


@pytest.mark.asyncio
async def test_the_sendgrid_failures_log_no_client_data(caplog):
    provider = SendGridProvider(api_key="sg_probe")
    boom = RuntimeError(_ERROR_TEXT)
    with (
        patch(f"{_LOGGER}.aiohttp.ClientSession", MagicMock(side_effect=boom)),
        caplog.at_level(logging.DEBUG, logger=_LOGGER),
    ):
        ok = await provider.send_email(
            to_email="client.probe@example.com", subject=_SUBJECT, html_body="<p>x</p>"
        )
    assert ok is False
    _assert_clean(caplog.records)
