"""The one rule for the day a stay ends. Invented people and papers only."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest

from backend.services.crm.stay_dates import StayDate, as_paper, decide_stay

TODAY = date(2027, 1, 2)


def day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


def paper(number: int, kind: str, issued: int | None, ends: int, **more: Any) -> dict[str, Any]:
    reading = {"visa_type": more.pop("title", None), "full_name": more.pop("holder", None)}
    reading |= {"permit_kind": more.pop("read_as", None)}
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
    name: str = "Person One",
    **more: Any,
) -> StayDate:
    client = {"full_name": name, "visa_expiry_date": None if card is None else day(card), **more}
    return decide_stay(client, papers, today=TODAY)


def at(offset: int) -> datetime:
    return datetime.combine(day(offset), datetime.min.time(), timezone.utc)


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
    # The reader that declares the kind of permit keeps the name in a field of its own.
    theirs["ocr_extracted_data"]["raw_response"] |= {"full_name": None, "holder_name": "Any Body"}
    assert stay(theirs).state == "misfiled"
    # A company has the papers of its people.
    assert stay(theirs, name="PT Example Company").end == day(60)
    assert stay(theirs, name="Example Holdings", client_type="company").end == day(60)
    assert stay(theirs, name="Example Holdings", client_type="individual").state == "misfiled"


def test_the_re_entry_permit_of_another_person_gives_no_date_to_the_card() -> None:
    for kind in ("merp", "kitas"):
        permit = paper(1, kind, -10, 300, holder="SOMEBODY ELSE", read_as="imk")
        assert stay(permit, card=300).state == "unknown"
        assert stay(permit, card=200).end == day(200)


def test_a_stamp_of_another_person_is_named_by_its_own_day() -> None:
    theirs = paper(1, "itk", -20, 40, holder="Somebody Else")
    assert stay(theirs) == StayDate("misfiled", None, "Visit visa", 1, day(40))


def test_the_card_speaks_when_no_paper_can() -> None:
    assert stay(card=9) == StayDate("known", day(9))
    assert stay() == StayDate("unknown")
    for paper_on_file in (paper(1, "kitas", -360, 5), paper(1, "kitas", -400, -50)):
        told = stay(paper_on_file, card=315)
        assert (told.end, told.document_id) == (paper_on_file["expiry_date"], 1)


@pytest.mark.parametrize(
    "permit",
    [paper(1, "visa", -5, 360, title="RE-ENTRY PERMIT"), paper(1, "re-entry visa", -5, 360)],
)
def test_a_re_entry_permit_says_nothing_of_the_stay(permit) -> None:
    assert stay(permit, card=40) == StayDate("known", day(40))
    assert stay(permit) == StayDate("unknown")
    assert stay(permit, paper(2, "visa", -5, 50, title="MULTIPLE ENTRY")).document_id == 2


def test_three_permits_in_a_row_end_with_the_last_one_issued() -> None:
    first, second = paper(1, "visit visa", -400, 330), paper(2, "kitas", -100, 265)
    third, stamp = paper(3, "visit visa", -50, 300), paper(4, "itk", -50, 300)
    assert stay(first, second, third, stamp).document_id == 4
    assert stay(first, second, third) == StayDate("entry", None, "Visit visa", 3, day(300))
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


def test_a_kitap_replaces_a_kitas_also_when_it_ends_first() -> None:
    assert stay(paper(1, "kitas", -300, 360), paper(2, "kitap", -1, 180)).document_id == 2


def test_on_the_day_of_the_exit_a_new_stay_comes_after_it() -> None:
    old, leaving = paper(1, "kitas", -366, 8), paper(2, "epo", -1, 180)
    assert stay(old, leaving).state == "closed"
    assert stay(old, leaving, paper(3, "kitas", -1, 120)).document_id == 3


def test_an_upload_after_midnight_in_bali_is_of_that_day() -> None:
    late = datetime(2026, 12, 31, 16, 30, tzinfo=timezone.utc)
    permit = paper(1, "kitas", None, 360, created_at=late)
    assert stay(permit, paper(2, "epo", -1, 6)).end == day(360)
    assert stay(permit, paper(2, "epo", 0, 7)).state == "closed"


def test_an_exit_before_the_last_day_to_enter_can_be_the_way_back_in() -> None:
    evisa = paper(1, "kitas", -60, 30)
    left = paper(2, "epo", -5, 2)
    assert stay(evisa, left).state == "entry"
    for last_day, state in ((-6, "closed"), (-5, "entry")):
        for kind in ("kitas", "visit visa"):
            assert stay(paper(1, kind, last_day - 90, last_day), left).state == state


@pytest.mark.parametrize(
    ("title", "read_as", "state"),
    [("E28A", "evisa", "entry"), ("B211A", "evisa", "entry"), ("E28A", "itas", "unknown")],
)
def test_the_reader_keeps_the_last_day_to_enter_in_its_own_field(title, read_as, state) -> None:
    read = {**paper(1, "visa", -5, 0, title=title, read_as=read_as), "expiry_date": None}
    read["ocr_extracted_data"]["raw_response"]["entry_deadline"] = day(85).isoformat()
    assert read["expiry_date"] is None
    for card in (None, 85):  # the card that repeats it is not told either
        told = stay(as_paper(read), card=card if state == "entry" else None)
        assert (told.state, told.old_date) == (state, day(85) if state == "entry" else None)
    if title == "B211A":
        assert stay(as_paper(read), paper(2, "itk", -2, 58)).end == day(58)
        assert stay(as_paper(read), paper(2, "kitas", -360, 5)).end == day(5)


def test_the_way_back_in_is_for_the_stay_that_the_exit_closed() -> None:
    evisa, visit = paper(1, "kitas", -30, 60), paper(2, "itk", -50, 40)
    assert stay(evisa, visit).end == day(40)
    left = stay(evisa, visit, paper(3, "epo", -5, 2))
    assert (left.state, left.document_id, left.old_date) == ("entry", 1, day(60))
    # An exit after the last day to enter was not the way back in.
    late = paper(1, "kitas", -100, -10)
    assert stay(late, paper(3, "epo", -5, 2)).state == "closed"
    # An exit before the stay that is running closed another one.
    assert stay(evisa, visit, paper(3, "epo", -60, -53)).end == day(40)


def test_a_stamp_dated_in_the_future_does_not_hide_the_end_of_a_kitas() -> None:
    kitas = paper(1, "kitas", -345, 20)
    assert stay(kitas, paper(2, "itk", 25, 85)) == stay(kitas)
    assert stay(kitas).end == day(20)
    # one given today, after a KITAS that was over yesterday, is of a new visit
    assert stay(paper(1, "kitas", -345, -1), paper(2, "itk", 0, 60)).end == day(60)


def test_a_stamp_keeps_the_day_of_somebody_who_has_an_e_visa_to_enter_with() -> None:
    evisa, stamp = paper(1, "kitas", -10, 80), paper(3, "itk", -75, 15)
    visit = paper(2, "visit visa", -120, -30)
    assert stay(evisa, visit, stamp) == StayDate("known", day(15), "Visit visa", 3)
    # The visa that the stamp extends was never filed; an exit of before the stamp is no matter.
    assert stay(evisa, stamp, paper(4, "epo", -90, -83)).end == day(15)
    assert stay(evisa, visit, paper(3, "itk", -75, -3)).state == "entry"


def test_an_e_visa_hides_a_card_date_that_is_over_only_while_it_can_be_used() -> None:
    for ends in (-1, 0, 40):
        evisa = paper(1, "kitas", ends - 90, ends)
        assert (stay(evisa, card=-30).state == "known") == (ends < 0)
        assert stay(evisa, card=ends).state == "entry"  # the copy of its day
        assert stay(evisa, card=50).end == day(50)


@pytest.mark.parametrize("title", ["Limited Stay Visa", "Visa Tinggal Terbatas", "VTT-314", "VTT"])
def test_the_copy_of_a_last_day_to_enter_is_not_told_whatever_the_title(title) -> None:
    told = stay(paper(1, "visa", -20, 70, title=title), card=70)
    assert told == StayDate("entry", None, "KITAS", 1, day(70))


def test_an_e_visa_that_can_not_be_used_any_more_does_not_hide_a_permit_that_is_over() -> None:
    permit = paper(1, "kitas", -400, -10)
    assert stay(permit, paper(2, "kitas", -95, -5)).end == day(-10)
    assert stay(permit, paper(2, "kitas", -90, 0)).state == "entry"
    assert stay(paper(2, "kitas", -95, -5)).state == "entry"


def test_an_exit_paper_without_a_date_closes_nothing() -> None:
    undated = {**paper(2, "visa", None, 0, file_name="EPO - PERSON ONE.pdf"), "expiry_date": None}
    assert stay(paper(1, "kitas", -300, 65), undated).end == day(65)


def test_an_e_visa_to_enter_with_does_not_stop_the_reading_of_a_visit() -> None:
    visit, stamp, evisa = (
        paper(1, "visit visa", -89, 1),
        paper(3, "itk", -59, 1),
        paper(2, "kitas", -1, 89),
    )
    assert stay(visit, stamp, evisa) == StayDate("known", day(1), "Visit visa", 3)
    assert stay(visit, evisa) == StayDate("entry", None, "Visit visa", 1, day(1))
    # the e-visa of a KITAS can be for an early renewal: only a visit visa says that somebody left
    assert stay(paper(1, "kitas", -65, 300), evisa).end == day(300)


def test_the_e_visa_of_a_stay_that_was_closed_does_not_speak_again() -> None:
    evisa, permit = paper(1, "kitas", -89, 1), paper(2, "kitas", -80, 180)
    left = paper(3, "epo", -45, -30)
    assert stay(evisa, permit, left).state == "closed"
    assert stay(evisa, permit, left, card=180).end is None
    again = paper(4, "kitas", -20, 70)
    assert stay(evisa, permit, left, again).state == "entry"
    # The card still has the day of the permit that the exit closed.
    assert stay(evisa, permit, left, again, card=180).state == "entry"


def test_of_two_stay_permits_the_one_given_last_speaks() -> None:
    newer = paper(2, "kitas", -5, 170)
    assert stay(paper(1, "kitas", -100, 300), newer).document_id == 2
    # A paper with no issue date was given by the day it was uploaded.
    assert stay(paper(1, "kitas", None, 300, created_at=at(-50)), newer).document_id == 2
    assert stay(paper(1, "kitas", None, 300, created_at=at(-2)), newer).document_id == 1


def test_an_old_stamp_filed_late_does_not_end_a_new_visa() -> None:
    old = paper(2, "itk", None, -40, created_at=at(-1))
    told = stay(paper(1, "visit visa", -30, 60, created_at=at(-20)), old)
    assert told == StayDate("entry", None, "Visit visa", 1, day(60))


def test_a_paper_given_and_ended_on_one_day_is_not_a_new_permit() -> None:
    permit, misread = paper(1, "kitas", -300, 20), paper(2, "kitas", -5, -5)
    assert stay(permit, misread).document_id == 1
    assert stay(permit, misread, paper(3, "epo", -5, 2)).state == "closed"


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
    assert stay(permit, stamp, paper(3, "epo", -5, 2)).state == "closed"
    # During a KITAS nobody extends a visit: the permit speaks.
    assert stay(paper(1, "kitas", -200, 20), stamp).end == day(20)
    # It does not use up the e-visa that the person is about to enter with.
    evisa = paper(4, "kitas", -30, 60)
    assert stay(evisa, paper(2, "itk", -10, 15)).end == day(15)
    assert stay(evisa, paper(2, "itk", -10, -3)).state == "entry"


def test_an_exit_paper_with_no_issue_date_closes_the_stay_before_it() -> None:
    permit = paper(1, "kitas", -300, 360)
    left = paper(2, "epo", None, -1, created_at=at(-1))
    assert stay(permit, left).state == "closed"
    # Filed months later, it is still of its own date: the permit given after it speaks.
    assert stay(permit, paper(2, "epo", None, -310, created_at=at(-1))).document_id == 1


def test_the_kind_that_the_reader_of_documents_says_wins_over_the_index() -> None:
    permit = paper(1, "kitas", -300, 20)
    back = paper(2, "visa", -5, 700, title="E28A", read_as="imk")
    assert stay(permit, back).end == day(20)
    assert stay(back).state == "unknown"
    assert stay(paper(3, "visa", -5, 100, title="E28A", read_as="evisa")).state == "entry"
    assert stay(paper(3, "visa", -5, 100, title="E28A", read_as="itas")).end == day(100)
    stamp = paper(4, "visa", -5, 40, title="C1", read_as="itk")
    assert stay(paper(5, "visit visa", -20, 30), stamp) == StayDate(
        "known", day(40), "Visit visa", 4
    )


@pytest.mark.parametrize(
    ("before", "visa", "with_its_stamp", "without"),
    [
        # Given after a KITAS, it is the stay that the person is on; without the stamp the person may
        # not have come in with it yet, and the KITAS goes on.
        ([paper(1, "kitas", -360, 5)], (-20, 60), ("known", 60, 10), ("known", 5, 1)),
        ([paper(1, "kitas", -360, -1)], (-20, 60), ("known", 60, 10), ("entry", None, 9)),
        # Nobody has two permits: given more than 90 days before the end of the KITAS, it says that
        # the person had left that one.
        ([paper(1, "kitas", -295, 70)], (-20, 60), ("known", 60, 10), ("known", 70, 1)),
        ([paper(1, "kitas", -294, 71)], (-20, 60), ("known", 60, 10), ("entry", None, 9)),
        ([paper(1, "kitas", -65, 300)], (-20, -3), ("known", -3, 10), ("entry", None, 9)),
        # The same limit for the stamp of the visit before.
        (
            [paper(1, "visit visa", -300, 430), paper(2, "itk", -60, 71)],
            (-20, 60),
            ("known", 71, 2),
            ("entry", None, 9),
        ),
        (
            [paper(1, "visit visa", -300, 430), paper(2, "itk", -60, 70)],
            (-20, 60),
            ("known", 70, 2),
            ("known", 70, 2),
        ),
        # a visit visa does not replace another: the one that ends last speaks, until its stamp
        ([paper(1, "visit visa", -100, 200)], (-20, 10), ("known", 10, 10), ("entry", None, 1)),
        # given after an e-visa, it is what the person entered with
        (
            [paper(1, "kitas", -400, -35), paper(2, "kitas", -20, 70)],
            (-10, 50),
            ("known", 50, 10),
            ("entry", None, 9),
        ),
        (
            [paper(1, "kitas", -400, -35), paper(2, "kitas", -20, 70)],
            (-30, -5),
            ("entry", None, 2),
            ("entry", None, 9),
        ),
        # Over, and nobody can enter with the visa any more: somebody came in with it.
        ([paper(1, "kitas", -360, -10)], (-95, -5), ("known", -5, 10), ("entry", None, 9)),
        ([paper(1, "itk", -150, -61)], (-91, -1), ("known", -1, 10), ("entry", None, 9)),
        # Given long before the end: the person had left that stay, now as when it was running.
        ([paper(1, "kitas", -360, -10)], (-150, -60), ("known", -60, 10), ("entry", None, 9)),
        # Given near the end, and its last day to enter came before it: nobody used it after the stay.
        ([paper(1, "kitas", -360, -10)], (-60, -20), ("known", -20, 10), ("known", -10, 1)),
        # a visa of before the stay, of which no stamp was ever filed, asks for nothing now
        ([paper(1, "kitas", -360, -10)], (-450, -365), ("known", -10, 1), ("known", -10, 1)),
        ([paper(1, "kitas", -30, 335)], (-60, 400), ("known", 335, 1), ("known", 335, 1)),
    ],
)
def test_a_visit_visa_speaks_with_its_stamp_when_no_permit_came_after_it(
    before, visa, with_its_stamp, without
) -> None:
    papers = [*before, paper(9, "visit visa", *visa)]
    for said, (state, ends, number) in (
        (stay(*papers, paper(10, "itk", *visa)), with_its_stamp),
        (stay(*papers), without),
    ):
        assert (said.state, said.document_id) == (state, number)
        assert said.end == (None if ends is None else day(ends))


@pytest.mark.parametrize("ends", [0, 9, 20, 700, -1, -300])
@pytest.mark.parametrize("issued", [-20, -90, None])
@pytest.mark.parametrize("card", [None, 5, 400])
def test_a_visit_visa_without_its_stamp_gives_no_date(ends, issued, card) -> None:
    visa = paper(1, "visit visa", issued, ends)
    told = StayDate("entry", None, "Visit visa", 1, day(ends))
    assert stay(visa, card=card) == told
    # a stamp of an earlier visit is not the one that is missing
    if issued and ends >= 0:
        assert stay(visa, paper(2, "itk", -500, -400), card=card) == told
    # with the stamp, its day is the end, also when the visa is good for years
    assert stay(visa, paper(3, "itk", -10, 50), card=card).end == day(50)


def test_the_e_visa_of_the_next_kitas_does_not_hide_the_visit_that_waits_for_its_stamp() -> None:
    left, visit, evisa = (
        paper(1, "kitas", -65, 300),
        paper(2, "visit visa", -20, 70),
        paper(3, "kitas", -1, 89),
    )
    waits = StayDate("entry", None, "Visit visa", 2, day(70))
    assert stay(left, visit) == stay(left, visit, evisa) == stay(visit, evisa) == waits
    assert stay(visit, evisa, card=75) == waits
    # of two visas, only the first was given before the last 90 days: it says that the person had left
    kitas, first, second = (
        paper(1, "kitas", -285, 80),
        paper(4, "visit visa", -40, 50),
        paper(5, "visit visa", -5, 85),
    )
    assert stay(kitas, first, second).document_id == 4
    assert stay(kitas, second).end == day(80)


def test_the_stamp_of_one_copy_is_the_stamp_of_the_other() -> None:
    visa, stamp = paper(1, "visit visa", -60, 30), paper(2, "itk", -50, -5)
    copy = paper(3, "visit visa", None, 30, created_at=at(-2))
    assert (
        stay(visa, stamp, copy) == stay(visa, stamp) == StayDate("known", day(-5), "Visit visa", 2)
    )
    assert stay(stamp, copy).state == "entry"


@pytest.mark.parametrize("placed", [True, False])
def test_a_visa_given_after_an_exit_speaks(placed) -> None:
    kind, title = ("visit visa", None) if placed else ("visa", "MULTIPLE ENTRY")
    permit, visa = paper(1, "kitas", -400, 200), paper(9, kind, -25, 5, title=title)
    stamp = paper(10, "itk", -25, 5)
    assert stay(permit, paper(2, "epo", -30, -23), visa, stamp).end == day(5)
    assert stay(permit, paper(2, "epo", -20, -13), visa, stamp).state == "closed"
    # without the stamp it is the way back in, and the exit can have come before it or after it
    for left in (-30, -20):
        told = stay(permit, paper(2, "epo", left, left + 7), visa)
        assert told == StayDate("entry", None, "Visit visa", 9, day(5))


@pytest.mark.parametrize("issued", [None, -400, -10, 80, 90])
def test_a_visa_that_kita_cannot_place_speaks_only_when_no_permit_does(issued) -> None:
    unplaced = paper(9, "visa", issued, 80, title="MULTIPLE ENTRY")
    assert stay(unplaced) == StayDate("entry", None, "Visit visa", 9, day(80))
    assert stay(unplaced, paper(10, "itk", -1, 60)).end == day(60)
    for ends in (18, -10):
        for kind in ("kitas", "itk"):
            told = stay(paper(1, kind, -347, ends), unplaced)
            its_stamp = kind == "itk" and issued == -400  # given since that visa
            over = ends < 0 and kind == "itk" and not its_stamp
            assert told.end == (None if over else day(ends))
