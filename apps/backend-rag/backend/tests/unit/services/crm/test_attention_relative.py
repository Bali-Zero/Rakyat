"""The permit item of a relative tells the answer of the rule. Invented people and papers only."""

from __future__ import annotations

from typing import Any

import pytest

from backend.services.crm.client_attention import build_client_attention
from backend.services.crm.stay_dates import StayDate, decide_stay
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


def answer(*papers, typed=None, cases=()) -> StayDate:
    relative = {
        "full_name": "Person Two",
        "visa_expiry_date": None if typed is None else day(typed),
    }
    return decide_stay(relative, papers, cases, today=TODAY)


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


@pytest.mark.parametrize(("ends", "state"), [(60, "urgent"), (200, None), (-1, "expired")])
def test_a_date_typed_on_the_relative_keeps_its_type(ends, state) -> None:
    told = answer(typed=ends)
    expected = [("KITAS", state, day(ends).isoformat(), None, None)] if state else []
    assert permits(told=told, typed=ends, title="E28A Investor KITAS") == expected


def test_a_date_typed_with_no_type_is_told_like_the_client_card() -> None:
    told = answer(typed=60)
    assert permits(typed=60) == []
    assert permits(told=told, typed=60) == [
        ("Stay permit", "upcoming", day(60).isoformat(), None, None)
    ]
