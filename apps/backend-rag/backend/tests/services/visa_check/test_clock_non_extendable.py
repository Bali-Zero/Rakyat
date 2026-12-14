"""be-visa-76: non-extendable visas must not be told to prepare an extension.

EXTENSION_POLICY marks C7 / C7A / C7B / C18 / C22A / E23-FREELANCE as
(count=0, days=0) — non-extendable. For those visas the clock timeline must
not mention extension / renewal / biometrics / pickup / appointment, and must
say the visa cannot be extended.
"""

from __future__ import annotations

import re
from datetime import date

import pytest

from backend.services.visa_check.catalogue import EXTENSION_POLICY, VisaType
from backend.services.visa_check.clock import clock_timeline

_EXTENDABLE_JARGON = re.compile(
    r"\b(extension|extensions|renewal|renew|biometrics|biometric|pickup|"
    r"appointment|imigrasi)\b",
    re.IGNORECASE,
)

NON_EXTENDABLE_TYPES = [vt for vt, (count, _days) in sorted(EXTENSION_POLICY.items()) if count == 0]


def _checkpoint_texts(visa_type: VisaType) -> list[str]:
    tl = clock_timeline(visa_type=visa_type, entry_date=date(2026, 1, 1))
    return [f"{c.title}\n{c.body}" for c in tl.checkpoints]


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


class TestNonExtendableTimeline:
    @pytest.mark.parametrize("visa_type", NON_EXTENDABLE_TYPES)
    def test_no_extendable_jargon(self, visa_type: VisaType):
        for text in _checkpoint_texts(visa_type):
            assert not _EXTENDABLE_JARGON.search(text), (
                f"{visa_type} checkpoint leaks extendable copy: {text!r}"
            )

    @pytest.mark.parametrize("visa_type", NON_EXTENDABLE_TYPES)
    def test_says_cannot_be_extended(self, visa_type: VisaType):
        for text in _checkpoint_texts(visa_type):
            assert "cannot be extended" in text.lower(), (
                f"{visa_type} checkpoint missing the plain fact: {text!r}"
            )

    def test_c7_keeps_same_labels_and_offsets_as_extendable(self):
        c7 = clock_timeline(visa_type=VisaType.C7, entry_date=date(2026, 1, 1))
        b1 = clock_timeline(visa_type=VisaType.B1, entry_date=date(2026, 1, 1))
        # Same entry date, same 30-day inclusive stay shape: identical labels.
        assert [c.label for c in c7.checkpoints] == [c.label for c in b1.checkpoints]
