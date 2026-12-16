"""A mail with a personal link goes to its recipient only, as the Visa Clock confirmation does.

Each mail is sent by its real caller (the portal sign-in link, the portal invitation, the
newsletter confirmation) through the real ``/send-email`` route and its copy rule; recording
doubles stand in for the HTTP client and the three mail providers. Nothing leaves the process;
all data is synthetic.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.modules.notifications import router as route
from backend.app.routers import auth as auth_module
from backend.app.routers.newsletter import send_confirmation_email
from backend.app.routers.portal_invite import send_portal_invite_email
from backend.app.services.internal_email import FORWARDED_EMAIL_TYPES, send_internal_email

OUTSIDE = "person@example.test"
LINK = "https://example.test/personal-link-1234"
ROUTE = "backend.app.modules.notifications.router"
CHAINS = [
    ((), ["brevo"]),
    (("brevo",), ["brevo", "resend"]),
    (("brevo", "resend"), ["brevo", "resend", "zoho"]),
]
PERSONAL_LINK_TYPES = {
    "portal_login_link",
    "portal_invitation",
    "newsletter_confirmation",
}


class _Providers:
    """Recording doubles for the three providers; ``fail`` names the ones that refuse."""

    def __init__(self, fail: tuple[str, ...] = ()) -> None:
        self.calls: list[tuple[str, str, str, list[str] | None, list[str] | None]] = []
        self.fail = fail

    def _make(self, name: str):
        async def sender(to, subject, body, cc, bcc=None, attachments=None, **kw):
            self.calls.append((name, to, body, cc, bcc))
            return name not in self.fail

        return AsyncMock(side_effect=sender)

    def patches(self):
        return (
            patch(f"{ROUTE}._send_via_brevo", new=self._make("brevo")),
            patch(f"{ROUTE}._send_via_resend", new=self._make("resend")),
            patch(f"{ROUTE}._send_via_zoho_smtp", new=self._make("zoho")),
        )


class _RouteClient:
    """An HTTP client whose POST is answered by the real route."""

    def __init__(self, *_args, **_kwargs) -> None:
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def post(self, url, headers=None, json=None, **_kw):
        answer = await route.send_direct_email(route.SendEmailRequest(**json), _auth={})
        response = MagicMock()
        response.raise_for_status = MagicMock()
        response.json = MagicMock(return_value=answer.model_dump())
        return response


def _pool():
    """The audit trail is out of scope here: its two calls are doubled."""
    return (
        patch(
            "backend.app.services.internal_email.log_email_attempt",
            new=AsyncMock(return_value=1),
        ),
        patch("backend.app.services.internal_email.record_email_result", new=AsyncMock()),
    )


async def _portal_login_link():
    return await auth_module._send_magic_link_email(OUTSIDE, None, LINK)


async def _portal_invitation():
    a, b = _pool()
    with a, b:
        await send_portal_invite_email(
            to=OUTSIDE, client_name="Test Client", invite_url=LINK, db_pool=MagicMock(), client_id=1
        )
    return True


async def _newsletter_confirmation():
    await send_confirmation_email(email=OUTSIDE, token="t" * 40)
    return True


CALLERS = {
    "portal_login_link": _portal_login_link,
    "portal_invitation": _portal_invitation,
    "newsletter_confirmation": _newsletter_confirmation,
}


async def _run(caller, providers: _Providers):
    client = _RouteClient()
    p1, p2, p3 = providers.patches()
    with (
        patch("httpx.AsyncClient", _RouteClient),
        patch(
            "backend.app.services.internal_email.get_email_client",
            new=AsyncMock(return_value=client),
        ),
        p1,
        p2,
        p3,
    ):
        return await caller()


@pytest.mark.asyncio
@pytest.mark.parametrize("name", sorted(CALLERS))
@pytest.mark.parametrize(("fail", "expected"), CHAINS)
async def test_the_mail_has_one_recipient_with_every_provider(name, fail, expected):
    providers = _Providers(fail=fail)
    assert await _run(CALLERS[name], providers) is not False
    assert [c[0] for c in providers.calls] == expected
    for _provider, to, _body, cc, bcc in providers.calls:
        assert to == OUTSIDE
        assert cc is None
        assert bcc is None


@pytest.mark.asyncio
@pytest.mark.parametrize("name", sorted(CALLERS))
async def test_the_link_is_in_the_body(name):
    providers = _Providers()
    await _run(CALLERS[name], providers)
    body = providers.calls[0][2]
    if name == "newsletter_confirmation":
        assert "/api/blog/newsletter/confirm?token=" + "t" * 40 in body
    else:
        assert LINK in body


@pytest.mark.asyncio
async def test_an_ordinary_mail_to_the_same_address_keeps_its_copy():
    providers = _Providers()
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
        sent = await send_internal_email(to=OUTSIDE, subject="s", body="<p>b</p>")
    assert sent is True
    assert providers.calls == [("brevo", OUTSIDE, "<p>b</p>", [route._ACCOUNTING_CC], None)]


@pytest.mark.parametrize("name", sorted(PERSONAL_LINK_TYPES))
def test_each_personal_link_type_is_in_both_sets(name):
    assert name in FORWARDED_EMAIL_TYPES
    assert name in route._CREDENTIAL_DELIVERY_EMAIL_TYPES


def test_a_type_in_one_set_is_in_the_other():
    # garuda_magic_link is sent with a key, which carries the type already.
    assert route._CREDENTIAL_DELIVERY_EMAIL_TYPES - FORWARDED_EMAIL_TYPES == {"garuda_magic_link"}
    assert FORWARDED_EMAIL_TYPES <= route._CREDENTIAL_DELIVERY_EMAIL_TYPES


def test_the_invitation_keeps_the_audit_treatment_it_had_under_its_old_type():
    from backend.services.notifications.email_audit import (
        CRITICAL_EMAIL_TYPES,
        NON_RESURRECTABLE_EMAIL_TYPES,
    )

    assert "portal_invitation" in CRITICAL_EMAIL_TYPES
    assert "portal_invitation" in NON_RESURRECTABLE_EMAIL_TYPES
