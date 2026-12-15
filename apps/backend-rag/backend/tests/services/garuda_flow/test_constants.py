"""`earliest_accepted_passport_expiry`: six CALENDAR months, clamped to the month end."""

from __future__ import annotations

from datetime import date

import pytest

from backend.services.garuda_flow.constants import earliest_accepted_passport_expiry


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        (date(2026, 8, 29), date(2027, 2, 28)),
        (date(2026, 8, 30), date(2027, 2, 28)),
        (date(2026, 8, 31), date(2027, 2, 28)),
        (date(2027, 8, 31), date(2028, 2, 29)),  # leap year
        (date(2028, 2, 29), date(2028, 8, 29)),
        (date(2026, 10, 31), date(2027, 4, 30)),
        (date(2026, 7, 15), date(2027, 1, 15)),
        (date(2026, 12, 31), date(2027, 6, 30)),
        (date(9999, 6, 30), date(9999, 12, 30)),
    ],
)
def test_the_same_day_six_months_later_or_the_last_day_of_a_shorter_month(
    entry: date, expected: date
) -> None:
    assert earliest_accepted_passport_expiry(entry) == expected


@pytest.mark.parametrize("entry", [date(9999, 7, 1), date(9999, 12, 31)])
def test_a_sixth_month_past_the_last_year_raises_overflow(entry: date) -> None:
    with pytest.raises(OverflowError):
        earliest_accepted_passport_expiry(entry)
