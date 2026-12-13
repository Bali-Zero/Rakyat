"""extract_costs_from_text reads a figure by locale, counts it once, and decides USD by pattern."""

from unittest.mock import AsyncMock

import pytest

from backend.services.pricing.dynamic_pricing_service import (
    IDR_PER_USD_ROUGH,
    DynamicPricingService,
    parse_localized_number,
)

RATE = IDR_PER_USD_ROUGH


@pytest.fixture
def service() -> DynamicPricingService:
    return DynamicPricingService(AsyncMock(), AsyncMock())


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Fee Rp 1,5 juta total", [1_500_000]),
        ("Fee Rp 5.000.000 total", [5_000_000]),
        ("Fee Rp 5.000.000 IDR total", [5_000_000]),
        ("Fee Rp 750 ribu total", [750_000]),
        ("Fee $1,200.50 total", [1200.5 * RATE]),
        ("Fee USD 2,000 total", [2000 * RATE]),
        ("Fee 1,200 dollar total", [1200 * RATE]),
        ("Fee 5.000.000 IDR total", [5_000_000]),
        ("Corp 2023 annual report", []),
        ("Fee Rp 2.500.000,50 total", [2_500_000.5]),
        ("Notary Rp 1.000.000 and licence $100", [1_000_000, 100 * RATE]),
        ("Licence $100 and notary Rp 1.000.000", [100 * RATE, 1_000_000]),
        # The official visa texts glue a dot to the figure.
        ("Masa tinggal 1 tahun: Rp.7.000.000,-", [7_000_000]),
        ("Fee Rp.5.000 total", [5_000]),
        ("Fee Rp. 5.000 total", []),
        # Mixed marks with three digits at the end group thousands (visa D7, PPh brackets).
        ("Biaya visa Rp 1,500.000", [1_500_000]),
        ("Lapisan Rp 250.000,000", [250_000_000]),
        # A plural or suffixed multiplier still multiplies.
        ("Fee Rp 5 jutaan total", [5_000_000]),
        ("Fee Rp 500 ribuan total", [500_000]),
        ("Fee Rp 5 millions total", [5_000_000]),
        ("Fee Rp 2 thousands total", [2_000]),
        # Indonesian enclitics after a multiplier or currency word read as before.
        ("Biaya Rp 500 ribunya", [500_000]),
        ("Biaya Rp 5 jutanya", [5_000_000]),
        ("Biaya 5.000 rupiahnya", [5_000]),
        ("Biaya 100 dollarnya", [100 * RATE]),
        # A currency token never starts after a letter of any script.
        ("caféRp 500", []),
        ("ÄRp 5 and USD 3", [3 * RATE]),
        ("cafe\u0301Rp 500", []),
        ("\u0939\u093f\u0902\u0926\u0940Rp 500", []),
        # A numeral before a token is not a letter: read as before.
        ("\u2461Rp 5", [5]),
        # A mark glued between the currency and the figure reads as before.
        ("Fee USD.1.000 total", [1000 * RATE]),
        ("Fee USD.100 total", [100 * RATE]),
        ("Fee USD,1.000 total", [1000 * RATE]),
        ("Fee US$.1.000 total", [1000 * RATE]),
        ("Fee Rp,5.000 total", [5_000]),
        ("Fee Rp .5.000 total", [5_000]),
        # Adjacent figures are two figures; mixed marks group only on exactly 3 digits.
        ("Fee Rp 5.000$100", [5_000, 100 * RATE]),
        ("Fee $1,200.5000", [1200.5 * RATE]),
    ],
)
def test_figures(service: DynamicPricingService, text: str, expected: list[float]) -> None:
    assert [c.amount for c in service.extract_costs_from_text(text)] == expected


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        ("1,5", 1.5),
        ("1.5", 1.5),
        ("1.500", 1500),
        ("1,500", 1500),
        ("1.234.567", 1_234_567),
        ("1,234,567", 1_234_567),
        ("1.234,56", 1234.56),
        ("1,234.56", 1234.56),
        ("2023", 2023),
        ("10.0000", 10.0),
        ("1,500.000", 1_500_000),
        ("1.234,567", 1_234_567),
    ],
)
def test_parse_localized_number(raw: str, value: float) -> None:
    assert parse_localized_number(raw) == value


def test_an_unreadable_shape_is_refused_and_skipped(service: DynamicPricingService) -> None:
    with pytest.raises(ValueError):
        parse_localized_number("1.234,567.89")
    assert service.extract_costs_from_text("Fee Rp 1.234,567.89 total") == []


def test_a_figure_keeps_its_old_context_window(service: DynamicPricingService) -> None:
    """The match keeps the old span (trailing blanks included), so the +-50 character context
    and the category it gives are the ones the old parser gave."""
    text = "Biaya Rp 5.000.000" + " " * 30 + "x" * 18 + " visa"
    (item,) = service.extract_costs_from_text(text)
    assert item.amount == 5_000_000
    assert item.category == "Visa"
    assert item.description == text
