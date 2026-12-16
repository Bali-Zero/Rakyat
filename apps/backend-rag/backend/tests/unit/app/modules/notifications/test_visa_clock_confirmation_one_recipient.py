"""The Visa Clock confirmation mail has ONE recipient; the reminders keep their copy.

The link in the confirmation proves that the owner of the address agreed, so a copy would let a
second person press the button. Every test goes through the real chain: the sender
(``send_internal_email``), the real ``/send-email`` route and its copy rule, and recording
doubles in place of the three mail providers. Nothing leaves the process; all data is synthetic.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.modules.notifications import router as route
from backend.app.services.internal_email import FORWARDED_EMAIL_TYPES, send_internal_email

OUTSIDE = "person@example.test"
KEY = "12345678-1234-5678-1234-567812345678"
ROUTE = "backend.app.modules.notifications.router"


class _Providers:
    """Recording doubles for the three providers; ``fail`` names the ones that refuse."""

    def __init__(self, fail: tuple[str, ...] = ()) -> None:
        self.calls: list[tuple[str, str, list[str] | None, list[str] | None]] = []
        self.keys: list[str | None] = []
        self.fail = fail

    def _make(self, name: str):
        async def sender(to, subject, body, cc, bcc=None, attachments=None, **kw):
            self.calls.append((name, to, cc, bcc))
            self.keys.append(kw.get("idempotency_key"))
            return name not in self.fail

        return AsyncMock(side_effect=sender)

    def patches(self):
        return (
            patch(f"{ROUTE}._send_via_brevo", new=self._make("brevo")),
            patch(f"{ROUTE}._send_via_resend", new=self._make("resend")),
            patch(f"{ROUTE}._send_via_zoho_smtp", new=self._make("zoho")),
        )


class _RouteClient:
    """The HTTP client of ``send_internal_email``, answered by the real route."""

    def __init__(self) -> None:
        self.payloads: list[dict] = []

    async def post(self, url, headers=None, json=None):
        self.payloads.append(dict(json))
        answer = await route.send_direct_email(route.SendEmailRequest(**json), _auth={})
        response = MagicMock()
        response.raise_for_status = MagicMock()
        response.json = MagicMock(return_value=answer.model_dump())
        return response


async def _send(providers: _Providers, **kwargs) -> tuple[bool, _RouteClient]:
    client = _RouteClient()
    p1, p2, p3 = providers.patches()
    with (
        patch(
            "backend.app.services.internal_email.get_email_client",
            new=AsyncMock(return_value=client),
        ),
        p1,
        p2,
        p3,
    ):
        sent = await send_internal_email(to=OUTSIDE, subject="s", body="<p>b</p>", **kwargs)
    return sent, client


@pytest.mark.asyncio
async def test_confirmation_to_an_outside_address_has_one_recipient_and_no_copy():
    providers = _Providers()
    sent, client = await _send(providers, email_type="visa_clock_confirmation")
    assert sent is True
    assert providers.calls == [("brevo", OUTSIDE, None, None)]
    assert providers.keys == [None]  # no key: the fallback chain stays available
    assert "idempotency_key" not in client.payloads[0]
    assert client.payloads[0]["email_type"] == "visa_clock_confirmation"
    assert "cc" not in client.payloads[0]


@pytest.mark.asyncio
async def test_confirmation_stays_single_recipient_when_a_provider_fails_and_the_next_is_used():
    providers = _Providers(fail=("brevo", "resend"))
    sent, _ = await _send(providers, email_type="visa_clock_confirmation")
    assert sent is True
    assert [c[0] for c in providers.calls] == ["brevo", "resend", "zoho"]
    assert all(c[1] == OUTSIDE and c[2] is None and c[3] is None for c in providers.calls)


@pytest.mark.asyncio
async def test_a_reminder_to_the_same_address_keeps_the_copy():
    providers = _Providers()
    sent, client = await _send(providers)  # what fire_due sends: no type
    assert sent is True
    assert providers.calls == [("brevo", OUTSIDE, [route._ACCOUNTING_CC], None)]
    assert "email_type" not in client.payloads[0]


@pytest.mark.asyncio
async def test_the_garuda_magic_link_is_unchanged():
    providers = _Providers()
    sent, client = await _send(providers, email_type="garuda_magic_link", idempotency_key=KEY)
    assert sent is True
    assert providers.calls == [("brevo", OUTSIDE, None, None)]
    assert client.payloads[0]["email_type"] == "garuda_magic_link"
    assert client.payloads[0]["idempotency_key"] == KEY


@pytest.mark.asyncio
async def test_a_type_outside_the_fixed_set_without_a_key_sends_the_same_request_as_before():
    providers = _Providers()
    sent, client = await _send(providers, email_type="invoice_client")
    assert sent is True
    assert client.payloads[0] == {"to": OUTSIDE, "subject": "s", "body": "<p>b</p>"}
    assert providers.calls == [("brevo", OUTSIDE, [route._ACCOUNTING_CC], None)]


@pytest.mark.asyncio
async def test_a_type_outside_the_fixed_set_with_a_key_keeps_its_old_request():
    providers = _Providers()
    _, client = await _send(providers, email_type="garuda_voa_x", idempotency_key=KEY)
    assert client.payloads[0] == {
        "to": OUTSIDE,
        "subject": "s",
        "body": "<p>b</p>",
        "idempotency_key": KEY,
        "email_type": "garuda_voa_x",
    }


def test_only_the_personal_link_mails_are_forwarded_without_a_key():
    assert FORWARDED_EMAIL_TYPES == {
        "visa_clock_confirmation",
        "portal_login_link",
        "portal_invitation",
        "newsletter_confirmation",
    }
    assert route._CREDENTIAL_DELIVERY_EMAIL_TYPES == {
        "garuda_magic_link",
        *FORWARDED_EMAIL_TYPES,
    }


@pytest.mark.asyncio
async def test_the_scheduler_sends_the_confirmation_with_its_type_and_no_key_or_pool(monkeypatch):
    from datetime import datetime, timezone

    from backend.services.notifications.funnel_email import scheduler

    repo = SimpleNamespace(
        claim_confirmation=AsyncMock(return_value=True), release_confirmation=AsyncMock()
    )
    anchor = SimpleNamespace(id=7, email=OUTSIDE)
    monkeypatch.setattr(scheduler, "issue_confirmation_token", lambda _a: "t" * 40)
    monkeypatch.setattr(scheduler, "confirmation_url", lambda t: f"https://example.test/{t}")
    seen = AsyncMock(return_value=True)
    monkeypatch.setattr(scheduler, "send_internal_email", seen)
    await scheduler._send_confirmation_once(repo, anchor, now=datetime.now(timezone.utc))
    kwargs = seen.call_args.kwargs
    assert kwargs["email_type"] == "visa_clock_confirmation"
    assert "idempotency_key" not in kwargs and "pool" not in kwargs
    assert "cc" not in kwargs
