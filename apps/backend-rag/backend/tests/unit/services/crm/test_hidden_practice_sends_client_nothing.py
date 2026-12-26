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
from backend.services.crm import practice_status_listener as listener_mod
from backend.services.crm.automation import ProcessAutomationService, team_address
from backend.services.crm.completed_process_service import team_recipient
from backend.services.crm.practice_status_listener import PracticeStatusListener
from backend.services.crm.waiting_documents_service import WaitingDocumentsService
from backend.services.invoicing.accounting import ACCOUNTING_EMAIL
from backend.services.notifications.recipient_redirects import (
    RECIPIENT_REDIRECTS,
    redirect_recipients,
)


@pytest.fixture(autouse=True)
def _client_not_told_yet(monkeypatch):
    """No earlier payment email: the pools here are doubles and cannot answer the check
    (test_payment_mail_not_repeated_integration.py reads a real log)."""
    monkeypatch.setattr(listener_mod, "client_told_today", AsyncMock(return_value=False))


CLIENT = "client@example.invalid"
TEAM = "synthetic.staff@balizero.com"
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


OUTSIDE = "someone@example.invalid"
OTHER = "Other.Staff@BALIZERO.com"
# What the practice names as assignee and creator, and who the team's mail is addressed to.
FILED = [
    (TEAM, OTHER, [TEAM]),
    (CLIENT, OTHER, [OTHER]),
    (f"{CLIENT}, {TEAM}", OTHER, [TEAM]),
    (f"{TEAM},{OTHER}", None, [TEAM, OTHER]),
    (f"{TEAM};{CLIENT}", None, [ACCOUNTING_EMAIL]),
    (f"Synthetic Staff <{TEAM}>", None, [ACCOUNTING_EMAIL]),
    (f"{TEAM}.example.invalid", None, [ACCOUNTING_EMAIL]),
    ("staff@not-balizero.com", None, [ACCOUNTING_EMAIL]),
    (None, "system_auto_practice_creator", [ACCOUNTING_EMAIL]),
    (None, CLIENT, [ACCOUNTING_EMAIL]),
    (None, None, [ACCOUNTING_EMAIL]),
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
    return [recipient]


async def _milestone(listener, practice):
    listener._process_svc._fetch_practice_data = AsyncMock(return_value=practice)
    listener._process_svc._fetch_client_data = AsyncMock(return_value=_CLIENT_ROW)
    await listener._send_milestone_email(7, "approved", TEAM)
    return _recipients(listener._send_via_internal_api)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path", [_payment, _process_start, _waiting_documents, _completed, _milestone]
)
@pytest.mark.parametrize(("assigned_to", "created_by", "expected"), FILED)
async def test_the_team_mail_of_a_hidden_practice_goes_to_company_mailboxes_only(
    listener, path, assigned_to, created_by, expected
):
    practice = _practice(False, assigned_to=assigned_to, created_by=created_by)
    ((to),) = await path(listener, practice)
    assert to.split(", ") == expected


@pytest.mark.parametrize("flag", [True, None])
@pytest.mark.parametrize("assigned_to", [OUTSIDE, f"{CLIENT}, {TEAM}"])
def test_a_visible_practice_keeps_its_team_address(flag, assigned_to):
    assert team_address(_practice(flag, assigned_to=assigned_to)) == assigned_to


COMPANY = "@balizero.com"
TEAM_TYPES = [
    "payment_team",
    "process_start_team",
    "waiting_docs_team",
    "completion_team",
    "milestone_hidden_team",
]


@pytest.mark.parametrize("email_type", TEAM_TYPES)
@pytest.mark.parametrize("to", [OUTSIDE, TEAM, *RECIPIENT_REDIRECTS])
def test_what_the_send_endpoint_adds_to_a_team_mail_is_a_company_mailbox(to, email_type):
    """The endpoint adds a company copy to every mail (owner's rule) and redirects retired
    addresses. Both stay inside the company, so neither can reach a client's own mailbox."""
    cc, bcc = _enforce_balizero_cc(to, None, None, email_type, None)
    final_to, cc, bcc = redirect_recipients(to, cc, bcc)
    reached = [a for a in [final_to, *(cc or []), *(bcc or [])] if a != OUTSIDE]
    assert reached
    assert all(a.lower().endswith(COMPANY) for a in reached)
