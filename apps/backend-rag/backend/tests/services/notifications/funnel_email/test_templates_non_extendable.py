"""be-visa-76: clock drip emails must not tell non-extendable visas to extend.

C7 has (0, 0) in EXTENSION_POLICY: its drip emails must not mention
extension / renewal / biometrics / pickup / appointment, and must say the
visa cannot be extended. Extendable copy (E33G) is pinned verbatim.
"""

from __future__ import annotations

import re

import pytest

from backend.services.notifications.funnel_email.templates import render_clock

_EXTENDABLE_JARGON = re.compile(
    r"\b(extension|extensions|renewal|renew|biometrics|biometric|pickup|appointment)\b",
    re.IGNORECASE,
)

_TRIGGERS = [
    "visa_clock_d60",
    "visa_clock_d30",
    "visa_clock_d14",
    "visa_clock_d7",
    "visa_clock_d1",
]

_WA = "https://wa.me/6281234567890?text=hi"
_UNSUB = "https://balizero.com/unsub/tok"


def _render(trigger_type: str, visa_type: str):
    return render_clock(
        trigger_type=trigger_type,
        visa_type=visa_type,
        expiry_date="30 Jan 2026",
        whatsapp_url=_WA,
        unsubscribe_url=_UNSUB,
    )


class TestExtendableEmailsUnchanged:
    def test_e33g_subjects_pin_current_copy(self):
        assert _render("visa_clock_d60", "E33G").subject == (
            "Your E33G expires in 60 days — time to start"
        )
        assert _render("visa_clock_d30", "E33G").subject == (
            "E33G renewal: 30 days left to gather docs"
        )
        assert _render("visa_clock_d14", "E33G").subject == (
            "E33G: 14 days — kantor imigrasi window opens"
        )
        assert _render("visa_clock_d7", "E33G").subject == ("E33G: 1 week to pickup or renewal")
        assert _render("visa_clock_d1", "E33G").subject == "E33G expires tomorrow"

    def test_e33g_bodies_pin_current_copy(self):
        assert (
            _render("visa_clock_d60", "E33G").html.find(
                f"Your E33G expires on 30 Jan 2026. Today is D-60 — the right "
                f"time to decide: extend, switch, or let it lapse. "
                f"If you want us to handle the paperwork, reply to this email or message us "
                f"on WhatsApp: {_WA}."
            )
            != -1
        )
        assert (
            _render("visa_clock_d30", "E33G").html.find(
                f"30 days before your E33G expiry (30 Jan 2026). "
                f"Documents we usually need by now: passport valid 6+ months, proof of address, "
                f"and — if you're extending — confirmation of sponsor/employer. "
                f"Send us what you have; we'll flag gaps: {_WA}."
            )
            != -1
        )
        assert (
            _render("visa_clock_d1", "E33G").html.find(
                f"Your E33G expires tomorrow, 30 Jan 2026. If you still hold the "
                f"passport (no KITAS/extension in hand), message us NOW: {_WA}. "
                f"Overstaying costs IDR 1M per day and can trigger deportation."
            )
            != -1
        )


class TestNonExtendableEmails:
    @pytest.mark.parametrize("trigger_type", _TRIGGERS)
    def test_c7_email_has_no_extendable_jargon(self, trigger_type: str):
        r = _render(trigger_type, "C7")
        for text in (r.subject, r.preheader, r.html):
            assert not _EXTENDABLE_JARGON.search(text), (
                f"{trigger_type} leaks extendable copy: {text!r}"
            )

    @pytest.mark.parametrize("trigger_type", _TRIGGERS)
    def test_c7_email_says_cannot_be_extended(self, trigger_type: str):
        r = _render(trigger_type, "C7")
        assert "cannot be extended" in (r.subject + r.html).lower(), (
            f"{trigger_type} missing the plain fact"
        )

    @pytest.mark.parametrize("visa_type", ["C7A", "C7B", "C18", "C22A", "E23-FREELANCE"])
    def test_all_non_extendable_types_get_fixed_copy(self, visa_type: str):
        for trigger_type in _TRIGGERS:
            r = _render(trigger_type, visa_type)
            for text in (r.subject, r.preheader, r.html):
                assert not _EXTENDABLE_JARGON.search(text), (
                    f"{visa_type}/{trigger_type} leaks extendable copy: {text!r}"
                )
            assert "cannot be extended" in (r.subject + r.html).lower()
