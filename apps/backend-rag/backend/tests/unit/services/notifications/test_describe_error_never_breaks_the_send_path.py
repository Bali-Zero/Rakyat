"""A response/status getter that raises must not change what the send path answers or records."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.modules.notifications.router import SendEmailRequest, send_direct_email
from backend.services.crm.automation import _send_with_brevo_fallback
from backend.services.notifications.resend_http import send_via_resend

_NAME = "Zorblax Quenterfield"


class _HostileError(RuntimeError):
    @property
    def response(self):
        raise RuntimeError(f"getter for {_NAME}")


class _HostileStatus(RuntimeError):
    class _R:
        @property
        def status_code(self):
            raise RuntimeError(f"status for {_NAME}")

    response = _R()


@pytest.mark.asyncio
@pytest.mark.parametrize("error_cls", [_HostileError, _HostileStatus])
async def test_the_router_still_answers_with_success_false(error_cls):
    req = SendEmailRequest(to="team.probe@balizero.com", subject="s", body="<p>x</p>")
    with (
        patch(
            "backend.app.modules.notifications.service.SMTPProvider.send_email",
            new=AsyncMock(side_effect=error_cls("boom")),
        ),
        patch("backend.app.modules.notifications.router._send_via_brevo", new=AsyncMock(return_value=False)),
        patch("backend.app.modules.notifications.router._send_via_resend", new=AsyncMock(return_value=False)),
    ):
        resp = await send_direct_email(req, _auth={})
    assert resp.success is False


@pytest.mark.asyncio
@pytest.mark.parametrize("error_cls", [_HostileError, _HostileStatus])
async def test_resend_still_returns_false(error_cls, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_probe")
    fake = MagicMock()
    fake.post = AsyncMock(side_effect=error_cls("boom"))
    with patch(
        "backend.services.notifications.resend_http.get_email_client",
        new=AsyncMock(return_value=fake),
    ):
        assert await send_via_resend(to_email="c@example.com", subject="s", body="b") is False


@pytest.mark.asyncio
@pytest.mark.parametrize("error_cls", [_HostileError, _HostileStatus])
async def test_the_crm_still_writes_its_terminal_failed_row(error_cls):
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.__aexit__.return_value = False
    client.post = AsyncMock(side_effect=error_cls("boom"))
    record = AsyncMock()
    with (
        patch("backend.services.crm.automation.httpx.AsyncClient", MagicMock(return_value=client)),
        patch("backend.services.crm.automation.log_email_attempt", new=AsyncMock(return_value=1)),
        patch("backend.services.crm.automation.record_email_result", new=record),
        patch("backend.services.crm.automation.notify_email_failure_critical", new=MagicMock()),
        pytest.raises(error_cls),
    ):
        await _send_with_brevo_fallback(MagicMock(), "c@example.com", "s", "b", email_type="x")
    assert record.await_args.kwargs["status"] == "failed"
