"""A client who asks by the code of a visa finds its price.

"How much does the E28A cost?" was answered "not in the price list": the list names that service "Investor KITAS 2 Years".
The codes are those of ``visa_types.price_keys``, read on production on 2027-01-01.
"""

import json
import re
from pathlib import Path

import pytest

from backend.services.pricing.pricing_service import _PRICING_FILENAME, PricingService

_DATA = Path(__file__).resolve().parents[3] / "data" / _PRICING_FILENAME
_ROUTES = ("Altus/Onshore", "Offshore", "Extend")
_WORKING = {f"Working KITAS ({route})" for route in _ROUTES}
_INVESTOR = {f"Investor KITAS 2 Years ({route})" for route in _ROUTES}
_SPOUSE = {f"Spouse {stay} ({route})" for stay in ("1 Year", "2 Years") for route in _ROUTES}
_DEPENDENT = {f"Dependent {stay} ({route})" for stay in ("1 Year", "2 Years") for route in _ROUTES}
_CHILDREN = ["E31C", "E31D", "E31E", "E31F", "E31G", "E31H", "E31J"]
_CODES = (
    dict.fromkeys(_WORKING, ["E23"])
    | dict.fromkeys(_INVESTOR, ["E28A"])
    | dict.fromkeys(_SPOUSE, ["E31A", "E31B"])
    | dict.fromkeys(_DEPENDENT, _CHILDREN)
)


@pytest.fixture(scope="module")
def service() -> PricingService:
    return PricingService()


def _found(service: PricingService, question: str) -> set[str]:
    results = service.search_service(question).get("results") or {}
    return set(results.get("kitas_permits", {}))


def test_each_row_has_the_codes_of_its_visas_and_no_other_row_has_one() -> None:
    services = json.loads(_DATA.read_text(encoding="utf-8"))["services"]
    with_a_code = {
        key: row["keywords"]
        for category in services.values()
        for key, row in category.items()
        if any(re.fullmatch(r"[A-F]\d{1,2}[A-Z]?", word) for word in row.get("keywords", ()))
    }
    assert with_a_code == _CODES


@pytest.mark.parametrize("question", ["{}", "{} price", "harga {}", "How much is the {}?"])
@pytest.mark.parametrize(
    ("code", "rows"),
    [("E28A", _INVESTOR), ("E31A", _SPOUSE), ("E31B", _SPOUSE)]
    + [(code, _DEPENDENT) for code in _CHILDREN],
)
def test_the_code_finds_its_rows_and_no_other_permit(
    service: PricingService, question: str, code: str, rows: set[str]
) -> None:
    assert _found(service, question.format(code)) == rows


def test_e23_is_the_working_kitas_and_the_freelance_one(service: PricingService) -> None:
    freelance = {"Freelance E23 (Altus/Onshore)", "Freelance E23 (Offshore)"}
    assert _found(service, "E23 price") == _WORKING | freelance


@pytest.mark.parametrize("code", ["E28", "E28B", "E28C", "E31", "E31K", "E26"])
def test_a_code_without_a_price_finds_none(service: PricingService, code: str) -> None:
    assert "results" not in service.search_service(f"{code} price")


def test_the_list_for_the_assistant_shows_a_code_once(service: PricingService) -> None:
    lines = service.format_for_llm_context("kitas").splitlines()
    assert "- Investor KITAS 2 Years (Offshore) [E28A]: 17.000.000 IDR" in lines
    assert "- Spouse 1 Year (Offshore) [E31A, E31B]: 11.000.000 IDR" in lines
    assert "- E33G Remote Worker (Offshore): 13.000.000 IDR" in lines  # the name holds it
    assert sum("[" in line for line in lines) == len(_CODES)  # "pension" of the E33F is no code
