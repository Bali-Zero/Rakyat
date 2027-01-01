"""The official list's priced rows reach the AI's price context and the price helpers.

Pins the sections that already worked byte for byte, then checks the sections that were
missing: ``compliance_retainers``, and the caller vocabulary of ``get_pricing``
(``all`` / ``business_setup`` / ``tax_consulting`` / ``legal``).
"""

import hashlib
import json
import re
from pathlib import Path

import pytest

from backend.services.pricing.pricing_service import _PRICING_FILENAME, PricingService

_DATA = Path(__file__).resolve().parents[3] / "data" / _PRICING_FILENAME

# sha256 of format_for_llm_context(key) taken BEFORE the change. "other" was taken again when the two IMTA rows became
# "Process RPTKA Only" (2026-12-16), and again when their two prices were swapped (2026-12-25): only those two lines differ.
# "visa", "kitas" and "other" (the EPO) were taken again for the owner's 2027 price list (2026-12-31): only the changed price lines differ.
_PINNED = {
    "visa": "a18623422bc37e6e2bc7708ef3bc2f5d87613640411209beb6ed21e65165045a",  # pragma: allowlist secret
    "kitas": "256f8b385419848b1873e95d4a5d0883b1f2e27f57dce44066f90c52856d4006",  # pragma: allowlist secret
    "business": "fb631da701dfc5b3ccc61027057ef4eb86fc62956b9ced3d507dddcce4b6cf4e",  # pragma: allowlist secret
    "tax": "69472699ecca4c814bf86330b8edb59e6743e55ffdb8f9ab2532bf015cf7a9d3",  # pragma: allowlist secret
    "other": "2fcaf2d88598e3e0323810f9463e85be3011a994facfe142e2835d2947f1de20",  # pragma: allowlist secret
}


@pytest.fixture(scope="module")
def service() -> PricingService:
    return PricingService()


@pytest.fixture(scope="module")
def official() -> dict:
    with open(_DATA, encoding="utf-8") as f:
        return json.load(f)["services"]


def _headings(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("## ")]


def _section(text: str, heading: str) -> list[str]:
    lines = text.splitlines()
    start = lines.index(heading) + 1
    end = start
    while end < len(lines) and lines[end] != "":
        end += 1
    return lines[start:end]


@pytest.mark.parametrize("key", sorted(_PINNED))
def test_existing_section_keys_print_byte_identical(service: PricingService, key: str) -> None:
    # The codes in brackets came on 2027-01-01 (test_visa_codes_in_the_list.py); all the rest is as it was.
    text = re.sub(r" \[[A-J0-9, ]+\](?=: )", "", service.format_for_llm_context(key))
    assert hashlib.sha256(text.encode()).hexdigest() == _PINNED[key]


@pytest.mark.parametrize("key", sorted(_PINNED))
def test_everything_view_still_carries_each_pinned_section(
    service: PricingService, key: str
) -> None:
    keyed = service.format_for_llm_context(key)
    heading = _headings(keyed)[0]
    block = "\n".join([heading, *_section(keyed, heading), ""])
    assert block in service.format_for_llm_context(None)


@pytest.mark.parametrize(
    ("key", "headings"),
    [
        ("all", None),
        ("business_setup", ["## COMPANY & CONSULTANT SERVICES", "## OTHER SERVICES"]),
        ("tax_consulting", ["## TAX & ACCOUNTING", "## COMPLIANCE RETAINERS"]),
        ("legal", ["## COMPANY & CONSULTANT SERVICES", "## OTHER SERVICES"]),
    ],
)
def test_caller_keys_print_priced_sections(
    service: PricingService, key: str, headings: list[str] | None
) -> None:
    text = service.format_for_llm_context(key)
    if headings is None:
        assert _headings(text) == _headings(service.format_for_llm_context(None))
        assert text == service.format_for_llm_context(None)
        headings = _headings(text)
    else:
        assert _headings(text) == headings
    for heading in headings:
        rows = [row for row in _section(text, heading) if row.startswith("- ")]
        assert rows, heading
        assert any("IDR" in row for row in rows), heading


def test_caller_keys_reuse_the_section_key_output(service: PricingService) -> None:
    # business_setup and legal both serve get_business_prices(): company, consultant, other.
    for key in ("business_setup", "legal"):
        text = service.format_for_llm_context(key)
        assert _section(text, "## COMPANY & CONSULTANT SERVICES") == _section(
            service.format_for_llm_context("business"), "## COMPANY & CONSULTANT SERVICES"
        )
        assert _section(text, "## OTHER SERVICES") == _section(
            service.format_for_llm_context("other"), "## OTHER SERVICES"
        )


def test_compliance_retainers_reach_the_context(service: PricingService, official: dict) -> None:
    rows = official["compliance_retainers"]
    assert len(rows) == 5
    for key in ("compliance", None, "all", "tax_consulting"):
        text = service.format_for_llm_context(key)
        section = _section(text, "## COMPLIANCE RETAINERS")
        for entry in rows.values():
            assert f"- {entry['name']}: {entry['price']}" in section, (key, entry["name"])
    for key in ("visa", "kitas", "business", "tax", "other", "business_setup", "legal"):
        assert "COMPLIANCE RETAINERS" not in service.format_for_llm_context(key)


def test_compliance_retainers_reach_the_tax_helper(service: PricingService, official: dict) -> None:
    for payload in (service.get_tax_prices(), service.get_pricing("tax_consulting")):
        assert payload["compliance_retainers"] == official["compliance_retainers"]
    assert service.get_pricing("all")["services"]["compliance_retainers"]


def test_urgent_processing_has_no_rows_so_no_empty_section(
    service: PricingService, official: dict
) -> None:
    assert "urgent_processing" not in official
    for key in (None, "all", "urgent"):
        text = service.format_for_llm_context(key)
        assert "## URGENT PROCESSING" not in text
        assert "## URGENT PROCESSING" not in "".join(
            line for line in _headings(text) if not _section(text, line)
        )


def test_no_section_is_printed_empty(service: PricingService) -> None:
    for key in (None, "all", "tax_consulting", "legal", "business_setup", "compliance"):
        text = service.format_for_llm_context(key)
        for heading in _headings(text):
            if heading == "## IMPORTANT WARNINGS":
                continue
            assert _section(text, heading), (key, heading)


def test_official_list_is_untouched_by_loading(service: PricingService, official: dict) -> None:
    assert service.prices["services"] == official
