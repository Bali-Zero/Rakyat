"""A practice hidden from the client (client_visible = false) mails the client nothing.

Covers the listener (payment and milestone mails), the process-start mail
(automation) and the waiting-documents mail. Team mail still goes; true and
NULL keep today's behaviour. The invoice run is deliberately not covered:
sending an invoice is an explicit team gesture.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from backend.app.modules.notifications.router import _enforce_balizero_cc
from backend.services.crm.automation import ProcessAutomationService, team_address
from backend.services.crm.completed_process_service import team_recipient
from backend.services.crm.practice_status_listener import PracticeStatusListener
from backend.services.crm.waiting_documents_service import WaitingDocumentsService
from backend.services.notifications.recipient_redirects import (
    RECIPIENT_REDIRECTS,
    redirect_recipients,
)

CLIENT = "client@example.invalid"
TEAM = "team@example.invalid"
FLAGS = [(False, False), (None, True), (True, True)]


def _practice(flag, **extra):
    data = {
        "id": 7,
        "client_id": 1,
        "practice_type_name": "KITAS",
        "quoted_price": 1,
        "assigned_to": TEAM,
        "created_by": TEAM,
        "payment_status": "unpaid",
    }
    if flag is not None:
        data["client_visible"] = flag
    else:
        data["client_visible"] = None
    data.update(extra)
    return data


_CLIENT_ROW = {"id": 1, "full_name": "Synthetic Person", "email": CLIENT}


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
        yield lst


def _recipients(mock):
    return [c.args[0] for c in mock.await_args_list]


@pytest.mark.asyncio
@pytest.mark.parametrize(("flag", "client_mailed"), FLAGS)
async def test_the_payment_mail_to_the_client_follows_the_flag(listener, flag, client_mailed):
    listener._process_svc._fetch_practice_data = AsyncMock(return_value=_practice(flag))
    listener._process_svc._fetch_client_data = AsyncMock(return_value=_CLIENT_ROW)

    await listener._send_payment_emails(7, triggered_by=TEAM)

    recipients = _recipients(listener._send_via_internal_api)
    assert (CLIENT in recipients) is client_mailed
    assert TEAM in recipients, "the team mail always goes"


@pytest.mark.asyncio
@pytest.mark.parametrize(("flag", "client_mailed"), FLAGS)
async def test_the_milestone_mail_follows_the_flag_and_a_skip_is_not_audited(
    listener, flag, client_mailed
):
    listener._process_svc._fetch_practice_data = AsyncMock(return_value=_practice(flag))
    listener._process_svc._fetch_client_data = AsyncMock(return_value=_CLIENT_ROW)
    audit = AsyncMock(return_value=7)

    with patch("backend.services.crm.practice_status_listener.log_email_attempt", audit):
        await listener._send_milestone_email(7, "approved", TEAM)

    assert (CLIENT in _recipients(listener._send_via_internal_api)) is client_mailed
    audited = [c.kwargs["email_type"] for c in audit.await_args_list]
    # a skipped client mail is not recorded; the team notice has its own type
    assert audited == (["status_approved_client"] if client_mailed else ["milestone_hidden_team"])


@pytest.mark.asyncio
@pytest.mark.parametrize(("flag", "client_mailed"), FLAGS)
async def test_the_process_start_mail_follows_the_flag(flag, client_mailed):
    svc = ProcessAutomationService(AsyncMock())
    svc._send_client_process_start_email = AsyncMock()
    svc._send_team_leader_notification = AsyncMock()
    with (
        patch(
            "backend.services.crm.automation._fetch_practice_with_client",
            AsyncMock(return_value=(_practice(flag), _CLIENT_ROW)),
        ),
        patch("backend.services.crm.automation._log_activity", AsyncMock()),
    ):
        result = await svc.trigger_on_process_start(7, TEAM)

    assert svc._send_client_process_start_email.await_count == (1 if client_mailed else 0)
    assert svc._send_team_leader_notification.await_count == 1
    assert result["client_notified"] is client_mailed


@pytest.mark.asyncio
@pytest.mark.parametrize(("flag", "client_mailed"), FLAGS)
async def test_the_waiting_documents_mail_follows_the_flag(flag, client_mailed):
    svc = WaitingDocumentsService(AsyncMock())
    svc._fetch_practice_data = AsyncMock(return_value=_practice(flag))
    svc._fetch_client_data = AsyncMock(return_value=_CLIENT_ROW)
    svc._send_client_documents_request = AsyncMock()
    svc._send_team_leader_notification = AsyncMock()
    svc._log_activity = AsyncMock()

    result = await svc.trigger_on_waiting_documents(7, TEAM)

    assert svc._send_client_documents_request.await_count == (1 if client_mailed else 0)
    assert svc._send_team_leader_notification.await_count == 1
    assert result["client_notified"] is client_mailed
    description = svc._log_activity.await_args.kwargs["description"]
    assert ("and client" in description) is client_mailed


# The client's own mailbox, written another way, filed as the team's address.
CLIENT_AGAIN = "Client@EXAMPLE.invalid"
MISFILED = [
    ({"assigned_to": CLIENT_AGAIN, "created_by": TEAM}, [TEAM]),
    ({"assigned_to": CLIENT_AGAIN, "created_by": CLIENT_AGAIN}, []),
    ({"assigned_to": None, "created_by": CLIENT_AGAIN}, []),
]


async def _payment(listener, practice):
    listener._process_svc._fetch_practice_data = AsyncMock(return_value=practice)
    listener._process_svc._fetch_client_data = AsyncMock(return_value=_CLIENT_ROW)
    await listener._send_payment_emails(7, triggered_by=TEAM)
    return _recipients(listener._send_via_internal_api)


async def _process_start(listener, practice):
    svc = ProcessAutomationService(AsyncMock())
    svc._send_team_leader_notification = AsyncMock()
    log = AsyncMock()
    with (
        patch(
            "backend.services.crm.automation._fetch_practice_with_client",
            AsyncMock(return_value=(practice, _CLIENT_ROW)),
        ),
        patch("backend.services.crm.automation._log_activity", log),
    ):
        await svc.trigger_on_process_start(7, TEAM)
    sent = [c.kwargs["team_leader_email"] for c in svc._send_team_leader_notification.mock_calls]
    assert ("nothing sent" in log.await_args.args[4]) is (not sent)
    return sent


async def _waiting_documents(listener, practice):
    svc = WaitingDocumentsService(AsyncMock())
    svc._fetch_practice_data = AsyncMock(return_value=practice)
    svc._fetch_client_data = AsyncMock(return_value=_CLIENT_ROW)
    svc._send_team_leader_notification = AsyncMock()
    svc._log_activity = AsyncMock()
    await svc.trigger_on_waiting_documents(7, TEAM)
    sent = [c.kwargs["team_leader_email"] for c in svc._send_team_leader_notification.mock_calls]
    assert ("nothing sent" in svc._log_activity.await_args.kwargs["description"]) is (not sent)
    return sent


async def _completed(listener, practice):
    recipient, reason = team_recipient(practice, CLIENT)
    assert reason == "hidden_from_client"
    return [recipient] if recipient else []


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [_payment, _process_start, _waiting_documents, _completed])
@pytest.mark.parametrize(("filed", "expected"), MISFILED)
async def test_the_team_mail_of_a_hidden_practice_never_goes_to_the_client(
    listener, path, filed, expected
):
    assert await path(listener, _practice(False, **filed)) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["submitted", "approved"])
async def test_the_hidden_milestone_notice_never_goes_to_the_client(listener, status):
    practice = _practice(False, assigned_to=CLIENT_AGAIN)
    listener._process_svc._fetch_practice_data = AsyncMock(return_value=practice)
    listener._process_svc._fetch_client_data = AsyncMock(return_value=_CLIENT_ROW)
    await listener._send_milestone_email(7, status, TEAM)
    assert _recipients(listener._send_via_internal_api) == []


@pytest.mark.parametrize("flag", [True, None])
def test_a_visible_practice_keeps_its_team_address(flag):
    filed = _practice(flag, assigned_to=CLIENT_AGAIN)
    assert team_address(filed, CLIENT) == CLIENT_AGAIN


COMPANY = "@balizero.com"
TEAM_TYPES = [
    "payment_team",
    "process_start_team",
    "waiting_docs_team",
    "completion_team",
    "milestone_hidden_team",
]


@pytest.mark.parametrize("email_type", TEAM_TYPES)
@pytest.mark.parametrize("to", [TEAM, *RECIPIENT_REDIRECTS])
def test_what_the_send_endpoint_adds_to_a_team_mail_is_a_company_mailbox(to, email_type):
    """The endpoint adds a company copy to every mail (owner's rule) and redirects retired
    addresses. Both stay inside the company, so neither can reach a client's own mailbox."""
    cc, bcc = _enforce_balizero_cc(to, None, None, email_type, None)
    final_to, cc, bcc = redirect_recipients(to, cc, bcc)
    added = [a for a in [final_to, *(cc or []), *(bcc or [])] if a != TEAM]
    assert added
    assert all(a.lower().endswith(COMPANY) for a in added)
