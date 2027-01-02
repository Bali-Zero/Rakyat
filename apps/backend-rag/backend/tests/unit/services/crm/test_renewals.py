"""The renewals list gives each person one action, and only when there is something to do."""

from __future__ import annotations

from datetime import date, timedelta
from typing import NamedTuple

import pytest

from backend.services.crm import renewals as mod
from backend.services.crm.stay_dates import StayDate

TODAY = date(2027, 1, 2)


class _StayWithCase(NamedTuple):
    state: str
    end: date | None = None
    label: str | None = None
    document_id: int | None = None
    old_date: date | None = None
    case_id: int | None = None


def _ends(days: int) -> StayDate:
    return StayDate("known", TODAY + timedelta(days=days), "KITAS", 7)


@pytest.mark.parametrize(
    ("stay", "case_open", "holder", "missing_stamp", "action"),
    [
        (_ends(0), False, True, False, "contact"),
        (_ends(90), False, True, False, "contact"),
        (_ends(91), False, True, False, None),
        (_ends(91), True, True, False, None),
        (_ends(30), True, True, False, "follow_case"),
        (_ends(-1), True, True, False, "follow_case"),
        (_ends(-1), False, True, False, "confirm"),
        (
            StayDate("known", TODAY + timedelta(days=20), "Visit visa", 9),
            False,
            True,
            True,
            "file_stamp",
        ),
        (
            StayDate("known", TODAY - timedelta(days=15), "Visit visa", 9),
            False,
            True,
            True,
            "file_stamp",
        ),
        (
            StayDate("known", TODAY + timedelta(days=91), "Visit visa", 9),
            False,
            True,
            True,
            None,
        ),
        (
            _StayWithCase("known", TODAY + timedelta(days=30), "KITAS", 7, None, 3),  # type: ignore[arg-type]
            False,
            True,
            False,
            "leave_first",
        ),
        (
            _StayWithCase("known", TODAY + timedelta(days=91), "KITAS", 7, None, 3),  # type: ignore[arg-type]
            False,
            True,
            False,
            None,
        ),
        (
            _StayWithCase("known", TODAY + timedelta(days=30), "KITAS", 7, None, 3),  # type: ignore[arg-type]
            True,
            True,
            False,
            "follow_case",
        ),
        (StayDate("entry", old_date=TODAY), False, True, False, "file_stamp"),
        (StayDate("misfiled", old_date=TODAY), False, True, False, "check_document"),
        (StayDate("closed", document_id=4), False, True, False, None),
        (StayDate("unknown"), False, True, False, "find_date"),
        (StayDate("unknown"), False, False, False, None),
        (StayDate("unknown"), True, True, False, None),
    ],
)
def test_one_action_for_each_person(
    stay: StayDate,
    case_open: bool,
    holder: bool,
    missing_stamp: bool,
    action: str | None,
) -> None:
    assert (
        mod.action_for(
            stay,
            case_open=case_open,
            holds_a_permit=holder,
            today=TODAY,
            missing_stamp=missing_stamp,
        )
        == action
    )


def test_the_draft_says_the_same_day_as_the_list() -> None:
    draft = mod.draft_for("SAMPLE PERSON", date(2027, 2, 14), "Staff One")
    assert draft["subject"] == "Your visa expires on 14 February 2027"
    assert draft["body"].startswith("Dear Sample Person,")
    assert "expires on 14 February 2027" in draft["body"]
    assert draft["body"].endswith("Staff One\nBali Zero")


def test_the_draft_about_a_relative_names_them() -> None:
    draft = mod.draft_for("SAMPLE PERSON", date(2027, 2, 14), "Staff One", "SAMPLE CHILD")
    assert draft["subject"] == "The visa of Sample Child expires on 14 February 2027"
    assert draft["body"].startswith("Dear Sample Person,")
    assert "the visa or stay permit of Sample Child expires on 14 February 2027" in draft["body"]


@pytest.mark.parametrize(
    ("name", "day"),
    [
        ("ref-2028-02-22 ITAS E28A investor - SAMPLE PERSON.pdf", date(2028, 2, 22)),
        ("2027-06-04 itas E23.pdf", date(2027, 6, 4)),
        ("KITAS II - Sample Person - (15-11-2027).pdf", date(2027, 11, 15)),
        ("2027-01-19 Bridging Visa - SAMPLE PERSON.pdf", None),
        ("Kitas 23-08-2024.pdf", None),
        ("2028-02-31 ITAS E28A.pdf", None),
        ("kitas I 2026.jpg", None),
        (None, None),
    ],
)
def test_the_day_in_a_file_name(name: str | None, day: date | None) -> None:
    assert mod.day_in_name(name) == day


def test_the_paper_to_open_is_the_permit_with_the_latest_day() -> None:
    def paper(number: int, name: str) -> dict[str, object]:
        return {"id": number, "file_name": name}

    form, scan = paper(1, "PERMOHONAN KITAS.jpg"), paper(2, "kitas I.jpg")
    old, new = paper(3, "2026-02-01 ITAS.pdf"), paper(4, "Permit (01-02-2027).pdf")
    assert mod.paper_to_open([form, scan, old, new]) is new
    assert mod.paper_to_open([form, scan]) is scan
    assert mod.paper_to_open([form]) is form
    assert mod.paper_to_open([]) is None
