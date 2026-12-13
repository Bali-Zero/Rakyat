"""Stay-rule rows match the saved official Imigrasi pages.

The E33 family is capped at ten cumulative years.  E33A/B/C let the applicant
choose five or ten years from Tanda Masuk, while the pages do not state an
extension length. E32D is a one-year repatriation visa with no stated total
cap. D12 and C22 are 180 + 180 days, not 365 days.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


def _repo_root() -> Path:
    p = Path(__file__).resolve()
    while p != p.parent:
        if (p / "apps").is_dir() and (p / "scripts").is_dir():
            return p
        p = p.parent
    raise AssertionError("repo root not found")


ROOT = _repo_root()
ENRICH_PATH = ROOT / "scripts/enrich_visa_oracle_stay_rules.py"
PAGES = ROOT / "research/visa/2026-10-14-e33-documents/text"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ENRICH = _load(ENRICH_PATH, "enrich_visa_oracle_stay_rules_official_pages")

E33_PAGES = {
    "E33": "13e920cb-20261013T231103Z.txt",
    "E33A": "1bedd93f-20261013T231104Z.txt",
    "E33B": "d276549e-20261013T231104Z.txt",
    "E33C": "8712f82e-20261013T231105Z.txt",
    "E33E": "a5785df8-20261013T231105Z.txt",
}
VISA_VALIDITY = "Masa berlaku visa adalah 90 hari sejak diterbitkan"
TEN_YEAR_TOTAL = (
    "Izin Tinggal ini dapat diperpanjang dengan ketentuan keseluruhan Izin Tinggal "
    "di Wilayah Indonesia tidak lebih dari 10 (sepuluh) tahun"
)
E33_INITIAL_STAY = (
    "Anda diberikan izin tinggal pertama dengan masa berlaku paling lama 5 tahun dan dapat "
    "diperpanjang dengan ketentuan keseluruhan Izin Tinggal di Wilayah Indonesia tidak lebih "
    "dari 10 (sepuluh) tahun."
)
E33_TIERED_STAY = "Anda dapat tinggal di Indonesia selama 5 atau 10 tahun, sesuai dengan pilihan Anda."
EXPECTED_TIERED_INITIAL_STAY = "5 or 10 years from Tanda Masuk (date of entry), as chosen at application"


@pytest.mark.parametrize("code", E33_PAGES)
def test_saved_e33_pages_still_state_the_official_stay_sentences(code):
    page = (PAGES / E33_PAGES[code]).read_text(encoding="utf-8")
    assert TEN_YEAR_TOTAL in page
    assert (E33_INITIAL_STAY if code in ("E33", "E33E") else E33_TIERED_STAY) in page


@pytest.mark.parametrize("code", E33_PAGES)
def test_saved_e33_pages_still_state_the_ninety_day_visa_validity(code):
    page = (PAGES / E33_PAGES[code]).read_text(encoding="utf-8")
    assert VISA_VALIDITY in page


@pytest.mark.parametrize("code", E33_PAGES)
def test_e33_rows_have_a_ten_year_total_and_no_zero_extension_length(code):
    rule = ENRICH.RULES[code]
    metadata = ENRICH.build_metadata(
        {"stay_extension_days": 0, "stay_max_total_days": 1825}, rule
    )
    stay_section = ENRICH.build_stay_section(rule)

    assert rule.max_total_days == 3650
    assert metadata["stay_max_total_days"] == 3650
    assert metadata.get("stay_extension_days") != 0
    assert metadata.get("stay_max_total_days") != 1825
    assert "- **Max total stay (cumulative)**: 1825 days (5 years)" not in stay_section
    assert "- **Max total stay (cumulative)**: 3650 days (10 years)" in stay_section


@pytest.mark.parametrize("code", E33_PAGES)
def test_e33_rows_render_the_ninety_day_entry_window_not_a_five_or_ten_year_one(code):
    rule = ENRICH.RULES[code]
    stay_section = ENRICH.build_stay_section(rule)

    assert rule.visa_validity == "90 days from issuance"
    assert "- **Visa validity (entry window)**: 90 days from issuance" in stay_section
    assert "- **Visa validity (entry window)**: 5 or 10 years" not in stay_section


@pytest.mark.parametrize("code", ("E33A", "E33B", "E33C"))
def test_e33_tiered_rows_match_the_five_or_ten_year_choice(code):
    rule = ENRICH.RULES[code]
    stay_section = ENRICH.build_stay_section(rule)

    assert rule.tier_days == [1825, 3650]
    assert rule.initial_stay_text == EXPECTED_TIERED_INITIAL_STAY
    assert f"- **Initial stay**: {EXPECTED_TIERED_INITIAL_STAY}" in stay_section


@pytest.mark.parametrize("code", ("D12", "C22"))
def test_twelve_month_rows_are_exactly_two_180_day_periods(code):
    assert ENRICH.RULES[code].max_total_days == 360


def test_e32d_is_a_one_year_repatriation_stay_without_an_invented_total_cap():
    # Official E32D page, retrieved 2026-12-14:
    # https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E32D
    rule = ENRICH.RULES["E32D"]
    metadata = ENRICH.build_metadata(
        {"stay_extension_days": 0, "stay_max_total_days": 1825}, rule
    )
    stay_section = ENRICH.build_stay_section(rule)

    assert rule.initial_days == 365
    assert rule.extension_days is None
    assert rule.max_total_days is None
    assert rule.visa_validity == "90 days from issuance"
    assert metadata["stay_initial_days"] == 365
    assert metadata.get("stay_extension_days") != 0
    assert metadata.get("stay_max_total_days") is None
    assert "- **Max total stay (cumulative)**:" not in stay_section
    assert "5 or 10 years" not in stay_section
