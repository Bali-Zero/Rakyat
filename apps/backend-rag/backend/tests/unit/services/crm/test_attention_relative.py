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


def answer(*papers, typed=None, title=None, cases=()) -> StayDate:
    relative = {
        "full_name": "Person Two",
        "visa_expiry_date": None if typed is None else day(typed),
        "card_type": title,
    }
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


@pytest.mark.parametrize(("ends", "state"), [(60, "urgent"), (200, None), (-1, "expired")])
def test_a_date_typed_on_the_relative_keeps_its_type(ends, state) -> None:
    told = answer(typed=ends, title="E28A Investor KITAS")
    expected = [("KITAS", state, day(ends).isoformat(), None, None)] if state else []
    assert permits(told=told, typed=ends, title="E28A Investor KITAS") == expected


def test_a_date_typed_with_no_type_is_told_like_the_client_card() -> None:
    told = answer(typed=60)
    assert permits(typed=60) == []
    assert permits(told=told, typed=60) == [
        ("Stay permit", "upcoming", day(60).isoformat(), None, None)
    ]


OLD_STAMP = paper(1, "itk", -160, -100)
OLD_VISA = paper(1, "visit visa", -300, -210)
KITAS_CASE = done(-90, began=-120, to_reside=True)


@pytest.mark.parametrize(
    ("papers", "cases"),
    [
        ([OLD_STAMP], []),
        ([OLD_VISA], []),
        ([OLD_STAMP], [KITAS_CASE]),
        ([paper(1, "itk", -20, 40)], []),  # a visit that still runs
        ([paper(1, "visit visa", -30, 50)], []),  # a visa that waits for its stamp
        ([paper(1, "kitas", -285, 80, holder="SOMEBODY ELSE")], []),
        ([paper(1, "kitas", -400, -10)], []),  # their own, over
        ([], [KITAS_CASE]),
        # they left, and a new stay case is done since: the KITAS of before is over
        ([paper(1, "kitas", -400, -50)], [done(-52, closes=True), done(-30, number=8)]),
    ],
)
def test_a_kitas_typed_on_the_relative_does_not_give_way_to_what_is_older(papers, cases) -> None:
    told = answer(*papers, typed=60, title="E31B", cases=cases)
    assert told == StayDate("known", day(60), "KITAS")
    [item] = permits(*papers, told=told, typed=60, title="E31B")
    assert item[:3] == ("KITAS", "urgent", day(60).isoformat())


@pytest.mark.parametrize(
    ("papers", "cases", "state", "end"),
    [
        ([paper(1, "kitas", -300, 65)], [], "known", 65),  # a dated permit that still runs
        ([paper(1, "kitas", -300, 65)], [done(-3, to_reside=True)], "renewed", None),
        ([paper(1, "kitas", -400, -50), paper(2, "epo", -52, -45)], [], "closed", None),
        ([OLD_STAMP], [done(-3, closes=True)], "closed", None),
        ([paper(1, "visit visa", -30, 60)], [], "entry", None),  # the typed day is the visa's
    ],
)
def test_a_typed_kitas_gives_way_to_a_running_permit_an_exit_and_its_own_paper(
    papers, cases, state, end
) -> None:
    told = answer(*papers, typed=60, title="E31B", cases=cases)
    assert (told.state, told.end) == (state, None if end is None else day(end))


def test_a_typed_kitas_that_is_over_gives_way_to_the_papers() -> None:
    assert answer(OLD_STAMP, typed=-1, title="E31B") == answer(OLD_STAMP)


@pytest.mark.parametrize("title", ["ITK", None])
def test_a_typed_day_that_the_rule_says_is_known_has_its_item(title) -> None:
    told = answer(typed=40, title=title)
    assert permits(told=told, typed=40, title=title) == [
        ("Stay permit", "upcoming", day(40).isoformat(), None, None)
    ]


def test_a_typed_re_entry_permit_says_no_end_of_a_stay() -> None:
    told = answer(typed=40, title="MERP")
    assert told == StayDate("unknown")
    assert permits(told=told, typed=40, title="MERP") == []


def test_a_newborn_case_brings_the_permit_to_the_relative() -> None:
    born = done(-2, to_reside=True, to_enter=not PERMIT_IN_HAND.search("kitas_born"))
    assert answer(paper(1, "itk", -40, 20), cases=[born]).state == "renewed"
