"""The notification service and router failure lines name the failure kind and where it was
raised, never the exception text, a response body, a traceback or a client's file name. Every
record is rendered through the production JSON formatter (and its whole __dict__, which Sentry
breadcrumbs read)."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import aiosmtplib
import pytest
from fastapi import BackgroundTasks, HTTPException

from backend.app.modules.notifications import router as router_mod
from backend.app.modules.notifications.models import AlertStatus, AlertType, ClientAlert
from backend.app.modules.notifications.service import (
    NotificationService,
    SendGridProvider,
    SMTPProvider,
)
from backend.app.setup.logging_config import StructuredFormatter

# A conftest elsewhere in the suite stubs this module when it is missing: these tests need the
# real classes, so a stub must fail loudly here.
assert isinstance(aiosmtplib.SMTPException, type), "aiosmtplib must be the real module"

_SERVICE = "backend.app.modules.notifications.service"
_ROUTER = "backend.app.modules.notifications.router"

# Invented values only (this repo is public).
_NAME = "Zorblax Quenterfield"
_PASSPORT = "Q9X7741K2"
_LEAK = f"550 mailbox for {_NAME} ({_PASSPORT}) rejected"
_NEEDLES = (_NAME, "Quenterfield", _PASSPORT, "mailbox for")


def _render(records) -> str:
    fmt = StructuredFormatter()
    return "\n".join(fmt.format(r) + "\n" + repr(vars(r)) for r in records)


def _assert_clean(records) -> None:
    assert records, "nothing was logged"
    out = _render(records)
    for needle in _NEEDLES:
        assert needle not in out, needle
    assert all(r.exc_info is None for r in records)
    assert all("Traceback" not in (r.exc_text or "") for r in records)


def _alert() -> ClientAlert:
    return ClientAlert(
        id=7,
        client_id=123,
        alert_type=AlertType.BIRTHDAY,
        status=AlertStatus.PENDING,
        message="m",
        email_subject="s",
        email_body="<p>b</p>",
        created_at=datetime.now(tz=timezone.utc),
    )


class _Response:
    def __init__(self, status, body):
        self.status = status
        self._body = body

    async def text(self):
        return self._body

    async def json(self):
        return {"errors": [{"message": self._body}]}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False


def _session(response):
    session = MagicMock()
    session.post.return_value = response
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    return session


@pytest.mark.asyncio
async def test_a_sendgrid_rejection_returns_false_and_logs_no_body(caplog):
    provider = SendGridProvider(api_key="sg_probe")
    session = _session(_Response(400, _LEAK))
    with (
        patch(f"{_SERVICE}.aiohttp.ClientSession", MagicMock(return_value=session)),
        caplog.at_level(logging.DEBUG, logger=_SERVICE),
    ):
        ok = await provider.send_email(
            to_email="client.probe@example.com", subject="s", html_body="<p>x</p>"
        )
    assert ok is False
    assert any("SendGrid API error" in r.getMessage() for r in caplog.records)
    _assert_clean(caplog.records)


@pytest.mark.asyncio
async def test_process_alert_failure_names_the_kind_and_the_place_only(caplog):
    provider = MagicMock()
    provider.send_email = AsyncMock(side_effect=aiosmtplib.SMTPRecipientRefused(550, _LEAK, _LEAK))
    service = NotificationService(db_pool=MagicMock(), email_provider=provider)
    service._update_alert_status = AsyncMock()
    with caplog.at_level(logging.DEBUG, logger=_SERVICE):
        result = await service.process_alert(_alert(), "client.probe@example.com")
    assert result.success is False
    out = _render(caplog.records)
    assert "aiosmtplib.SMTPRecipientRefused code=550" in out
    assert re.search(r"at \S+:\d+", out)
    _assert_clean(caplog.records)


@pytest.mark.asyncio
async def test_the_batch_loop_failure_names_the_kind_and_the_place_only(caplog):
    service = NotificationService(db_pool=MagicMock(), email_provider=MagicMock())
    service._process_one = AsyncMock(side_effect=ValueError(_LEAK))
    with caplog.at_level(logging.DEBUG, logger=_SERVICE):
        results = await service.process_alerts_batch([_alert()], AsyncMock())
    assert [r.success for r in results] == [False]
    out = "\n".join(StructuredFormatter().format(r) for r in caplog.records)
    assert "ValueError" in out and "continuing with the rest of the batch" in out
    # the batch result still carries the text for the caller; only the LOG is clean
    _assert_clean(caplog.records)


@pytest.mark.asyncio
async def test_the_attachment_warning_logs_the_count_and_the_extension_only(monkeypatch, caplog):
    monkeypatch.setenv("SMTP_USER", "u")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    provider = SMTPProvider()
    monkeypatch.setattr(f"{_SERVICE}.aiosmtplib.send", AsyncMock(return_value=None))
    attachments = [
        {"name": f"{_NAME} passport {_PASSPORT}.PDF", "content": "abc"},
        {"filename": f"{_NAME}.png", "content": "abc"},
    ]
    with caplog.at_level(logging.DEBUG, logger=_SERVICE):
        ok = await provider.send_email(
            to_email="client.probe@example.com",
            subject="s",
            html_body="<p>x</p>",
            attachments=attachments,
        )
    assert ok is True
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert "2 in this mail" in warnings[0].getMessage()
    assert "extension .pdf" in warnings[0].getMessage()
    assert "extension .png" in warnings[1].getMessage()
    _assert_clean(caplog.records)


class _BoomPool:
    def acquire(self):
        raise RuntimeError(_LEAK)


@pytest.mark.asyncio
async def test_the_router_status_failure_logs_no_exception_text(caplog):
    with caplog.at_level(logging.DEBUG, logger=_ROUTER), pytest.raises(HTTPException):
        await router_mod.get_notification_status(current_user={}, pool=_BoomPool())
    out = _render(caplog.records)
    assert "Failed to get status: RuntimeError at " in out
    _assert_clean(caplog.records)


@pytest.mark.asyncio
async def test_the_router_expiry_check_failure_logs_no_exception_text(caplog):
    request = router_mod.CheckRequest()
    with (
        patch(f"{_ROUTER}.get_clients_from_db", AsyncMock(side_effect=ValueError(_LEAK))),
        caplog.at_level(logging.DEBUG, logger=_ROUTER),
        pytest.raises(HTTPException),
    ):
        await router_mod.run_expiry_check(
            request=request, background_tasks=BackgroundTasks(), current_user={}, pool=MagicMock()
        )
    out = _render(caplog.records)
    assert "Expiry check failed: ValueError at " in out
    _assert_clean(caplog.records)


@pytest.mark.asyncio
async def test_the_router_send_pending_failure_logs_no_exception_text(caplog):
    service = MagicMock()
    service.get_pending_alerts = AsyncMock(side_effect=RuntimeError(_LEAK))
    with (
        patch(f"{_ROUTER}.is_crm_admin", return_value=True),
        patch(f"{_ROUTER}.NotificationService", return_value=service),
        caplog.at_level(logging.DEBUG, logger=_ROUTER),
        pytest.raises(HTTPException),
    ):
        await router_mod.send_pending_alerts(current_user={}, pool=MagicMock())
    out = _render(caplog.records)
    assert "Failed to send pending alerts: RuntimeError at " in out
    _assert_clean(caplog.records)


def _no_record_attribute_holds(records, needles) -> None:
    """Sentry copies every non-standard LogRecord attribute into the event: none may hold text."""
    for r in records:
        for key, value in vars(r).items():
            if key in ("args", "msg"):
                continue
            for needle in needles:
                assert needle not in repr(value), (key, needle)


@pytest.mark.asyncio
async def test_a_failed_failure_record_logs_the_kind_and_no_extra_text(caplog):
    provider = MagicMock()
    provider.send_email = AsyncMock(side_effect=RuntimeError("provider down"))
    service = NotificationService(db_pool=MagicMock(), email_provider=provider)
    service._update_alert_status = AsyncMock(side_effect=ValueError(_LEAK))
    with caplog.at_level(logging.DEBUG, logger=_SERVICE):
        result = await service.process_alert(_alert(), "client.probe@example.com")
    assert result.success is False
    out = _render(caplog.records)
    assert "Could not record alert failure (ValueError at " in out
    _assert_clean(caplog.records)
    _no_record_attribute_holds(caplog.records, _NEEDLES)


@pytest.mark.asyncio
async def test_a_failed_team_leader_lookup_logs_the_kind_and_no_extra_text(caplog):
    provider = MagicMock()
    provider.send_email = AsyncMock(return_value=True)
    service = NotificationService(db_pool=MagicMock(), email_provider=provider)
    service._update_alert_status = AsyncMock()
    service._get_team_leader_email = AsyncMock(side_effect=ValueError(_LEAK))
    alert = _alert()
    alert.alert_type = AlertType.PASSPORT_CRITICAL
    with caplog.at_level(logging.DEBUG, logger=_SERVICE):
        result = await service.process_alert(alert, "client.probe@example.com")
    assert result.success is True
    out = _render(caplog.records)
    assert "Team leader lookup failed (ValueError at " in out
    _assert_clean(caplog.records)
    _no_record_attribute_holds(caplog.records, _NEEDLES)
