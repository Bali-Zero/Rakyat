"""A hidden practice tells the client nothing, and the team still hears of the milestone.

submitted / approved: the listener sends the assigned member its own audited mail; completed:
CompletedProcessService sends exactly one team notification; the activity log of on_process
says what really happened.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import BackgroundTasks

from backend.services.crm import practice_delivery
from backend.services.crm.automation import ProcessAutomationService
from backend.services.crm.completed_process_service import (
    CompletedProcessService,
    team_recipient,
)
from backend.services.crm.practice_status_listener import (
    HIDDEN_MILESTONE_TEAM_EMAIL_TYPE,
    PracticeStatusListener,
)
from backend.services.crm.waiting_documents_service import WaitingDocumentsService
from backend.services.invoicing.accounting import ACCOUNTING_EMAIL
from backend.services.notifications.email_audit import NON_RESURRECTABLE_EMAIL_TYPES

CLIENT = "client@example.invalid"
TEAM = "synthetic.staff@balizero.com"
CLIENT_ROW = {"id": 1, "full_name": "Synthetic Person", "email": CLIENT}
STATUSES = ["submitted", "approved", "completed"]


def _practice(flag, **extra):
    data = {
        "id": 7,
        "client_id": 1,
        "practice_type_name": "KITAS",
        "assigned_to": TEAM,
        "created_by": TEAM,
        "payment_status": "unpaid",
        "client_visible": flag,
    }
    data.update(extra)
    return data


@pytest.fixture
def listener():
    with (
        patch("backend.services.crm.practice_status_listener.ProcessAutomationService"),
        patch(
            "backend.services.crm.practice_status_listener.log_email_attempt",
            AsyncMock(return_value=7),
        ),
        patch("backend.services.crm.practice_status_listener.record_email_result", AsyncMock()),
    ):
        lst = PracticeStatusListener(db_dsn="postgres://fake:5432/test", db_pool=AsyncMock())
        lst._send_via_internal_api = AsyncMock()
        lst._completion_wording = AsyncMock(return_value="legacy")
        yield lst


def _seed(lst, flag, **extra):
    lst._process_svc._fetch_practice_data = AsyncMock(return_value=_practice(flag, **extra))
    lst._process_svc._fetch_client_data = AsyncMock(return_value=CLIENT_ROW)


def _addresses(call):
    """Every address a send carries: To, CC and BCC."""
    cc = call.kwargs.get("cc")
    bcc = call.kwargs.get("bcc")
    return [
        call.args[0],
        *(cc if isinstance(cc, list) else [cc]),
        *(bcc if isinstance(bcc, list) else [bcc]),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["submitted", "approved"])
async def test_hidden_milestone_goes_to_the_team_only(listener, status):
    _seed(listener, False)
    await listener._send_milestone_email(7, status, TEAM)

    calls = listener._send_via_internal_api.await_args_list
    assert len(calls) == 1
    assert CLIENT not in _addresses(calls[0])
    assert calls[0].args[0] == TEAM
    assert "client not notified" in calls[0].args[1]
    assert (
        "NOT notified" in calls[0].args[2] and "hidden from the client portal" in calls[0].args[2]
    )


@pytest.mark.asyncio
async def test_hidden_completed_sends_no_listener_mail_at_all(listener):
    _seed(listener, False)
    await listener._send_milestone_email(7, "completed", TEAM)
    assert listener._send_via_internal_api.await_count == 0


@pytest.mark.asyncio
async def test_hidden_with_nobody_assigned_tells_the_creator(listener):
    _seed(listener, False, assigned_to=None)
    await listener._send_milestone_email(7, "approved", TEAM)
    ((call,),) = [(c,) for c in listener._send_via_internal_api.await_args_list]
    assert call.args[0] == TEAM


@pytest.mark.asyncio
async def test_the_team_mail_is_audited_with_a_type_that_is_not_a_client_one(listener):
    _seed(listener, False)
    audit = AsyncMock(return_value=7)
    with patch("backend.services.crm.practice_status_listener.log_email_attempt", audit):
        await listener._send_milestone_email(7, "approved", TEAM)
    assert audit.await_args.kwargs["email_type"] == HIDDEN_MILESTONE_TEAM_EMAIL_TYPE
    assert not HIDDEN_MILESTONE_TEAM_EMAIL_TYPE.endswith("_client")
    assert HIDDEN_MILESTONE_TEAM_EMAIL_TYPE in NON_RESURRECTABLE_EMAIL_TYPES


@pytest.mark.asyncio
@pytest.mark.parametrize("status", STATUSES)
@pytest.mark.parametrize("flag", [True, None])
async def test_visible_and_null_keep_the_client_mail_with_its_cc(listener, status, flag):
    _seed(listener, flag)
    await listener._send_milestone_email(7, status, TEAM)

    calls = listener._send_via_internal_api.await_args_list
    assert len(calls) == 1
    assert calls[0].args[0] == CLIENT
    assert calls[0].kwargs["cc"] == TEAM


def _completed_service(practice):
    svc = CompletedProcessService(MagicMock())
    svc._fetch_practice_data = AsyncMock(return_value=practice)
    svc._fetch_client_data = AsyncMock(return_value=CLIENT_ROW)
    svc._log_activity = AsyncMock()
    svc._send_with_brevo_fallback = AsyncMock()
    return svc


@pytest.mark.asyncio
async def test_completed_hidden_gives_the_team_exactly_one_notification():
    svc = _completed_service(_practice(False))
    result = await svc.trigger_on_completed(7, TEAM)

    assert result == {"success": True, "team_notified": True}
    ((call,),) = [(c,) for c in svc._send_with_brevo_fallback.await_args_list]
    assert call.args[0] == TEAM
    assert "NOT notified" in call.args[2]
    assert "hidden from the client portal" in call.args[2]


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", [True, None])
async def test_completed_visible_keeps_its_old_behaviour(flag):
    svc = _completed_service(_practice(flag))
    result = await svc.trigger_on_completed(7, TEAM)
    assert result == {"success": True, "team_notified": False}
    assert svc._send_with_brevo_fallback.await_count == 0


async def _on_process_description(flag, **extra):
    svc = ProcessAutomationService(AsyncMock())
    svc._send_client_process_start_email = AsyncMock()
    svc._send_team_leader_notification = AsyncMock()
    log = AsyncMock()
    with (
        patch(
            "backend.services.crm.automation._fetch_practice_with_client",
            AsyncMock(return_value=(_practice(flag, **extra), CLIENT_ROW)),
        ),
        patch("backend.services.crm.automation._log_activity", log),
    ):
        await svc.trigger_on_process_start(7, TEAM)
    return log.await_args.args[-1]


@pytest.mark.asyncio
async def test_on_process_activity_text_for_a_hidden_practice_says_what_happened():
    text = await _on_process_description(False)
    assert text == (
        "Process started - notification sent to team leader (client not notified: "
        "practice hidden from the client)"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", [True, None])
async def test_on_process_activity_text_for_a_visible_practice_is_unchanged(flag):
    text = await _on_process_description(flag)
    assert text == "Process started - notifications sent to client and team leader"


@pytest.mark.asyncio
async def test_on_process_activity_text_for_a_hidden_paid_practice_does_not_claim_payment_mail():
    text = await _on_process_description(False, payment_status="paid")
    assert "client not notified" in text and "payment emails" not in text
    assert await _on_process_description(True, payment_status="paid") == (
        "Process started - no start emails (the payment emails already covered it)"
    )


@pytest.mark.parametrize(
    ("flag", "queued"),
    [
        (False, ["trigger_on_completed"]),
        (True, ["notify_practice_status_changed", "trigger_on_completed"]),
        (None, ["notify_practice_status_changed", "trigger_on_completed"]),
    ],
)
def test_final_delivery_queues_the_team_run_whatever_the_flag(flag, queued):
    tasks = BackgroundTasks()
    practice = {"id": 7, "client_id": 1, "name": "KITAS", "client_visible": flag}
    practice_delivery.queue_completed(MagicMock(), practice, TEAM, tasks)
    assert [task.func.__name__ for task in tasks.tasks] == queued


@pytest.mark.parametrize("flag", [False, True, None])
async def test_the_documents_mail_to_the_team_says_whether_the_client_was_told(flag):
    svc = WaitingDocumentsService(MagicMock())
    svc._send_with_brevo_fallback = AsyncMock()
    await svc._send_team_leader_notification(TEAM, "Synthetic Person", _practice(flag))
    body = svc._send_with_brevo_fallback.await_args.args[2]
    told = "A request email has already been sent to the client automatically."
    not_told = "The client was NOT notified because the practice is hidden from the client portal."
    assert (told in body, not_told in body) == (flag is not False, flag is False)


def test_a_hidden_completion_is_never_addressed_to_a_program_name():
    hidden = _practice(False, assigned_to=None, created_by="system_auto_practice_creator")
    assert team_recipient(hidden, CLIENT) == (ACCOUNTING_EMAIL, "hidden_from_client")
    hidden["created_by"] = TEAM
    assert team_recipient(hidden, CLIENT) == (TEAM, "hidden_from_client")
