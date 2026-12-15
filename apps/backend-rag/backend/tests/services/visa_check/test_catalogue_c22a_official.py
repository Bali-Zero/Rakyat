"""C22A in the legacy catalogue says what the verified official sheet says.

Source: law/C/C22A.json (imigrasi.go.id/wna/daftar-visa-indonesia/C22A, VERIFIED_FROM_SOURCE):
first stay up to 180 days; extendable by 180 days each time, the whole stay in Indonesia not
more than 12 months; convertible to an ITAS with the same sponsor; sponsor required.
Owner decision 9 (2026-12-15) aligns the catalogue to that sheet and adds the signed-pack check.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from backend.scripts.visa_engine.gold_replay_driver import select_highest_repository_pack
from backend.services.visa_check.catalogue import (
    DEFAULT_DURATION_DAYS,
    EXTENSION_POLICY,
    VISA_META,
    VisaType,
)
from backend.services.visa_check.match_tree import BudgetBand, Purpose, _steps_for, recommend_visa
from backend.services.visa_check.pricing_bridge import _SEARCH_HINTS

SHEET = Path(__file__).resolve().parents[3] / "services/visa_engine/families/law/C/C22A.json"
MAX_TOTAL_DAYS = 12 * 30  # the sheet caps the whole stay at 12 months; a month counts 30 days here


def _sheet() -> dict:
    return json.loads(SHEET.read_text(encoding="utf-8"))


def _sheet_facts() -> tuple[int, int, int]:
    """(first stay days, days per extension, months cap) read from the sheet's own sentences."""
    sheet = _sheet()
    first = int(re.search(r"maksimal (\d+) hari", sheet["stay_days"][0]).group(1))
    ext = re.search(r"jangka waktu (\d+) Hari setiap kali", sheet["extendable"][0])
    cap = re.search(r"tidak lebih dari (\d+) \(", sheet["extendable"][0])
    return first, int(ext.group(1)), int(cap.group(1))


def test_catalogue_c22a_matches_the_official_sheet() -> None:
    first, per_extension, cap_months = _sheet_facts()
    assert (first, per_extension, cap_months) == (180, 180, 12)
    meta = VISA_META[VisaType.C22A]
    assert meta.duration_days == first == DEFAULT_DURATION_DAYS[VisaType.C22A]
    count, days_each = meta.extensions
    assert days_each == per_extension
    assert EXTENSION_POLICY[VisaType.C22A] == (count, days_each)
    # As many extensions as keep the whole stay inside the sheet's 12-month cap, and no more.
    assert meta.duration_days + count * days_each <= MAX_TOTAL_DAYS + 5  # 12 months = 365 days
    assert meta.duration_days + (count + 1) * days_each > 365
    assert count == 1


def test_catalogue_c22a_is_not_the_old_sixty_day_non_extendable_entry() -> None:
    meta = VISA_META[VisaType.C22A]
    assert meta.duration_days != 60
    assert meta.extensions != (0, 0)
    assert "ITAS" in meta.notes and "sponsor" in meta.notes.lower()
    assert "imigrasi.go.id" in meta.duration_source and "NotebookLM" not in meta.duration_source


def test_c22a_is_an_internship_route_not_a_work_route() -> None:
    # The sheet bars pay for work in Indonesia (prohibited_or_conditions_verbatim).
    assert Purpose.WORK_EMPLOYEE not in VISA_META[VisaType.C22A].purposes
    assert Purpose.STUDENT in VISA_META[VisaType.C22A].purposes
    assert "dilarang" in " ".join(_sheet()["prohibited_or_conditions_verbatim"])
    r = recommend_visa(
        nationality="USA",
        purpose=Purpose.WORK_EMPLOYEE,
        duration_months=6,
        budget_band=BudgetBand.MID_50_500M,
    )
    assert VisaType.C22A not in {x.visa for x in r.ranking}


def test_c22a_reason_text_covers_360_days_and_not_60() -> None:
    r = recommend_visa(
        nationality="USA",
        purpose=Purpose.STUDENT,
        duration_months=6,
        budget_band=BudgetBand.MID_50_500M,
    )
    reason = next(x.reason for x in r.ranking if x.visa is VisaType.C22A)
    assert "Covers 360 days total." in reason
    assert not re.search(r"(?<!\d)60 days", reason)


def test_signed_head_pack_does_not_contradict_the_catalogue_on_c22a() -> None:
    """The highest signed PRODUCTION pack is the pack's side of the comparison.

    At head (see the pack path in the assertion message) the signed pack states nothing about
    C22A, so there is no pack figure to compare: the catalogue's C22A facts rest on the verified
    official sheet alone. The moment a signed pack names C22A this test fails, and the
    comparison of its stay, extension and 12-month total with the catalogue must be added here
    rather than assumed.
    """
    path, raw = select_highest_repository_pack()
    payload_text = json.dumps(raw["payload"])
    assert "C22A" not in payload_text, (
        f"{path.name} now mentions C22A: compare its stay (180), extension (180) and "
        "12-month total with VISA_META[C22A] and replace this tripwire"
    )


def test_c22a_checklist_is_the_internship_one_not_the_school_one() -> None:
    steps = " | ".join(_steps_for(VisaType.C22A, Purpose.STUDENT)).lower()
    assert "internship agreement" in steps
    assert "evisa.imigrasi.go.id" in steps
    assert "6 months" in steps and "3 months" in steps
    assert "acceptance letter" not in steps and "educational institution" not in steps
    # E30A keeps the school list.
    assert "acceptance letter" in " ".join(_steps_for(VisaType.E30A, Purpose.STUDENT)).lower()


def test_c22a_price_row_is_the_180_day_one_the_catalogue_presents() -> None:
    first_hint = _SEARCH_HINTS[VisaType.C22A][0]
    assert "(180 Days)" in first_hint and "(60 Days)" not in " ".join(_SEARCH_HINTS[VisaType.C22A])
    assert VISA_META[VisaType.C22A].duration_days == 180
