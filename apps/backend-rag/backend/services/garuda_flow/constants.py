"""GARUDA VOA pilot — Safe Clock + intake constants (single source of truth).

Every number here is traceable to a governance document, NOT invented:

- ``PILOT_INTAKE_THRESHOLD_DAYS`` (D-10): set 2026-07-24 (Zero-delegated) as
  SOP-v0-GARUDA-B1 §1 "Pilot intake threshold". Owner ruling 2026-07-27
  RETIRED that role: the gate was declining cases (e.g. 8 days of runway)
  that are still legally filable under the published deadline below, and
  it added margin nobody asked for — our threshold and the office's
  published deadline should be the same line. This constant survives
  ONLY as the SOP §6 internal staff-escalation checkpoint inside
  ``safe_clock.compute_stay`` — it is NEVER again an ACCEPT/DECLINE gate,
  and, as before, NEVER quoted to a client.
- ``PUBLISHED_FILING_DEADLINE_DAYS`` (D-7): the published Ngurah Rai filing
  deadline ("paling lambat 7 hari sebelum masa izin tinggal berakhir",
  verified verbatim on ngurahrai.imigrasi.go.id 2026-07-24). The one number
  that IS client-facing, AND (owner ruling 2026-07-27) the single source
  of truth `eligibility.screen()` derives the extension-intake runway
  gate from — no separately-tuned pilot margin anymore. "verify per
  office" — offices may differ.
- ``EXTENSION_WINDOW_OPENS_DAYS`` (D-14): INTERNAL-ONLY staff estimate of the
  earliest the extension window opens. The source states this two
  incompatible ways on the same page — "paling cepat ... 14 hari sebelum
  masa berlaku ... habis" (14 days before expiry) vs. "paling cepat 14
  hari setelah kedatangan" (14 days after arrival) — different dates on a
  30-day B1. This constant implements the BEFORE-EXPIRY reading because it
  is the conservative one (never earlier than an office might accept), not
  because the source confirms it. Never client-facing — see
  `safe_clock.filing_window_opens_for` docstring and
  `app/routers/garuda_voa.py` for the boundary this backs.
- ``INTERNAL_ESCALATION_DAYS`` (D-3) / ``FINAL_CHECK_DAYS`` (D-1): internal
  Bali Zero checkpoints only (SOP §6) — never quoted to clients.
- ``MIN_PASSPORT_VALIDITY_MONTHS`` (6 CALENDAR months, counted from entry on an
  issuance and from the day of the request on an extension): the official
  B1 page, https://www.imigrasi.go.id/wna/daftar-visa-indonesia/B1 (re-read
  2026-12-15), says "paling singkat 6 bulan"; the passport must expire on or
  after ``earliest_accepted_passport_expiry(...)``, never a day count. For the
  extension the Ngurah Rai page asks for "di atas 6 bulan" and names no start
  day; counting from the request is the prudent reading (decided
  2026-12-15).
- ``RULES_VERIFIED_ON``: the single machine-read stamp `freshness.py` reads for
  the "rule constants" truth source (DECISIONS.md Q9 / GROUND.md §2 — D-7,
  D-14, the eVOA usability window, the passport validity and the
  max-total-stay convention). This
  bundle was re-read in full on the official pages on 2026-12-15 (D-7 and
  D-14 on https://ngurahrai.imigrasi.go.id/layanan-wna/, which still states
  both readings of D-14; on the B1 page the e-VOA 90 days, the passport 6
  months, 30 days counted from arrival and one extension up to 60 days in
  total). A single stamp covering several facts is only honest if it reports
  the WEAKEST-verified one, so on a future pass re-source, re-check every
  constant this bundle covers, and only then move the date — never hand-edit
  one constant and carry the old stamp forward.
- ``b1_max_total_stay_exceeded()``: B1 stay is counted with the arrival day AS
  DAY 1 — imigrasi.go.id's own B1 page states the initial stay is "maksimal 30
  hari, dihitung sejak tanggal kedatangan" (max 30 days, counted FROM the
  arrival date). So for a legal maximum of N days (``VISA_META[VisaType.B1]``:
  30 + 1×30 extension = 60), day N of the stay is ``entry_date + (N - 1)``
  days, and a printed expiry of ``entry_date + N`` days is already day N+1 —
  one day past the maximum. The day-DIFFERENCE comparison against the max is
  therefore inclusive (``>=``), never strict (``>``); this helper is the
  single place that convention is expressed, so the internal preview CLI's
  B1 max-stay guard never re-derives it from a bare comparison operator
  (verified 2026-08-23: a previous strict-`>` inline comparison silently
  ACCEPTed a difference exactly equal to the max, one day over the legal
  maximum).

These are the enforceable form of what the Gate-1 role-play validated by hand.
"""

from __future__ import annotations

import calendar
from datetime import date

# ── Safe Clock (days before the VOA/extension expiry) ────────────────
EXTENSION_WINDOW_OPENS_DAYS: int = 14  # D-14 — earliest the window opens
PUBLISHED_FILING_DEADLINE_DAYS: int = 7  # D-7 — published Ngurah Rai deadline (client-facing)
PILOT_INTAKE_THRESHOLD_DAYS: int = 10  # D-10 — internal SOP §6 staff-escalation checkpoint only
INTERNAL_ESCALATION_DAYS: int = 3  # D-3 — internal escalation checkpoint
FINAL_CHECK_DAYS: int = 1  # D-1 — internal final-check checkpoint

# ── Intake ───────────────────────────────────────────────────────────
# 6 calendar months; official B1 page, re-read 2026-12-15: "paling singkat 6 bulan"
MIN_PASSPORT_VALIDITY_MONTHS: int = 6
# eVOA usability window from the GARUDA charter truth-sheet
# (## GARUDA B1 — fatti chiave, line 41; re-read 2026-12-15):
# "eVOA berlaku 90 hari sejak diterbitkan untuk digunakan."
# The engine has no issuance_date input, so today is used as the earliest
# possible issuance date; the gate is therefore conservative.
EVOA_USABILITY_WINDOW_DAYS: int = 90

# G-FRESHNESS-FAIL-CLOSED (DECISIONS.md Q9) — see the module docstring entry
# above for why one stamp covers the whole bundle. Read by
# `freshness.rule_constants_freshness`; never compared to `today` anywhere else.
RULES_VERIFIED_ON: str = "2026-12-15"


def b1_max_total_stay_exceeded(day_difference: int, max_total_stay_days: int) -> bool:
    """Whether a B1 printed-expiry day-difference exceeds the legal max stay.

    ``day_difference`` is ``(printed_expiry - entry_date).days``.
    ``max_total_stay_days`` is the legal maximum (base duration + extensions,
    e.g. derived from ``VISA_META[VisaType.B1]``) expressed as a day COUNT,
    not an offset. See the module docstring above for why the comparison is
    inclusive: the arrival day counts as day 1, so a difference equal to the
    max is already one day past it.
    """
    return day_difference >= max_total_stay_days


def earliest_accepted_passport_expiry(counted_from: date) -> date:
    """The earliest passport expiry date accepted, counting from ``counted_from``.

    Same day ``MIN_PASSPORT_VALIDITY_MONTHS`` calendar months later; when that
    month is shorter, its LAST day (31 Aug -> 28/29 Feb), never the next month.
    Raises ``OverflowError`` when the target falls past the last supported
    year, the same exception the engine raises for any other uncomputable date.
    """
    month_index = counted_from.month - 1 + MIN_PASSPORT_VALIDITY_MONTHS
    year = counted_from.year + month_index // 12
    month = month_index % 12 + 1
    if year > date.max.year:
        raise OverflowError("date value out of range")
    day = min(counted_from.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


__all__ = [
    "EVOA_USABILITY_WINDOW_DAYS",
    "EXTENSION_WINDOW_OPENS_DAYS",
    "FINAL_CHECK_DAYS",
    "INTERNAL_ESCALATION_DAYS",
    "MIN_PASSPORT_VALIDITY_MONTHS",
    "PILOT_INTAKE_THRESHOLD_DAYS",
    "PUBLISHED_FILING_DEADLINE_DAYS",
    "RULES_VERIFIED_ON",
    "b1_max_total_stay_exceeded",
    "earliest_accepted_passport_expiry",
]
