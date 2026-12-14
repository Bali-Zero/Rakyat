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
E33G_PAGE = "36b1e6a4-20261013T231107Z.txt"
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
E33_GUARANTEE_WINDOW = (
    "Memenuhi Bukti Jaminan Keimigrasian dalam jangka waktu paling lama 90 hari terhitung "
    "sejak tanggal diberikannya Izin Tinggal Terbatas, berupa:"
)
E33_OWN_ACCOUNT_GUARANTEE = (
    "Jaminan Keimigrasian dengan melampirkan Surat Pernyataan Komitmen akan menanamkan "
    "investasi di Indonesia sebagai berikut: pernyataan komitmen akan menyimpan dana pada "
    "rekening atas nama sendiri pada bank milik negara senilai paling sedikit US$130.000 "
    "(seratus tiga puluh ribu dolar Amerika) atau setara; atau"
)
E33_APARTMENT_GUARANTEE = (
    "Pernyataan komitmen akan membeli properti berupa rumah susun atau apartemen di Indonesia "
    "senilai paling sedikit US$1.000.000 (satu juta dolar Amerika) atau setara,"
)
E33E_AGE_AND_NO_SPONSOR = (
    "Visa Indeks E33E diperuntukkan bagi orang asing berusia 55 tahun atau lebih yang ingin "
    "tinggal dan menetap di Indonesia tanpa memerlukan penjamin, baik perorangan maupun "
    "perusahaan, dengan ketentuan memenuhi Jaminan Keimigrasian."
)
E33E_DUAL_ACTIVITY = (
    "Selain itu, anda juga dapat melakukan kegiatan bekerja, menempuh pendidikan atau kegiatan "
    "lainnya dengan melakukan pelaporan rangkap kegiatan ke kantor imigrasi yang menerbitkan "
    "izin tinggal."
)
E33E_BANK_GUARANTEE = (
    "Jaminan Keimigrasian dengan melampirkan surat pernyataan komitmen menyimpan dana pada "
    "rekening sendiri di bank milik negara senilai paling sedikit US$50.000 atau setara;"
)
E33E_MONTHLY_INCOME = (
    "Dokumen lain berupa Bukti penghasilan atau tunjangan dengan nilai sekurang-kurangnya "
    "US$3.000 (tiga ribu dolar Amerika Serikat) per bulan."
)


@pytest.mark.parametrize("code", E33_PAGES)
def test_saved_e33_pages_still_state_the_official_stay_sentences(code):
    page = (PAGES / E33_PAGES[code]).read_text(encoding="utf-8")
    assert TEN_YEAR_TOTAL in page
    assert (E33_INITIAL_STAY if code in ("E33", "E33E") else E33_TIERED_STAY) in page


@pytest.mark.parametrize("code", E33_PAGES)
def test_saved_e33_pages_still_state_the_ninety_day_visa_validity(code):
    page = (PAGES / E33_PAGES[code]).read_text(encoding="utf-8")
    assert VISA_VALIDITY in page


def test_saved_e33_and_e33e_pages_pin_the_second_home_guarantee_terms():
    e33_page = (PAGES / E33_PAGES["E33"]).read_text(encoding="utf-8")
    e33e_page = (PAGES / E33_PAGES["E33E"]).read_text(encoding="utf-8")

    assert E33_GUARANTEE_WINDOW in e33_page
    assert E33_OWN_ACCOUNT_GUARANTEE in e33_page
    assert E33_APARTMENT_GUARANTEE in e33_page
    assert E33E_AGE_AND_NO_SPONSOR in e33e_page
    assert E33E_DUAL_ACTIVITY in e33e_page
    assert E33E_BANK_GUARANTEE in e33e_page
    assert E33E_MONTHLY_INCOME in e33e_page


@pytest.mark.parametrize(
    ("code", "expected_terms", "obsolete_terms"),
    (
        ("E33", ("USD 130,000", "USD 1,000,000"), ("Rp 2 billion", "Perda Bali")),
        ("E33E", ("55+", "USD 3,000"), ("60+", "NO work")),
    ),
)
def test_e33_and_e33e_operational_notes_follow_the_official_pages(
    code, expected_terms, obsolete_terms
):
    rule = ENRICH.RULES[code]
    stay_section = ENRICH.build_stay_section(rule)

    for term in expected_terms:
        assert term in rule.notes
    for term in obsolete_terms:
        assert term not in rule.notes
    assert f"**Operational notes**: {rule.notes}" in stay_section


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


def test_e33g_saved_page_and_row_state_the_one_year_stay_and_six_year_total():
    page = (PAGES / E33G_PAGE).read_text(encoding="utf-8")
    rule = ENRICH.RULES["E33G"]

    assert "Anda dapat tinggal di Indonesia selama 1 tahun" in page
    assert rule.initial_days == 365
    assert rule.max_total_days == 2190


def test_e33g_stay_section_describes_the_total_cap_without_an_extension_count():
    stay_section = ENRICH.build_stay_section(ENRICH.RULES["E33G"])

    assert "2190 days (6 years)" in stay_section
    assert "up to 1 year" in stay_section
    assert "730" not in stay_section
    assert "Max extensions" not in stay_section
    assert "renewable once" not in stay_section


def test_e33g_notes_and_legal_basis_state_the_article_based_kitap_limit():
    rule = ENRICH.RULES["E33G"]

    assert "Pasal 113(1)" in rule.notes
    assert "Pasal 173" in rule.notes
    assert "Pasal 113(1)" in rule.legal_basis
    assert "Pasal 173" in rule.legal_basis
    for obsolete in ("Max 2 years", "After 2 years", "E28A"):
        assert obsolete not in rule.notes
        assert obsolete not in rule.legal_basis


def test_e33g_metadata_omits_an_invented_zero_extension_count():
    metadata = ENRICH.build_metadata({}, ENRICH.RULES["E33G"])

    assert metadata["stay_max_total_days"] == 2190
    assert "stay_max_extensions" not in metadata
