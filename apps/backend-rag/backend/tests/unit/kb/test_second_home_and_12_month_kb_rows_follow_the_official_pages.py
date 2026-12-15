"""Stay-rule rows match the saved official Imigrasi pages.

The E33 family is capped at ten cumulative years.  E33A/B/C let the applicant
choose five or ten years from Tanda Masuk, while the pages do not state an
extension length. E32D is a one-year repatriation visa with no stated total
cap. D12 and C22 are 180 + 180 days, not 365 days.
"""

from __future__ import annotations

import importlib.util
import json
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


def test_e33g_says_no_direct_conversion_and_that_the_permit_can_be_changed():
    block = ENRICH.build_stay_section(ENRICH.RULES["E33G"])

    assert (
        "no direct conversion: this activity is not in the list of Permenkumham 22/2023 Pasal 173"
        in block
    )
    assert "The stay permit can be changed to another stay permit" in block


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


@pytest.mark.parametrize(("code", "page"), (("E29", E29_PAGE), ("E35", E35_PAGE)))
def test_e29_and_e35_say_nothing_about_kitap_because_their_saved_page_says_nothing(code, page):
    # Saved page research/visa/2026-12-15-e29-e35-pages/text/<page>: only the title line "<code> Visa ..." at
    # line 117-118 under "Detail Visa", no KITAP, no permanent residence, no "dapat dialihkan".
    text = (E29_E35_PAGES / page).read_text(encoding="utf-8")
    assert f"Detail Visa\n{code} Visa" in text
    for word in ("KITAP", "Izin Tinggal Tetap", "dialihkan", "alih status"):
        assert word.lower() not in text.lower()
    rule = ENRICH.RULES[code]
    block = ENRICH.build_stay_section(rule)
    assert rule.kitap_eligible is None
    assert "NOT eligible" not in rule.notes and "KITAP" not in rule.notes
    assert "not stated on the official Imigrasi page (confirm before advising)" in block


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
    ):
        assert old not in text
    assert (
        "Retirees age 55+" in text
    )  # E33F.json owner_rulings (55), Permenkumham 11/2024 Pasal 173 f(4)
    assert "## Not in the Pasal 173 list, or not confirmed" in text
    assert (
        "- E29 Research \u2014 the official page says nothing about KITAP; confirm before advising"
        in text
    )
    assert (
        "- E35 Working Holiday \u2014 the official page says nothing about KITAP; confirm before advising"
        in text
    )
    assert (
        "- E30A/E30B Students \u2014 education is not named in the reviewed conversion activity list; "
        "that is not an express prohibition, confirm before advising"
    ) in text
    assert (
        "- E33G Remote Worker \u2014 no direct conversion: remote worker is not in the Pasal 173 list."
        in text
    )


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
        "- **KITAP conversion**: no direct conversion: this activity is not in the list of "
        "Permenkumham 22/2023 Pasal 173 (as amended by 11/2024). The stay permit can be changed to "
        "another stay permit; a KITAP then follows the rules of that category"
    )
    block = ENRICH.build_stay_section(ENRICH.RULES["E33G"])
    assert line in block
    assert "automatic" not in block and "KITAP is" not in block


def test_the_concept_note_keeps_the_amendment_and_the_category_rule_on_the_e33g_line():
    # Same sources as the generic line above (E33G.json itap_verbatim, E30/ITAP.json notes[0]).
    line = next(x for x in _concept().splitlines() if x.startswith("- E33G Remote Worker"))
    assert "remote worker is not in the Pasal 173 list." in line
    assert "The stay permit can be changed to another stay permit;" in line
    assert line.endswith("a KITAP then follows the rules of that category")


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
        ("E29", "Research visa."),
        ("E30A", "Student visa (school). The official page says this stay permit can be changed"),
        (
            "E30B",
            "Education visa (general/university). The official page says this stay permit can be changed",
        ),
        ("E35", "Working Holiday Visa. Age 18-30."),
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
