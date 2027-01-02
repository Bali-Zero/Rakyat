"""The completed cases in the rule for the day a stay ends. Invented people, papers and cases only."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import pytest

from backend.services.crm import delivery_catalog, stay_dates
from backend.services.crm.stay_dates import PERMIT_IN_HAND, Case, StayDate, decide_stay
from backend.tests.unit.services.crm.test_stay_dates import TODAY, at, day, paper


def stay(
    *papers: dict[str, Any],
    card: int | None = None,
    cases: list[Case] | None = None,
    with_deleted: bool = True,
) -> StayDate:
    client = {"full_name": "Person One", "visa_expiry_date": None if card is None else day(card)}
    return decide_stay(client, papers, cases or [], today=TODAY, with_deleted=with_deleted)


def done(
    on: int, *, closes: bool = False, number: int = 7, began: int | None = None, **more
) -> Case:
    return Case(number, day(on if began is None else began), day(on), closes, **more)


def test_an_exit_closes_also_with_only_the_paper_of_another_person_on_file() -> None:
    other = paper(1, "kitas", -60, 60, holder="SOMEBODY ELSE")
    assert stay(other, cases=[done(-10, closes=True)]) == StayDate("closed", case_id=7)
    assert stay(other, cases=[done(-10)]).state == "misfiled"


def test_a_visa_that_kita_cannot_place_is_the_permit_of_a_case_only_when_it_speaks() -> None:
    old, new = paper(1, "kitas", -360, 5), paper(2, "visa", -20, 60, title="MULTIPLE ENTRY")
    case = done(-5, began=-30)
    for papers in ([old], [old, new]):
        told = stay(*papers, cases=[case])
        assert (told.state, told.document_id, told.case_id) == ("renewed", 1, 7)
    assert stay(new, paper(3, "itk", -20, 60), cases=[case]).end == day(60)
    assert stay(new, cases=[case]) == StayDate("entry", None, "Visit visa", 2, day(60))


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


@pytest.mark.parametrize(
    ("kind", "issued", "ends", "began", "completed"),
    [
        ("itk", -20, 10, -25, -2),
        ("kitas", -100, 80, -110, -5),
        ("kitas", -100, 80, -100, 0),
    ],
)
def test_a_case_that_was_closed_late_does_not_renew_the_permit_it_gave(
    kind, issued, ends, began, completed
) -> None:
    permit, case = paper(1, kind, issued, ends), done(completed, began=began)
    assert stay(permit, cases=[case]).end == day(ends)
    # Nor does it after an exit: the client left with that permit.
    left = paper(2, "epo", issued + 5, issued + 12)
    assert stay(permit, left, cases=[case]).state == "closed"


def test_a_kitas_case_closed_months_late_does_not_renew_the_kitas_it_gave() -> None:
    case = done(-5, began=-200, to_reside=True)
    assert stay(paper(1, "kitas", -180, 2), cases=[case]).end == day(2)


def test_an_e_visa_to_enter_with_is_not_the_permit_of_its_case() -> None:
    case = done(-5, began=-110, to_reside=True)
    assert stay(paper(1, "kitas", -100, -11), cases=[case]).state == "renewed"


def test_a_visa_that_kita_cannot_place_can_be_given_after_an_exit_case() -> None:
    old, visa = paper(1, "kitas", -400, 200), paper(2, "visa", -25, 5, title="MULTIPLE ENTRY")
    stamp, late_exit = paper(5, "itk", -25, 5), done(-1, closes=True, began=-35)
    assert stay(old, visa, stamp, cases=[late_exit]).document_id == 5
    undated = paper(6, "itk", None, 40, created_at=at(-20))
    assert stay(old, visa, undated, cases=[late_exit]).document_id == 6
    left, its_case = done(-35, closes=True, began=-40), done(-1, began=-30, number=8)
    assert stay(old, visa, stamp, cases=[left, its_case]).end == day(5)
    # Given after the e-visa, it is the stay that the person entered for.
    ended, evisa = paper(1, "kitas", -400, -35), paper(2, "kitas", -20, 70)
    used = paper(3, "visa", -10, -5, title="MULTIPLE ENTRY")
    came_in = paper(4, "itk", -10, -5)
    told = stay(ended, evisa, used, came_in, cases=[done(-25, closes=True, began=-30)])
    assert (told.state, told.document_id) == ("known", 4)


def test_the_stamps_of_a_visit_are_not_the_kitas_that_replaces_it() -> None:
    visit, stamp = paper(1, "visit visa", -90, -30), paper(2, "itk", -32, 5)
    case = done(-1, began=-60, to_reside=True)
    assert stay(visit, stamp, cases=[case]).state == "renewed"
    assert stay(visit, stamp, cases=[case._replace(to_reside=False)]).end == day(5)


def test_an_exit_that_was_closed_late_does_not_close_the_next_permit() -> None:
    old, new = paper(1, "kitas", -400, -35), paper(2, "kitas", -10, 355)
    left, case = paper(3, "epo", -60, -53), done(-3, closes=True, began=-62)
    assert stay(old, left, new, cases=[case]).end == day(355)
    assert stay(old, new, cases=[case]).end == day(355)
    # given on the day that the case began
    assert stay(new, cases=[case._replace(began_on=day(-10))]).end == day(355)
    # A permit given after the case was closed says nothing of when the person left: what was filed
    # before that day is closed.
    kitap, stamp = paper(4, "kitap", None, 30, created_at=at(-366)), paper(5, "itk", -89, 89)
    assert stay(kitap, stamp, cases=[done(-365, closes=True, began=-410)]).end == day(89)
    # With no issue date nothing says that the permit came after the exit.
    undated = {**new, "issue_date": None}
    assert stay(undated, cases=[case]).state == "closed"


def test_an_exit_closes_the_stay_unless_a_new_one_came_with_it() -> None:
    permit = paper(1, "kitas", -200, 165)
    assert stay(permit, cases=[done(-10, closes=True)]).state == "closed"
    assert stay(permit, cases=[done(-300, closes=True)]).state == "known"  # the stay before
    fresh = paper(1, "visa", -12, 78, title="Limited Stay Visa")
    assert stay(fresh, cases=[done(-10, closes=True), done(-10, number=8)]).state == "entry"


@pytest.mark.parametrize(("completed", "state"), [(-10, "unknown"), (-60, "closed")])
def test_a_new_stay_after_the_exit_waits_for_its_permit(completed, state) -> None:
    told = stay(paper(1, "epo", -40, -35), cases=[done(completed)])
    assert (told.state, told.end, told.case_id) == (state, None, 7 if state == "unknown" else None)


@pytest.mark.parametrize("exit_paper", [True, False])
def test_an_exit_is_an_exit_on_paper_or_as_a_case(exit_paper) -> None:
    def after(left: int, *papers: dict[str, Any], back: int | None = None) -> StayDate:
        new = [] if back is None else [done(back, number=8)]
        if exit_paper:
            return stay(*papers, paper(9, "epo", left, left + 7), cases=new)
        return stay(*papers, cases=[done(left, closes=True), *new])

    permit = paper(1, "kitas", -165, 200)
    assert after(-20, permit).state == "closed"
    # The stay that came after it has no permit on file: the date of the closed one is not told.
    told = after(-20, permit, back=-10)
    assert (told.state, told.end, told.case_id) == ("renewed", None, 8)
    # A visa that Kita cannot place speaks when it was given after the exit, like any other permit.
    unplaced = {"title": "MULTIPLE ENTRY"}
    for given, state in ((-5, "known"), (-30, "closed")):
        papers = [permit, paper(2, "visa", given, 50, **unplaced)]
        assert after(-20, *papers, paper(3, "itk", given, 50)).state == state
        assert after(-20, *papers).state == "entry"  # it can be the way back in


def test_an_exit_before_the_last_day_to_enter_can_be_the_way_back_in() -> None:
    evisa = paper(1, "kitas", -60, 30)
    assert stay(evisa, cases=[done(-5, closes=True)]).state == "entry"
    used = paper(1, "kitas", -120, -30)
    assert stay(used, cases=[done(-5, closes=True)]).state == "closed"


def test_the_way_back_in_is_for_the_stay_that_the_exit_closed() -> None:
    evisa, visit = paper(1, "kitas", -30, 60), paper(2, "itk", -50, 40)
    assert stay(evisa, visit).end == day(40)
    for left in (
        stay(evisa, visit, cases=[done(-5, closes=True)]),
        stay(evisa, visit, paper(3, "epo", -5, 2)),
    ):
        assert (left.state, left.document_id, left.old_date) == ("entry", 1, day(60))
    # An exit after the last day to enter was not the way back in.
    late = paper(1, "kitas", -100, -10)
    assert stay(late, cases=[done(-5, closes=True)]).state == "closed"
    assert stay(late, paper(3, "epo", -5, 2)).state == "closed"
    # An exit before the stay that is running closed another one.
    assert stay(evisa, visit, cases=[done(-60, closes=True)]).end == day(40)


def test_a_stamp_keeps_the_day_of_somebody_who_has_an_e_visa_to_enter_with() -> None:
    evisa, stamp = paper(1, "kitas", -10, 80), paper(3, "itk", -75, 15)
    visit = paper(2, "visit visa", -120, -30)
    assert stay(evisa, visit, stamp) == StayDate("known", day(15), "Visit visa", 3)
    # The visa that the stamp extends was never filed; an exit of before the stamp is no matter.
    assert stay(evisa, stamp, cases=[done(-90, closes=True)]).end == day(15)
    assert stay(evisa, visit, paper(3, "itk", -75, -3)).state == "entry"


def test_a_stamp_given_while_the_next_visa_was_made_is_of_the_visit_before() -> None:
    stamp, case = paper(1, "itk", -30, -1), done(-3, began=-60, to_enter=True)
    assert stay(stamp, cases=[case]).state == "renewed"
    # with the stamp of the new visit on file, that one says the day
    assert stay(stamp, paper(2, "itk", -1, 58), cases=[case]).end == day(58)


def test_a_permit_given_after_the_case_is_not_waited_for() -> None:
    long, short = paper(1, "itk", -400, 30), paper(2, "itk", -89, 14)
    assert stay(long, cases=[done(-90)]).state == "renewed"
    assert stay(long, short, cases=[done(-90)]).end == day(30)


def test_a_stamp_given_after_the_last_stay_is_of_a_new_visit() -> None:
    visit = StayDate("known", day(50), "Visit visa", 2)
    stamp, undated = paper(2, "itk", -10, 50), paper(2, "itk", None, 50, created_at=at(-1))
    permit, left = paper(1, "kitas", -200, -20), paper(3, "epo", -40, -35)
    for card in (None, 50):
        assert stay(permit, stamp, card=card) == stay(permit, undated, card=card) == visit
        assert stay(left, stamp, card=card) == stay(permit, left, stamp, card=card) == visit
    # A stamp of before the exit was closed with the rest. As for a permit, the day of the upload
    # stands for an issue date that is missing.
    assert stay(left, paper(2, "itk", -60, 50)).state == "closed"
    assert stay(left, undated) == visit
    assert stay(permit, stamp, cases=[done(-30, closes=True)]) == visit
    assert stay(permit, stamp, cases=[done(-5, closes=True)]).state == "closed"
    # During a KITAS nobody extends a visit: the permit speaks.
    assert stay(paper(1, "kitas", -200, 20), stamp).end == day(20)
    # It does not use up the e-visa that the person is about to enter with.
    evisa = paper(4, "kitas", -30, 60)
    assert stay(evisa, paper(2, "itk", -10, 15)).end == day(15)
    assert stay(evisa, paper(2, "itk", -10, -3)).state == "entry"


def test_an_e_visa_to_enter_with_is_not_the_permit_of_a_renewal() -> None:
    old, evisa = paper(1, "kitas", -360, 5), paper(2, "kitas", -10, 80)
    assert stay(old, evisa, cases=[done(-25)]).state == "renewed"
    assert stay(old, evisa).end == day(5)


@pytest.mark.parametrize("filed", [True, False])  # the e-visa that completed the case
@pytest.mark.parametrize(
    ("papers", "ends"),
    [
        ([("visit visa", -45, 15), ("itk", -45, 15)], 15),
        ([("itk", -45, 15)], 15),
        ([("kitas", -335, 30)], 30),
        ([("visit visa", -20, 300), ("itk", -20, 9)], 9),
        ([("itk", -60, 0)], 0),  # the last day is a day of the stay
    ],
)
def test_a_visa_to_come_back_with_does_not_hide_the_stay_that_goes_on(papers, ends, filed) -> None:
    here = [paper(n, *of) for n, of in enumerate(papers, 1)]
    evisa = [paper(9, "kitas", -3, 87)] if filed else []
    case = done(-3, began=-30, to_reside=True, to_enter=True)
    told = stay(*here, *evisa, cases=[case])
    assert told == stay(*here)
    assert (told.state, told.end) == ("known", day(ends))
    # the permit of a change of stay, when it comes, is the stay
    assert stay(*here, *evisa, paper(10, "kitas", -1, 729), cases=[case]).end == day(729)
    # a case that is completed with the new permit in hand takes the place of the old stay at once
    assert stay(*here, *evisa, cases=[case._replace(to_enter=False)]).state == "renewed"
    # an exit ends the stay that goes on
    left = done(-1, closes=True, number=8)
    assert stay(*here, *evisa, cases=[case, left]).state == ("entry" if filed else "closed")


def test_a_visa_to_come_back_with_counts_once_the_old_stay_is_over() -> None:
    old, case = paper(1, "itk", -61, -1), done(-3, began=-30, to_enter=True)
    assert stay(old, cases=[case]) == StayDate("renewed", None, "Visit visa", 1, day(-1), 7)
    evisa = paper(2, "kitas", -3, 87)
    assert stay(old, evisa, cases=[case]) == StayDate("entry", None, "KITAS", 2, day(87))
    assert stay(old, paper(3, "itk", -1, 59), cases=[case]).end == day(59)


def test_what_a_case_gives_is_what_the_delivery_catalogue_says() -> None:
    with (Path(stay_dates.__file__).parent / "delivery_catalog.csv").open() as catalogue:
        given = {
            row["service_code"]: row["bonus_trigger"]
            for row in csv.DictReader(catalogue)
            if row["service_code"].startswith(("visa", "ext", "kita"))
        }
    # of a newborn, never read for the parent: the e-ITAS comes with it, as the catalogue says
    assert given.pop("kitas_born") == "service_delivered"
    assert PERMIT_IN_HAND.search("kitas_born")
    by_evisa = {code for code, proof in given.items() if proof == "electronic_visa_issued"}
    assert len(by_evisa) > 30 and len(given) - len(by_evisa) > 10
    assert {code for code in given if not PERMIT_IN_HAND.search(code)} == by_evisa
    for old, code in delivery_catalog._LEGACY_CODES.items():
        assert bool(PERMIT_IN_HAND.search(old)) == bool(PERMIT_IN_HAND.search(code)), old
    assert PERMIT_IN_HAND.search("ext_d12")  # sold, and not in the catalogue yet
    # the types of before the catalogue: what does not say that it extends may be an e-visa
    assert all(
        map(PERMIT_IN_HAND.search, ("extension_visa", "extension_kitas", "kitap_application"))
    )
    assert not any(map(PERMIT_IN_HAND.search, ("visa", "kitas")))


def test_a_stamp_dated_after_today_is_not_the_permit_of_a_case() -> None:
    kitas, case = paper(1, "kitas", -345, 20), done(-2, began=-20, to_reside=True)
    assert stay(kitas, paper(2, "itk", 25, 85), cases=[case]).state == "renewed"
    assert stay(kitas, paper(2, "kitas", 0, 365), cases=[case]).end == day(365)


def test_a_renewal_is_completed_after_the_middle_and_in_the_last_90_days() -> None:
    visit, kitas = paper(1, "itk", -30, 30), paper(1, "kitas", -275, 90)
    assert stay(visit, cases=[done(0)]).end == day(30)
    assert stay(paper(1, "itk", -31, 29), cases=[done(0)]).state == "renewed"
    assert stay(kitas, cases=[done(0)]).end == day(90)
    assert stay(paper(1, "kitas", -276, 89), cases=[done(0)]).state == "renewed"
    # of a visa to enter with for years, only the last 90 days say that it was replaced
    assert stay(paper(1, "visit visa", -600, 90), cases=[done(0)]).state == "entry"
    assert stay(paper(1, "visit visa", -600, 89), cases=[done(0)]).state == "renewed"


@pytest.mark.parametrize(
    ("cases", "state", "case_id"),
    [
        ([], "unknown", None),
        ([done(-10, closes=True)], "closed", 7),
        ([done(-10, closes=True), done(-5, number=8)], "unknown", 8),
        ([done(-5, number=8), done(-5, closes=True)], "unknown", 8),
    ],
)
def test_with_nothing_on_file_the_last_case_says_an_exit_or_where_to_look(
    cases, state, case_id
) -> None:
    assert stay(cases=cases) == StayDate(state, case_id=case_id)


def test_the_last_of_two_exits_closes_the_stay_between_them() -> None:
    left = paper(1, "epo", -60, -55)
    assert stay(left, cases=[done(-40, number=8)]) == StayDate("unknown", case_id=8)
    unplaced = paper(2, "visa", -180, -30, title="MULTIPLE ENTRY")
    assert stay(unplaced, left, cases=[done(-40, number=8)]).state == "renewed"
    assert stay(left, cases=[done(-40, number=8), done(-10, closes=True)]).state == "closed"
