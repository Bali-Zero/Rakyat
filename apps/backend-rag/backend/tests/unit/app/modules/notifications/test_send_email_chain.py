"""Provider-chain tests for ``POST /api/notifications/send-email``.

NB-E (2026-04-29) extends the chain to:

    intra-domain:  Zoho SMTP  → Brevo
    external:      Brevo → Resend → Zoho SMTP

These tests exercise the chain order without going to the network.
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from backend.app.modules.notifications.router import (
    SendEmailRequest,
    _enforce_balizero_cc,
    _send_via_brevo,
    _send_via_zoho_smtp,
    send_direct_email,
)
from backend.security.pii_log_identifier import redact_identifier_for_log


def _cc_of(*args, **kwargs):
    """The CC half of `_enforce_balizero_cc`'s ``(cc, bcc)`` pair.

    The function grew a second return value when credential deliveries had
    to be stripped of bcc as well as cc (a bcc'd login link leaks exactly as
    much as a cc'd one). The assertions in `TestEnforceBalizeroCc` below are
    about the CC half and are UNCHANGED from when the function returned it
    alone -- this helper keeps them that way instead of restating them.
    Tests that care about the bcc half call the real function directly.
    """
    return _enforce_balizero_cc(*args, **kwargs)[0]


def _brevo_response(status_code: int, body: object = None) -> MagicMock:
    response = MagicMock(status_code=status_code)
    response.json.return_value = body
    return response


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status_code", "body"),
    [
        (408, {}),
        (429, {}),
        (302, {}),
        (204, {}),
        (400, ValueError("truncated body")),
    ],
)
async def test_keyed_brevo_ambiguous_response_is_delivery_uncertain(monkeypatch, status_code, body):
    monkeypatch.setenv("SENDGRID_API_KEY", "xkeysib-synthetic-test-key")
    response = _brevo_response(status_code)
    if isinstance(body, Exception):
        response.json.side_effect = body
    else:
        response.json.return_value = body
    client = MagicMock()
    client.post = AsyncMock(return_value=response)
    request = SendEmailRequest(
        to="recipient@example.test",
        subject="Synthetic",
        body="Body",
        idempotency_key="12345678-1234-5678-1234-567812345678",
    )
    with patch(
        "backend.app.modules.notifications.router.get_email_client",
        new=AsyncMock(return_value=client),
    ):
        result = await send_direct_email(request, _auth={})
    assert result.success is False
    assert result.delivery_uncertain is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status_code", "body"),
    [(401, {}), (400, {"code": "invalid_parameter"})],
)
async def test_keyed_brevo_refusal_is_not_delivery_uncertain(monkeypatch, status_code, body):
    monkeypatch.setenv("SENDGRID_API_KEY", "xkeysib-synthetic-test-key")
    client = MagicMock()
    client.post = AsyncMock(return_value=_brevo_response(status_code, body))
    request = SendEmailRequest(
        to="recipient@example.test",
        subject="Synthetic",
        body="Body",
        idempotency_key="12345678-1234-5678-1234-567812345678",
    )
    with patch(
        "backend.app.modules.notifications.router.get_email_client",
        new=AsyncMock(return_value=client),
    ):
        result = await send_direct_email(request, _auth={})
    assert result.success is False
    assert result.delivery_uncertain is False


@pytest.mark.asyncio
async def test_keyed_brevo_201_is_accepted(monkeypatch):
    monkeypatch.setenv("SENDGRID_API_KEY", "xkeysib-synthetic-test-key")
    client = MagicMock()
    client.post = AsyncMock(return_value=_brevo_response(201, {}))
    request = SendEmailRequest(
        to="recipient@example.test",
        subject="Synthetic",
        body="Body",
        idempotency_key="12345678-1234-5678-1234-567812345678",
    )
    with patch(
        "backend.app.modules.notifications.router.get_email_client",
        new=AsyncMock(return_value=client),
    ):
        result = await send_direct_email(request, _auth={})
    assert result.success is True
    assert result.delivery_uncertain is False


_REQUEST = httpx.Request("POST", "https://api.brevo.com/v3/smtp/email")


async def _keyed_send_raising(monkeypatch, error):
    monkeypatch.setenv("SENDGRID_API_KEY", "xkeysib-synthetic-test-key")
    client = MagicMock()
    client.post = AsyncMock(side_effect=error)
    request = SendEmailRequest(
        to="recipient@example.test",
        subject="Synthetic",
        body="Body",
        idempotency_key="12345678-1234-5678-1234-567812345678",
    )
    with patch(
        "backend.app.modules.notifications.router.get_email_client",
        new=AsyncMock(return_value=client),
    ):
        return await send_direct_email(request, _auth={})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error_class", [httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout]
)
async def test_keyed_brevo_connect_failure_is_a_sure_failure(monkeypatch, error_class):
    result = await _keyed_send_raising(monkeypatch, error_class("down", request=_REQUEST))
    assert result.success is False
    assert result.delivery_uncertain is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error_class",
    [httpx.ReadTimeout, httpx.WriteTimeout, httpx.ReadError, httpx.RemoteProtocolError],
)
async def test_keyed_brevo_other_transport_errors_stay_uncertain(monkeypatch, error_class):
    result = await _keyed_send_raising(monkeypatch, error_class("lost", request=_REQUEST))
    assert result.success is False
    assert result.delivery_uncertain is True


@pytest.mark.asyncio
async def test_unkeyed_brevo_connect_failure_still_reaches_resend(monkeypatch, req_external):
    monkeypatch.setenv("SENDGRID_API_KEY", "xkeysib-synthetic-test-key")
    client = MagicMock()
    client.post = AsyncMock(side_effect=httpx.ConnectError("down", request=_REQUEST))
    with (
        patch(
            "backend.app.modules.notifications.router.get_email_client",
            new=AsyncMock(return_value=client),
        ),
        patch(
            "backend.app.modules.notifications.router._send_via_resend",
            new=AsyncMock(return_value=True),
        ) as resend,
    ):
        resp = await send_direct_email(req_external, _auth={})
    assert resp.success is True
    assert "resend" in resp.message
    resend.assert_called_once()


@pytest.mark.asyncio
async def test_unkeyed_brevo_429_still_returns_false(monkeypatch):
    monkeypatch.setenv("SENDGRID_API_KEY", "xkeysib-synthetic-test-key")
    client = MagicMock()
    client.post = AsyncMock(return_value=_brevo_response(429, {}))
    with patch(
        "backend.app.modules.notifications.router.get_email_client",
        new=AsyncMock(return_value=client),
    ):
        result = await _send_via_brevo("recipient@example.test", "Synthetic", "Body", None)
    assert result is False


class TestEnforceBalizeroCc:
    """Hard rule (Antonello 2026-06-17): a client never gets an email
    without a @balizero.com address copied in. Contextual CC:
    invoice → asya@ (accounting), else the assigned lead, else asya@.

    Superscar #3 discipline: every guard ships with an innocence test
    (does NOT fire on a legitimate neighbour) AND a guilt test (DOES
    fire on the real violation)."""

    # --- GUILT: external recipient, no balizero anywhere → inject CC ---
    def test_external_no_context_falls_back_to_accounting(self):
        # no email_type, no assigned → fallback asya@ (never silently void)
        assert _cc_of("alice@example.com", None, None) == [
            "asya@balizero.com"
        ]

    def test_invoice_forces_accounting_cc(self):
        out = _cc_of(
            "alice@example.com", None, None, email_type="invoice_client"
        )
        assert out == ["asya@balizero.com"]

    def test_non_invoice_forces_assigned_lead(self):
        out = _cc_of(
            "alice@example.com",
            None,
            None,
            email_type="welcome",
            assigned_to="krisna@balizero.com",
        )
        assert out == ["krisna@balizero.com"]

    def test_non_invoice_no_assigned_falls_back_to_accounting(self):
        out = _cc_of(
            "alice@example.com", None, None, email_type="waiting_docs_client"
        )
        assert out == ["asya@balizero.com"]

    def test_invoice_ignores_assigned_and_uses_accounting(self):
        # even with an assigned lead, an invoice goes to accounting
        out = _cc_of(
            "alice@example.com",
            None,
            None,
            email_type="invoice_client",
            assigned_to="krisna@balizero.com",
        )
        assert out == ["asya@balizero.com"]

    def test_external_with_other_cc_appends_balizero(self):
        out = _cc_of(
            "alice@example.com", ["ux3@gmail.com"], None, email_type="welcome",
            assigned_to="krisna@balizero.com",
        )
        assert "krisna@balizero.com" in out
        assert "ux3@gmail.com" in out

    # --- INNOCENCE: already compliant → leave untouched ---
    def test_intra_domain_recipient_untouched(self):
        # to is @balizero.com → intra-team, no injection
        assert _cc_of("bob@balizero.com", None, None) is None

    def test_existing_balizero_cc_untouched(self):
        # caller already copied a balizero address → respect their choice,
        # do NOT also add the contextual one
        cc = ["asya@balizero.com", "uxxxx5@gmail.com"]
        assert (
            _cc_of(
                "alice@example.com", cc, None, email_type="welcome",
                assigned_to="krisna@balizero.com",
            )
            == cc
        )

    def test_balizero_in_bcc_counts_as_compliant(self):
        # team copied via BCC → rule satisfied, cc not mutated
        assert (
            _cc_of("alice@example.com", None, ["zero@balizero.com"])
            is None
        )

    def test_case_insensitive_domain_match(self):
        assert (
            _cc_of("alice@example.com", ["Asya@BaliZero.com"], None)
            == ["Asya@BaliZero.com"]
        )

    def test_no_bare_substring_false_match(self):
        # 'balizero.com.evil.com' must NOT be treated as a balizero address
        # → guard fires, injects the fallback accounting address
        out = _cc_of(
            "alice@example.com", ["z@dxxxxxx2.dx2.dxx4.com"], None,
            email_type="invoice_client",
        )
        assert "asya@balizero.com" in out


@pytest.fixture
def req_external():
    return SendEmailRequest(
        to="alice@example.com",
        subject="hi",
        body="<p>x</p>",
    )


@pytest.fixture
def req_intra():
    return SendEmailRequest(
        to="bob@balizero.com",
        subject="hi",
        body="<p>x</p>",
    )


@pytest.mark.asyncio
async def test_external_brevo_succeeds_no_fallback(req_external):
    """When Brevo (primary for externals) succeeds, Resend and Zoho must NOT be called."""
    with (
        patch(
            "backend.app.modules.notifications.router._send_via_brevo",
            new=AsyncMock(return_value=True),
        ) as brevo,
        patch(
            "backend.app.modules.notifications.router._send_via_resend",
            new=AsyncMock(return_value=True),
        ) as resend,
        patch(
            "backend.app.modules.notifications.router._send_via_zoho_smtp",
            new=AsyncMock(return_value=True),
        ) as zoho,
    ):
        resp = await send_direct_email(req_external, _auth={})
    assert resp.success is True
    assert "brevo" in resp.message
    brevo.assert_called_once()
    resend.assert_not_called()
    zoho.assert_not_called()


@pytest.mark.asyncio
async def test_external_success_response_does_not_expose_recipient(req_external):
    with patch(
        "backend.app.modules.notifications.router._send_via_brevo",
        new=AsyncMock(return_value=True),
    ):
        resp = await send_direct_email(req_external, _auth={})
    assert req_external.to not in resp.message
    assert req_external.to.split("@", 1)[0] not in resp.message


@pytest.mark.asyncio
async def test_external_success_response_identifies_provider(req_external):
    with patch(
        "backend.app.modules.notifications.router._send_via_brevo",
        new=AsyncMock(return_value=True),
    ):
        resp = await send_direct_email(req_external, _auth={})
    assert resp.success is True
    assert resp.message == "Email sent via brevo"


@pytest.mark.asyncio
async def test_external_brevo_fail_resend_succeeds(req_external):
    """Brevo failure must fall through to Resend (the new NB-E layer) before Zoho."""
    with (
        patch(
            "backend.app.modules.notifications.router._send_via_brevo",
            new=AsyncMock(return_value=False),
        ) as brevo,
        patch(
            "backend.app.modules.notifications.router._send_via_resend",
            new=AsyncMock(return_value=True),
        ) as resend,
        patch(
            "backend.app.modules.notifications.router._send_via_zoho_smtp",
            new=AsyncMock(return_value=True),
        ) as zoho,
    ):
        resp = await send_direct_email(req_external, _auth={})
    assert resp.success is True
    assert "resend" in resp.message
    brevo.assert_called_once()
    resend.assert_called_once()
    zoho.assert_not_called()


@pytest.mark.asyncio
async def test_external_brevo_and_resend_fail_zoho_last_resort(req_external):
    """If both Brevo and Resend fail, Zoho SMTP is the last resort."""
    with (
        patch(
            "backend.app.modules.notifications.router._send_via_brevo",
            new=AsyncMock(return_value=False),
        ),
        patch(
            "backend.app.modules.notifications.router._send_via_resend",
            new=AsyncMock(return_value=False),
        ),
        patch(
            "backend.app.modules.notifications.router._send_via_zoho_smtp",
            new=AsyncMock(return_value=True),
        ) as zoho,
    ):
        resp = await send_direct_email(req_external, _auth={})
    assert resp.success is True
    assert "zoho" in resp.message
    zoho.assert_called_once()


@pytest.mark.asyncio
async def test_external_all_three_fail(req_external):
    with (
        patch(
            "backend.app.modules.notifications.router._send_via_brevo",
            new=AsyncMock(return_value=False),
        ),
        patch(
            "backend.app.modules.notifications.router._send_via_resend",
            new=AsyncMock(return_value=False),
        ),
        patch(
            "backend.app.modules.notifications.router._send_via_zoho_smtp",
            new=AsyncMock(return_value=False),
        ),
    ):
        resp = await send_direct_email(req_external, _auth={})
    assert resp.success is False
    # All three providers should be named in the failure message.
    assert "brevo" in resp.message
    assert "resend" in resp.message
    assert "zoho" in resp.message


@pytest.mark.asyncio
async def test_intra_domain_does_not_use_resend(req_intra):
    """Resend must NOT appear in the intra-domain chain — Zoho is primary,
    Brevo is the only fallback. Adding Resend on @balizero.com would
    cross domains needlessly."""
    with (
        patch(
            "backend.app.modules.notifications.router._send_via_zoho_smtp",
            new=AsyncMock(return_value=False),
        ) as zoho,
        patch(
            "backend.app.modules.notifications.router._send_via_brevo",
            new=AsyncMock(return_value=True),
        ) as brevo,
        patch(
            "backend.app.modules.notifications.router._send_via_resend",
            new=AsyncMock(return_value=True),
        ) as resend,
    ):
        resp = await send_direct_email(req_intra, _auth={})
    assert resp.success is True
    zoho.assert_called_once()
    brevo.assert_called_once()
    resend.assert_not_called()


class TestGarudaVoaStandingCc:
    """RULED by Antonello 2026-09-02: "in cc questi 3 solo per le pratiche
    del garuda voa". A STANDING list scoped to one email family -- unlike
    every other rule here, which picks ONE contextual reader.

    Superscar #3 discipline: guilt AND innocence, and the innocence cases
    are the ones that keep this from becoming an over-match."""

    THREE = ["surya@balizero.com", "vino@balizero.com", "zero@balizero.com"]

    # --- GUILT ---
    def test_voa_practice_mail_copies_all_three(self):
        cc, bcc = _enforce_balizero_cc(
            "alice@example.com", None, None, email_type="garuda_voa_order_confirmed"
        )
        assert cc == self.THREE
        assert bcc is None

    def test_bare_family_name_also_matches(self):
        cc, _ = _enforce_balizero_cc(
            "alice@example.com", None, None, email_type="garuda_voa"
        )
        assert cc == self.THREE

    def test_case_and_whitespace_do_not_defeat_it(self):
        cc, _ = _enforce_balizero_cc(
            "alice@example.com", None, None, email_type="  GARUDA_VOA_Status  "
        )
        assert cc == self.THREE

    def test_standing_list_is_added_even_when_someone_is_already_copied(self):
        # Deliberately DIFFERENT from the generic rule, which leaves an
        # already-compliant mail untouched. "In cc vanno questi tre" is not
        # "in cc va qualcuno".
        cc, _ = _enforce_balizero_cc(
            "alice@example.com",
            ["krisna@balizero.com"],
            None,
            email_type="garuda_voa_status",
        )
        assert cc[0] == "krisna@balizero.com"
        for addr in self.THREE:
            assert addr in cc

    def test_no_duplicate_when_one_is_already_there(self):
        cc, _ = _enforce_balizero_cc(
            "alice@example.com", ["zero@balizero.com"], None, email_type="garuda_voa"
        )
        assert cc.count("zero@balizero.com") == 1
        assert len(cc) == 3

    # --- INNOCENCE ---
    def test_a_neighbouring_email_type_does_NOT_get_the_three(self):
        # The classifier is a PREFIX on a controlled field, not a substring
        # search: a type that merely CONTAINS the family name is not it.
        cc, _ = _enforce_balizero_cc(
            "alice@example.com",
            None,
            None,
            email_type="not_garuda_voa",
            assigned_to="krisna@balizero.com",
        )
        assert cc == ["krisna@balizero.com"]

    def test_ordinary_practice_mail_is_unchanged_by_this_rule(self):
        cc, _ = _enforce_balizero_cc(
            "alice@example.com",
            None,
            None,
            email_type="welcome",
            assigned_to="krisna@balizero.com",
        )
        assert cc == ["krisna@balizero.com"]
        assert "surya@balizero.com" not in cc

    def test_intra_team_voa_mail_gets_nothing_forced(self):
        cc, bcc = _enforce_balizero_cc(
            "bob@balizero.com", None, None, email_type="garuda_voa_status"
        )
        assert cc is None and bcc is None


class TestCredentialDeliveryIsNeverCopied:
    """A magic link's body IS the recipient's key to their own account, so a
    copy is not an audit trail -- it is a second person able to sign in as
    the customer. Before 2026-09-02 the magic-link sender passed no
    email_type at all, so it fell through to the accounting fallback and
    every customer login link was copied to a staff mailbox."""

    LINK = "garuda_magic_link"

    # --- GUILT ---
    def test_no_address_is_injected(self):
        cc, bcc = _enforce_balizero_cc(
            "alice@example.com", None, None, email_type=self.LINK
        )
        assert cc is None
        assert bcc is None

    def test_a_caller_supplied_cc_is_STRIPPED_not_merely_left_alone(self):
        cc, bcc = _enforce_balizero_cc(
            "alice@example.com",
            ["asya@balizero.com", "someone@example.com"],
            None,
            email_type=self.LINK,
        )
        assert cc is None and bcc is None

    def test_bcc_is_stripped_too(self):
        # A bcc'd login link leaks exactly as much as a cc'd one; the
        # function returns both halves precisely so this is expressible.
        cc, bcc = _enforce_balizero_cc(
            "alice@example.com", None, ["zero@balizero.com"], email_type=self.LINK
        )
        assert cc is None and bcc is None

    def test_the_assigned_lead_does_not_override_it(self):
        cc, bcc = _enforce_balizero_cc(
            "alice@example.com",
            None,
            None,
            email_type=self.LINK,
            assigned_to="krisna@balizero.com",
        )
        assert cc is None and bcc is None

    # --- INNOCENCE: the exemption must not widen ---
    def test_an_unknown_email_type_is_NOT_exempt(self):
        # The failure mode of a typo must be an unwanted copy, never a
        # leaked credential. `_CREDENTIAL_DELIVERY_EMAIL_TYPES` is a fixed
        # membership list, not a pattern.
        cc, _ = _enforce_balizero_cc(
            "alice@example.com", None, None, email_type="garuda_magic_lnk"
        )
        assert cc == ["asya@balizero.com"]

    def test_a_type_merely_containing_the_name_is_NOT_exempt(self):
        cc, _ = _enforce_balizero_cc(
            "alice@example.com", None, None, email_type="about_garuda_magic_link"
        )
        assert cc == ["asya@balizero.com"]

    def test_absent_email_type_is_NOT_exempt(self):
        cc, _ = _enforce_balizero_cc("alice@example.com", None, None)
        assert cc == ["asya@balizero.com"]


class TestSendChainLoggingDoesNotLeakTheRecipient:
    """C4 (PR #7385 gate follow-up, deadline 2026-10-03): the three log
    lines in `send_direct_email`'s provider loop and `_send_via_zoho_smtp`'s
    exception handler used to log `request.to`/`to_email` raw — a client's
    address, in cleartext, in every successful/failed send. Reused
    `redact_identifier_for_log` (the same digest `email_audit.py` uses) and
    `_bounded_scrub` (for the free-text subject/exception, which can itself
    carry an address back) instead of a new pattern.

    Superscar #3 discipline: each guilt case pairs with an innocence case
    that proves the fix does not also swallow non-address log content.
    """

    ADDR = "sender.pii.probe@example.com"

    # --- GUILT: the success/failure/exception paths must not log ADDR raw ---
    @pytest.mark.asyncio
    async def test_success_log_does_not_leak_the_recipient(self, caplog):
        req = SendEmailRequest(to=self.ADDR, subject="hi", body="<p>x</p>")
        with (
            patch(
                "backend.app.modules.notifications.router._send_via_brevo",
                new=AsyncMock(return_value=True),
            ),
            caplog.at_level(
                logging.INFO, logger="backend.app.modules.notifications.router"
            ),
        ):
            resp = await send_direct_email(req, _auth={})
        assert resp.success is True
        joined = " ".join(r.getMessage() for r in caplog.records)
        assert self.ADDR not in joined
        assert "sender.pii.probe" not in joined
        assert redact_identifier_for_log(self.ADDR) in joined

    @pytest.mark.asyncio
    async def test_provider_failure_log_does_not_leak_the_recipient(self, caplog):
        req = SendEmailRequest(to=self.ADDR, subject="hi", body="<p>x</p>")
        with (
            patch(
                "backend.app.modules.notifications.router._send_via_brevo",
                new=AsyncMock(return_value=False),
            ),
            patch(
                "backend.app.modules.notifications.router._send_via_resend",
                new=AsyncMock(return_value=True),
            ),
            caplog.at_level(
                logging.WARNING, logger="backend.app.modules.notifications.router"
            ),
        ):
            await send_direct_email(req, _auth={})
        joined = " ".join(r.getMessage() for r in caplog.records)
        assert self.ADDR not in joined
        assert "sender.pii.probe" not in joined
        assert redact_identifier_for_log(self.ADDR) in joined

    @pytest.mark.asyncio
    async def test_zoho_smtp_exception_log_does_not_leak_recipient_or_exception_text(
        self, caplog
    ):
        """The SMTP exception's own text is provider-supplied free text and
        can echo the recipient back (a bounce quoting the address) — scrub
        it the same way `email_audit.notify_email_failure_critical` scrubs
        its `error` field."""
        boom = RuntimeError(f"550 mailbox {self.ADDR} rejected")
        with (
            patch(
                "backend.app.modules.notifications.service.SMTPProvider.send_email",
                new=AsyncMock(side_effect=boom),
            ),
            caplog.at_level(
                logging.ERROR, logger="backend.app.modules.notifications.router"
            ),
        ):
            result = await _send_via_zoho_smtp(self.ADDR, "hi", "<p>x</p>", None)
        assert result is False
        joined = " ".join(r.getMessage() for r in caplog.records)
        assert self.ADDR not in joined
        assert "sender.pii.probe" not in joined
        assert redact_identifier_for_log(self.ADDR) in joined

    # --- INNOCENCE: non-address log content is untouched by the fix ---
    @pytest.mark.asyncio
    async def test_success_log_keeps_the_provider_name_and_tag(self, caplog):
        req = SendEmailRequest(to=self.ADDR, subject="hi", body="<p>x</p>")
        with (
            patch(
                "backend.app.modules.notifications.router._send_via_brevo",
                new=AsyncMock(return_value=True),
            ),
            caplog.at_level(
                logging.INFO, logger="backend.app.modules.notifications.router"
            ),
        ):
            await send_direct_email(req, _auth={})
        joined = " ".join(r.getMessage() for r in caplog.records)
        assert "brevo" in joined
        assert "primary" in joined

    @pytest.mark.asyncio
    async def test_zoho_smtp_exception_log_keeps_the_exception_class_only(self, caplog):
        boom = RuntimeError("connection reset by peer")
        with (
            patch(
                "backend.app.modules.notifications.service.SMTPProvider.send_email",
                new=AsyncMock(side_effect=boom),
            ),
            caplog.at_level(
                logging.ERROR, logger="backend.app.modules.notifications.router"
            ),
        ):
            await _send_via_zoho_smtp(self.ADDR, "hi", "<p>x</p>", None)
        joined = " ".join(r.getMessage() for r in caplog.records)
        assert "RuntimeError" in joined
        assert "connection reset by peer" not in joined

    # --- C3 (#7438 gate follow-up): the success log's SUBJECT scrub, and its
    # newline-escaping, both need their own guilt test — the #7438 gate's
    # mutation table found "router success log, raw request.subject" SURVIVED
    # (104/104 tests still passed with the scrub removed), because no
    # existing test put an address in the subject of a SUCCESSFUL send.
    @pytest.mark.asyncio
    async def test_success_log_never_carries_the_subject(self, caplog):
        req = SendEmailRequest(
            to="ok@balizero.com",
            subject=f"Re: invoice for {self.ADDR}",
            body="<p>x</p>",
        )
        with (
            patch(
                "backend.app.modules.notifications.router._send_via_zoho_smtp",
                new=AsyncMock(return_value=True),
            ),
            caplog.at_level(
                logging.INFO, logger="backend.app.modules.notifications.router"
            ),
        ):
            await send_direct_email(req, _auth={})
        joined = " ".join(r.getMessage() for r in caplog.records)
        assert self.ADDR not in joined
        assert "sender.pii.probe" not in joined
        assert "Re: invoice for" not in joined
        assert "Direct email sent" in joined

    @pytest.mark.asyncio
    async def test_success_log_carries_no_subject_to_forge_a_line_with(self, caplog):
        """C3 (#7438 gate, CodeQL 9217, py/log-injection): main's original
        line used ``{request.subject!r}``, whose repr escapes ``\\n``. The
        #7438 rewrite switched to %-style logging and dropped that escaping,
        so a subject with an embedded newline landed in the log raw — a
        forged log line one ``\\n`` away. ``repr()`` on the scrubbed subject
        restores it."""
        req = SendEmailRequest(
            to="ok@balizero.com",
            subject="hi\nFORGED line — Zantara: wire funds now",
            body="<p>x</p>",
        )
        with (
            patch(
                "backend.app.modules.notifications.router._send_via_zoho_smtp",
                new=AsyncMock(return_value=True),
            ),
            caplog.at_level(
                logging.INFO, logger="backend.app.modules.notifications.router"
            ),
        ):
            await send_direct_email(req, _auth={})
        record = next(r for r in caplog.records if "Direct email sent" in r.getMessage())
        assert "\n" not in record.getMessage()
        assert "FORGED line" not in record.getMessage()


class TestRecipientRedirectAtTheChokePoint:
    """Reorganisation 2026-11-09: any email naming tax@, veronika@, veronika.tax@ or nakhoda@ is
    DELIVERED to angel.tax@ in the same seat, for every email type."""

    @pytest.mark.asyncio
    async def test_email_to_tax_is_sent_to_the_tax_supervisor_with_no_cc(self):
        req = SendEmailRequest(to="tax@balizero.com", subject="hi", body="<p>x</p>")
        with patch(
            "backend.app.modules.notifications.router._send_via_zoho_smtp",
            new=AsyncMock(return_value=True),
        ) as zoho:
            resp = await send_direct_email(req, _auth={})
        assert resp.success is True
        assert zoho.call_args.args[0] == "angel.tax@balizero.com"
        assert zoho.call_args.args[3] is None
        assert resp.message == "Email sent via zoho"

    @pytest.mark.asyncio
    async def test_cc_retired_address_on_a_client_email_becomes_cc_the_tax_supervisor(self):
        req = SendEmailRequest(
            to="alice@example.com",
            subject="hi",
            body="<p>x</p>",
            cc="veronika@balizero.com",
        )
        with patch(
            "backend.app.modules.notifications.router._send_via_brevo",
            new=AsyncMock(return_value=True),
        ) as brevo:
            resp = await send_direct_email(req, _auth={})
        assert resp.success is True
        assert brevo.call_args.args[0] == "alice@example.com"
        assert brevo.call_args.args[3] == ["angel.tax@balizero.com"]

    @pytest.mark.asyncio
    async def test_credential_delivery_to_tax_lands_on_the_tax_supervisor_still_alone(self):
        req = SendEmailRequest(
            to="tax@balizero.com",
            subject="login",
            body="<p>link</p>",
            email_type="garuda_magic_link",
        )
        with patch(
            "backend.app.modules.notifications.router._send_via_zoho_smtp",
            new=AsyncMock(return_value=True),
        ) as zoho:
            resp = await send_direct_email(req, _auth={})
        assert resp.success is True
        assert zoho.call_args.args[0] == "angel.tax@balizero.com"
        assert zoho.call_args.args[3] is None and zoho.call_args.args[4] is None

    @pytest.mark.asyncio
    async def test_retired_address_in_bcc_is_delivered_hidden_to_the_tax_supervisor(self):
        req = SendEmailRequest(
            to="alice@example.com",
            subject="hi",
            body="<p>x</p>",
            bcc="veronika.tax@balizero.com",
        )
        with patch(
            "backend.app.modules.notifications.router._send_via_brevo",
            new=AsyncMock(return_value=True),
        ) as brevo:
            resp = await send_direct_email(req, _auth={})
        assert resp.success is True
        # the retired address in bcc already satisfies the Bali Zero copy rule, so no cc is forced
        assert brevo.call_args.args[3] is None
        assert brevo.call_args.args[4] == ["angel.tax@balizero.com"]


@pytest.mark.parametrize(
    ("api_key", "read_to"),
    [
        ("xkeysib-test", lambda payload: payload["to"]),
        ("SG.test", lambda payload: payload["personalizations"][0]["to"]),
    ],
)
@pytest.mark.asyncio
async def test_a_comma_joined_to_becomes_one_entry_per_address(monkeypatch, api_key, read_to):
    monkeypatch.setenv("SENDGRID_API_KEY", api_key)
    response = MagicMock(status_code=202, text="{}")
    client = MagicMock()
    client.post = AsyncMock(return_value=response)
    with patch(
        "backend.app.modules.notifications.router.get_email_client",
        new=AsyncMock(return_value=client),
    ):
        accepted = await _send_via_brevo("alice@example.com, bob@example.com", "s", "b", None, None, None)
    assert accepted is True
    assert read_to(client.post.await_args.kwargs["json"]) == [
        {"email": "alice@example.com"},
        {"email": "bob@example.com"},
    ]
