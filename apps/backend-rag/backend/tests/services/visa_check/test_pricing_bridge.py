"""PricingBridge integration — no hardcoded prices, name-based hints.

Every VisaType must resolve to its exact catalogue row and positive IDR
cost from the real JSON. KNOWN_NONE_VISAS is empty in the 2026 catalogue
(C6 and E30A are priced).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from backend.services.pricing.pricing_service import PricingService
from backend.services.visa_check.catalogue import VISA_META, VisaType
from backend.services.visa_check.pricing_bridge import (
    KNOWN_NONE_VISAS,
    _extract_cost,
    _idr_string_to_int,
    estimate_match_cost,
)


class TestIdrParser:
    def test_parses_plain_integer_with_idr_suffix(self):
        assert _idr_string_to_int("1500 IDR") == 1500

    def test_parses_thousands_dots(self):
        assert _idr_string_to_int("5.800.000 IDR") == 5_800_000

    def test_parses_thousands_commas(self):
        assert _idr_string_to_int("5,800,000 IDR") == 5_800_000
        assert _idr_string_to_int("1,500 IDR") == 1500

    def test_parses_with_spaces(self):
        assert _idr_string_to_int("  10.000.000 IDR  ") == 10_000_000

    def test_rejects_non_idr(self):
        assert _idr_string_to_int("$100") is None

    def test_empty_returns_none(self):
        assert _idr_string_to_int("") is None

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("1,500.00 IDR", 1500),
            ("5.800.000,00 IDR", 5_800_000),
            ("1500.0 IDR", 1500),
            ("Rp.5.800.000 IDR", 5_800_000),
        ],
    )
    def test_a_zero_decimal_part_is_not_read_as_more_digits(self, raw: str, expected: int) -> None:
        assert _idr_string_to_int(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            "1,500.50 IDR",  # was read as 150_050
            "1.500,5 IDR",
            "15.50 IDR",
            "1.500.00 IDR",  # the same sign cannot be both thousands and decimals
            "5.800,000 IDR",  # two signs, neither reading is sure
            "58.00.000 IDR",
            ". IDR",
        ],
    )
    def test_an_amount_that_is_not_a_whole_number_of_rupiah_gives_no_price(self, raw: str) -> None:
        assert _idr_string_to_int(raw) is None


class TestExtractCost:
    def test_int_price_returned_as_is(self):
        assert _extract_cost({"price": 2_300_000}) == 2_300_000

    def test_idr_string_price_parsed(self):
        assert _extract_cost({"price": "2.300.000 IDR"}) == 2_300_000

    def test_float_price_returns_none(self):
        # Floats are not handled: isinstance(raw, int) is False and only str
        # goes through _idr_string_to_int, so a float price is dropped.
        assert _extract_cost({"price": 1500.75}) is None
        assert _extract_cost({"price": 1500.0}) is None

    def test_zero_price_is_falsy_and_falls_through_to_price_idr(self):
        # `item.get("price") or item.get("price_idr")` treats 0 as missing.
        assert _extract_cost({"price": 0}) is None
        assert _extract_cost({"price": 0, "price_idr": "1.000.000 IDR"}) == 1_000_000
        assert _extract_cost({"price_idr": 0}) == 0

    def test_missing_or_unparseable_price_returns_none(self):
        assert _extract_cost({}) is None
        assert _extract_cost({"price": "Contact"}) is None


_EXPECTED_SOURCES: dict[VisaType, str] = {
    VisaType.B1: "B1 Visa on Arrival (VOA)",
    VisaType.C1: "C1 Tourism",
    VisaType.C2: "C2 Business",
    VisaType.C6: "C6 Social Activity",
    VisaType.C7: "C7A,B,C Music/Art",
    VisaType.C7A: "C7A,B,C Music/Art",
    VisaType.C7B: "C7A,B,C Music/Art",
    VisaType.C18: "C18 Work Trial",
    VisaType.C22A: "C22A&B Internship (180 Days)",
    VisaType.D2: "D2 Business (1 Year)",
    VisaType.D12: "D12 Business Investigation (1 Year)",
    VisaType.E23: "Working KITAS (Offshore)",
    VisaType.E23_FREELANCE: "Freelance E23 (Offshore)",
    VisaType.E28A: "Investor KITAS 2 Years (Offshore)",
    VisaType.E30A: "E30A Education Visa (1 Year)",
    VisaType.E31: "Dependent 1 Year (Offshore)",
    VisaType.E33: "E33 Second Home (5 Years)",
    VisaType.E33E: "E33E Second Home Senior (5 Years)",
    VisaType.E33F: "E33F Second Home Senior (1 Year, Offshore)",
    VisaType.E33G: "E33G Remote Worker (Offshore)",
}


class TestEstimateMatchCost:
    def setup_method(self):
        self.pricing = PricingService()

    def test_known_none_set_is_subset_of_visatype(self):
        for vt in KNOWN_NONE_VISAS:
            assert vt in VISA_META

    def test_every_non_known_none_visa_resolves(self):
        assert self.pricing.loaded
        for vt in VisaType:
            if vt in KNOWN_NONE_VISAS:
                continue
            cost, source = estimate_match_cost(visa_type=vt, pricing=self.pricing)
            assert cost is not None, f"{vt.value}: no price found in JSON"
            assert cost > 0, f"{vt.value}: zero cost"
            assert source, f"{vt.value}: source string empty"

    @pytest.mark.parametrize("visa_type", list(VisaType), ids=[vt.value for vt in VisaType])
    def test_visa_resolves_to_exact_catalogue_row(self, visa_type: VisaType):
        assert self.pricing.loaded
        assert set(_EXPECTED_SOURCES) == set(VisaType)
        expected_source = _EXPECTED_SOURCES[visa_type]
        cost, source = estimate_match_cost(visa_type=visa_type, pricing=self.pricing)
        assert source == expected_source
        _category, entry = _catalogue_row(expected_source)
        expected_cost = _catalogue_row_price(entry)
        assert expected_cost > 0
        assert cost == expected_cost

    def test_investor_resolves_to_positive_cost(self):
        assert self.pricing.loaded
        cost, source = estimate_match_cost(visa_type=VisaType.E28A, pricing=self.pricing)
        assert source == "Investor KITAS 2 Years (Offshore)"
        assert cost == _catalogue_price("kitas_permits", "Investor KITAS 2 Years (Offshore)")
        assert cost > 0

    def test_e33g_prefers_offshore(self):
        assert self.pricing.loaded
        cost, source = estimate_match_cost(visa_type=VisaType.E33G, pricing=self.pricing)
        assert source == "E33G Remote Worker (Offshore)"
        assert source.endswith("(Offshore)")
        assert cost == _catalogue_price("kitas_permits", "E33G Remote Worker (Offshore)")

    def test_freelance_e23_separate_from_working_kitas(self):
        assert self.pricing.loaded
        freelance_cost, freelance_source = estimate_match_cost(
            visa_type=VisaType.E23_FREELANCE, pricing=self.pricing
        )
        working_cost, working_source = estimate_match_cost(
            visa_type=VisaType.E23, pricing=self.pricing
        )
        assert freelance_source == "Freelance E23 (Offshore)"
        assert working_source == "Working KITAS (Offshore)"
        assert freelance_cost == _catalogue_price("kitas_permits", "Freelance E23 (Offshore)")
        assert working_cost == _catalogue_price("kitas_permits", "Working KITAS (Offshore)")
        assert freelance_cost != working_cost, (
            "E23_FREELANCE and E23 should resolve to different price entries"
        )


_CATALOGUE = Path(__file__).resolve().parents[3] / "data" / "bali_zero_official_prices_2026.json"


def _catalogue_price(category: str, key: str) -> int:
    raw = json.loads(_CATALOGUE.read_text())["services"][category][key]["price"]
    return int(raw.replace(" IDR", "").replace(".", ""))


def _catalogue_row(key: str) -> tuple[str, dict[str, Any]]:
    services = json.loads(_CATALOGUE.read_text(encoding="utf-8"))["services"]
    matches = [
        (category, entry)
        for category, items in services.items()
        if isinstance(items, dict)
        for row_key, entry in items.items()
        if row_key == key and isinstance(entry, dict)
    ]
    assert len(matches) == 1, f"{key!r}: expected 1 catalogue row, found {len(matches)}"
    return matches[0]


def _catalogue_row_price(entry: dict[str, Any]) -> int:
    raw = entry["price"]
    return int(raw.replace(" IDR", "").replace(".", ""))


class TestQuotesPinnedToTheirOwnCatalogueRow:
    """A visa type with its own catalogue row must be quoted from THAT row.

    D2 used to be hinted at the D12 row first and so was quoted 7.500.000
    instead of its own 6.500.000 (audit 2026-10-12).
    """

    def setup_method(self):
        self.pricing = PricingService()

    def test_d2_is_its_own_row_not_d12(self):
        assert self.pricing.loaded
        cost, source = estimate_match_cost(visa_type=VisaType.D2, pricing=self.pricing)
        assert source == "D2 Business (1 Year)"
        assert cost == _catalogue_price("multiple_entry_visas", "D2 Business (1 Year)")
        assert cost != _catalogue_price(
            "multiple_entry_visas", "D12 Business Investigation (1 Year)"
        )

    def test_c6_and_e30a_are_priced_from_their_rows(self):
        assert self.pricing.loaded
        c6, c6_src = estimate_match_cost(visa_type=VisaType.C6, pricing=self.pricing)
        assert c6_src == "C6 Social Activity"
        assert c6 == _catalogue_price("single_entry_visas", "C6 Social Activity")
        e30a, e30a_src = estimate_match_cost(visa_type=VisaType.E30A, pricing=self.pricing)
        assert e30a_src == "E30A Education Visa (1 Year)"
        assert e30a == _catalogue_price("kitas_permits", "E30A Education Visa (1 Year)")
