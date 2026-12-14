"""be-visa-76: clock drip emails must not tell non-extendable visas to extend.

The non-extendable set is EXTENSION_POLICY (count=0, days=0) minus
_NON_EXTENDABLE_COPY_EXCLUDED. C22A keeps the extendable copy: catalogue.py
says (0,0) but the verified official sheet law/C/C22A.json (imigrasi.go.id)
says extendable, and the catalogue reconciliation is a separate finding.
Extendable copy (E33G) is pinned verbatim.
"""

from __future__ import annotations

import re

import pytest

from backend.services.notifications.funnel_email.templates import render_clock
from backend.services.visa_check.catalogue import EXTENSION_POLICY, VisaType
from backend.services.visa_check.clock import (
    _NON_EXTENDABLE_COPY_EXCLUDED,
    uses_non_extendable_copy,
)

_EXTENDABLE_JARGON = re.compile(
    r"\b(extension|extensions|renewal|renew|biometrics|biometric|pickup|appointment)\b",
    re.IGNORECASE,
)

_BANNED_PHRASES = ["nothing to file", "nothing to collect", "office visit", "different visa"]

_TRIGGERS = [
    "visa_clock_d60",
    "visa_clock_d30",
    "visa_clock_d14",
    "visa_clock_d7",
    "visa_clock_d1",
]

NON_EXTENDABLE_TYPES = [
    vt.value
    for vt, (count, _days) in sorted(EXTENSION_POLICY.items())
    if count == 0 and vt not in _NON_EXTENDABLE_COPY_EXCLUDED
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


def _strip_allowed_phrases(text: str) -> str:
    # These negated statements are the point of the fixed copy; only
    # affirmative extension wording is banned.
    for phrase in ("cannot be extended", "no extension to apply for"):
        text = text.replace(phrase, "")
    return text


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


class TestC22AKeepsExtendableCopy:
    # catalogue.py says C22A (0,0) but the verified official sheet
    # law/C/C22A.json (imigrasi.go.id) says extendable; keep the extension
    # copy until the catalogue is reconciled (separate finding).
    def test_helper_excludes_c22a(self):
        assert uses_non_extendable_copy(VisaType.C22A) is False

    def test_c22a_gets_extendable_subjects(self):
        for trigger_type in _TRIGGERS:
            r = _render(trigger_type, "C22A")
            assert r.subject == _render(trigger_type, "E33G").subject.replace("E33G", "C22A"), (
                f"C22A/{trigger_type} must use the extendable copy"
            )


class TestNonExtendableEmails:
    @pytest.mark.parametrize("visa_type", NON_EXTENDABLE_TYPES)
    def test_no_extendable_jargon(self, visa_type: str):
        for trigger_type in _TRIGGERS:
            r = _render(trigger_type, visa_type)
            for text in (r.subject, r.preheader, r.html):
                text = _strip_allowed_phrases(text)
                assert not _EXTENDABLE_JARGON.search(text), (
                    f"{visa_type}/{trigger_type} leaks extendable copy: {text!r}"
                )
                for phrase in _BANNED_PHRASES:
                    assert phrase not in text.lower(), (
                        f"{visa_type}/{trigger_type} uses banned phrase {phrase!r}: {text!r}"
                    )

    @pytest.mark.parametrize("visa_type", NON_EXTENDABLE_TYPES)
    def test_says_cannot_be_extended(self, visa_type: str):
        for trigger_type in _TRIGGERS:
            r = _render(trigger_type, visa_type)
            assert "cannot be extended" in (r.subject + r.html).lower(), (
                f"{visa_type}/{trigger_type} missing the plain fact"
            )

    @pytest.mark.parametrize("trigger_type", _TRIGGERS)
    def test_e23_freelance_d14_mentions_epo(self, trigger_type: str):
        # E23-FREELANCE is a KITAS: leaving without renewal may need an EPO.
        r = _render(trigger_type, "E23-FREELANCE")
        if trigger_type == "visa_clock_d14":
            assert "EPO" in r.html
        else:
            assert "EPO" not in r.html
