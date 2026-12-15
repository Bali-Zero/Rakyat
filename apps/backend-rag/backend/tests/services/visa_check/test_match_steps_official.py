"""The pre-arrival list of each visa is the document list of its own official page (2026-12-16).

The client reads the list as "Pre-arrival checklist" and the funnel e-mail calls it "the essentials":
one list per visa code, every line provable on the page of that code, no line of another visa.

Pages: https://www.imigrasi.go.id/id/detail-visa/<slug>, read 2026-12-16 (slugs in PAGE_SLUG). The
pages of D2, D12, E30A, E31A..E31J (research/visa/2026-12-16-portal-addresses-seq38/text) and E28A
(research/visa/2026-10-15-e28-pages/text) are in the repository and checked here; for the other codes
the Indonesian sentence that proves the line is in PROOF.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from backend.services.visa_check import match_tree
from backend.services.visa_check.catalogue import VISA_META, VisaType
from backend.services.visa_check.match_tree import (
    _BANK_2000,
    _BANK_5000,
    _BANK_PLAIN,
    _CV,
    _IMPRESARIAT_AND_CONTRACT,
    _ITINERARY,
    _LINK_LETTER,
    _ORGANISER_INVITATION,
    _ORGANISER_STATEMENT,
    _PASSPORT_6_MONTHS,
    _PASSPORT_12,
    _PHOTO,
    _TRAVEL_DOC_EXTRA,
    BudgetBand,
    Purpose,
    _steps_for,
    recommend_visa,
)

REPO_ROOT = Path(__file__).resolve().parents[6]
PORTAL = REPO_ROOT / "research/visa/2026-12-16-portal-addresses-seq38/text"
E28 = REPO_ROOT / "research/visa/2026-10-15-e28-pages/text"

PAGE_SLUG = {
    "B1": "b1-visa-kunjungan-wisata",
    "C1": "c1-visa-kunjungan-wisata",
    "C2": "c2-visa-kunjungan-bisnis",
    "C7": "c7-visa-kunjungan-penampilan-seni-dan-budaya",
    "C7A": "c7a-visa-kunjungan-penampilan-musik",
    "C6": "c6-visa-kunjungan-kegiatan-sosial",
    "C18": "c18-visa-kunjungan-uji-kemampuan-tenaga-kerja-asing",
    "C22A": "c22a-visa-kunjungan-pemagangan-akademik",
    "D2": "d2-visa-kunjungan-bisnis",
    "D12": "d12-visa-kunjungan-pra-investasi",
    "E23": "e23-visa-kerja",
    "E28A": "e28a-visa-investor",
    "E30A": "e30a-visa-pendidikan-dasar-dan-menengah",
    "E33E": "e33e-visa-rumah-kedua-lansia-untuk-5-tahun",
    "E33F": "e33f-visa-rumah-kedua-lansia-untuk-1-tahun",
    "E33G": "e33g-visa-rumah-kedua-pekerja-jarak-jauh",
}

# Pages kept in the repository: code -> (directory, title the saved page starts with, or None for all).
_IN_REPO = {
    "D2": (PORTAL, "Visa Kunjungan Bisnis"),
    "D12": (PORTAL, "Visa Kunjungan Pra-Investasi"),
    "E30A": (PORTAL, "Visa Pendidikan Dasar dan Menengah"),
    "E28A": (E28, None),
}


def _norm(text: str) -> str:
    return re.sub(r"[\s$]+", "", text.lower())


def _page_text(code: str) -> str:
    folder, title = _IN_REPO[code]
    parts = []
    for path in sorted(folder.glob("*.txt")):
        body = path.read_text(encoding="utf-8")
        if title is None or body.startswith(title):
            parts.append(body)
    assert parts, f"no saved page for {code}"
    return _norm("\n".join(parts))


_PASSPORT_6 = ("paling singkat 6 bulan sebelum masa berlakunya habis",)
_PASSPORT_12_CLAUSE = ("harus berlaku selama 12 bulan",)
_BANK_PAGE = ("rekening koran 3 bulan terakhir atas nama orang asing atau penjamin",)
_CV_PAGE = ("daftar riwayat hidup", "curriculum vitae")
_ITIN_PAGE = ("rincian perjalanan", "riwayat perjalanan", "rencana perjalanan (travel itinerary)", "travel itinerary")

# line -> Indonesian sentences of the official pages, any one of which proves it.
PROOF: dict[str, tuple[str, ...]] = {
    _PASSPORT_6_MONTHS: _PASSPORT_6,
    _PASSPORT_12: _PASSPORT_12_CLAUSE,
    _BANK_PLAIN: _BANK_PAGE,
    _BANK_2000: ("minimal USD2000",),
    _BANK_5000: ("minimal USD5000",),
    _PHOTO: ("pasfoto berwarna terbaru (setahun terakhir)",),
    _CV: _CV_PAGE,
    _ITINERARY: _ITIN_PAGE,
    _LINK_LETTER: ("menjelaskan hubungan dengan orang asing",),
    _TRAVEL_DOC_EXTRA: ("Izin Masuk Kembali ke negara tempat", "tiket kembali/tiket terusan ke negara lain"),
    _ORGANISER_STATEMENT: ("surat pernyataan penjamin dari penyelenggara kegiatan",),
    _ORGANISER_INVITATION: ("surat undangan dari penyelenggara kegiatan",),
    _IMPRESARIAT_AND_CONTRACT: ("surat permohonan visa dari impresariat dan kontrak kerja sama penampil",),
    "Guarantee letter and visa application letter from the impresariat, and the performer's cooperation contract "
    "with the event organiser, for music performers and crew": (
        "surat penjaminan dan surat permohonan visa dari impresariat dan kontrak kerja sama penampil",
    ),
    "Return or onward ticket to another country": ("tiket kembali atau tiket terusan ke negara lain",),
    "Application letter and statement from your sponsor": ("surat permohonan dan surat pernyataan penjamin",),
    "Letter from a government body or private institution that describes your activities and trip in Indonesia": (
        "menjelaskan rincian kegiatan dan perjalanan",
    ),
    "Invitation letter for the skill trial from a government body or private institution": (
        "surat undangan uji coba kemampuan",
    ),
    "Your sponsor applies for the visa on evisa.imigrasi.go.id (the sponsor needs an account there first)": (
        "penjamin dapat mengajukan visa c22a",
    ),
    "Application letter and the sponsor's statement": ("surat permohonan dan surat pernyataan penjamin",),
    "Passport valid for at least 6 months (12 months for a travel document that is not a national passport)": (
        "harus berlaku selama 12 bulan",
    ),
    "Bank statement for the last 3 months, in the name of the foreigner or of the sponsor": _BANK_PAGE,
    "Recent colour passport photo (taken within the last year)": ("pasfoto berwarna terbaru",),
    "Internship agreement, or a statement from the government agency or private institution that runs the internship": (
        "surat perjanjian pemagangan atau keterangan dari instansi pemerintah atau lembaga swasta",
    ),
    "Letter, invitation or correspondence from a government body or private institution that explains its link "
    "with you, or a statement from your Indonesian spouse or parent about your family tie and your activities "
    "in Indonesia, with the family card or a similar document": (
        "menjelaskan hubungan dengan orang asing",
        "menjelaskan ikatan keluarga dengan orang asing",
    ),
    "Application letter and statement from your sponsor that the sponsor gives you work": (
        "surat pernyataan penjamin yang memberikan kerja",
    ),
    "Work permit from the Ministry of Manpower": ("izin bekerja dari kementerian tenaga kerja",),
    "Acceptance letter from the school that states the length of the programme (for university studies the visa is E30B)": (
        "surat penerimaan dari institusi pendidikan yang mencantumkan lama masa pendidikan",
    ),
    "Guarantee from your sponsor, an individual or the educational institution where you study": (
        "bukti penjaminan dari penjamin yang merupakan perorangan atau institusi pendidikan",
    ),
    "Commitment letter that you will place this deposit, attached to the visa application": (
        "melampirkan surat pernyataan komitmen menyimpan dana",
    ),
    "USD 50,000 deposit at a state-owned (BUMN) Indonesian bank, placed within 90 days of arrival": (
        "bank milik negara senilai paling sedikit us$50.000",
    ),
    "Proof of income or allowance ≥ USD 3,000/month": ("bukti penghasilan atau tunjangan",),
    "Proof of income or allowance ≥ USD 3,000/month (this route requires no deposit)": (
        "bukti penghasilan atau tunjangan",
    ),
    "Bank statement for the last 3 months, in your own name, of at least USD 2,000 or equivalent": (
        "rekening koran pribadi",
    ),
    "Travel history and itinerary": ("riwayat perjalanan",),
    "Any other document that explains why you are coming to Indonesia": (
        "dokumen lain untuk menerangkan maksud/tujuan kedatangan",
    ),
    "Guarantee letter from your sponsor": ("surat penjaminan dari penjamin",),
    "Bank proof of salary or income of at least USD 60,000 a year": ("us$60.000 per tahun",),
    "Employment agreement with a company established outside Indonesia": (
        "perjanjian kerja dengan perusahaan yang didirikan di luar wilayah indonesia",
    ),
    # E28A and the impresariat lines are pinned elsewhere (test_catalogue_e28a_1015, test_match_tree).
    "Application letter for the visa": ("surat permohonan penerbitan visa",),
}
_NOT_ON_A_PAGE_BY_DESIGN = {
    # The two impresariat lines are the owner's product facts; their manpower words need their own source
    # (row x-route-hire-foreign-worker), so they stay untouched and are not checked against a page here.
    "Sponsorship by Bali Zero as impresario company (acts as your employer for this role)",
    "RPTKA (temporary, max 6 months) and job title for your specific role (e.g. DJ, coach, dancer)",
    # E28A lines whose proof is in test_catalogue_e28a_1015.STEP_FRAGMENTS.
    "Proof of your own shareholding of at least IDR 10 billion in the sponsoring company, registered at the Investment Ministry / BKPM",
    "Kemenkumham decision approving the establishment of the sponsoring company",
    "Company current-account statement for the last 2 months (a company under 2 months old may file it within 90 days after the ITAS is issued)",
}

# E31: only the pages E31C and E31D (child of a mixed marriage) have the clause, and the line says so.
CODES_WITH_12_MONTHS_ON_THE_PAGE = {"B1", "C1", "C2", "C6", "C7", "C7A", "C7B", "C18", "C22A", "D12", "E31"}

# E31: start of the line, letters of the pages that ask it, sentences that must ALL be on each of those pages.
_REPORTED = "bukti pelaporan atau pencatatan pada perwakilan republik indonesia"
_PERMIT_OF = "izin tinggal terbatas/izin tinggal tetap atau visa tinggal terbatas"
_GUARANTEE = "bukti jaminan dari penjamin"
E31_PROOF: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Passport valid", "ABCDEFGHJ", _PASSPORT_6),
    ("Passport valid", "CD", _PASSPORT_12_CLAUSE),
    ("Application letter from your spouse", "ABCDFG", ("surat permohonan visa dari",)),
    ("Application letter from your spouse", "EHJ", (_GUARANTEE, "atau pernyataan komitmen")),
    ("If you join your spouse:", "AB", (_REPORTED, "buku nikah atau akta perkawinan")),
    (
        "If you are the child of a mixed marriage:",
        "CD",
        ("bukti kelahiran berupa", "bukti perkawinan orang tua berupa", _REPORTED, "kartu keluarga (kk) ayah/ibu"),
    ),
    (
        "If you join a parent who holds",
        "E",
        ("surat keterangan nikah atau buku nikah", "surat keterangan lahir", _PERMIT_OF + " milik orang tua"),
    ),
    ("If an Indonesian court ruling", "F", ("putusan pengadilan indonesia", "kartu keluarga orangtua")),
    ("If you join your Indonesian child", "G", ("kartu keluarga anak", "akta kelahiran", "akta penetapan anak")),
    ("If you join your child who holds", "H", ("akta kelahiran", _PERMIT_OF)),
    ("If you join your sibling who holds", "J", ("akta kelahiran saudara kandung", _PERMIT_OF)),
    ("Certificates in a language other than English", "ABDEGHJ", ("penerjemah tersumpah", "inggris")),
)

# The lines of each code, in order, under short names: a line that moves, leaves or enters fails here.
LABELS = {
    "passport": _PASSPORT_6_MONTHS,
    "passport12": _PASSPORT_12,
    "bank": _BANK_PLAIN,
    "bank2000": _BANK_2000,
    "bank5000": _BANK_5000,
    "photo": _PHOTO,
    "cv": _CV,
    "itinerary": _ITINERARY,
    "link": _LINK_LETTER,
    "nopassport": _TRAVEL_DOC_EXTRA,
    "organiser": _ORGANISER_STATEMENT,
    "invitation": _ORGANISER_INVITATION,
    "impresariat": _IMPRESARIAT_AND_CONTRACT,
    "history": "Travel history and itinerary",
}
# A word with a capital letter is the start of a line that belongs to one code.
EXPECTED = {
    "B1": "passport12, photo, Return or onward ticket",
    "C1": "passport12, bank2000, photo, nopassport",
    "C2": "passport12, bank, photo, link, nopassport",
    "C6": "Application letter and statement, passport12, bank, photo, Letter from a government body, nopassport",
    "C18": "passport12, bank, photo, Invitation letter for the skill trial, nopassport",
    "C22A": "Your sponsor applies, Application letter and the sponsor, Passport valid for at least 6 months (12 months, "
    "Bank statement for the last 3 months, Recent colour passport photo, Internship agreement, nopassport",
    "C7": "organiser, passport12, bank, photo, invitation, impresariat, nopassport",
    "C7A": "organiser, passport12, bank, photo, invitation, Guarantee letter and visa application letter, nopassport",
    "C7B": "organiser, passport12, bank, photo, invitation, impresariat, nopassport",
    "D2": "passport, bank2000, photo, cv, itinerary, Letter, nopassport",
    "D12": "passport12, bank5000, photo, cv, itinerary, link, nopassport",
    "E23": "Application letter and statement, passport, bank2000, photo, cv, itinerary, Work permit",
    "E23-FREELANCE": "Sponsorship by Bali Zero, RPTKA (temporary, passport, bank2000, photo, cv, itinerary",
    "E28A": "Application letter for the visa, passport, bank2000, photo, cv, itinerary, Proof of your own shareholding, "
    "Kemenkumham decision, Company current-account statement",
    "E30A": "Acceptance letter from the school that, Guarantee from your sponsor, passport, bank2000, photo, cv, itinerary",
    "E31": "Passport valid, bank2000, photo, cv, itinerary, Application letter from your spouse, If you join your spouse, "
    "If you are the child of a mixed marriage, If you join a parent, If an Indonesian court ruling, "
    "If you join your Indonesian child, If you join your child who holds, If you join your sibling, Certificates",
    "E33E": "USD 50,000 deposit, Commitment letter, Proof of income or allowance, passport, "
    "Bank statement for the last 3 months, photo, cv, history, Any other document",
    "E33F": "Proof of income or allowance, Guarantee letter, passport, bank2000, photo, cv, history",
    "E33G": "Bank proof of salary, Employment agreement, passport, bank2000, photo, cv, history",
}
BANNED = (
    "accommodation",
    "insurance",
    "helper",
    "linkedin",
    "notarised",
    "joint household",
    "investment plan",
    "pt pma incorporated",
    "portfolio",
)


def _rankable_codes() -> list[VisaType]:
    """Every code that can be ranking[0]: a code with a purpose, plus the impresariat."""
    codes = [v for v, meta in VISA_META.items() if meta.purposes]
    codes.append(VisaType.E23_FREELANCE)
    return codes


@pytest.mark.parametrize("visa", _rankable_codes(), ids=lambda v: v.value)
def test_every_rankable_code_has_its_own_list(visa: VisaType) -> None:
    assert visa in match_tree._STEPS_BY_VISA, f"{visa.value} would show the three common lines"
    assert _steps_for(visa) == match_tree._STEPS_BY_VISA[visa]


def test_a_code_without_a_list_gets_the_three_common_lines_never_another_visas() -> None:
    common = [_PASSPORT_6_MONTHS, _BANK_PLAIN, _PHOTO]
    assert VisaType.E33 not in match_tree._STEPS_BY_VISA
    assert _steps_for(VisaType.E33) == common
    assert _steps_for(None) == common


def test_the_lists_are_returned_as_copies() -> None:
    first = _steps_for(VisaType.C1)
    first.append("x")
    assert "x" not in _steps_for(VisaType.C1)


def test_every_recommendation_returns_the_list_of_its_first_code() -> None:
    seen = set()
    for purpose in Purpose:
        for nat in ("USA", "GBR", "IND"):
            for band in BudgetBand:
                for months in (1, 6, 12, 24, 60):
                    r = recommend_visa(
                        nationality=nat, purpose=purpose, duration_months=months, budget_band=band
                    )
                    if r.ranking:
                        seen.add(r.recommended_visa)
                        assert r.pre_arrival_steps == _steps_for(r.ranking[0].visa)
                        assert r.pre_arrival_steps == match_tree._STEPS_BY_VISA.get(
                            r.ranking[0].visa, [_PASSPORT_6_MONTHS, _BANK_PLAIN, _PHOTO]
                        )
    assert len(seen) >= 8


@pytest.mark.parametrize("visa", sorted(match_tree._STEPS_BY_VISA, key=lambda v: v.value), ids=lambda v: v.value)
def test_every_line_has_a_page_sentence_and_no_banned_word(visa: VisaType) -> None:
    steps = match_tree._STEPS_BY_VISA[visa]
    assert len(steps) == len(set(steps)), "the page uses the line as React key"
    for step in steps:
        by_case = visa is VisaType.E31 and any(step.startswith(start) for start, _, _ in E31_PROOF)
        assert by_case or step in PROOF or step in _NOT_ON_A_PAGE_BY_DESIGN, f"{visa.value}: no page sentence for {step!r}"
        lowered = step.lower()
        for word in BANNED:
            assert word not in lowered, (visa.value, word, step)


@pytest.mark.parametrize("code", sorted(_IN_REPO))
def test_each_line_is_on_the_saved_page_of_its_code(code: str) -> None:
    page = _page_text(code)
    for step in match_tree._STEPS_BY_VISA[VisaType(code)]:
        if step in _NOT_ON_A_PAGE_BY_DESIGN:
            continue
        assert any(_norm(fragment) in page for fragment in PROOF[step]), f"{code}: {step!r}"


def test_each_code_has_exactly_the_lines_of_its_page() -> None:
    assert set(EXPECTED) == {v.value for v in match_tree._STEPS_BY_VISA}
    for code, wanted in EXPECTED.items():
        steps = match_tree._STEPS_BY_VISA[VisaType(code)]
        names = wanted.split(", ")
        assert len(steps) == len(names), (code, steps)
        for step, name in zip(steps, names, strict=True):
            assert step == LABELS[name] if name in LABELS else step.startswith(name), (code, name, step)


def test_each_family_line_is_on_the_pages_of_its_case() -> None:
    pages = {}
    for path in PORTAL.glob("*.txt"):
        body = path.read_text(encoding="utf-8")
        if found := re.search(r"^E31([A-J]) Visa Keluarga", body, re.MULTILINE):
            pages[found.group(1)] = _norm(body)
    assert "".join(sorted(pages)) == "ABCDEFGHJ"
    steps = match_tree._STEPS_BY_VISA[VisaType.E31]
    for start, letters, sentences in E31_PROOF:
        assert len([s for s in steps if s.startswith(start)]) == 1, start
        for letter in letters:
            for sentence in sentences:
                assert _norm(sentence) in pages[letter], (letter, start, sentence)
    own = [s for s in steps if not any(s.startswith(start) for start, _, _ in E31_PROOF)]
    assert own == [_BANK_2000, _PHOTO, _CV, _ITINERARY]
    assert all("rekening koran 3 bulan".replace(" ", "") in page for page in pages.values())


def test_the_family_lines_say_both_certificates_and_the_papers_of_a_marriage_abroad() -> None:
    steps = match_tree._STEPS_BY_VISA[VisaType.E31]

    def line(start: str) -> str:
        return next(s for s in steps if s.startswith(start))

    assert "child of a mixed marriage: 12 months" in line("Passport valid")
    for start in ("If you join your spouse", "If you are the child of a mixed marriage"):
        assert "married outside Indonesia" in line(start) and "registr" in line(start), start
    for start in ("If you are the child of a mixed marriage", "If you join a parent"):
        assert "birth certificate" in line(start) and "marriage certificate" in line(start), start
    assert "commitment letter" in line("Application letter from your spouse")


def test_the_school_visa_sends_university_students_to_e30b_and_e33e_asks_the_commitment_letter() -> None:
    e30a = match_tree._STEPS_BY_VISA[VisaType.E30A]
    assert [s for s in e30a if "university" in s] == [e30a[0]] and "the visa is E30B" in e30a[0]
    assert any(s.startswith("Commitment letter") for s in match_tree._STEPS_BY_VISA[VisaType.E33E])
    assert not any("ommitment" in s for s in match_tree._STEPS_BY_VISA[VisaType.E33F])


def test_the_proof_table_has_no_line_that_no_list_uses() -> None:
    used = {s for steps in match_tree._STEPS_BY_VISA.values() for s in steps}
    assert set(PROOF) <= used, sorted(set(PROOF) - used)


@pytest.mark.parametrize("visa", sorted(match_tree._STEPS_BY_VISA, key=lambda v: v.value), ids=lambda v: v.value)
def test_passport_line_states_six_whole_months_and_the_twelve_clause_only_where_the_page_has_it(visa) -> None:
    passport = [s for s in match_tree._STEPS_BY_VISA[visa] if s.startswith("Passport valid")]
    assert len(passport) == 1
    line = passport[0]
    assert re.search(r"(?<!\d)6 months", line), line
    assert ("12 months for a travel document that is not a national passport" in line) == (
        visa.value in CODES_WITH_12_MONTHS_ON_THE_PAGE
    ), line
    assert "from entry date" not in line


def test_bank_statement_amount_follows_the_page_of_each_code() -> None:
    def bank(visa: VisaType) -> list[str]:
        return [s for s in match_tree._STEPS_BY_VISA[visa] if s.startswith("Bank statement")]

    for visa in (VisaType.C1, VisaType.D2, VisaType.E23, VisaType.E23_FREELANCE, VisaType.E28A, VisaType.E30A):
        assert "USD 2,000" in bank(visa)[0], visa
    for visa in (VisaType.E31, VisaType.E33E, VisaType.E33F, VisaType.E33G):
        assert "USD 2,000" in bank(visa)[0], visa
    assert "USD 5,000" in bank(VisaType.D12)[0]
    for visa in (VisaType.C2, VisaType.C6, VisaType.C7, VisaType.C7A, VisaType.C7B, VisaType.C18, VisaType.C22A):
        assert bank(visa) and "USD" not in bank(visa)[0], visa
    assert bank(VisaType.B1) == []


def test_ticket_line_is_for_everyone_only_on_b1() -> None:
    assert "Return or onward ticket to another country" in match_tree._STEPS_BY_VISA[VisaType.B1]
    for code in ("C1", "C2", "C6", "C7", "C7A", "C7B", "C18", "C22A", "D2", "D12"):
        visa = VisaType(code)
        tickets = [s for s in match_tree._STEPS_BY_VISA[visa] if "ticket" in s]
        assert tickets == [_TRAVEL_DOC_EXTRA], visa
        assert "only if you are stateless or hold a travel document" in tickets[0]


def test_lines_that_other_tests_and_pages_depend_on_stay_word_for_word() -> None:
    e33e = match_tree._STEPS_BY_VISA[VisaType.E33E]
    assert e33e[0] == "USD 50,000 deposit at a state-owned (BUMN) Indonesian bank, placed within 90 days of arrival"
    assert "Bank proof of salary or income of at least USD 60,000 a year" in match_tree._STEPS_BY_VISA[VisaType.E33G]
    assert any("requires no deposit" in s for s in match_tree._STEPS_BY_VISA[VisaType.E33F])
    assert not any("50,000" in s for s in match_tree._STEPS_BY_VISA[VisaType.E33F])
    for visa in (VisaType.E33E, VisaType.E33F):
        assert "Proof of income or allowance ≥ USD 3,000/month" in " | ".join(match_tree._STEPS_BY_VISA[visa])
    assert len(match_tree._STEPS_BY_VISA[VisaType.E28A]) == 9


def test_e23_asks_the_work_permit_in_the_words_of_the_page_and_the_impresariat_keeps_rptka() -> None:
    e23 = " | ".join(match_tree._STEPS_BY_VISA[VisaType.E23])
    assert "Work permit from the Ministry of Manpower" in e23
    assert "RPTKA" not in e23 and "contract" not in e23.lower() and "certificate" not in e23.lower()
    free = " | ".join(match_tree._STEPS_BY_VISA[VisaType.E23_FREELANCE])
    assert "Bali Zero as impresario company" in free and "RPTKA" in free


def test_c18_has_its_own_list_without_a_work_permit() -> None:
    c18 = " | ".join(match_tree._STEPS_BY_VISA[VisaType.C18]).lower()
    assert "invitation letter for the skill trial" in c18
    assert "work permit" not in c18 and "rptka" not in c18


def test_d12_has_a_passport_line_and_no_pt_pma_plan() -> None:
    d12 = match_tree._STEPS_BY_VISA[VisaType.D12]
    assert d12[0].startswith("Passport valid")
    assert not any("PT PMA" in s or "Investment" in s for s in d12)


def test_no_list_is_empty_and_none_is_another_visas_copy() -> None:
    # C7 and C7B have the same document list on their pages, so C7B is the one allowed twin.
    lists = [tuple(v) for k, v in match_tree._STEPS_BY_VISA.items() if k is not VisaType.C7B]
    assert all(lists) and all(match_tree._STEPS_BY_VISA.values())
    assert len(set(lists)) == len(lists)
