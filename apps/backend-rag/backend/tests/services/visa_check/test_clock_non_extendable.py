"""be-visa-76: non-extendable visas must not be told to prepare an extension.

The non-extendable set is EXTENSION_POLICY (count=0, days=0) minus
_NON_EXTENDABLE_COPY_EXCLUDED. C22A keeps the extendable copy: catalogue.py
says (0,0) but the verified official sheet law/C/C22A.json (imigrasi.go.id)
says extendable (180-day steps up to 12 months, convertible to ITAS), and
the catalogue reconciliation is a separate finding. For the remaining
non-extendable visas the clock timeline must not mention extension / renewal
/ biometrics / pickup / appointment, and must say the visa cannot be
extended.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

import pytest

from backend.services.notifications.funnel_email.templates import (
    _CLOCK_SUBJECTS,
    _CLOCK_SUBJECTS_FIXED,
    render_clock,
)
from backend.services.visa_check.catalogue import EXTENSION_POLICY, VisaType
from backend.services.visa_check.clock import (
    _CHECKPOINT_TEMPLATE,
    _CHECKPOINT_TEMPLATE_FIXED,
    _NON_EXTENDABLE_COPY_EXCLUDED,
    clock_timeline,
    uses_non_extendable_copy,
)

_EXTENDABLE_JARGON = re.compile(
    r"\b(extension|extensions|renewal|renew|biometrics|biometric|pickup|"
    r"appointment|imigrasi)\b",
    re.IGNORECASE,
)

_BANNED_PHRASES = ["nothing to file", "nothing to collect", "office visit", "different visa"]

_TRIGGERS = list(_CLOCK_SUBJECTS)

NON_EXTENDABLE_TYPES = [
    vt
    for vt, (count, _days) in sorted(EXTENSION_POLICY.items())
    if count == 0 and vt not in _NON_EXTENDABLE_COPY_EXCLUDED
]


def _checkpoint_texts(visa_type: VisaType) -> list[str]:
    tl = clock_timeline(visa_type=visa_type, entry_date=date(2026, 1, 1))
    return [f"{c.title}\n{c.body}" for c in tl.checkpoints]


def _strip_allowed_phrases(text: str) -> str:
    # These negated statements are the point of the fixed copy; only
    # affirmative extension wording is banned.
    for phrase in ("cannot be extended", "no extension to apply for"):
        text = text.replace(phrase, "")
    return text


class TestExtendableTimelineUnchanged:
    def test_e33g_checkpoints_pin_current_extendable_copy(self):
        tl = clock_timeline(visa_type=VisaType.E33G, entry_date=date(2026, 1, 1))
        got = [(c.label, c.title, c.body) for c in tl.checkpoints]
        assert got == [
            (
                "D-60",
                "Start paperwork",
                "Begin collecting renewal / extension documents. "
                "Confirm your visa type and sponsor.",
            ),
            (
                "D-30",
                "Documents ready",
                "All docs translated and notarised where required. Book imigrasi appointment.",
            ),
            (
                "D-14",
                "Kantor Imigrasi visit",
                "Biometrics + passport hand-in. Plan to be unavailable to travel abroad.",
            ),
            (
                "D-7",
                "Pickup window",
                "Most offices release the new visa 5-10 days after intake. Keep the receipt handy.",
            ),
            (
                "D-1",
                "Final check",
                "Verify the stamp/KITAS in hand. If you have not picked up yet, go today.",
            ),
        ]


class TestC22AKeepsExtendableCopy:
    # catalogue.py says C22A (0,0) but the verified official sheet
    # law/C/C22A.json (imigrasi.go.id) says extendable; keep the extension
    # copy until the catalogue is reconciled (separate finding).
    def test_helper_excludes_c22a(self):
        assert uses_non_extendable_copy(VisaType.C22A) is False

    def test_c22a_clock_matches_extendable_template(self):
        c22a = clock_timeline(visa_type=VisaType.C22A, entry_date=date(2026, 1, 1))
        ext_template = [
            (label, title)
            for label, offset, title, _body in _CHECKPOINT_TEMPLATE
            if c22a.expiry_date - timedelta(days=offset) >= c22a.entry_date
        ]
        assert [(c.label, c.title) for c in c22a.checkpoints] == ext_template

    def test_c22a_email_subjects_match_extendable_template(self):
        for trigger_type in _TRIGGERS:
            subject = render_clock(
                trigger_type=trigger_type,
                visa_type=VisaType.C22A.value,
                expiry_date="30 Jan 2026",
                whatsapp_url="https://wa.me/6281234567890?text=hi",
                unsubscribe_url="https://balizero.com/unsub/tok",
            ).subject
            assert subject == _CLOCK_SUBJECTS[trigger_type].format(visa_type=VisaType.C22A.value)


class TestNonExtendableTimeline:
    @pytest.mark.parametrize("visa_type", NON_EXTENDABLE_TYPES)
    def test_no_extendable_jargon(self, visa_type: VisaType):
        for text in _checkpoint_texts(visa_type):
            text = _strip_allowed_phrases(text)
            assert not _EXTENDABLE_JARGON.search(text), (
                f"{visa_type} checkpoint leaks extendable copy: {text!r}"
            )
            for phrase in _BANNED_PHRASES:
                assert phrase not in text.lower(), (
                    f"{visa_type} checkpoint uses banned phrase {phrase!r}: {text!r}"
                )

    @pytest.mark.parametrize("visa_type", NON_EXTENDABLE_TYPES)
    def test_says_cannot_be_extended(self, visa_type: VisaType):
        for text in _checkpoint_texts(visa_type):
            assert "cannot be extended" in text.lower(), (
                f"{visa_type} checkpoint missing the plain fact: {text!r}"
            )

    def test_e23_freelance_d14_mentions_epo(self):
        # E23-FREELANCE is a KITAS: leaving without renewal may need an EPO.
        d14 = [
            t for t in _checkpoint_texts(VisaType.E23_FREELANCE) if t.startswith("Prepare to leave")
        ]
        assert d14 and "EPO" in d14[0]

    def test_c7_keeps_same_labels_and_offsets_as_extendable(self):
        c7 = clock_timeline(visa_type=VisaType.C7, entry_date=date(2026, 1, 1))
        b1 = clock_timeline(visa_type=VisaType.B1, entry_date=date(2026, 1, 1))
        # Same entry date, same 30-day inclusive stay shape: identical labels.
        assert [c.label for c in c7.checkpoints] == [c.label for c in b1.checkpoints]


class TestClockAndEmailSelectionAgree:
    @pytest.mark.parametrize("visa_type", list(VisaType))
    def test_clock_and_email_agree_with_helper(self, visa_type: VisaType):
        non_extendable = uses_non_extendable_copy(visa_type)

        tl = clock_timeline(visa_type=visa_type, entry_date=date(2026, 1, 1))
        template = _CHECKPOINT_TEMPLATE_FIXED if non_extendable else _CHECKPOINT_TEMPLATE
        expected = [
            (label, title)
            for label, offset, title, _body in template
            if tl.expiry_date - timedelta(days=offset) >= tl.entry_date
        ]
        assert [(c.label, c.title) for c in tl.checkpoints] == expected

        subjects = _CLOCK_SUBJECTS_FIXED if non_extendable else _CLOCK_SUBJECTS
        for trigger_type in _TRIGGERS:
            subject = render_clock(
                trigger_type=trigger_type,
                visa_type=visa_type.value,
                expiry_date="30 Jan 2026",
                whatsapp_url="https://wa.me/6281234567890?text=hi",
                unsubscribe_url="https://balizero.com/unsub/tok",
            ).subject
            assert subject == subjects[trigger_type].format(visa_type=visa_type.value)
