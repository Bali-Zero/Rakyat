"""Clients ask for our services in Indonesian and in plain English; the price list names them in its own words.

Measured on 2026-12-16: "berapa harga tutup perusahaan?" found no row, "pendirian PT" found the Investor KITAS first,
and "police clearance" found the right row but the judge of the sources, who reads names and prices, refused it.
"""

import copy
import hashlib
import json

import pytest

from backend.services.pricing import pricing_service as pricing
from backend.services.pricing import search_words
from backend.services.pricing.search_words import SEARCH_WORDS, words_for
from backend.services.rag.agentic import wa_package_builder as builder
from backend.services.rag.agentic.reasoning_utils import calculate_evidence_score

# the question, the rows that must come first
ASKED = {
    "berapa harga tutup perusahaan?": ("Dissolving Company", "Close PMA Company"),
    "berapa biaya penutupan PT PMA?": ("Close PMA Company",),
    "how much to close my company?": ("Dissolving Company",),
    "harga pembubaran perusahaan": ("Dissolving Company", "Close PMA Company"),
    "berapa harga pendirian PT?": ("New Company (PT PMA)",),
    "biaya bikin perusahaan di Bali": ("New Company (PT PMA)",),
    "how much to set up a company": ("New Company (PT PMA)",),
    "berapa biaya ganti direktur?": ("Akta Perubahan (Revision Company)",),
    "biaya ganti direktur PT PMA": ("Akta Perubahan (Revision Company)",),
    "how much to open a PT PMA?": ("New Company (PT PMA)",),
    "biaya likuidasi PT PMA": ("Close PMA Company", "Dissolving Company"),
    "berapa harga KITAS investor untuk PT PMA?": ("Investor KITAS 2 Years (Altus/Onshore)",),
    "extend KITAS price": ("Working KITAS (Extend)", "Investor KITAS 2 Years (Extend)"),
    "biaya pindah alamat di KITAS": ("Mutation Address", "Mutation Address 2 Kanim"),
    "biaya ganti paspor di KITAS": ("Mutation Passport",),
    "harga ganti paspor": ("Passport 5 Years", "Passport 10 Years"),
    "harga perpanjangan paspor": ("Passport 5 Years", "Passport 10 Years"),
    "berapa harga izin kerja?": ("Working KITAS (Altus/Onshore)", "Working KITAS (Offshore)"),
    "berapa harga kitas istri?": ("Spouse 1 Year (Altus/Onshore)", "Spouse 1 Year (Offshore)"),
    "how much is a KITAS for my wife?": (
        "Spouse 1 Year (Altus/Onshore)",
        "Spouse 1 Year (Offshore)",
    ),
    "kitas untuk suami berapa?": ("Spouse 1 Year (Altus/Onshore)", "Spouse 1 Year (Offshore)"),
    "harga kitas anak": ("Dependent 1 Year (Altus/Onshore)", "Dependent 1 Year (Offshore)"),
    "harga kitas pensiun": ("E33F Second Home Senior (1 Year, Offshore)",),
    "berapa harga visa turis?": ("A1 Visa-Free Tourism", "B1 Visa on Arrival (VOA)"),
    "harga visa bisnis": ("C2 Business",),
    "harga visa pelajar": ("E30A Education Visa (1 Year)",),
    "harga visa mahasiswa": ("E30B Higher Education (1 Year)", "E30B Higher Education (2 Years)"),
    "berapa harga perpanjangan visa?": ("B1 Visa on Arrival Extension", "C1 Tourism Extension"),
    "harga perpanjangan kitas istri": ("Spouse 1 Year (Extend)", "Spouse 2 Years (Extend)"),
    "harga perpanjang KITAS saya": ("Working KITAS (Extend)", "Investor KITAS 2 Years (Extend)"),
    "biaya lapor pajak bulanan": ("monthly_tax_basic::Tier 0-50",),
    "harga paspor elektronik": ("Electronic Passport 5 Years", "Electronic Passport 10 Years"),
    "berapa biaya paspor elektronik 10 tahun?": ("Electronic Passport 10 Years",),
    "biaya perpanjang paspor elektronik": ("Electronic Passport 5 Years",),
    "SPT tahunan pribadi berapa?": ("Annual Tax Personal", "Annual Tax Personal (additional)"),
    "biaya SPT tahunan badan": ("Annual Tax Company",),
    "biaya SPT tahunan": ("Annual Tax Company", "Annual Tax Personal"),
    "harga surat kelakuan baik": ("SKCK",),
    "how much is a police clearance": ("SKCK",),
    "harga sertifikat halal": ("Halal Certificate",),
}
# none of this is our business, or the list has no row for it: our words must not lead to a row. The first lines share a
# word with a phrase of ours (found by the first reviewer: "pasang AC" met "pasangan" and got the price of a spouse KITAS)
NOT_OURS = (
    "berapa biaya pasang AC?", "harga pasangan sepatu", "how much is my wife ticket?", "tiket untuk istri saya berapa?",
    "berapa biaya perpanjangan kontrak rumah?", "harga perpanjang domain", "harga paspor Amerika", "sarung paspor harga",
    "berapa harga software akuntansi buat PT saya?", "harga laptop buat perusahaan", "harga sekolah anak saya",
    "student discount price", "harga wisata Nusa Penida", "tourist map price", "quanto costa una SIM a Bali?",
    "harga kartu sim", "likuidasi aset harga", "biaya pindah alamat rumah", "biaya domisili email",
    "harga merek dagang", "trademark price", "biaya izin restoran", "biaya PBG", "harga penerjemah tersumpah",
    "apostille cost", "biaya menikah di Bali", "biaya akta nikah", "biaya surat kuasa", "price wedding planner",
    "biaya buka rekening bank", "harga sewa kantor", "biaya perjanjian sewa",
    "biaya pembuatan SIM internasional", "biaya mutasi alamat STNK", "biaya pajak tahunan mobil",
    "biaya pajak kendaraan", "biaya surat domisili perusahaan", "berapa biaya pendirian PT perorangan?",
    "biaya bikin PT lokal", "harga tutup PT perorangan", "how much to open a company bank account?",
    "how much to register a company trademark?", "close the company bank account price",
    "how much is a police clearance from Australia?",
)  # fmt: skip
# what a phrase must name, by the category of the rows it finds: one word alone never says which service is meant
OBJECTS = {
    "single_entry_visas": {"visa"},
    "multiple_entry_visas": {"visa"},
    "kitas_permits": {"visa", "kitas", "kerja", "work"},
    "company_services": {
        "pt",
        "perusahaan",
        "company",
        "direktur",
        "direksi",
        "director",
        "directors",
        "halal",
    },
    "consultant_services": {"pt", "perusahaan", "company"},
    "other_process": {"paspor", "kitas", "kitap", "surat", "police"},
    "tax_accounting": {"pajak", "spt", "tax"},
}


@pytest.fixture(scope="module")
def service() -> pricing.PricingService:
    out = pricing.PricingService()
    assert out.loaded
    return out


def _rows(service, question: str) -> list[tuple[str, dict]]:
    found = service.search_service(question).get("results") or {}
    return [(key, entry) for items in found.values() for key, entry in items.items()]


def _sealed(question: str) -> str:
    """What the judge of the sources and the writer read: the price text of the sealed package."""
    package = builder.seal_evidence(
        builder.PublicEvidence(builder.QueryDomain.GENERAL, [], False),
        user_query=question,
        history=[],
        thread_epoch=0,
        dlp=False,
        conversation_style=None,
    )
    texts = [c["text"] for c in package.chunks if c["collection"] == "pricing"]
    return texts[0] if texts else ""


@pytest.mark.parametrize(("question", "first"), ASKED.items())
def test_the_service_asked_for_comes_first_and_the_sources_back_it(service, question, first):
    assert tuple(key for key, _entry in _rows(service, question))[: len(first)] == first
    text = _sealed(question)
    source = {"collection": "pricing", "text": text, "score": 1.0}
    assert calculate_evidence_score([source], [text], question) >= 0.3, question


def test_the_question_that_was_refused_now_passes_with_the_word_that_found_the_row():
    question = "how much is a police clearance"
    text = _sealed(question)
    (line,) = [row for row in text.splitlines() if row.startswith("SKCK")]
    assert line.startswith("SKCK (asked as: police clearance): ")
    for shown, low, high in (
        (text, 0.6, 1.0),
        (text.replace(" (asked as: police clearance)", ""), 0.0, 0.1),
    ):
        source = {"collection": "pricing", "text": shown, "score": 1.0}
        assert low <= calculate_evidence_score([source], [shown], question) <= high


def test_a_row_that_shows_its_key_shows_the_word_too():
    (line,) = [
        row
        for row in _sealed("biaya lapor pajak bulanan").splitlines()
        if "basic::Tier 0-50" in row
    ]
    assert (
        "(also listed as: monthly_tax_basic::Tier 0-50) (asked as: lapor pajak bulanan): " in line
    )


@pytest.mark.parametrize("question", NOT_OURS)
def test_a_question_about_something_else_gets_no_words(service, question):
    assert not [key for key, entry in _rows(service, question) if "asked_as" in entry]


def test_every_phrase_names_the_service_with_its_object(service):
    category = {key: c for c, key, _e in pricing._iter_service_entries(service.prices["services"])}
    for phrases, keys in SEARCH_WORDS:
        for phrase in phrases:
            words = set(phrase.split())
            assert len(words) > 1, phrase
            for key in keys:
                assert words & OBJECTS[category[key]], (phrase, key)


def test_the_table_is_the_one_that_was_read():
    """No rule can tell "pajak kendaraan" from "pajak tahunan perusahaan" (found by the first reviewer): a person reads
    each phrase against its rows, and against what else clients ask with the same words. Then this value changes."""
    table = json.dumps([SEARCH_WORDS, {k: sorted(v) for k, v in search_words._UNLESS.items()}])
    assert hashlib.sha256(table.encode()).hexdigest()[:16] == "11fdaa09587d8f50"


def test_every_row_that_has_words_is_in_the_list_and_can_be_shown(service):
    entries = {
        key: entry for _c, key, entry in pricing._iter_service_entries(service.prices["services"])
    }
    for words, keys in SEARCH_WORDS:
        assert words and keys
        for key in keys:
            assert key in entries, key
            assert not pricing._is_internal_service(service, key, entries[key]), key
    for key in entries:
        assert len(words_for(key)) == len(set(words_for(key))), key


def test_every_word_finds_its_rows(service):
    """A word that is all noise, or that no question can hold, would be dead text."""
    for words, keys in SEARCH_WORDS:
        for word in words:
            found = {key.split("::")[-1] for key, _entry in _rows(service, f"harga {word}")}
            assert found.issuperset(keys), word


def test_the_row_carries_our_words_and_never_the_words_of_the_client(service):
    rows = _rows(service, "Someone Private, +62 811 000 000, berapa harga tutup perusahaan?")
    ours = {word for words, _keys in SEARCH_WORDS for word in words}
    carried = [word for _key, entry in rows for word in entry.get("asked_as", [])]
    assert carried == ["tutup perusahaan"] * 2 and ours.issuperset(carried)


def test_a_phrase_that_is_in_the_name_is_not_repeated(service):
    rows = dict(_rows(service, "extend KITAS price"))
    assert "asked_as" not in rows["Working KITAS (Extend)"]
    assert "asked_as" in dict(_rows(service, "perpanjang KITAS harga"))["Working KITAS (Extend)"]


def test_the_list_itself_is_not_changed(service):
    before = copy.deepcopy(service.prices)
    entries = {key: entry for _c, key, entry in pricing._iter_service_entries(before["services"])}
    rows = _rows(service, "berapa harga tutup perusahaan?")
    assert rows
    for key, entry in rows:
        assert {k: v for k, v in entry.items() if k != "asked_as"} == entries[key]
    assert service.prices == before


def test_the_rows_that_answer_more_of_the_question_come_first(service):
    """By category and inside each: here the general rows of the first category are behind the two of the spouse."""
    found = service.search_service("harga perpanjangan kitas istri")["results"]
    assert next(iter(found)) == "kitas_permits"
    keys = list(found["kitas_permits"])
    assert set(keys[:2]) == {"Spouse 1 Year (Extend)", "Spouse 2 Years (Extend)"}
    assert keys.index("Working KITAS (Offshore)") > keys.index("Working KITAS (Extend)")


def test_rows_with_the_same_score_keep_the_order_of_the_list(service):
    order = [key for _c, key, _e in pricing._iter_service_entries(service.prices["services"])]
    keys = [key for key, _entry in _rows(service, "harga SKTT SKCK")]
    assert keys == sorted(keys, key=order.index) and len(keys) == 2


def test_the_longest_question_is_sealed_whole():
    """Every word of ours and every name at once: nothing is cut on the way to the judge (found by a signer)."""
    service = pricing.PricingService()
    names = [
        f"{k} {e.get('name') or k}"
        for _c, k, e in pricing._iter_service_entries(service.prices["services"])
    ]
    question = " ".join([w for words, _keys in SEARCH_WORDS for w in words] + names)
    block = builder._sanitize_pricing_block(service.search_service(question))
    shown = [
        (key, entry) for items in block["results"].values() for key, entry in items.items()
        if entry.get("price") or entry.get("tier_range")
    ]  # fmt: skip
    text = _sealed(question)
    for key, entry in shown:
        price = entry.get("price") or " - ".join(entry["tier_range"])
        assert f"{pricing.searchable_name(key, entry)}: {price}" in text.splitlines(), key
    # about 4,000 tokens for a question that nobody asks: when the phrases outgrow this, a person decides
    assert len(shown) > 120 and len(text) < 17000
