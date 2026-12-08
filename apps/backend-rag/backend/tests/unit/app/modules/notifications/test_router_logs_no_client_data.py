"""The email router's send chain logs no subject, name, passport-like value or exception text."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, patch

import pytest

from backend.app.modules.notifications.router import (
    SendEmailRequest,
    _send_via_zoho_smtp,
    send_direct_email,
)

_LOGGER = "backend.app.modules.notifications.router"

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
@pytest.mark.parametrize("provider", ["brevo", "zoho"])
async def test_the_success_log_carries_no_subject(provider, caplog):
    req = SendEmailRequest(
        to="team.probe@balizero.com" if provider == "zoho" else "ext.probe@example.com",
        subject=_SUBJECT,
        body=f"<p>{_NAME}</p>",
    )
    target = "_send_via_zoho_smtp" if provider == "zoho" else "_send_via_brevo"
    with (
        patch(f"{_LOGGER}.{target}", new=AsyncMock(return_value=True)),
        caplog.at_level(logging.DEBUG, logger=_LOGGER),
    ):
        resp = await send_direct_email(req, _auth={})
    assert resp.success is True
    assert any("Direct email sent to" in r.getMessage() for r in caplog.records)
    _assert_clean(caplog.records)


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [RuntimeError(_ERROR_TEXT), ValueError(_ERROR_TEXT)])
async def test_the_zoho_smtp_failure_logs_the_class_and_no_text(error, caplog):
    with (
        patch(
            "backend.app.modules.notifications.service.SMTPProvider.send_email",
            new=AsyncMock(side_effect=error),
        ),
        caplog.at_level(logging.DEBUG, logger=_LOGGER),
    ):
        ok = await _send_via_zoho_smtp("team.probe@balizero.com", _SUBJECT, "<p>x</p>", None)
    assert ok is False
    assert any(type(error).__name__ in r.getMessage() for r in caplog.records)
    _assert_clean(caplog.records)
