"""Stay-rule rows match the saved official Imigrasi pages.

The E33 family is capped at ten cumulative years.  E33A/B/C let the applicant
choose five or ten years from Tanda Masuk, while the pages do not state an
extension length. E32D is a one-year repatriation visa with no stated total
cap. D12 and C22 are 180 + 180 days, not 365 days.
"""

from __future__ import annotations

import importlib.util
import json
import re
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
LAW = ROOT / "apps/backend-rag/backend/services/visa_engine/families/law"
E29_E35_PAGES = ROOT / "research/visa/2026-12-15-e29-e35-pages/text"
E33F_PAGE = "429f10c0-20261013T231106Z.txt"
E29_PAGE = "feeead94-20261215T111936Z.txt"
E35_PAGE = "4558c74f-20261215T111936Z.txt"
CHANGE_SENTENCE = "dapat dialihkan menjadi izin tinggal lainnya"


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


def test_e32d_is_a_one_year_repatriation_stay_with_the_total_of_pasal_113():
    # Official E32D page, retrieved 2026-12-14:
    # https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E32D
    rule = ENRICH.RULES["E32D"]
    metadata = ENRICH.build_metadata(
        {"stay_extension_days": 0, "stay_max_total_days": 1825}, rule
    )
    stay_section = ENRICH.build_stay_section(rule)

    assert rule.initial_days == 365
    assert rule.extension_days is None
    # Permenkumham 22/2023 Pasal 113(1): a first stay under 5 years, 6 years of KITAS in all.
    assert rule.max_total_days == 2190
    assert rule.visa_validity == "90 days from issuance"
    assert metadata["stay_initial_days"] == 365
    assert metadata.get("stay_extension_days") != 0
    assert metadata.get("stay_max_total_days") == 2190
    assert "- **Max total stay (cumulative)**: 2190 days (6 years)" in stay_section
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


# ---- E33F, KITAP line (x-e33f-stale-texts, x-kitap-line) -------------------------------------


def _sheet(relative: str) -> dict:
    return json.loads((LAW / relative).read_text(encoding="utf-8"))


def _kitas_blocks() -> dict[str, str]:
    return {
        c: ENRICH.build_stay_section(r) for c, r in ENRICH.RULES.items() if r.visa_family == "kitas"
    }


def test_e33f_saved_page_and_sheet_state_one_year_six_year_total_and_ninety_days():
    # Saved page 2026-10-14-e33-documents/text/429f10c0...txt: "selama 1 tahun" (line 73).
    page = (PAGES / E33F_PAGE).read_text(encoding="utf-8")
    sheet = _sheet("E33/E33F.json")

    assert "Anda dapat tinggal di Indonesia selama 1 tahun" in page
    assert sheet["stay_days"] == ["Anda dapat tinggal di Indonesia selama 1 tahun."]
    # E33F.json supplementary_stay_evidence.extension_verbatim (the official extension table).
    assert "tidak lebih dari 6 tahun" in sheet["supplementary_stay_evidence"]["extension_verbatim"]
    # E33F.json ketentuan_lain_verbatim[0] and requirements_verbatim[6].
    assert sheet["ketentuan_lain_verbatim"][0].startswith(
        "Masa berlaku visa adalah 90 hari sejak diterbitkan"
    )
    assert "US$3.000" in sheet["requirements_verbatim"][6]["text"]
    # E33F.json sponsor_required.
    assert sheet["sponsor_required"]["as_stated_boolean"] is True


def test_e33f_row_renders_what_the_sheet_says_and_none_of_the_old_claims():
    rule = ENRICH.RULES["E33F"]
    block = ENRICH.build_stay_section(rule)
    metadata = ENRICH.build_metadata(
        {"stay_extension_days": 365, "stay_max_total_days": 1825}, rule
    )

    assert rule.initial_days == 365 and rule.max_total_days == 2190
    assert "2190 days (6 years)" in block
    assert "- **Visa validity (entry window)**: 90 days from issuance" in block
    assert "USD 3,000" in block and "Pasal 113(1)" in block
    assert "Sponsor (penjamin) required" in block
    assert "the regulation sets no number of extensions" in block
    for old in ("1825", "5 years", "1,500", "Pasal 33", "agency REQUIRED", "NO work allowed"):
        assert old not in block
    assert metadata["stay_max_total_days"] == 2190
    assert "stay_extension_days" not in metadata and "stay_max_extensions" not in metadata


def test_e33f_still_says_kitap_after_three_consecutive_years():
    # E33F.json itap_verbatim / dasar_hukum: Pasal 179(1), 3 consecutive years.
    assert _sheet("E33/E33F.json")["itap_eligibility_as_stated_boolean"] is True
    block = ENRICH.build_stay_section(ENRICH.RULES["E33F"])
    assert "eligible after 3 consecutive years" in block


def test_no_kitas_row_says_a_category_cannot_lead_to_permanent_residence():
    for code, block in _kitas_blocks().items():
        assert "cannot lead to permanent residence" not in block, code
        assert "NOT eligible for KITAP" not in block and "NOT ELIGIBLE" not in block, code


def test_a_kitas_row_is_false_only_if_its_sheet_says_false_and_the_change_sentence():
    false_rows = [
        c for c, r in ENRICH.RULES.items() if r.visa_family == "kitas" and r.kitap_eligible is False
    ]
    assert false_rows == ["E33G"]
    for code in false_rows:
        sheet = _sheet(f"E33/{code}.json")
        # E33G.json itap_eligibility_as_stated_boolean (false) and jenis_visa_verbatim.
        assert sheet["itap_eligibility_as_stated_boolean"] is False
        assert CHANGE_SENTENCE in sheet["jenis_visa_verbatim"]
        assert "(no remote worker)" in json.dumps(sheet["itap_verbatim"])


def test_e33g_says_remote_worker_cannot_convert_and_defers_to_the_office():
    block = ENRICH.build_stay_section(ENRICH.RULES["E33G"])

    assert (
        "remote worker is not in the list of activities that can convert to KITAP "
        "(Permenkumham 22/2023 Pasal 173, as amended by 11/2024)" in block
    )
    assert "confirm with the immigration office" in block
    # the list is a fact, the denial was our inference: no field of the card may repeat it.
    rule = ENRICH.RULES["E33G"]
    for text in (block, rule.notes, rule.legal_basis, json.dumps(ENRICH.build_metadata({}, rule))):
        assert "no direct" not in text.lower()


@pytest.mark.parametrize("code", ("E30A", "E30B"))
def test_e30_rows_are_not_false_and_carry_the_change_sentence_of_their_sheet(code):
    # E30A.json / E30B.json jenis_visa_verbatim; E30/ITAP.json: null + TO_VERIFY, "not an express per-code prohibition".
    sheet = _sheet(f"E30/{code}.json")
    itap = _sheet("E30/ITAP.json")
    rule = ENRICH.RULES[code]
    block = ENRICH.build_stay_section(rule)

    assert CHANGE_SENTENCE in sheet["jenis_visa_verbatim"]
    assert {m["code"]: m["itas_to_itap_eligible_as_stated"] for m in itap["code_mapping"]}[
        code
    ] is None
    assert any("not an express per-code prohibition" in n for n in itap["notes"])
    assert rule.kitap_eligible is None
    assert (
        "The official page says this stay permit can be changed to another stay permit."
        in rule.notes
    )
    assert "not stated on the official Imigrasi page (confirm before advising)" in block


def _page(name: str) -> str:
    return (E29_E35_PAGES / name).read_text(encoding="utf-8")


@pytest.mark.parametrize(("code", "name"), (("E29", E29_PAGE), ("E35", E35_PAGE)))
def test_the_saved_e29_and_e35_pages_hold_the_change_sentence_and_name_no_kitap(code, name):
    # The saved text is made from the script-borne content of the raw HTML (receipt text_method), so it
    # holds the visa body; it must say the permit can be changed and must not name KITAP or the ITAP.
    page = _page(name)
    assert f"Dengan visa {code}, Anda dapat" in page
    lead = "Izin Tinggal ini" if code == "E29" else "Izin Tinggal dari jenis visa ini"
    assert f"{lead} dapat diperpanjang dan dapat dialihkan menjadi izin tinggal lainnya." in page
    assert "Masa berlaku visa adalah 90 hari sejak diterbitkan." in page
    for word in ("kitap", "izin tinggal tetap", "itap", "alih status"):
        assert word not in page.lower()


def test_the_e29_card_follows_its_saved_page_line_by_line():
    page = _page(E29_PAGE)
    rule = ENRICH.RULES["E29"]
    block = ENRICH.build_stay_section(rule)
    # page: "Anda dapat tinggal selama 1 (satu) tahun dihitung sejak tanggal kedatangan."
    assert "Anda dapat tinggal selama 1 (satu) tahun dihitung sejak tanggal kedatangan." in page
    assert rule.initial_days == 365 and rule.extension_days is None and rule.max_total_days is None
    # page: "Masa berlaku visa adalah 90 hari sejak diterbitkan."
    assert "Masa berlaku visa adalah 90 hari sejak diterbitkan." in page
    assert rule.visa_validity == "90 days from issuance"
    # page: "Izin Tinggal ini dapat diperpanjang ..." and "Perpanjangan izin tinggal dapat dilakukan secara online"
    assert "Perpanjangan izin tinggal dapat dilakukan secara online" in page
    assert rule.max_extensions == "can be extended; the official page gives no number of extensions"
    # page: Penjamin (Sponsor) + Persyaratan khusus (research institution, BRIN permit)
    assert "Anda membutuhkan penjamin/sponsor untuk mengajukan visa ini." in page
    assert "lembaga yang memiliki keterkaitan dalam penelitian ilmiah" in page
    assert "Izin dari Badan Riset dan Inovasi Nasional" in page
    assert rule.notes == (
        "Research visa (official page E29). Sponsor (penjamin) required: an institution linked to scientific "
        "research; permit of the Badan Riset dan Inovasi Nasional. "
        "The official page says this stay permit can be changed to another stay permit."
    )
    assert rule.kitap_eligible is None
    for old in ("renewable annually", "project duration", "max 1 year", "NOT eligible"):
        assert old not in block + rule.notes
    assert "not stated on the official Imigrasi page (confirm before advising)" in block


def test_the_e35_card_follows_its_saved_page_line_by_line():
    page = _page(E35_PAGE)
    rule = ENRICH.RULES["E35"]
    block = ENRICH.build_stay_section(rule)
    # page: "Anda dapat tinggal di Indonesia selama 1 tahun. Perpanjangan izin tinggal dapat dilakukan secara online"
    assert (
        "Anda dapat tinggal di Indonesia selama 1 tahun. Perpanjangan izin tinggal dapat dilakukan secara online"
        in page
    )
    assert rule.initial_days == 365 and rule.extension_days is None and rule.max_total_days is None
    assert rule.max_extensions == "can be extended; the official page gives no number of extensions"
    # page: work "paling lama 6 (enam) bulan sesuai dengan perjanjian antara Indonesia dengan Australia"
    assert (
        "paling lama 6 (enam) bulan sesuai dengan perjanjian antara Indonesia dengan Australia"
        in page
    )
    assert "at most 6 months, under the agreement between Indonesia and Australia" in rule.notes
    # page: 90 days, sponsor
    assert "Masa berlaku visa adalah 90 hari sejak diterbitkan." in page
    assert rule.visa_validity == "90 days from issuance"
    assert "Anda membutuhkan penjamin/sponsor untuk mengajukan visa ini." in page
    assert "Sponsor (penjamin) required." in rule.notes
    # the page states no age and no list of countries: the card must not either
    assert "usia" not in page.lower() and "umur" not in page.lower()
    assert "Age and other countries: confirm before advising." in rule.notes
    for old in ("18-30", "NOT renewable", "not renewable", "bilateral", "E35A"):
        assert old not in block + rule.notes
    assert (
        "The official page says this stay permit can be changed to another stay permit."
        in rule.notes
    )
    assert rule.kitap_eligible is None
    assert "not stated on the official Imigrasi page (confirm before advising)" in block


@pytest.mark.parametrize(
    ("code", "tiers", "text"),
    (("E30A", [365, 730], "1 or 2 years"), ("E30B", [365, 730, 1460], "1, 2 or 4 years")),
)
def test_e30_cards_put_the_stay_length_in_the_stay_and_the_ninety_days_in_the_entry_window(
    code, tiers, text
):
    # E30A.json stay_days[0] "selama 1 atau 2 tahun"; E30B.json stay_days[0] "selama 1 tahun 2 tahun, atau 4 tahun";
    # both sheets ketentuan_lain_verbatim[0]: "Masa berlaku visa adalah 90 hari sejak diterbitkan."
    sheet = _sheet(f"E30/{code}.json")
    assert sheet["ketentuan_lain_verbatim"][0].startswith(
        "Masa berlaku visa adalah 90 hari sejak diterbitkan"
    )
    assert ("1 atau 2 tahun" if code == "E30A" else "1 tahun 2 tahun, atau 4 tahun") in sheet[
        "stay_days"
    ][0]
    rule = ENRICH.RULES[code]
    block = ENRICH.build_stay_section(rule)
    assert rule.visa_validity == "90 days from issuance" and rule.tier_days == tiers
    assert f"- **Initial stay**: {text} from arrival" in block
    assert (
        rule.initial_stay_text
        == f"{text} from arrival (official page {code})"
    )
    # sheet extendable[0]/[1]: "dapat diperpanjang", online extension; no number of extensions on the sheet
    assert "dapat diperpanjang" in sheet["extendable"][0]
    assert rule.max_extensions == "can be extended; the official page gives no number of extensions"
    assert (
        "- **Extensions**: can be extended; the official page gives no number of extensions"
        in block
    )
    assert "- **Visa validity (entry window)**: 90 days from issuance" in block
    assert "until graduation" not in block and "based on program" not in block
    assert ENRICH.build_metadata({}, rule)["stay_tier_days"] == tiers


def _concept() -> str:
    return next(d["text"] for d in ENRICH.CONCEPT_DOCS if d["concept_id"] == "nb2-kitap-conversion")


def test_the_kitap_concept_note_no_longer_states_what_no_source_states():
    text = _concept()

    for old in (
        "2-year cumulative cap",
        "Retirees age 60+",
        "Who is NOT eligible",
        "does not qualify",
        "not a permanent residence category",
        "3 consecutive years on the same KITAS",
        "3 years KITAS PLUS",
        "B1 level",
        "14 working days",
        "NOT eligible for KITAP",
    ):
        assert old not in text


def test_the_concept_note_needs_no_three_years_of_kitas_from_a_spouse_or_a_family_member():
    # official ITAP page (imigrasi.go.id "Saat Berada di Indonesia"): penyatuan keluarga and
    # repatriasi "tanpa syarat ITAS 3 tahun"; the 2-year condition is on the marriage (Pasal 179(2) to (4)).
    text = _concept()
    assert "Family reunification and repatriation do not need the 3 years" in text
    assert "Spouse of a WNI: legal marriage of at least 2 years, shown by marriage documents" in text
    for line in text.splitlines():
        if "3 years" in line and "not need" not in line:  # the two exemption lines say "not need"
            low = line.lower()
            assert "spouse" not in low and "family" not in low and "marri" not in low, line


def test_the_concept_note_bars_only_the_relatives_of_pasal_120_6():
    # Permenkumham 11/2024 Pasal 120(6) names only numbers 2, 5, 8 and 9 of (1)(d): who joins a KITAS or
    # KITAP holder. Number 4, the child of a foreigner married to a WNI, stays eligible (page, line 169).
    line = next(x for x in _concept().splitlines() if "Pasal 120(6)" in x)
    assert line.startswith("A foreigner who joins a KITAS or KITAP holder")
    assert "if that holder's own permit is a family reunification one" in line
    assert "the child of a foreigner married to an Indonesian are not barred" in line


def test_the_concept_note_counts_the_three_special_cases_as_second_home():
    # official ITAP page: "rumah kedua (rumah kedua, keahlian khusus, tokoh dunia, dan lanjut usia 55 tahun ke
    # atas)": the 3 years apply to them too.
    line = next(x for x in _concept().splitlines() if x.startswith("A KITAS converts to a KITAP only"))
    assert "second home (also special skills, world figure, age 55 or older)" in line


def test_the_concept_note_fits_the_whatsapp_packet():
    assert len(_concept()) < 3960  # a longer text is cut, and the cut part is never read


def test_the_concept_note_gives_both_filing_rules_the_page_and_the_law():
    line = next(x for x in _concept().splitlines() if "Pasal 174(2)" in x)
    assert "until the KITAS ends" in line and "at most 30 days before it ends" in line
    assert "Confirm the date with the office." in line


def test_the_concept_note_ties_the_three_years_to_work_religion_investment_and_second_home():
    # official ITAP page: "Pekerja, Rohaniwan, Penanaman Modal Asing (PMA), dan rumah kedua: ...
    # 3 (tiga) tahun berturut-turut sejak ITAS pertama"; Permenkumham 22/2023 Pasal 179(1).
    assert (
        "Worker, religious figure, investor and second home need 3 years in a row in Indonesia "
        "since the first KITAS" in _concept()
    )


def test_the_concept_note_keeps_the_direct_kitap_of_the_law():
    # Permenkumham 11/2024 Pasal 120(2) and (4): these three get a KITAP without alih status.
    line = next(x for x in _concept().splitlines() if x.startswith("A KITAP can be given directly"))
    for who in ("former dual-citizenship child", "born in Indonesia", "lost citizenship"):
        assert who in line
    assert "The filing deadlines are short: see the page." in line  # 14 working days, 14 days, 90 days


def test_the_concept_note_names_no_language_test_and_no_fourteen_working_days():
    # the official page requires the signed Pernyataan Integrasi and names no language test;
    # it gives no processing time (Permenkumham 22/2023 Pasal 182 gives 3 + 5 working days).
    text = _concept()
    assert "No language test is named." in text
    assert "B1" not in text and "Pancasila" not in text
    assert "14 working days" not in text and "~14" not in text
    assert "The page gives no processing time." in text


def test_the_concept_note_states_the_senior_income_the_investment_floor_and_the_three_fees():
    # official ITAP page: lanjut usia 55+ "US$3.000 per bulan", PMA "Rp15.000.000.000"; PP 45/2024.
    # Permenkumham 22/2023 Pasal 176(2)(c) as amended by 11/2024 scopes the Rp 15 billion to
    # investors with a stay of up to 2 years (Pasal 120(1)(c) angka 1).
    text = _concept()
    assert "Age 55 or older: income or allowance of at least US$3,000 a month." in text
    assert "the page asks every investor shares of at least Rp 15 billion" in text
    assert "Pasal 176(2)(c) as amended asks them of investors with a stay of up to 2 years" in text
    for fee in (
        "KITAP 5 years: Rp 7,000,000.",
        "KITAP 10 years: Rp 12,000,000.",
        "KITAP unlimited: Rp 15,000,000.",
    ):
        assert fee in text


def _e33f_sheet_text() -> str:
    return json.dumps(_sheet("E33/E33F.json"), ensure_ascii=False)


def test_e33f_legal_basis_cites_the_articles_the_sheet_quotes():
    # E33F.json itap_verbatim[1]: "Pasal 173 huruf f angka 4 (Pasal 173 as amended by Permenkumham 11/2024 ...)";
    # itap_verbatim[2]: "Pasal 178 ... Pasal 179 (1) ... paling singkat 3 (tiga) tahun berturut-turut";
    # supplementary_stay_evidence.extension_verbatim: the ITAS extension table (Pasal 113(1) per catalogue).
    sheet = _e33f_sheet_text()
    assert "Pasal 173 huruf f angka 4" in sheet and "as amended by Permenkumham 11/2024" in sheet
    assert "Pasal 178:" in sheet and "Pasal 179 (1)" in sheet
    basis = ENRICH.RULES["E33F"].legal_basis
    assert "Permenkumham 22/2023 Pasal 113(1)" in basis
    assert "Pasal 173 letter f item 4 (as amended by Permenkumham 11/2024)" in basis
    assert "Pasal 178" in basis and "Pasal 179(1)" in basis
    assert basis.endswith(
        "for the ITAP"
    )  # Pasal 178/179 govern alih status to the ITAP (itap_verbatim[2])
    metadata = ENRICH.build_metadata({}, ENRICH.RULES["E33F"])
    assert metadata["stay_legal_basis"] == basis
    assert f"**Legal basis**: {basis}" in ENRICH.build_stay_section(ENRICH.RULES["E33F"])


def test_e33f_validation_stamp_names_the_page_and_the_extension_table_it_read():
    # E33F.json supplementary_stay_evidence.scope: "ITAS duration/extension table"; the saved page is E33F_PAGE.
    evidence = _sheet("E33/E33F.json")["supplementary_stay_evidence"]
    assert "extension table" in evidence["scope"]
    stamp = ENRICH.RULES["E33F"].validated_by
    assert stamp == "official E33F page and ITAS extension table + Permenkumham 22/2023, 2026-12-15"
    assert ENRICH.build_metadata({}, ENRICH.RULES["E33F"])["stay_rules_validated"] == stamp


def test_e33f_notes_say_age_income_or_allowance_and_the_two_prohibitions_of_the_sheet():
    sheet = _sheet("E33/E33F.json")
    notes = ENRICH.RULES["E33F"].notes
    # age: E33F.json owner_rulings[0].ruling "55 per owner ruling + Pasal 173 f angka 4".
    assert sheet["owner_rulings"][0]["ruling"].startswith("55 per owner ruling")
    assert "Age 55+." in notes and "Age 54" not in notes and "60+" not in notes
    # income: requirements_verbatim[6] "Bukti penghasilan atau tunjangan ... US$3.000 ... per bulan".
    assert "Bukti penghasilan atau tunjangan" in sheet["requirements_verbatim"][6]["text"]
    assert (
        "Proof of income or allowance of at least USD 3,000 a month (official page E33F)." in notes
    )
    # prohibitions: prohibited_or_conditions_verbatim[0].
    prohibited = sheet["prohibited_or_conditions_verbatim"][0]
    assert "pekerjaan yang tidak sesuai dengan izin tinggal" in prohibited
    assert "penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya" in prohibited
    assert "Not allowed: work that does not match the stay permit;" in notes
    assert "selling goods or services unless the work requires it." in notes
    assert "Second Home for seniors (Lansia), 1 year." in notes  # stay_days[0]: "selama 1 tahun"


def test_the_generic_kitap_line_cites_the_amendment_and_does_not_promise_a_kitap():
    # E33G.json itap_verbatim[3]: "Permenkumham 11/2024 angka 36, Pasal 173 huruf f (no remote worker)";
    # itap_verbatim[0]: "dapat dialihkan menjadi izin tinggal lainnya";
    # E30/ITAP.json notes[0]: no per-code conversion eligibility is inferred from a family/category label.
    sheet = _sheet("E33/E33G.json")
    assert "Permenkumham 11/2024 angka 36" in json.dumps(sheet["itap_verbatim"])
    assert CHANGE_SENTENCE in sheet["itap_verbatim"][0]["text"]
    assert "No per-code conversion eligibility is inferred" in _sheet("E30/ITAP.json")["notes"][0]
    line = (
        "- **KITAP conversion**: remote worker is not in the list of activities that can convert "
        "to KITAP (Permenkumham 22/2023 Pasal 173, as amended by 11/2024); confirm with the "
        "immigration office"
    )
    block = ENRICH.build_stay_section(ENRICH.RULES["E33G"])
    assert line in block
    assert "automatic" not in block and "KITAP is" not in block


def test_the_concept_note_names_no_per_code_denial_and_defers_every_other_activity_to_the_office():
    # Same sources as the generic line above (E33G.json itap_verbatim, E30/ITAP.json notes[0]): no
    # per-code conversion eligibility is inferred; the note lists the Pasal 173 activities and sends
    # every other activity to the immigration office instead of naming codes.
    text = _concept()
    for code in ("E23", "E28", "E29", "E30", "E31", "E32", "E33", "E35"):
        assert code not in text
    assert (
        "Any other KITAS activity is not in this list; confirm with the office." in text
    )


def test_e33f_extension_text_is_the_sheets_extension_rule_without_an_invented_count():
    # E33F.json supplementary_stay_evidence.extension_verbatim: "Dapat diberikan perpanjangan ITAS untuk jangka
    # waktu tidak melebihi jangka waktu pemberian ITAS pertama dengan ketentuan keseluruhan ITAS tidak lebih
    # dari 6 tahun." The first grant is 1 year (stay_days[0]).
    extension = _sheet("E33/E33F.json")["supplementary_stay_evidence"]["extension_verbatim"]
    assert "tidak melebihi jangka waktu pemberian ITAS pertama" in extension
    assert "keseluruhan ITAS tidak lebih dari 6 tahun" in extension
    assert ENRICH.RULES["E33F"].max_extensions == (
        "each extension up to 1 year (not longer than the first grant), renewable up to the 6-year total; "
        "the regulation sets no number of extensions"
    )


@pytest.mark.parametrize(
    ("code", "note"),
    (
        ("E29", "Research visa (official page E29)."),
        ("E30A", "Student visa (school). The official page says this stay permit can be changed"),
        (
            "E30B",
            "Education visa (general/university). The official page says this stay permit can be changed",
        ),
        ("E35", "Working Holiday Visa (official page E35)."),
    ),
)
def test_the_notes_of_the_four_rows_start_with_their_description_and_hold_no_kitap_denial(
    code, note
):
    # Saved page titles: E29 "Visa Kerja Peneliti", E35 "Visa Kemudahan Bekerja Saat Berlibur"
    # (research/visa/2026-12-15-e29-e35-pages); E30A/E30B jenis_visa_verbatim: "dapat dialihkan".
    assert ENRICH.RULES[code].notes.startswith(note)


def test_e33g_metadata_says_not_kitap_eligible_whatever_the_point_held():
    # E33G.json itap_eligibility_as_stated_boolean is false.
    assert _sheet("E33/E33G.json")["itap_eligibility_as_stated_boolean"] is False
    for stale in (True, False, None):
        assert (
            ENRICH.build_metadata({"kitap_eligible": stale}, ENRICH.RULES["E33G"])["kitap_eligible"]
            is False
        )


@pytest.mark.parametrize(
    ("code", "stamp"),
    (
        ("E29", "official E29 page, read 2026-12-15"),
        ("E35", "official E35 page, read 2026-12-15"),
        ("E30A", "official E30A page (law sheet E30A.json, read 2026-10-17)"),
        ("E30B", "official E30B page (law sheet E30B.json, read 2026-10-17)"),
    ),
)
def test_the_stamp_of_the_four_rows_names_the_page_and_the_date_it_was_read(code, stamp):
    # E30A.json / E30B.json: source_url imigrasi.go.id/wna/daftar-visa-indonesia/<code>, retrieved_at 2026-10-17;
    # E29 / E35: the receipts of research/visa/2026-12-15-e29-e35-pages (fetched_at 2026-12-15).
    if code.startswith("E30"):
        sheet = _sheet(f"E30/{code}.json")
        assert sheet["source_url"].endswith(f"/daftar-visa-indonesia/{code}")
        assert sheet["retrieved_at"].startswith("2026-10-17")
    assert ENRICH.RULES[code].validated_by == stamp
    assert ENRICH.build_metadata({}, ENRICH.RULES[code])["stay_rules_validated"] == stamp


@pytest.mark.parametrize(
    ("code", "tiers", "years"),
    (("E30A", [365, 730], "1 atau 2 tahun"), ("E30B", [365, 730, 1460], "1 tahun 2 tahun, atau 4 tahun")),
)
def test_the_e30_cards_keep_no_single_stay_or_extension_length_because_the_sheet_gives_a_choice(
    code, tiers, years
):
    # the sheet stay_days[0] gives a choice of years and extendable[] gives no length of an extension
    sheet = _sheet(f"E30/{code}.json")
    assert years in sheet["stay_days"][0]
    assert not any(ch.isdigit() for line in sheet["extendable"] for ch in line)
    rule = ENRICH.RULES[code]
    assert rule.initial_days is None and rule.extension_days is None and rule.max_total_days is None
    assert rule.tier_days == tiers
    meta = ENRICH.build_metadata({"stay_initial_days": 365, "stay_extension_days": 365}, rule)
    assert "stay_initial_days" not in meta and "stay_extension_days" not in meta
    assert meta["stay_tier_days"] == tiers
    assert "as chosen" not in rule.initial_stay_text and "sheet" not in rule.initial_stay_text
    assert rule.initial_stay_text.endswith(f"(official page {code})")


# ---- the family KITAP rule (Permenkumham 22/2023 Pasal 179, 11/2024 Pasal 120) ------------------

NO_WAIT_CODES = ("E31C", "E31D", "E31F", "E31G", "E32A", "E32B", "E32C", "E32D")
BARRED_CODES = ("E31B", "E31E", "E31H", "E31J")
THIRTEEN = (
    "E31A",
    "E31B",
    "E31C",
    "E31D",
    "E31E",
    "E31F",
    "E31G",
    "E31H",
    "E31J",
    "E32A",
    "E32B",
    "E32C",
    "E32D",
)
SECOND_HOME_CODES = ("E33", "E33A", "E33B", "E33C", "E33E", "E33F")
NO_WAIT = "no 3-year wait: the request can be made as soon as the KITAS is given (Permenkumham 22/2023 Pasal 179(2))"


def _kitap_line(code: str) -> str:
    block = ENRICH.build_stay_section(ENRICH.RULES[code])
    return next(x for x in block.splitlines() if "KITAP conversion" in x)


@pytest.mark.parametrize("code", THIRTEEN)
def test_the_thirteen_family_and_repatriation_cards_never_say_three_years(code):
    # Permenkumham 22/2023 Pasal 179(2): penyatuan keluarga and repatriasi convert from the day
    # the KITAS is given; the old "eligible after 3 consecutive years" was wrong for all thirteen.
    block = ENRICH.build_stay_section(ENRICH.RULES[code])
    assert "3 consecutive years" not in block
    assert "3y KITAS" not in block and "3y" not in (ENRICH.RULES[code].notes or "")
    assert ENRICH.RULES[code].kitap_eligible is True
    assert ENRICH.RULES[code].kitap_years_required is None
    assert NO_WAIT in _kitap_line(code)
    metadata = ENRICH.build_metadata({"kitap_years_required": 3}, ENRICH.RULES[code])
    assert "kitap_years_required" not in metadata


def test_e31a_says_two_years_of_marriage_not_three_of_kitas():
    # Pasal 179(3): the condition is on the marriage, not on a 3-year KITAS wait.
    line = _kitap_line("E31A")
    assert "the marriage to the Indonesian must be at least 2 years old (Pasal 179(3))" in line
    notes = ENRICH.RULES["E31A"].notes
    assert "requires 3y" not in notes and "at least 2 years old" in notes


def test_the_bar_of_pasal_120_6_is_on_exactly_the_four_codes_that_join_a_permit_holder():
    # Permenkumham 11/2024 Pasal 120(6): only numbers 2, 5, 8 and 9 of Pasal 120(1)(d).
    barred = [c for c, r in ENRICH.RULES.items() if r.kitap_note and "Pasal 120(6)" in r.kitap_note]
    assert sorted(barred) == sorted(BARRED_CODES)
    for code in BARRED_CODES:
        assert "not possible if the relative joined holds a family reunification permit" in _kitap_line(
            code
        )
        assert "confirm with the immigration office" in _kitap_line(code)


def test_the_four_barred_cards_say_that_the_visa_itself_is_barred_too():
    # Permenkumham 11/2024 Pasal 33(7): numbers 2, 5, 8 and 9 of Pasal 33(2)(h) "tidak dapat diajukan untuk
    # penyatuan kepada pemegang Izin Tinggal Penyatuan Keluarga". A client must know it before paying a visa.
    for code in BARRED_CODES:
        line = _kitap_line(code)
        assert "in that case the visa itself cannot be asked either" in line
        assert "Pasal 120(6) and 33(7)" in line


def test_the_cards_given_on_a_commitment_ask_to_fulfil_it_first():
    # Permenkumham 22/2023 Pasal 178 and the official KITAP page ("Pemenuhan Komitmen"): no conversion before the
    # commitment of the KITAS is fulfilled. Pasal 196(4)(b) and (5)(a) check it for repatriation and for family;
    # the relative's guarantee is accepted for E31B, E31E, E31H and E31J (Pasal 44, 47, 50, 50A (1)(b)).
    asked = [c for c, r in ENRICH.RULES.items() if r.kitap_note and "Pasal 178" in r.kitap_note]
    assert sorted(asked) == ["E31B", "E31E", "E31H", "E31J", "E32A", "E32B", "E32C", "E32D"]
    for code in asked:
        assert (
            "the guarantee must be fulfilled first (Pasal 178)"  # these three always carry one
            if code in {"E32A", "E32B", "E32D"}
            else "if the KITAS was given on a commitment (investment or immigration guarantee), "
            "that commitment must be fulfilled first (Pasal 178)"
        ) in _kitap_line(code)


@pytest.mark.parametrize(
    "code,initial,tiers,cap,letter,facts",
    [
        # Official pages read 2026-12-16, https://www.imigrasi.go.id/id/detail-visa/<slug>; stay lengths also in
        # Permenkumham 11/2024 Pasal 105(9): (a) with a sponsor 1 or 2 years, (b) without 1 or 5, (c) descendants 5 or 10.
        ("E32A", 1825, None, 3650, "b", ("up to 5 years", "no sponsor needed")),
        ("E32B", None, [1825, 3650], 3650, "c", ("Child or grandchild", "no sponsor needed")),
        ("E32C", 730, None, 2190, "a", ("up to 2 years", "sponsor needed", "USD 2,000")),
        ("E32D", 365, None, 2190, "b", ("up to 1 year", "no sponsor needed")),
    ],
)
def test_each_repatriation_card_gives_the_stay_and_the_sponsor_of_its_own_page(
    code, initial, tiers, cap, letter, facts
):
    rule = ENRICH.RULES[code]
    assert (rule.initial_days, rule.tier_days, rule.max_total_days) == (initial, tiers, cap)
    assert rule.extension_days is None  # no page gives the length of one extension
    assert rule.visa_validity == "90 days from issuance"
    under_five = "; Permenkumham 22/2023 Pasal 113(1)" if cap == 2190 else ""
    assert rule.legal_basis == f"Permenkumham 11/2024 Pasal 105(9)({letter})" + under_five
    for fact in facts:
        assert fact in rule.notes
    assert ("no sponsor" in rule.notes) is (code != "E32C")
    assert len(rule.notes) <= 500  # the metadata copy is cut there
    block = ENRICH.build_stay_section(rule)
    assert "penjamin" not in block and "1 or 2 years" not in block
    metadata = ENRICH.build_metadata({"stay_extension_days": 365}, rule)
    assert metadata.get("stay_extension_days") is None
    assert metadata.get("stay_tier_days") == tiers


def test_the_e32b_card_says_the_client_chooses_five_or_ten_years():
    block = ENRICH.build_stay_section(ENRICH.RULES["E32B"])
    assert "5 years or 10 years from the date of entry, as you choose" in block


@pytest.mark.parametrize(
    "code,letter,relative",
    [
        # Official pages read 2026-12-16: "selama 1 tahun atau 2 tahun dihitung sejak tanggal kedatangan", "Masa
        # berlaku visa adalah 90 hari sejak diterbitkan", "dapat diperpanjang". Pasal 105(8): 5 and 10 years are
        # listed only where the relative holds a KITAS or KITAP, and never beyond that permit.
        ("E31A", "a", None),
        ("E31B", "b", "the KITAS or KITAP of the husband or wife"),
        ("E31C", "c", None),
        ("E31D", "d", None),
        ("E31E", "e", "the parent's KITAS or KITAP, nor past the child's 18th birthday"),
        ("E31F", "f", None),
        ("E31G", "g", None),
        ("E31H", "h", "the child's KITAS or KITAP"),
        ("E31J", "i", "the KITAS or KITAP of the brother or sister"),
    ],
)
def test_each_family_card_keeps_the_stay_apart_from_the_ninety_days_to_enter(code, letter, relative):
    rule = ENRICH.RULES[code]
    assert (rule.initial_days, rule.extension_days, rule.tier_days) == (None, None, [365, 730])
    assert rule.max_total_days == 2190  # Permenkumham 22/2023 Pasal 113(1)
    assert rule.legal_basis == (
        f"Permenkumham 11/2024 Pasal 105(8)({letter}); Permenkumham 22/2023 Pasal 113(1)"
    )
    block = ENRICH.build_stay_section(rule)
    assert "- **Visa validity (entry window)**: 90 days from issuance\n" in block
    stay = f"- **Initial stay**: 1 or 2 years from arrival, as you choose (official page {code})"
    if relative:
        stay += (
            f"; the law also lists 5 and 10 years (Permenkumham 11/2024 Pasal 105(8)({letter}));"
            f" never longer than {relative}"
        )
    assert stay + "\n" in block
    assert "each time for no longer than the first stay; a first stay under 5 years gives 6 years in all" in block
    assert "- **Max total stay (cumulative)**: 2190 days (6 years)" in block
    metadata = ENRICH.build_metadata({"stay_initial_days": 365, "stay_extension_days": 365}, rule)
    assert metadata.get("stay_initial_days") is None
    assert metadata.get("stay_extension_days") is None
    assert metadata["stay_tier_days"] == [365, 730]


def test_the_family_cards_keep_no_claim_that_neither_page_nor_law_makes():
    # E31A page: "Anda membutuhkan penjamin/sponsor"; "Surat permohonan visa dari suami/istri warga negara Indonesia".
    note = ENRICH.RULES["E31A"].notes
    assert "NO penjamin" not in note and "asks for a sponsor" in note
    # Permenkumham 11/2024 Pasal 191(4)(a): no duty to have one for a foreigner legally married to an Indonesian.
    assert "Pasal 191(4)(a)" in note and "confirm with the immigration office" in note
    assert len(note) <= 500  # the metadata copy is cut there
    # E31D: neither the page nor Pasal 33(2)(h) number 4, 46 and 105(8)(d) name an age.
    assert "18" not in ENRICH.build_stay_section(ENRICH.RULES["E31D"])


def test_the_e33g_card_keeps_what_its_own_page_says_about_conversion():
    # official E33G page: "dapat diperpanjang dan dapat dialihkan menjadi izin tinggal lainnya".
    assert "this stay permit can be converted into another one" in ENRICH.RULES["E33G"].notes


def test_the_four_barred_cards_say_what_the_law_names_and_what_the_page_names():
    # official ITAP page, line 148: husband, wife, father, mother, child of an ITAP holder; no brother or
    # sister anywhere. Permenkumham 11/2024 Pasal 120(1)(d): a relative with ITAS or ITAP, siblings at number 9.
    for code in ("E31B", "E31E", "E31H"):
        assert (
            "the law names a relative with KITAS or KITAP, the official KITAP page a relative with KITAP"
            in _kitap_line(code)
        )
    line = _kitap_line("E31J")
    assert "the law names brothers and sisters (Pasal 120(1)(d) number 9), the official KITAP page does not" in line
    assert "page a relative" not in line


@pytest.mark.parametrize(
    "fact",
    (
        "at least US$130,000 in an own-name state-bank account",
        "an apartment worth at least US$1,000,000",
        "unless the marriage is 10 years old or more",
        "leaves Indonesia for over 1 year",
        "follows the relative's KITAP when the relative holds one, at most 5 years",
        "Repatriation and other family cases: own proofs, see the page.",
        "Pasal 174(2) says at most 30 days before it ends",
        "A KITAS with a commitment (investment or Jaminan Keimigrasian) cannot convert before it is met.",
        "only the highest position in a company, or chief of a foreign representative office",
        "invitation or statement from the central government",
        "A worker married to an Indonesian for more than 2 years is exempt too (Pasal 179(4)).",
        "employing foreign workers without a work permit",
        "Pasal 182: 3 working days at the office, then 5 at the Director General",
    ),
)
def test_the_concept_note_keeps_the_figures_of_the_page_and_the_law(fact):
    assert fact in _concept()


@pytest.mark.parametrize("code", SECOND_HOME_CODES)
def test_the_second_home_rows_keep_their_three_years_and_their_text(code):
    # Pasal 179(1): worker, religious figure, investor and second home keep the 3-year wait.
    rule = ENRICH.RULES[code]
    assert rule.kitap_years_required == 3
    assert "eligible after 3 consecutive years on this KITAS" in ENRICH.build_stay_section(rule)
    assert ENRICH.build_metadata({}, rule)["kitap_years_required"] == 3


def test_the_concept_note_bar_says_cannot_ask_and_names_the_four_relatives():
    # Permenkumham 11/2024 Pasal 120(6): numbers 2, 5, 8 and 9 are spouse, child, parent, sibling.
    line = next(x for x in _concept().splitlines() if "Pasal 120(6)" in x)
    assert "cannot ask" in line  # a mutant "can ask" must fail here
    for who in ("spouse", "parent", "child", "sibling"):
        assert who in line


def test_the_former_dual_citizenship_child_must_be_in_indonesia():
    # Permenkumham 11/2024 Pasal 120(2)(a): "...sampai dengan umur 21 tahun di Wilayah Indonesia";
    # official page line 276. All three direct cases are in Indonesia.
    line = next(x for x in _concept().splitlines() if x.startswith("A KITAP can be given directly"))
    assert "made no choice by 21 in Indonesia" in line
    assert "born in Indonesia" in line and "lost citizenship in Indonesia" in line


def test_who_joins_a_kitap_holder_attaches_the_relatives_kitap():
    # Official page line 148 and Permenkumham 22/2023 Pasal 175(f); for the minor child of a
    # foreigner the page (line 170) names a parent with KITAP.
    text = _concept()
    assert "Who joins a KITAP holder attaches the relative's KITAP (Pasal 175(f))" in text
    assert "for the minor child of a foreigner the page names a parent with KITAP" in text


# ---- open points of Rakyat #2599 (F1 to F5). Pages read 2026-12-16 at https://www.imigrasi.go.id/id/detail-visa/<slug>.

EXCLUSIONS = (
    "citizens of a country once part of Indonesia",  # E32A.txt:119, E32B.txt:139 "pernah menjadi bagian dari Wilayah Indonesia"
    "who works or worked abroad as civil servant, law enforcement, intelligence or military",  # E32A.txt:120
    "who was in a separatist group",  # E32A.txt:121 "pernah terlibat dalam kelompok separatisme"
    "who acted against the national interest",  # E32A.txt:122 "pernah bertentangan dengan kepentingan nasional"
)


@pytest.mark.parametrize("code", ("E32A", "E32B"))
@pytest.mark.parametrize("exclusion", EXCLUSIONS)
def test_e32a_and_e32b_notes_name_each_of_the_four_exclusions_of_their_page(code, exclusion):
    assert exclusion in ENRICH.RULES[code].notes
    assert ENRICH.RULES[code].notes.count("Not for:") == 1


def test_e32a_notes_say_the_commitment_is_kept_while_the_stay_permit_is_valid():
    # E32A.txt:127 "Nilai Jaminan Keimigrasian harus dipertahankan ... selama izin tinggalnya masih berlaku".
    assert "kept while the stay permit is valid" in ENRICH.RULES["E32A"].notes


@pytest.mark.parametrize("code", THIRTEEN)
def test_no_note_is_cut_by_the_500_character_limit_of_the_metadata_copy(code):
    rule = ENRICH.RULES[code]
    assert len(rule.notes) <= 500
    assert ENRICH.build_metadata({}, rule)["operational_notes"] == rule.notes


# Mutants of the receipt of #2599 (F5), each caught by a line of the page.
def test_e32a_keeps_the_exclusion_by_citizenship_and_the_ninety_days():
    notes = ENRICH.RULES["E32A"].notes
    assert "citizens of a country once part of Indonesia" in notes  # E32A.txt:119
    assert "within 90 days of entry" in notes  # E32A.txt:105 "paling lama 90 hari terhitung sejak tanggal masuk"
    assert "30 days" not in notes


def test_e32b_pays_30000_for_five_years_and_60000_for_ten_in_that_order():
    # E32B page: US$30.000 for 5 years, US$60.000 for 10 years (E32B.txt:125-135).
    assert ENRICH.RULES["E32B"].guarantee.startswith("at least USD 30,000 (5 years) or USD 60,000 (10 years), official page")


# The guarantee: the official page (E32A.txt, E32B.txt, E32D.txt, read 2026-12-16) and Permen Imipas 3/2025 Pasal 7(2),
# 10(2) and 11(2), 6(2) give the same amounts. Pasal 45 of the same act revokes Pasal 52 to 55 of Permenkumham 22/2023,
# which asked more: a revoked article or its amount is never on a card.
GUARANTEES = {
    "E32A": ("USD 25,000", "Pasal 7"),
    "E32B": ("USD 30,000 (5 years) or USD 60,000 (10 years)", "Pasal 10 and 11"),
    "E32D": ("USD 10,000", "Pasal 6"),
}


@pytest.mark.parametrize("code", GUARANTEES)
def test_the_guarantee_names_both_sources_and_asks_to_confirm_before_money_moves(code):
    amount, pasal = GUARANTEES[code]
    line = (
        f"- **Immigration guarantee**: at least {amount}, official page read 2026-12-16 and Permen Imipas 3/2025 {pasal}. "
        "Confirm the amount with us before moving money"
    )
    rule = ENRICH.RULES[code]
    block = ENRICH.build_stay_section(rule)
    lines = block.splitlines()
    assert lines.count(line) == 1
    assert lines[lines.index(line) + 1].startswith("- **KITAP conversion**")  # read before what depends on it
    # no one reads the amount without the rest of that line: it is nowhere else in the block or in the metadata
    rest = block.replace(line, "") + str(ENRICH.build_metadata({}, rule))
    for found in re.findall(r"\d+,000", amount):
        assert found not in rest
    # Pasal 178 holds without an "if": these three visas always carry the guarantee
    assert rule.kitap_note.endswith("; the guarantee must be fulfilled first (Pasal 178)")


def test_no_card_cites_an_article_that_permen_imipas_3_2025_revoked():
    for code, rule in ENRICH.RULES.items():
        text = ENRICH.build_stay_section(rule)
        assert not re.search(r"22/2023[^;.]*Pasal (43|45|52|53|54|55)\b", text), code
        for old in ("35,000", "50,000", "100,000", "15,000"):
            assert code not in GUARANTEES or old not in text, (code, old)


def test_what_the_guarantee_asks_stays_on_the_cards():
    assert "government bonds, listed shares, mutual funds or a state-bank deposit" in ENRICH.RULES["E32A"].notes
    for code, words in (("E32A", "met and reported within 90 days of entry"), ("E32B", "met and reported within 90 days of entry"), ("E32D", "Guarantee met within 90 days of entry")):
        assert words in ENRICH.RULES[code].notes


def test_only_those_three_cards_carry_a_guarantee_line():
    assert {c for c, r in ENRICH.RULES.items() if r.guarantee} == set(GUARANTEES)
    for code, rule in ENRICH.RULES.items():
        assert ("**Immigration guarantee**" in ENRICH.build_stay_section(rule)) is (code in GUARANTEES)


def test_the_e32b_note_still_ends_where_the_whatsapp_assistant_stops_reading():
    # wa_package_builder cuts a card at 4,000 characters; on the live card the stay block starts at character 2,872.
    block = ENRICH.build_stay_section(ENRICH.RULES["E32B"]).lstrip("\n")
    end = block.index("\n", block.index("**Operational notes**"))
    assert 2872 + end <= 4000


def test_e31j_asks_under_18_and_unmarried_and_e31j_needs_a_sponsor():
    notes = ENRICH.RULES["E31J"].notes
    assert "must be under 18 and not married" in notes  # Pasal 50A(1); the page asks the brother or sister's permit (E31J.txt:105)
    assert "21" not in notes


def test_e32d_asks_the_bank_statement_of_the_last_three_months():
    # E32D page, the document list: "rekening koran 3 bulan terakhir ... minimal USD $2000".
    assert "Bank statements of the last 3 months with at least USD 2,000" in ENRICH.RULES["E32D"].notes


# F2: E31B to E31J say that a sponsor is needed, with the words of each page (line 93-94 of each page).
SPONSOR = "The official page says you need a sponsor"
SPONSOR_OF_PAGE = {
    "E31B": SPONSOR + ".",  # E31B.txt:94 "Anda membutuhkan penjamin/sponsor"
    "E31C": SPONSOR + ".",  # E31C.txt:93
    "E31D": SPONSOR + ".",  # E31D.txt:93
    "E31E": SPONSOR + ": a guarantee from an Indonesian sponsor, or a commitment statement from the child's foreign parent.",
    # E31E.txt:97 "Bukti jaminan dari Penjamin (WNI) atau pernyataan komitmen orang tuanya (WNA)"
    "E31F": SPONSOR + ".",  # E31F.txt:93
    "E31G": SPONSOR + ".",  # E31G.txt:93
    "E31H": SPONSOR + ": a guarantee from a sponsor, or a commitment statement from the parent.",
    # E31H.txt:102 "Bukti jaminan dari Penjamin atau pernyataan komitmen orang tua"
    "E31J": SPONSOR + ": a guarantee from a sponsor, or a commitment statement from the brother or sister.",
    # E31J.txt:103 "Bukti jaminan dari Penjamin atau pernyataan komitmen saudara kandung."
}


@pytest.mark.parametrize("code", SPONSOR_OF_PAGE)
def test_each_family_card_says_a_sponsor_is_needed_in_the_words_of_its_own_page(code):
    assert SPONSOR_OF_PAGE[code] in ENRICH.RULES[code].notes
    assert len(ENRICH.RULES[code].notes) <= 500


def test_the_sponsor_sentences_differ_where_the_pages_differ():
    sentences = {c: ENRICH.RULES[c].notes[ENRICH.RULES[c].notes.index(SPONSOR):] for c in SPONSOR_OF_PAGE}
    assert len(set(sentences.values())) == 4  # plain, E31E, E31H, E31J


# F3: the total of 6 years holds for a first stay under 5 years (KITAP.txt:128), 10 years for a longer first stay (KITAP.txt:129).
@pytest.mark.parametrize("code", BARRED_CODES)
def test_the_six_year_total_of_the_four_cards_that_name_longer_stays_is_for_a_first_stay_under_five_years(code):
    block = ENRICH.build_stay_section(ENRICH.RULES[code])
    assert (
        "- **Max total stay (cumulative)**: 2190 days (6 years), for a first stay under 5 years; 10 years in all for a "
        "first stay of 5 years or more (Permenkumham 22/2023 Pasal 113(1) and (2))\n"
    ) in block
    assert len(block) < 4000  # the assistant cuts the stay block there


@pytest.mark.parametrize("code", [c for c in THIRTEEN if c not in BARRED_CODES])
def test_the_other_cards_keep_their_plain_total(code):
    block = ENRICH.build_stay_section(ENRICH.RULES[code])
    assert "for a first stay under 5 years; 10 years in all" not in block
