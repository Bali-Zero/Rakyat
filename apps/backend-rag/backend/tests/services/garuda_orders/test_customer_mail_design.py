"""Customer-only correspondence. Never dispatch real mail in these tests."""

from __future__ import annotations

from html.parser import HTMLParser
from unittest.mock import AsyncMock

import pytest

from backend.services.garuda_orders import outbox_handlers as jobs
from backend.services.garuda_portal.customer_email import portal_email
from backend.services.portal.portal_mail import invitation_email, sign_in_email


class _Message(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links = []
        self.tags = []
        self.text = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == "a":
            self.links.append(dict(attrs).get("href"))

    def handle_data(self, data):
        self.text.append(data)


def _render_all():
    order = jobs.OrderEmailFacts(
        "ord_test", "test@example.invalid", "issuance", 750000, "paid", False
    )
    late = jobs.LateRefundFacts(order.order_id, order.email, order.case_type, "refund")
    yield "payment", jobs.PaymentPaidEmailHandler._body(order)
    yield "checkout", jobs.CheckoutReadyEmailHandler._body(order, "https://pay.invalid/test")
    yield "failure", jobs.PaymentFailedEmailHandler._body(order, "Please check with your bank.")
    yield "expiry", jobs.PaymentExpiredEmailHandler._body(order)
    yield "refund", jobs.RefundEmailHandler._body(order)
    yield "returned", jobs.LateRefundConfirmationEmailHandler._body(late)
    yield "received", jobs.PracticeReceivedEmailHandler._body(order)
    for key, _, copy, states in jobs._PRACTICE_TRANSITION_EMAILS:
        facts = jobs.PracticeTransitionEmailFacts(
            order.order_id, order.email, "extension", states[0], None, None, False
        )
        yield key, jobs._practice_transition_body(copy)(facts)


def test_every_transactional_state_has_a_readable_single_action_with_a_preview(monkeypatch):
    monkeypatch.setenv("GARUDA_TRACKER_BASE_URL", "https://example.invalid/orders")
    mail = dict(_render_all())
    assert len(mail) == 14
    for state, markup in mail.items():
        doc = _Message(markup)
        assert doc.tags.count("h1") == 1, state
        assert 'name="viewport"' in markup and 'role="presentation"' in markup, state
        assert "max-width:600px" in markup and "display:none" in markup, state
        assert not {"script", "style", "img", "form"}.intersection(doc.tags), state
        assert doc.links.count("https://example.invalid/orders/ord_test") == 1, state
        assert "test@example.invalid" not in markup
        assert all(link.startswith("https://") for link in doc.links)
        assert len(markup.encode()) < 30000
        text = " ".join(" ".join(doc.text).split())
        assert "Bali Zero Visa on Arrival Indonesia" in text, state
        assert markup.endswith(
            "</td></tr></table>\n<!--[if mso]></td></tr></table><![endif]-->\n"
            "</td></tr></table></body></html>"
        ), f"{state}: nothing after the card"
    assert _Message(mail["checkout"]).links[0] == "https://pay.invalid/test"
    assert "matching request in My Bali Zero" in mail["practice_blocked_email"]
    assert "keep passport images out of email replies" in mail["practice_blocked_email"]
    assert mail["payment"].count("750.000") == 1
    for state in ("failure", "expiry"):
        assert "before trying again" in mail[state].lower()
        assert "not charged" not in mail[state].lower()
        assert "no payment was taken" not in mail[state].lower()
    for state in ("refund", "returned"):
        assert "750.000" not in mail[state]
        assert "card provider" not in mail[state]


@pytest.mark.asyncio
async def test_voa_portal_invitation_uses_the_journey_style_without_changing_other_invites(
    monkeypatch,
):
    from backend.app.routers import portal_invite

    send = AsyncMock()
    monkeypatch.setattr(portal_invite, "send_internal_email", send)
    url = "https://example.invalid/invite?first=demo&next=demo"
    args = {
        "to": "visitor@example.invalid",
        "client_name": "Example",
        "invite_url": url,
        "db_pool": None,
        "client_id": 1,
    }
    await portal_invite.send_portal_invite_email(**args, garuda_voa=True)
    message = send.call_args.kwargs
    assert message["email_type"] == "portal_invitation"
    assert message["subject"] == "Open your Visa on Arrival portal | Bali Zero"
    assert _Message(message["body"]).links == [url]
    assert "Visa on Arrival" in message["body"]
    assert "72 hours" in message["body"]
    await portal_invite.send_portal_invite_email(**args)
    assert send.call_args.kwargs["body"] == portal_invite.invitation_email("Example", url)
    assert "Visa on Arrival" not in send.call_args.kwargs["body"]


@pytest.mark.parametrize("mail", ["invitation", "voa invitation", "sign-in link"])
def test_the_mails_that_open_the_portal_have_one_link_and_ask_for_no_pin(mail):
    url = "https://example.invalid/open?token=" + "s" * 43
    body = {
        "invitation": lambda: invitation_email("Example", url, "Consultant"),
        "voa invitation": lambda: portal_email(url),
        "sign-in link": lambda: sign_in_email("Example", url, 15),
    }[mail]()
    doc = _Message(body)
    text = " ".join("".join(doc.text).split())

    assert doc.links == [url]
    assert "s" * 43 not in text, "the link is in the button only"
    assert "PIN" not in text.replace("will ever ask for your PIN", "")
    assert ("72 hours" in text) is (mail != "sign-in link")
    assert ("15 minutes" in text) is (mail == "sign-in link")


@pytest.mark.asyncio
async def test_email_link_is_only_in_the_action_and_keeps_its_own_delivery_class(monkeypatch):
    from backend.services.garuda_portal import magic_link_store as magic

    post = AsyncMock()
    post.return_value = type(
        "Response",
        (),
        {"raise_for_status": lambda self: None, "json": lambda self: {"success": True}},
    )()
    monkeypatch.setattr(magic.httpx.AsyncClient, "post", post)
    monkeypatch.setenv("GARUDA_MAGIC_LINK_BASE_URL", "https://example.invalid/visa/voa/auth")
    await magic._default_send_magic_link_email(
        email="visitor@example.invalid", result_id="r" * 24, raw_token="s" * 43
    )
    payload = post.call_args.kwargs["json"]
    assert payload["email_type"] == "garuda_magic_link"
    doc = _Message(payload["body"])
    assert doc.tags.count("h1") == 1
    assert len(doc.links) == 1 and "magic_token=" + "s" * 43 in doc.links[0]
    assert "s" * 43 not in "".join(doc.text)
    assert "15 minutes" in "".join(doc.text)
    assert "one-time" in payload["body"].lower()


@pytest.mark.asyncio
async def test_rejected_delivery_is_not_logged_as_dispatched(monkeypatch, caplog):
    import httpx

    from backend.services.garuda_portal import magic_link_store as magic

    response = httpx.Response(
        200, json={"success": False}, request=httpx.Request("POST", "https://example.invalid")
    )
    post = AsyncMock(return_value=response)
    monkeypatch.setattr(magic.httpx.AsyncClient, "post", post)
    with caplog.at_level("INFO"):
        await magic._default_send_magic_link_email(
            email="visitor@example.invalid", result_id="r" * 24, raw_token="s" * 43
        )
    assert post.await_count == 1
    assert "email send failed" in caplog.text
    assert "dispatched" not in caplog.text
    assert "visitor@example.invalid" not in caplog.text
