"""Practice kickoff and stale-practice mails count as sent only when the endpoint says so.

The internal send endpoint answers HTTP 200 with ``success: false`` when every provider failed
and with ``delivery_uncertain`` when a keyed send cannot be confirmed. The practice kickoff mail
wrote its idempotency marker on the 200 alone, so a failed mail was never retried; the stale
practice notifier counted the admin summary and every leader alert as delivered.

Not claimed here: a retry job for the kickoff, or email_send_log audit rows.
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

import backend.services.crm.stale_practice_notifier as stale_mod
import backend.services.crm.welcome.welcome_practice_service as kickoff_mod

FAILED = {"success": False, "message": "All providers failed: x"}
UNCERTAIN = {"success": False, "message": "delivery uncertain", "delivery_uncertain": True}
SENT = {"success": True, "message": "Email sent"}


def _patch_http(monkeypatch: pytest.MonkeyPatch, body: Any) -> list[httpx.Request]:
    calls: list[httpx.Request] = []
    real = httpx.AsyncClient

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=body)

    def factory(**kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(answer)
        return real(**kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    return calls


# ── practice kickoff mail ─────────────────────────────────────────────────────


def _pool() -> tuple[MagicMock, AsyncMock]:
    conn = AsyncMock()
    conn.fetchval = AsyncMock(return_value=None)  # nothing sent before
    acquired = MagicMock()
    acquired.__aenter__ = AsyncMock(return_value=conn)
    acquired.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquired)
    return pool, conn


async def _kickoff(monkeypatch: pytest.MonkeyPatch, body: Any) -> tuple[bool, AsyncMock]:
    monkeypatch.setattr(kickoff_mod, "_EMAIL_PRACTICE_ACTIVE", True)
    _patch_http(monkeypatch, body)
    pool, conn = _pool()
    sent = await kickoff_mod._send_email(
        practice_id=7,
        client_id=3,
        client={"email": "client@example.test"},
        lang="en",
        first_name="Test",
        advisor_name="Advisor",
        advisor_email="advisor@example.test",
        practice_type_code="KITAS",
        service_name="Test service",
        db_pool=pool,
    )
    return sent, conn


@pytest.mark.asyncio
async def test_failed_kickoff_mail_writes_no_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    sent, conn = await _kickoff(monkeypatch, FAILED)
    assert sent is False
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_uncertain_kickoff_mail_is_not_sent_but_is_never_requeued(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent, conn = await _kickoff(monkeypatch, UNCERTAIN)
    assert sent is False
    conn.execute.assert_awaited_once()
    details = conn.execute.await_args.args[3]
    assert "practice_id=7" in details
    assert "uncertain=1" in details


@pytest.mark.asyncio
async def test_delivered_kickoff_mail_writes_the_plain_marker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent, conn = await _kickoff(monkeypatch, SENT)
    assert sent is True
    conn.execute.assert_awaited_once()
    details = conn.execute.await_args.args[3]
    assert "practice_id=7" in details
    assert "uncertain" not in details


# ── stale practice notifier ───────────────────────────────────────────────────


def _notifier(
    monkeypatch: pytest.MonkeyPatch,
    assignees: tuple[Any, ...] = ("zz.leader1@balizero.com", "zz.leader2@balizero.com"),
) -> stale_mod.StalePracticeNotifier:
    notifier = stale_mod.StalePracticeNotifier(MagicMock())
    stale = [
        {
            "id": i,
            "client_name": f"Client {i}",
            "practice_type_name": "Type",
            "status": "in_progress",
            "assigned_to": assignee,
            "days_stale": 9,
            "updated_at": None,
        }
        for i, assignee in enumerate(assignees, start=1)
    ]
    monkeypatch.setattr(notifier, "_get_stale_practices", AsyncMock(return_value=stale))
    return notifier


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [FAILED, UNCERTAIN], ids=["failed", "uncertain"])
async def test_stale_notifier_counts_nothing_the_endpoint_refused(
    monkeypatch: pytest.MonkeyPatch, body: Any
) -> None:
    calls = _patch_http(monkeypatch, body)
    result = await _notifier(monkeypatch).check_and_notify()
    assert len(calls) == 3  # admin summary + two leaders were attempted
    assert result["admin_notified"] is False
    assert result["leaders_notified"] == 0
    assert len(result["errors"]) == 3


@pytest.mark.asyncio
async def test_stale_notifier_keeps_its_counts_when_the_mails_went_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_http(monkeypatch, SENT)
    result = await _notifier(monkeypatch).check_and_notify()
    assert result["admin_notified"] is True
    assert result["leaders_notified"] == 2
    assert result["errors"] == []


ONE, TWO = "zz.leader1@balizero.com", "zz.leader2@balizero.com"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("assignees", "written_to"),
    [
        ((ONE, ONE, TWO), [ONE, TWO]),  # one mail per leader, as before
        ((f"{ONE}, {TWO}",), [ONE, TWO]),
        ((f"{ONE},{ONE}",), [ONE]),
        (("client@example.test",), []),  # an outside address, the client's own included
        ((f"client@example.test,{ONE}",), [ONE]),
        ((f"Client <{ONE}>", "client@balizero.com.example.test", "garuda"), []),
        ((None, ""), []),
    ],
)
async def test_the_reminder_is_written_to_company_mailboxes_only(
    monkeypatch: pytest.MonkeyPatch, assignees: tuple[Any, ...], written_to: list[str]
) -> None:
    calls = _patch_http(monkeypatch, SENT)
    result = await _notifier(monkeypatch, assignees).check_and_notify()

    summary, *reminders = [json.loads(call.content) for call in calls]
    assert [mail["to"] for mail in reminders] == written_to
    assert result["leaders_notified"] == len(written_to) and result["errors"] == []
    # whoever the assignee is, the practice is in the summary, once
    assert summary["to"] == stale_mod.settings.admin_notification_email
    for i in range(1, len(assignees) + 1):
        assert f"Client {i}<" in summary["body"]
    # a leader reads a practice once, however often the assignee field names them
    for mail in reminders:
        assert mail["body"].count(">#1</a>") <= 1
