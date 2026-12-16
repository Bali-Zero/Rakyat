"""be-visa-70: the Match nationality is re-checked after strip/upper.

Field(min_length=2, max_length=3) runs on the raw text. Before the fix, two
spaces became "" (stored, and offered visas) and a ligature or sharp s grew past
VARCHAR(3) on upper-casing ("ﬃﬃ" -> "FFIFFI"), so the INSERT failed into a 500.
Both must now be a 422 from validation; real ISO codes keep working.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from backend.app.routers.visa_check import MatchRequest
from backend.services.visa_check.match_tree import BudgetBand, Purpose


def _match(nationality: str) -> MatchRequest:
    return MatchRequest(
        nationality=nationality,
        purpose=next(iter(Purpose)),
        duration_months=6,
        budget_band=next(iter(BudgetBand)),
    )


@pytest.mark.parametrize("raw", ["  ", "   ", "\t\t", "ﬃﬃ", "ßß", "ﬀ", "1A", "I-T", "ÉS"])
def test_bad_nationality_is_rejected_at_validation(raw: str) -> None:
    with pytest.raises(ValidationError):
        _match(raw)


@pytest.mark.parametrize(
    ("raw", "expected"), [("it", "IT"), (" IT", "IT"), ("idn", "IDN"), ("Au ", "AU")]
)
def test_iso_codes_are_normalised_and_accepted(raw: str, expected: str) -> None:
    assert _match(raw).nationality == expected
