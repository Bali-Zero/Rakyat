"""The pure part of the clock after delivery (V5): the end of stay, the extension day, when a
practice has a clock and the shape of its answer."""

from datetime import date

import pytest

from backend.services.crm import practice_stay as module

EXTENSION = {"code": "zz_c1_ext", "name": "Zz C1 Extension"}


def row(**over):
    base = {
        "status": "completed",
        "delivered": True,
        "card_stage": "new",
        "vt_code": "C1",
        "stay_days": 60,
        "extendable": True,
        "ext_count": 1,
        "ext_code": EXTENSION["code"],
        "ext_name": EXTENSION["name"],
        "entry_date": date(2026, 12, 12),
        "entry_source": "confirmed",
        "extension": None,
        "extension_practice_id": None,
    }
    return {**base, **over}


@pytest.mark.parametrize(
    ("entry", "days", "end"),
    [
        (date(2026, 12, 12), 60, date(2027, 2, 9)),
        (date(2026, 12, 12), 1, date(2026, 12, 12)),
        (date(2027, 12, 31), 30, date(2028, 1, 29)),
        (date(2028, 2, 1), 30, date(2028, 3, 1)),
        (date(2027, 2, 1), 30, date(2027, 3, 2)),
        (date(2026, 12, 12), 180, date(2027, 6, 9)),
    ],
    ids=["sixty-days", "one-day", "over-the-year", "leap-february", "common-february", "d12"],
)
def test_the_end_of_stay_counts_the_entry_day(entry, days, end):
    assert module.end_of_stay(entry, days) == end


@pytest.mark.parametrize("days", [None, 0, -5])
def test_no_end_of_stay_without_a_positive_number_of_days(days):
    assert module.end_of_stay(date(2026, 12, 12), days) is None


@pytest.mark.parametrize(
    ("end", "first"),
    [
        (date(2027, 2, 9), date(2027, 1, 26)),
        (date(2027, 1, 10), date(2026, 12, 27)),
        (date(2028, 3, 1), date(2028, 2, 16)),
    ],
)
def test_the_extension_may_be_filed_from_fourteen_days_before_the_end(end, first):
    assert module.extension_from(end) == first


@pytest.mark.parametrize(
    "over",
    [
        {"delivered": False},
        {"status": "on_process"},
        {"status": "cancelled"},
        {"status": None},
        {"card_stage": "extension"},
        {"card_stage": "conversion"},
        {"card_stage": None},
    ],
    ids=[
        "no-final-delivery",
        "on-process",
        "cancelled",
        "no-status",
        "extension-card",
        "conversion-card",
        "no-active-card",
    ],
)
def test_no_clock_without_final_delivery_a_completed_status_and_a_new_card(over):
    assert module.shape(row(**over)) is None


def test_a_clock_with_an_entry_day_names_the_end_and_the_extension():
    assert module.shape(row()) == {
        "entry_date": "2026-12-12",
        "entry_source": "confirmed",
        "stay_days": 60,
        "end_of_stay": "2027-02-09",
        "extension": {
            "from": "2027-01-26",
            "service": EXTENSION,
            "answer": None,
            "practice_id": None,
        },
    }


def test_a_clock_without_an_entry_day_has_no_end_and_no_extension_day():
    got = module.shape(row(entry_date=None, entry_source=None))
    assert (got["entry_date"], got["end_of_stay"]) == (None, None)
    assert got["extension"] == {
        "from": None,
        "service": EXTENSION,
        "answer": None,
        "practice_id": None,
    }


def test_the_recorded_answer_and_the_opened_practice_are_read_back():
    got = module.shape(row(extension="opened", extension_practice_id=901))
    assert (got["extension"]["answer"], got["extension"]["practice_id"]) == ("opened", 901)


@pytest.mark.parametrize(
    "over",
    [
        {"extendable": False},
        {"extendable": None},
        {"ext_count": 0},
        {"ext_count": 2},
        {"stay_days": None},
        {"vt_code": None},
    ],
    ids=[
        "not-extendable",
        "extendable-unknown",
        "no-extension-card",
        "two-extension-cards",
        "stay-not-in-days",
        "no-verified-visa",
    ],
)
def test_no_extension_offered_unless_extendable_with_one_card_and_a_stay_in_days(over):
    assert module.shape(row(**over))["extension"] is None


def test_a_stay_without_a_verified_visa_row_has_no_length():
    got = module.shape(row(vt_code=None))
    assert (got["stay_days"], got["end_of_stay"]) == (None, None)
    assert got["entry_date"] == "2026-12-12"
