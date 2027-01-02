"""The permit item of a relative tells the answer of the rule. Invented people and papers only."""

from __future__ import annotations

from typing import Any

import pytest

from backend.services.crm.client_attention import build_client_attention
from backend.services.crm.stay_dates import PERMIT_IN_HAND, StayDate, decide_stay
from backend.tests.unit.services.crm.test_stay_dates import TODAY, day, paper
from backend.tests.unit.services.crm.test_stay_dates_cases import done


def permits(
    *papers: dict[str, Any],
    told: StayDate | None = None,
    typed: int | None = None,
    title: str | None = None,
) -> list[tuple]:
    relative = {
        "id": 5,
        "full_name": "Person Two",
        "current_visa_type": title,
        "visa_expiry": None if typed is None else day(typed),
    }
    result = build_client_attention(
        client={},
        family_members=[relative],
        documents=[{**p, "family_member_id": 5} for p in papers],
        company_links=[],
        lkpm_reports=[],
        today=TODAY,
        relative_stays=None if told is None else {5: told},
    )
    return [
        (i["label"], i["state"], i["date"], i["note"], i["document_id"])
        for i in result["attention"]
        if i["kind"] == "permit"
    ]


def answer(*papers, cases=()) -> StayDate:
    relative = {"full_name": "Person Two", "visa_expiry_date": None}
    return decide_stay(relative, papers, cases, today=TODAY, with_deleted=True)


def test_the_item_is_of_the_paper_that_the_rule_names() -> None:
    papers = (
        paper(1, "kitas", -285, 80),
        paper(2, "visit visa", -40, 50),
        paper(3, "visit visa", -5, 85),
    )
    assert permits(*papers) == [("KITAS", "urgent", day(80).isoformat(), None, 1)]
    assert permits(*papers, told=answer(*papers)) == [
        ("Visit visa", "upcoming", day(50).isoformat(), "itk_missing", 2)
    ]


@pytest.mark.parametrize(
    ("papers", "cases"),
    [
        ([paper(1, "kitas", -360, -10)], [done(-3, to_reside=True)]),  # renewed, not on file
        ([paper(1, "kitas", -360, 5)], [done(-3, closes=True)]),  # left
        ([paper(1, "kitas", -300, 65, holder="SOMEBODY ELSE")], []),
    ],
)
def test_a_day_that_is_not_true_has_no_item(papers, cases) -> None:
    assert permits(*papers)
    assert permits(*papers, told=answer(*papers, cases=cases)) == []


def test_a_stamp_with_no_visa_on_file_says_the_end_of_the_visit() -> None:
    stamp = paper(1, "itk", -20, 40)
    assert permits(stamp) == []
    assert permits(stamp, told=answer(stamp)) == [
        ("Visit visa", "upcoming", day(40).isoformat(), None, 1)
    ]


def imk(ends: int) -> dict[str, Any]:
    return paper(2, "merp", -200, ends, read_as="imk")


OLD_STAMP = paper(1, "itk", -160, -100)
BESIDE_A_TYPED_DATE = {
    "nothing": ([], []),
    "an old stamp": ([OLD_STAMP], []),
    "a visit visa": ([paper(1, "visit visa", -300, -210)], []),
    "an e-visa to enter": ([OLD_STAMP, paper(2, "kitas", -20, 70)], []),
    "a re-entry permit of the same day": ([paper(1, "kitas", -400, -10), imk(60)], []),
    "a KITAS over": ([paper(1, "kitas", -400, -10)], []),
    "a KITAS running": ([paper(1, "kitas", -300, 80)], []),
    "an exit": ([paper(1, "kitas", -400, -50), paper(2, "epo", -52, -45)], []),
    "a completed stay case": ([OLD_STAMP], [done(-90, began=-120, to_reside=True)]),
    "a completed exit": ([], [done(-3, closes=True)]),
}


@pytest.mark.parametrize(
    ("typed", "title"), [(60, "E31B"), (-1, "E31B"), (40, None), (200, "E31B")]
)
@pytest.mark.parametrize("beside", BESIDE_A_TYPED_DATE)
def test_a_relative_with_a_typed_date_is_read_as_with_no_answer(beside, typed, title) -> None:
    papers, cases = BESIDE_A_TYPED_DATE[beside]
    told = answer(*papers, cases=cases)
    assert permits(*papers, told=told, typed=typed, title=title) == permits(
        *papers, typed=typed, title=title
    )


def test_a_newborn_case_brings_the_permit_to_the_relative() -> None:
    born = done(-2, to_reside=True, to_enter=not PERMIT_IN_HAND.search("kitas_born"))
    assert answer(paper(1, "itk", -40, 20), cases=[born]).state == "renewed"
