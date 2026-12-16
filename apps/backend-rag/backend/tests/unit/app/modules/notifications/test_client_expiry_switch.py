"""The client expiry mail switch: off unless the exact word true, checked first."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest

from backend.app.modules.notifications import service as svc
from backend.app.modules.notifications.models import AlertStatus, AlertType, ClientAlert


def _alert(
    alert_type: AlertType = AlertType.VISA_CRITICAL, alert_id: int | None = 5
) -> ClientAlert:
    return ClientAlert(
        id=alert_id,
        client_id=1,
        alert_type=alert_type,
        message="m",
        email_subject="s",
        email_body="<p>b</p>",
        created_at=datetime.now(timezone.utc),
    )


def _service() -> tuple[svc.NotificationService, Mock]:
    provider = Mock()
    provider.send_email = AsyncMock(return_value=True)
    service = svc.NotificationService(MagicMock(), email_provider=provider)
    service._update_alert_status = AsyncMock()
    service._get_team_leader_email = AsyncMock(return_value=None)
    return service, provider


@pytest.mark.parametrize("value", [None, "", " ", "false", "1", "yes", "on", "truee"])
def test_anything_but_the_word_true_is_off(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv(svc.CLIENT_EXPIRY_EMAILS_ENV, raising=False)
    else:
        monkeypatch.setenv(svc.CLIENT_EXPIRY_EMAILS_ENV, value)
    assert svc.client_expiry_emails_enabled() is False


@pytest.mark.parametrize("value", ["true", " TRUE ", "True"])
def test_only_the_word_true_is_on(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(svc.CLIENT_EXPIRY_EMAILS_ENV, value)
    assert svc.client_expiry_emails_enabled() is True


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [None, "", "false", "1", "yes"])
async def test_off_sends_nothing_and_suppresses_before_the_team_leader_lookup(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv(svc.CLIENT_EXPIRY_EMAILS_ENV, raising=False)
    else:
        monkeypatch.setenv(svc.CLIENT_EXPIRY_EMAILS_ENV, value)
    service, provider = _service()
    alert = _alert()

    result = await service.process_alert(alert, "c@example.com")

    provider.send_email.assert_not_called()
    service._get_team_leader_email.assert_not_called()
    service._update_alert_status.assert_awaited_once_with(
        alert, AlertStatus.SUPPRESSED, svc.EMAILS_OFF_REASON
    )
    assert result.success is False
    assert result.error_message == svc.EMAILS_OFF_REASON


@pytest.mark.asyncio
async def test_on_sends_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(svc.CLIENT_EXPIRY_EMAILS_ENV, "true")
    service, provider = _service()
    alert = _alert()

    result = await service.process_alert(alert, "c@example.com")

    provider.send_email.assert_awaited_once()
    service._update_alert_status.assert_awaited_once_with(alert, AlertStatus.SENT)
    assert result.success is True


def test_the_provider_is_not_built_while_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(svc.CLIENT_EXPIRY_EMAILS_ENV, raising=False)
    built = Mock()
    monkeypatch.setattr(svc.NotificationService, "_create_provider", built)
    svc.NotificationService(MagicMock())
    built.assert_not_called()


@pytest.mark.asyncio
async def test_a_service_built_off_builds_its_provider_when_the_switch_is_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(svc.CLIENT_EXPIRY_EMAILS_ENV, raising=False)
    provider = Mock()
    provider.send_email = AsyncMock(return_value=True)
    monkeypatch.setattr(svc.NotificationService, "_create_provider", Mock(return_value=provider))
    service = svc.NotificationService(MagicMock())
    service._update_alert_status = AsyncMock()
    service._get_team_leader_email = AsyncMock(return_value=None)
    monkeypatch.setenv(svc.CLIENT_EXPIRY_EMAILS_ENV, "true")

    await service.process_alert(_alert(), "c@example.com")

    provider.send_email.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_failed_suppression_write_still_sends_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(svc.CLIENT_EXPIRY_EMAILS_ENV, raising=False)
    service, provider = _service()
    service._update_alert_status = AsyncMock(side_effect=RuntimeError("db down"))

    result = await service.process_alert(_alert(), "c@example.com")

    provider.send_email.assert_not_called()
    assert result.success is False
