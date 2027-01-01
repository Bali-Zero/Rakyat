"""The one rule for the day a stay ends. Invented people, papers and cases only."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest

from backend.services.crm.stay_dates import Case, StayDate, decide_stay, names_another

TODAY = date(2027, 1, 2)


def day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


def paper(number: int, kind: str, issued: int | None, ends: int, **more: Any) -> dict[str, Any]:
    reading = {"visa_type": more.pop("title", None), "full_name": more.pop("holder", None)}
    return {
        "id": number,
        "document_type": kind,
        "file_name": "scan.pdf",
        "status": "active",
        "issue_date": None if issued is None else day(issued),
        "expiry_date": day(ends),
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "deleted_at": None,
        "is_archived": False,
        "ocr_extracted_data": {"raw_response": reading},
        **more,
    }


def stay(
    *papers: dict[str, Any],
    card: int | None = None,
    cases: list[Case] | None = None,
    name: str = "Person One",
) -> StayDate:
    client = {"full_name": name, "visa_expiry_date": None if card is None else day(card)}
    return decide_stay(client, papers, cases or [], today=TODAY)


def done(on: int, *, closes: bool = False, number: int = 7) -> Case:
    return Case(number, day(on), closes)


def test_the_permit_says_the_day_and_names_itself() -> None:
    assert stay(paper(1, "kitas", -300, 65)) == StayDate("known", day(65), "KITAS", 1)


def test_the_stamp_sets_the_end_of_a_visit_not_the_date_of_the_visa() -> None:
    told = stay(paper(1, "visit visa", -60, 600), paper(2, "itk", -20, 40), card=600)
    assert (told.state, told.end, told.document_id) == ("known", day(40), 2)


@pytest.mark.parametrize("days", [89, 90])
@pytest.mark.parametrize(
    ("kind", "title"),
    [("visa", "Limited Stay Visa"), ("e-visa", "Limited Stay Visa"), ("kitas", None)],
)
def test_the_last_day_to_enter_is_not_the_end_of_a_stay(kind, title, days) -> None:
    evisa = paper(1, kind, -20, days - 20, title=title)
    assert stay(evisa, card=days - 20) == StayDate("entry", None, "KITAS", 1, day(days - 20))
    # the card, written later by a person, knows more; a permit on file knows best
    assert stay(evisa, card=340).end == day(340)
    assert stay(evisa, paper(2, "kitas", 0, 365)).end == day(365)


def test_a_short_permit_that_is_not_an_entry_visa_keeps_its_date() -> None:
    assert stay(paper(1, "kitas", -42, 65)).end == day(65)  # reissued on a new passport


@pytest.mark.parametrize("completed", [-40, -1, 0])
def test_a_completed_renewal_makes_the_old_date_untrue(completed) -> None:
    told = stay(paper(1, "kitas", -360, 5), card=5, cases=[done(completed)])
    assert told == StayDate("renewed", None, "KITAS", 1, day(5), 7)


def test_the_new_permit_brings_the_date_back_by_itself() -> None:
    old, new = paper(1, "kitas", -360, 5), paper(2, "kitas", -30, 370)
    assert stay(old, new, card=5, cases=[done(-25)]) == StayDate("known", day(370), "KITAS", 2)


def test_the_case_that_gave_the_permit_does_not_renew_it() -> None:
    assert stay(paper(1, "kitas", -30, 335), cases=[done(-10)]).state == "known"
    assert stay(paper(1, "itk", -50, 10), cases=[done(-45)]).state == "known"
    # a long permit: a case a year before its end is not its renewal
    assert stay(paper(1, "kitas", -530, 200), cases=[done(-10)]).state == "known"


def test_an_exit_closes_the_stay_unless_a_new_one_came_with_it() -> None:
    permit = paper(1, "kitas", -200, 165)
    assert stay(permit, cases=[done(-10, closes=True)]).state == "closed"
    assert stay(permit, cases=[done(-300, closes=True)]).state == "known"  # the stay before
    fresh = paper(1, "visa", -12, 78, title="Limited Stay Visa")
    assert stay(fresh, cases=[done(-10, closes=True), done(-10, number=8)]).state == "entry"


@pytest.mark.parametrize("name", ["20270101 EPO - PERSON ONE.pdf", "TSP -  PERSON ONE.pdf"])
def test_a_closing_paper_closes_the_stay_whatever_was_read_on_it(name) -> None:
    assert stay(paper(1, "visa", -1, 6, title="KITAS", file_name=name), card=6).state == "closed"
    assert stay(paper(1, "visa", -1, 6, title="KITAS", file_name="Deposit.pdf")).state == "known"


def test_a_kitas_replaces_the_visit_visa_that_was_still_running() -> None:
    told = stay(paper(1, "visit visa", -400, 330), paper(2, "kitas", -100, 265))
    assert (told.end, told.document_id) == (day(265), 2)


def test_the_paper_of_another_person_gives_no_date_and_neither_does_its_copy_on_the_card() -> None:
    theirs = paper(1, "visa", -60, 60, title="ITAS", holder="Somebody Else")
    assert stay(theirs, card=60) == StayDate("misfiled", None, "KITAS", 1, day(60))
    assert stay(theirs, paper(2, "kitas", -60, 90, holder="ONE, PERSON")).end == day(90)
    assert stay(theirs, name="PT Example Company").end == day(60)


@pytest.mark.parametrize("holder", [None, "", "Иван", "Mr PÉRSON"])
def test_a_name_that_proves_nothing_is_not_another_person(holder) -> None:
    assert not names_another(paper(1, "visa", 0, 9, holder=holder), "Person One")


def test_the_card_speaks_when_no_paper_can() -> None:
    assert stay(card=9) == StayDate("known", day(9))
    assert stay() == StayDate("unknown")
    running, ended = paper(1, "kitas", -360, 5), paper(1, "kitas", -400, -50)
    assert stay(running, card=370).end == day(5)
    assert stay(ended, card=315) == StayDate("known", day(315), "KITAS", None)


@pytest.mark.parametrize(
    "permit",
    [paper(1, "visa", -5, 360, title="RE-ENTRY PERMIT"), paper(1, "re-entry visa", -5, 360)],
)
def test_a_re_entry_permit_says_nothing_of_the_stay(permit) -> None:
    assert stay(permit, card=40) == StayDate("known", day(40))
    assert stay(permit) == StayDate("unknown")
    assert stay(permit, paper(2, "visa", -5, 50, title="MULTIPLE ENTRY")).document_id == 2


@pytest.mark.parametrize(
    ("completed", "closes", "state"),
    [
        (-1, False, "renewed"),
        (-1, True, "closed"),
        (-25, False, "known"),  # thirty days or more before the end: the case that gave this date
        (-60, True, "known"),
    ],
)
def test_a_completed_case_speaks_also_when_only_the_card_has_a_date(
    completed, closes, state
) -> None:
    told = stay(card=5, cases=[done(completed, closes=closes)])
    assert (told.state, told.end) == (state, day(5) if state == "known" else None)


def test_three_permits_in_a_row_end_with_the_last_one_issued() -> None:
    first, second = paper(1, "visit visa", -400, 330), paper(2, "kitas", -100, 265)
    third = paper(3, "visit visa", -50, 300)
    assert stay(first, second, third).document_id == 3
    assert stay(first, second).document_id == 2


@pytest.mark.parametrize("name", ["EPO - PERSON ONE.pdf", "20270101 TSP - PERSON ONE.pdf"])
@pytest.mark.parametrize("title", [None, "Visit Visa", "Limited Stay Visa"])
def test_a_file_named_as_an_exit_closes_the_stay_whatever_was_read(name, title) -> None:
    leaving = paper(2, "visa", -1, 0, title=title, file_name=name)
    assert stay(leaving, card=0).state == "closed"
    assert stay(paper(1, "kitas", -300, 65), leaving).state == "closed"
    assert stay(paper(2, "passport", -1, 400, file_name=name), card=40).end == day(40)
