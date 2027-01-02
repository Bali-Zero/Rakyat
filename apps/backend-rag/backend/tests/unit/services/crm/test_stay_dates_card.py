"""The date on the client card in the rule for the day a stay ends. Invented data only."""

from __future__ import annotations

from itertools import product

import pytest

from backend.services.crm.stay_dates import StayDate
from backend.tests.unit.services.crm.test_stay_dates import day, paper
from backend.tests.unit.services.crm.test_stay_dates_cases import done, stay


def test_a_card_says_nothing_beside_a_permit_or_an_exit() -> None:
    for papers in (
        [paper(1, "kitas", -400, -1)],  # one that is over as well: the team looks at it
        [paper(1, "kitap", -1800, -1)],
        [paper(1, "kitas", -360, 0)],  # the last day is a day of the stay
        [paper(1, "kitas", -360, 5)],
        [paper(1, "kitas", -400, -50), paper(2, "epo", -52, -45)],
        [paper(1, "visit visa", -61, -1)],  # the day of a visit is on its visa and stamps
        [paper(1, "kitas", -400, -50), paper(2, "itk", -40, -1)],
        [paper(1, "kitas", -400, -50), paper(2, "kitas", -30, 60)],  # an e-visa to enter with
        [paper(1, "kitas", -400, -50), paper(2, "visit visa", -30, -5)],  # waits for its stamp
    ):
        assert stay(*papers, card=315) == stay(*papers)
    left = [done(-52, closes=True)]
    assert stay(paper(1, "kitas", -400, -50), card=315, cases=left).state == "closed"
    back = [*left, done(-30, number=8)]  # a new stay after the exit: its permit is waited for
    assert stay(paper(1, "kitas", -400, -50), card=315, cases=back).state == "renewed"
    renewed = [done(-3, to_reside=True)]  # the old stay goes on, and the card may be of before
    assert stay(paper(1, "kitas", -360, 5), card=315, cases=renewed).state == "renewed"


@pytest.mark.parametrize(
    ("case", "card", "state"),
    [
        (done(-10, to_reside=True), -1, "renewed"),
        (done(-90, to_reside=True), -1, "renewed"),
        (done(-91, to_reside=True), -1, "known"),  # 90 days before: perhaps it gave this date
        (done(-28), -1, "renewed"),
        (done(-29), -1, "known"),
        (done(-90, closes=True), -1, "closed"),
        (done(-91, closes=True), -1, "known"),
        (done(-5, to_reside=True), -300, "renewed"),
        (done(-5, to_reside=True, to_enter=True), -1, "renewed"),
    ],
)
def test_a_case_completed_near_the_end_of_a_card_that_is_over_speaks(case, card, state) -> None:
    told = stay(card=card, cases=[case])
    if state == "known":
        assert told == StayDate("known", day(card))
    else:
        assert told == StayDate(state, None, None, None, day(card), 7)


def test_the_last_case_speaks_for_a_card_that_is_over() -> None:
    left, back = done(-20, closes=True), done(-5, number=8)
    assert stay(card=-15, cases=[left, back]).case_id == 8
    assert stay(card=-15, cases=[left, done(-25, number=8)]).state == "closed"
    # Back in on a visit after the exit: the card has the day of that visit, and nobody left since.
    visit = done(-65, number=8)
    assert stay(card=-1, cases=[done(-70, closes=True), visit]) == StayDate("known", day(-1))


def test_no_case_hides_a_card_date_still_to_come() -> None:
    for completed, began, to_reside, to_enter in product(
        (-200, -30, -1, 0), (-250, -10), (True, False), (True, False)
    ):
        case = done(completed, began=min(began, completed), to_reside=to_reside, to_enter=to_enter)
        for card in (0, 20, 400):
            assert stay(card=card, cases=[case]).end == day(card)
    for card in (0, 20, 400):  # nothing says that the card is of before the exit
        assert stay(card=card, cases=[done(-1, closes=True)]).end == day(card)
