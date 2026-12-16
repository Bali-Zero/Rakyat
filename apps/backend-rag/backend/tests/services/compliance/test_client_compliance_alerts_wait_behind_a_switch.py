"""Client compliance alerts (mail and WhatsApp) go out only behind CLIENT_COMPLIANCE_ALERTS_ENABLED.

The portal-user resolver injected here stands in for the column that the schema may lack;
the switch, not that column, decides. No database: a fake connection records the log rows.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any
from unittest.mock import AsyncMock

import pytest

from backend.services.compliance.alert_dispatcher import AlertDispatcher
from backend.services.compliance.alert_repository import AlertRow

ENV = "CLIENT_COMPLIANCE_ALERTS_ENABLED"
PORTAL_USER = "00000000-0000-0000-0000-0000000000b1"


class _FakeConn:
    """Both preferences on; nothing sent before; records every notification_log insert."""

    def __init__(self) -> None:
        self.logged: list[str] = []

    async def fetchval(self, query: str, *args: Any) -> Any:
        return None

    async def fetchrow(self, query: str, *args: Any) -> dict[str, bool]:
        return {"email_enabled": True, "wa_enabled": True}

    async def execute(self, query: str, *args: Any) -> None:
        self.logged.append(args[1])


def _alert(severity: str = "critical") -> AlertRow:
    return AlertRow(
        alert_id=f"alert_{severity}",
        client_id=1,
        category="visa_expiry",
        severity=severity,
        status="pending",
        deadline=date.today() + timedelta(days=7),
        days_until=7,
        compliance_item_ref="doc_1",
        dedup_key="visa:1:doc_1",
        message_it="it",
        message_en="en",
        message_id="id",
        suggested_action="renew",
        estimated_cost_idr=None,
        evidence_refs=[],
        nb2_ref=None,
    )


def _rig() -> tuple[AlertDispatcher, _FakeConn, dict[str, AsyncMock]]:
    svc = {k: AsyncMock() for k in ("email", "telegram", "inapp", "wa")}
    conn = _FakeConn()
    dispatcher = AlertDispatcher(
        None,
        connection=conn,  # type: ignore[arg-type]
        email_service=svc["email"],
        telegram_service=svc["telegram"],
        inapp_service=svc["inapp"],
        wa_service=svc["wa"],
        _resolve_portal_user_id=lambda client_id: PORTAL_USER,
    )
    return dispatcher, conn, svc


@pytest.mark.parametrize("value", [None, "", "1", "yes", "false", "tru"])
@pytest.mark.parametrize("severity", ["warning", "urgent", "critical"])
async def test_off_sends_nothing_to_the_client(
    monkeypatch: pytest.MonkeyPatch, value: str | None, severity: str
) -> None:
    if value is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, value)
    dispatcher, conn, svc = _rig()

    await dispatcher.dispatch(_alert(severity))

    svc["email"].send.assert_not_awaited()
    svc["wa"].send.assert_not_awaited()
    assert "email_client" not in conn.logged and "wa_client" not in conn.logged
    assert "inapp_team" in conn.logged  # the team channels keep working
    svc["inapp"].emit.assert_awaited()


async def test_off_still_calls_the_team_channels_as_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(ENV, raising=False)
    dispatcher, conn, svc = _rig()

    await dispatcher.dispatch(_alert("critical"))

    svc["telegram"].send_message.assert_awaited_once()
    svc["inapp"].emit.assert_awaited_once()
    assert sorted(conn.logged) == ["inapp_team", "telegram_owner"]


async def test_the_expiry_email_switch_does_not_arm_this_door(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(ENV, raising=False)
    monkeypatch.setenv("CLIENT_EXPIRY_EMAILS_ENABLED", "true")
    dispatcher, conn, svc = _rig()

    await dispatcher.dispatch(_alert("critical"))

    svc["email"].send.assert_not_awaited()
    svc["wa"].send.assert_not_awaited()


@pytest.mark.parametrize("value", ["true", "TRUE", " true ", "True "])
async def test_on_sends_to_the_client_as_before(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(ENV, value)
    dispatcher, conn, svc = _rig()

    await dispatcher.dispatch(_alert("critical"))

    svc["email"].send.assert_awaited_once()
    svc["wa"].send.assert_awaited_once()
    assert {"email_client", "wa_client"} <= set(conn.logged)


async def test_the_hold_back_is_one_info_line_without_client_id(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv(ENV, raising=False)
    dispatcher, _conn, _svc = _rig()
    with caplog.at_level(logging.INFO, logger="backend.services.compliance.alert_dispatcher"):
        for _ in range(3):
            await dispatcher.dispatch(_alert("urgent"))

    held = [r for r in caplog.records if "held back" in r.getMessage()]
    assert len(held) == 1 and held[0].levelno == logging.INFO
    assert "client_id" not in held[0].getMessage()
