"""Visa Clock branch: compute stay-expiry timeline (up to 5 checkpoints).

Input: visa_type + entry_date.
Output: expiry_date + checkpoints on or after entry_date from
        (D-60, D-30, D-14, D-7, D-1) with ISO dates and what the user should do.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from backend.services.visa_check.catalogue import (
    DEFAULT_DURATION_DAYS,
    EXTENSION_POLICY,
    VisaType,
)


@dataclass(frozen=True)
class Checkpoint:
    label: str  # "D-60"
    at: date  # absolute calendar date
    title: str  # "Start paperwork"
    body: str  # short human description


@dataclass(frozen=True)
class ClockTimeline:
    visa_type: VisaType
    entry_date: date
    expiry_date: date
    extensions_possible: int
    extension_days: int
    checkpoints: list[Checkpoint]


_CHECKPOINT_TEMPLATE: list[tuple[str, int, str, str]] = [
    # (label, days_before_expiry, title, body)
    (
        "D-60",
        60,
        "Start paperwork",
        "Begin collecting renewal / extension documents. Confirm your visa type and sponsor.",
    ),
    (
        "D-30",
        30,
        "Documents ready",
        "All docs translated and notarised where required. Book imigrasi appointment.",
    ),
    (
        "D-14",
        14,
        "Kantor Imigrasi visit",
        "Biometrics + passport hand-in. Plan to be unavailable to travel abroad.",
    ),
    (
        "D-7",
        7,
        "Pickup window",
        "Most offices release the new visa 5-10 days after intake. Keep the receipt handy.",
    ),
    (
        "D-1",
        1,
        "Final check",
        "Verify the stamp/KITAS in hand. If you have not picked up yet, go today.",
    ),
]

# Visas that keep the extendable copy even though EXTENSION_POLICY gives
# them (0, 0). The catalogue reconciliation for these is a separate finding;
# until then the verified official sheets win over the catalogue.
# catalogue says (0,0) but the verified official sheet law/C/C22A.json says
# extendable; keep the extension copy until the catalogue is reconciled
_NON_EXTENDABLE_COPY_EXCLUDED = frozenset({VisaType.C22A})


def uses_non_extendable_copy(visa_type: VisaType) -> bool:
    """True when the fixed non-extendable copy applies to this visa type.

    EXTENSION_POLICY decides, minus _NON_EXTENDABLE_COPY_EXCLUDED. Shared
    by clock.py (page timeline) and funnel_email/templates.py (drip emails)
    so both renderers never disagree.
    """
    count, _days = EXTENSION_POLICY.get(visa_type, (0, 0))
    return count == 0 and visa_type not in _NON_EXTENDABLE_COPY_EXCLUDED


# Same labels/offsets as _CHECKPOINT_TEMPLATE, used when
# uses_non_extendable_copy() is true (EXTENSION_POLICY gives 0 extensions
# for the visa, e.g. C7, C7A, C7B, C18, E23-FREELANCE). Plain, accurate
# copy: this visa cannot be extended. E23-FREELANCE is a KITAS, so D-14
# flags the possible exit permit (EPO).
_CHECKPOINT_TEMPLATE_FIXED: list[tuple[str, int, str, str]] = [
    (
        "D-60",
        60,
        "Plan your next step",
        "This visa cannot be extended. Plan to leave Indonesia on or before "
        "the expiry date, or ask us about a new application.",
    ),
    (
        "D-30",
        30,
        "Confirm your plans",
        "This visa cannot be extended. Use the remaining month to plan your "
        "departure, or ask us about a new application.",
    ),
    (
        "D-14",
        14,
        "Prepare to leave",
        "Two weeks left. This visa cannot be extended, so there is no "
        "extension to apply for. If you hold a KITAS, ask us whether you "
        "need an exit permit (EPO) before you leave.",
    ),
    (
        "D-7",
        7,
        "Departure week",
        "One week left on your stay. This visa cannot be extended. Confirm your departure date.",
    ),
    (
        "D-1",
        1,
        "Expires tomorrow",
        "Your visa expires tomorrow, the last day of your stay. This visa "
        "cannot be extended — leave Indonesia by then. Overstaying costs "
        "IDR 1M per day.",
    ),
]


def clock_timeline(*, visa_type: VisaType, entry_date: date) -> ClockTimeline:
    duration_days = DEFAULT_DURATION_DAYS.get(visa_type, 60)
    ext_count, ext_days = EXTENSION_POLICY.get(visa_type, (0, 0))

    # Prudent Day-1 inclusive stay count: arrival calendar day counts as Day 1
    # to avoid overstay exposure under UU 6/2011 Pasal 78 (e.g. B1 30d entered
    # 2026-10-18 expires 2026-11-16; civil-day math in frontend voa/SafeClock.tsx).
    expiry = entry_date + timedelta(days=max(duration_days - 1, 0))

    template = (
        _CHECKPOINT_TEMPLATE
        if not uses_non_extendable_copy(visa_type)
        else _CHECKPOINT_TEMPLATE_FIXED
    )
    checkpoints = [
        Checkpoint(label=label, at=at, title=title, body=body)
        for label, offset, title, body in template
        if (at := expiry - timedelta(days=offset)) >= entry_date
    ]

    return ClockTimeline(
        visa_type=visa_type,
        entry_date=entry_date,
        expiry_date=expiry,
        extensions_possible=ext_count,
        extension_days=ext_days,
        checkpoints=checkpoints,
    )
