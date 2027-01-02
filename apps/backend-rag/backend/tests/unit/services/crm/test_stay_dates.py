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


def at(offset: int) -> datetime:
    return datetime.combine(day(offset), datetime.min.time(), timezone.utc)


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
        (-60, True, "closed"),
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


def test_a_new_entry_visa_does_not_hide_the_permit_of_somebody_who_is_here() -> None:
    evisa = paper(2, "kitas", -10, 80)
    assert stay(paper(1, "kitas", -300, 18), evisa) == StayDate("known", day(18), "KITAS", 1)
    assert stay(paper(1, "kitas", -360, -3), evisa).state == "entry"
    assert stay(paper(1, "epo", -20, -15), evisa).state == "entry"


@pytest.mark.parametrize(("completed", "state"), [(-10, "renewed"), (-60, "closed")])
def test_a_new_stay_after_the_exit_waits_for_its_permit(completed, state) -> None:
    told = stay(paper(1, "epo", -40, -35), cases=[done(completed)])
    assert (told.state, told.end, told.case_id) == (state, None, 7 if state == "renewed" else None)


def test_a_kitap_replaces_a_kitas_also_when_it_ends_first() -> None:
    assert stay(paper(1, "kitas", -300, 360), paper(2, "kitap", -1, 180)).document_id == 2


def test_on_the_day_of_the_exit_a_new_stay_comes_after_it() -> None:
    old, leaving = paper(1, "kitas", -366, 8), paper(2, "epo", -1, 180)
    assert stay(old, leaving).state == "closed"
    assert stay(old, leaving, paper(3, "kitas", -1, 120)).document_id == 3


def test_an_upload_after_midnight_in_bali_is_of_that_day() -> None:
    late = datetime(2026, 12, 31, 16, 30, tzinfo=timezone.utc)
    permit = paper(1, "kitas", None, 360, created_at=late)
    assert stay(permit, cases=[done(-1, closes=True)]).end == day(360)
    assert stay(permit, cases=[done(0, closes=True)]).state == "closed"


@pytest.mark.parametrize(("left", "state"), [(-62, "closed"), (-330, "closed"), (-340, "known")])
def test_an_exit_of_the_last_year_closes_also_a_stay_that_only_the_card_has(left, state) -> None:
    assert stay(card=30, cases=[done(left, closes=True)]).state == state
    back = [done(left, closes=True), done(left + 5, number=8)]
    assert stay(card=30, cases=back).end == day(30)


def test_an_exit_before_the_last_day_to_enter_can_be_the_way_back_in() -> None:
    evisa = paper(1, "kitas", -60, 30)
    assert stay(evisa, cases=[done(-5, closes=True)]).state == "entry"
    used = paper(1, "kitas", -120, -30)
    assert stay(used, cases=[done(-5, closes=True)]).state == "closed"


def test_an_exit_paper_without_a_date_closes_nothing() -> None:
    undated = {**paper(2, "visa", None, 0, file_name="EPO - PERSON ONE.pdf"), "expiry_date": None}
    assert stay(paper(1, "kitas", -300, 65), undated).end == day(65)


def test_an_e_visa_to_enter_with_does_not_stop_the_reading_of_a_visit() -> None:
    evisa = paper(2, "kitas", -1, 89)
    assert stay(paper(1, "visit visa", -89, 1), evisa) == StayDate("known", day(1), "Visit visa", 1)


def test_the_e_visa_of_a_stay_that_was_closed_does_not_speak_again() -> None:
    evisa, permit = paper(1, "kitas", -89, 1), paper(2, "kitas", -80, 180)
    left = paper(3, "epo", -45, -30)
    assert stay(evisa, permit, left).state == "closed"
    assert stay(evisa, permit, left, card=180).end is None
    again = paper(4, "kitas", -20, 70)
    assert stay(evisa, permit, left, again).state == "entry"
    # The card still has the day of the permit that the exit closed.
    assert stay(evisa, permit, left, again, card=180).state == "entry"
    assert stay(evisa, permit, left, again, card=200).end == day(200)


def test_of_two_stay_permits_the_one_given_last_speaks() -> None:
    newer = paper(2, "kitas", -5, 170)
    assert stay(paper(1, "kitas", -100, 300), newer).document_id == 2
    # A paper with no issue date was given by the day it was uploaded.
    assert stay(paper(1, "kitas", None, 300, created_at=at(-50)), newer).document_id == 2
    assert stay(paper(1, "kitas", None, 300, created_at=at(-2)), newer).document_id == 1


def test_a_permit_given_after_the_case_is_not_waited_for() -> None:
    long, short = paper(1, "visit visa", -400, 30), paper(2, "visit visa", -89, 14)
    assert stay(long, cases=[done(-90)]).state == "renewed"
    assert stay(long, short, cases=[done(-90)]).end == day(30)


def test_a_stay_given_after_the_exit_keeps_the_later_date_of_the_card() -> None:
    first = paper(1, "kitas", -80, -30)
    assert stay(first, card=180, cases=[done(-180, closes=True)]).end == day(180)
    assert stay(first, card=180, cases=[done(-40, closes=True)]).state == "closed"


def test_an_old_stamp_filed_late_does_not_end_a_new_visa() -> None:
    old = paper(2, "itk", None, -40, created_at=at(-1))
    assert stay(paper(1, "visit visa", -30, 60, created_at=at(-20)), old).end == day(60)


def test_a_paper_given_and_ended_on_one_day_is_not_a_new_permit() -> None:
    permit, misread = paper(1, "kitas", -300, 20), paper(2, "kitas", -5, -5)
    assert stay(permit, misread).document_id == 1
    assert stay(permit, misread, cases=[done(-5, closes=True)]).state == "closed"


def test_the_card_can_have_the_day_of_a_stamp() -> None:
    papers = paper(1, "kitas", -200, -20), paper(2, "itk", -150, 40)
    assert stay(*papers, card=40).end == day(40)
