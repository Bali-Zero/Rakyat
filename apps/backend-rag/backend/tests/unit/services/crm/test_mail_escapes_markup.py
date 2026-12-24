"""A client or service name with markup never reaches a CRM e-mail as markup (be-crm-h61).

Every mail is sent from the company address, so an anchor or image tag in a name would render as
a link or a hidden image inside a trusted notice. Subjects stay plain text; wording is unchanged.
Synthetic data only; the HTTP layer is mocked, nothing is sent.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.crm import automation as auto
from backend.services.crm import practice_status_listener as listener_mod
from backend.services.crm.completed_process_service import CompletedProcessService
from backend.services.crm.waiting_documents_service import WaitingDocumentsService


@pytest.fixture(autouse=True)
def _client_not_told_yet(monkeypatch):
    """No earlier payment email: the pools here are doubles and cannot answer the check
    (test_payment_mail_not_repeated_integration.py reads a real log)."""
    monkeypatch.setattr(
        "backend.services.crm.practice_status_listener.client_told_today",
        AsyncMock(return_value=False),
    )


EVIL = '<a href="https://evil.example.test/x">Client Example</a><img src=x>'
EVIL_SERVICE = "Visa <b>Service</b>"
ORDINARY = "Client Example"
TO = "client.example@example.test"


def _no_markup(html_text: str) -> None:
    assert '<a href="https://evil' not in html_text
    assert "<img src=x>" not in html_text
    assert "<b>Service</b>" not in html_text
    assert "&lt;a href=" in html_text
    assert "&lt;img src=x&gt;" in html_text


def _practice(**extra) -> dict:
    return {
        "id": 7,
        "client_id": 3,
        "practice_type_name": EVIL_SERVICE,
        "assigned_to": "staff.example@example.test",
        "quoted_price": "1000",
        **extra,
    }


def _http_client(posted: list) -> AsyncMock:
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.__aexit__.return_value = False

    async def post(url, **kwargs):
        posted.append(kwargs["json"])
        return MagicMock()

    client.post = post
    return client


# ── practice_status_listener ──────────────────────────────────────────────


async def _payment_calls(name: str, service: str) -> list:
    listener = listener_mod.PracticeStatusListener("unused", MagicMock())
    practice = _practice(practice_type_name=service)
    listener._case = AsyncMock(return_value=(practice, {"full_name": name, "email": TO}))
    listener._send_logged = AsyncMock()
    await listener._send_payment_emails(7, triggered_by="staff.example@example.test")
    return listener._send_logged.await_args_list


async def _post_through_the_listener(subject: str, body: str, **kwargs) -> dict:
    listener = listener_mod.PracticeStatusListener("unused", MagicMock())
    posted: list = []
    answer = MagicMock()
    answer.json.return_value = {"success": True, "message": "ok"}
    client = _http_client(posted)

    async def post(url, **kw):
        posted.append(kw["json"])
        return answer

    client.post = post
    with patch.object(listener_mod.httpx, "AsyncClient", return_value=client):
        await listener._send_via_internal_api(TO, subject, body, **kwargs)
    return posted[0]


@pytest.mark.asyncio
async def test_payment_team_mail_escapes_the_name_and_keeps_the_subject_plain():
    calls = await _payment_calls(EVIL, EVIL_SERVICE)
    team = next(c for c in calls if c.args[0] == "payment_team")
    subject, body = team.args[4], team.args[5]
    _no_markup(body)
    assert subject == f"[PAYMENT IN] ✅ {EVIL} — {EVIL_SERVICE} — Proceed Now"


@pytest.mark.asyncio
async def test_payment_team_mail_goes_out_when_the_practice_has_no_type():
    calls = await _payment_calls("Client Example", None)
    team = next(c for c in calls if c.args[0] == "payment_team")
    assert "Immigration Service" in team.args[5]
    assert "None" not in team.args[4]


@pytest.mark.asyncio
async def test_payment_client_mail_posts_the_name_escaped():
    calls = await _payment_calls(EVIL, EVIL_SERVICE)
    client_call = next(c for c in calls if c.args[0] == "payment_client")
    subject, body = client_call.args[4], client_call.args[5]
    assert EVIL_SERVICE in subject
    posted = await _post_through_the_listener(subject, body, include_logo=True)
    _no_markup(posted["body"])
    assert posted["subject"] == subject


@pytest.mark.asyncio
async def test_milestone_mail_through_the_sender_escapes_the_name():
    subject, body = listener_mod._milestone_content(EVIL, EVIL_SERVICE, 7, "submitted", None)
    posted = await _post_through_the_listener(subject, body, include_logo=True)
    _no_markup(posted["body"])
    assert (
        posted["subject"]
        == subject
        == f"[CLIENT] 📤 Update: Your {EVIL_SERVICE} Has Been Submitted!"
    )
    assert "<br>" in posted["body"]


@pytest.mark.asyncio
async def test_ordinary_name_renders_unchanged():
    calls = await _payment_calls(ORDINARY, "Visa Service")
    team = next(c for c in calls if c.args[0] == "payment_team")
    assert ORDINARY in team.args[5]
    client_call = next(c for c in calls if c.args[0] == "payment_client")
    posted = await _post_through_the_listener(client_call.args[4], client_call.args[5])
    assert f"Hi {ORDINARY},<br>" in posted["body"]
    assert "&amp;" not in posted["body"]
    # the prebuilt team HTML is posted as it is: never escaped a second time
    prebuilt = await _post_through_the_listener("s", "<b>x</b>", prebuilt_html=True)
    assert prebuilt["body"] == "<b>x</b>"


# ── automation ────────────────────────────────────────────────────────────


async def _automation_post(method: str, **kwargs) -> dict:
    posted: list = []
    svc = auto.ProcessAutomationService(MagicMock())
    with (
        patch.object(auto.httpx, "AsyncClient", return_value=_http_client(posted)),
        patch.object(auto, "log_email_attempt", AsyncMock(return_value=1)),
        patch.object(auto, "record_email_result", AsyncMock()),
        patch.object(auto, "raise_if_not_delivered", MagicMock()),
    ):
        await getattr(svc, method)(**kwargs)
    return posted[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "to_key", "subject_prefix"),
    [
        ("_send_client_process_start_email", "client_email", "[CLIENT] 🎉 Great News "),
        (
            "_send_team_leader_notification",
            "team_leader_email",
            "[TEAM] 🚀 Let's Go! Process Started - ",
        ),
    ],
)
async def test_process_start_mails_escape_the_name(method, to_key, subject_prefix):
    posted = await _automation_post(
        method, **{to_key: TO, "client_name": EVIL, "practice_data": _practice()}
    )
    _no_markup(posted["body"])
    assert posted["subject"].startswith(subject_prefix)
    assert EVIL in posted["subject"]


@pytest.mark.asyncio
async def test_process_start_client_mail_ordinary_name_unchanged():
    posted = await _automation_post(
        "_send_client_process_start_email",
        client_email=TO,
        client_name=ORDINARY,
        practice_data=_practice(practice_type_name="Visa Service"),
    )
    assert posted["body"].startswith(f"Hi {ORDINARY},<br><br>Wonderful news!")


@pytest.mark.asyncio
async def test_prebuilt_html_through_the_automation_sender_is_not_escaped_again():
    posted: list = []
    with (
        patch.object(auto.httpx, "AsyncClient", return_value=_http_client(posted)),
        patch.object(auto, "log_email_attempt", AsyncMock(return_value=1)),
        patch.object(auto, "record_email_result", AsyncMock()),
        patch.object(auto, "raise_if_not_delivered", MagicMock()),
    ):
        await auto._send_with_brevo_fallback(
            MagicMock(), TO, "s", "<b>ready</b>", email_type="x", prebuilt_html=True
        )
    assert posted[0]["body"] == "<b>ready</b>"


# ── the sibling CRM senders with the same pattern ─────────────────────────


@pytest.mark.asyncio
async def test_waiting_documents_mails_escape_the_name():
    svc = WaitingDocumentsService(MagicMock())
    svc._send_with_brevo_fallback = AsyncMock()
    await svc._send_team_leader_notification(
        team_leader_email=TO, client_name=EVIL, practice_data=_practice()
    )
    _no_markup(svc._send_with_brevo_fallback.await_args.args[2])
    assert svc._send_with_brevo_fallback.await_args.args[1].count(EVIL) == 1

    posted: list = []
    client = AsyncMock()

    async def post(url, **kw):
        posted.append(kw["json"])
        return MagicMock()

    client.post = post
    plain = WaitingDocumentsService(MagicMock())
    with (
        patch(
            "backend.services.crm.waiting_documents_service.get_email_client",
            AsyncMock(return_value=client),
        ),
        patch(
            "backend.services.crm.waiting_documents_service.log_email_attempt",
            AsyncMock(return_value=1),
        ),
        patch("backend.services.crm.waiting_documents_service.record_email_result", AsyncMock()),
    ):
        await plain._send_client_documents_request(
            client_email=TO, client_name=EVIL, practice_data=_practice()
        )
    _no_markup(posted[0]["body"])


@pytest.mark.asyncio
async def test_waiting_documents_team_mail_goes_out_when_the_practice_has_no_type():
    svc = WaitingDocumentsService(MagicMock())
    svc._send_with_brevo_fallback = AsyncMock()
    await svc._send_team_leader_notification(
        team_leader_email=TO,
        client_name="Client Example",
        practice_data=_practice(practice_type_name=None),
    )
    assert "Immigration Service" in svc._send_with_brevo_fallback.await_args.args[2]


@pytest.mark.asyncio
async def test_completed_process_team_mail_escapes_the_name():
    svc = CompletedProcessService(MagicMock())
    svc._send_with_brevo_fallback = AsyncMock()
    await svc._send_team_leader_completion_notification(
        team_leader_email=TO, client_name=EVIL, practice_data=_practice(), reason="x"
    )
    _no_markup(svc._send_with_brevo_fallback.await_args.args[2])
    assert EVIL in svc._send_with_brevo_fallback.await_args.args[1]
