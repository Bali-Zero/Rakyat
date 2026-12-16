"""The price search finds the opening of a PT PMA in the words of the clients, and nothing else changes."""

from __future__ import annotations

import json

import pytest

from backend.services.pricing import pricing_service as pricing
from backend.services.pricing import search_words
from backend.services.pricing.search_words import _closing, asked_for
from backend.services.rag.agentic import wa_package_builder as builder
from backend.services.rag.agentic.reasoning_utils import calculate_evidence_score

NEW_PMA = "New Company (PT PMA)"

# questions of clients, Indonesian and English: the phrase that finds the row
ASKED = {
    "berapa biaya pendirian PT PMA?": "pendirian pt",
    "harga pendirian PT": "pendirian pt",
    "biaya buat PT": "buat pt",
    "harga bikin PT PMA di Bali": "bikin pt",
    "mau mendirikan PT PMA, berapa biayanya": "mendirikan pt",
    "berapa harga pendirian perusahaan asing": "pendirian perusahaan",
    "bikin perusahaan asing di Bali berapa": "bikin perusahaan",
    "harga pembuatan perusahaan": "pembuatan perusahaan",
    "biaya mendirikan perusahaan di Indonesia": "mendirikan perusahaan",
    "berapa jasa pembuatan PT PMA": "pembuatan pt",
    "how much to set up a PT PMA?": "set up a pt",
    "how to open a PT in Bali price": "open a pt",
    "open a foreign owned company in Indonesia price": "open a foreign owned company",
    "how much to open a foreign-owned company in Indonesia": "open a foreign owned company",
    "cost of setting up a foreign company in Bali": "setting up a foreign company",
    "set up a foreign company in Indonesia cost": "set up a foreign company",
    "company formation price Indonesia": "company formation",
    "cost to start a company in Indonesia as a foreigner": "start a company",
    "price to incorporate a PT PMA": "incorporate a pt",
    "how much to register a company in Bali": "register a company",
    "Mereka mau buat PT PMA, berapa?": "buat pt",  # "mereka" is not "merek"
}
# no phrase of ours, or a word that switches them off: the answer of the search without the opening phrases
NOT_ASKED = (
    "berapa biaya buat PT lokal", "biaya pendirian PT PMDN", "biaya pendirian PT non PMA", "biaya pendirian PT non-PMA",
    "biaya bikin PT tanpa modal asing", "pendirian PT bukan PMA", "how much to set up a company without foreign owners",
    "harga buat CV", "how much to set up a CV", "pendirian PT perorangan", "biaya pendirian yayasan",
    "how much to open a company bank account", "biaya buka rekening perusahaan", "harga merek perusahaan",
    "biaya buat PT lalu SPT tahunan", "berapa biaya ubah direktur PT", "biaya perubahan akta pendirian PT",
    "virtual office untuk pendirian PT", "harga alamat perusahaan untuk buat PT", "biaya izin alkohol untuk buat PT",
    "berapa biaya tutup PT PMA", "how much to close my company", "biaya pembubaran perusahaan", "biaya pendirian PT lalu tutup",
    "harga PT PMA", "harga visa turis", "biaya KITAS istri", "biaya buat kitas investor", "biaya buat paspor",
    "biaya pembuatan SIM", "how much to start a business", "harga paspor elektronik", "harga perpanjang visa",
    "biaya SPT tahunan", "berapa biaya daftar PT PMA", "pendaftaran PT", "company", "PT", "buat", "pendirian", "",
)  # fmt: skip
# questions with a phrase for the closing: the closing answers, whatever else they ask
# "buat" here is "for": the question asks for another service, for a company that exists.
FOR_A_COMPANY = (
    "jasa pembukuan buat perusahaan kecil", "KITAS buat PT saya berapa?", "harga KITAS investor buat PT PMA",
    "visa kerja buat perusahaan saya berapa", "harga RPTKA buat PT kami", "konsultasi hukum buat PT",
    "laporan keuangan buat perusahaan", "payroll buat PT berapa", "sewa mobil buat perusahaan",
)  # fmt: skip
# A copy on purpose: the words after which "buat" is "make".
BEFORE_MAKE = (
    "akan bantu berapa biaya biayanya cara harga harganya ingin kalau kalo mau minta mo ongkos pengen pengin pingin proses "
    "rencana tarif tolong total".split()
)  # fmt: skip
CLOSING_AND_OPENING = (
    "biaya tutup PT lalu buka PT PMA baru", "close my PT and set up a company", "biaya tutup perusahaan dan pendirian PT PMA",
    "biaya tutup PT bank dan buat PT PMA", "how much to close my company and open a foreign company",
    "berapa biaya tutup PT PMA", "biaya tutup PT non PMA", "tutup PT dan bikin perusahaan asing",
)  # fmt: skip
# written here too, so that a word that leaves the table is seen
OFF = (
    "tutup nutup menutup penutupan bubar bubarkan membubarkan pembubaran likuidasi close closing closure dissolve "
    "dissolution liquidate liquidation pmdn lokal local domestic cv perorangan perseorangan firma yayasan koperasi non "
    "bukan tanpa tidak not without no bank account rekening trademark merek brand website cabang branch office kantor "
    "virtual spt lkpm pajak tax pesangon severance denda penalt penalty ubah mengubah perubahan ganti mengganti change "
    "amend amendment direktur director alamat address izin license licence lisensi alkohol alcohol halal slhs"
).split()
ENDINGS = ("", "nya", "s", "es", "d", "ed")
# whole words that merely start or contain a word of the table
LOOKALIKES = (
    "mereka",
    "bankrupt",
    "accounting",
    "officer",
    "taxi",
    "nonton",
    "nomor",
    "notaris",
    "cvv",
    "tidaklah",
    "localize",
)


@pytest.fixture(scope="module")
def service() -> pricing.PricingService:
    out = pricing.PricingService()
    assert out.loaded
    return out


def _rows(service, question: str) -> dict[str, dict]:
    found = service.search_service(question).get("results") or {}
    return {key: entry for items in found.values() for key, entry in items.items()}


def _listed(service) -> dict[str, dict]:
    return {key: e for _c, key, e in pricing._iter_service_entries(service.prices["services"])}


def _without_opening(service, question: str) -> str:
    """The whole answer, with its order, of a search that has the closing phrases only."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pricing, "asked_for", _closing)
        return json.dumps(service.search_service(question))


def _sealed(question: str) -> str:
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


@pytest.mark.parametrize(("question", "phrase"), ASKED.items())
def test_the_opening_is_found_with_its_price_and_the_sources_back_it(service, question, phrase):
    rows = _rows(service, question)
    assert [key for key, entry in rows.items() if "asked_as" in entry] == [NEW_PMA]
    entry = rows[NEW_PMA]
    listed = _listed(service)[NEW_PMA]
    assert entry["asked_as"] == phrase
    assert entry["price"] == listed["price"] == "25.000.000 IDR"  # the price of the list, as it is
    assert {k: v for k, v in entry.items() if k not in ("asked_as", "about")} == listed
    text = _sealed(question)
    assert f"{NEW_PMA} (asked as: {phrase}. {listed['description_en']}): {listed['price']}" in text
    source = {"collection": "pricing", "text": text, "score": 1.0}
    assert calculate_evidence_score([source], [text], question) >= 0.3, question


@pytest.mark.parametrize("question", ASKED)
def test_a_phrase_only_adds_the_row_and_nothing_moves(service, question):
    bare = json.loads(_without_opening(service, question)).get("results", {})
    ours = service.search_service(question).get("results", {})
    for category, items in bare.items():
        assert [k for k in ours[category] if k in items] == list(items)
        assert all(ours[category][k] == v for k, v in items.items() if k != NEW_PMA)
    assert {k for c in ours.values() for k in c} - {k for c in bare.values() for k in c} <= {
        NEW_PMA
    }


@pytest.mark.parametrize("question", NOT_ASKED)
def test_any_other_question_gets_the_same_answer_as_before(service, question):
    assert asked_for(pricing._words(question)) == _closing(pricing._words(question))
    assert json.dumps(service.search_service(question)) == _without_opening(service, question)


@pytest.mark.parametrize("question", CLOSING_AND_OPENING)
def test_a_closing_question_keeps_the_answer_of_the_closing(service, question):
    words = pricing._words(question)
    assert asked_for(words) == _closing(words)
    assert json.dumps(service.search_service(question)) == _without_opening(service, question)
    assert NEW_PMA not in {k for k, e in _rows(service, question).items() if "asked_as" in e}


def test_the_name_of_every_row_gets_the_same_answer_as_before(service):
    for key in _listed(service):
        for question in (key, f"berapa harga {key}?", f"how much is {key}"):
            assert json.dumps(service.search_service(question)) == _without_opening(
                service, question
            ), question


@pytest.mark.parametrize("word", OFF)
def test_each_word_that_switches_the_opening_off_has_its_test(word):
    """One by one, wherever it stands, with every ending that is allowed, whatever the phrase."""
    for ending in ENDINGS:
        for question in (
            f"biaya pendirian PT PMA {word}{ending}",
            f"{word}{ending}: how much to set up a PT PMA?",
            f"berapa biaya buat PT {word}{ending} asing",
        ):
            assert NEW_PMA not in asked_for(pricing._words(question)), question


@pytest.mark.parametrize("word", LOOKALIKES)
def test_a_word_that_only_looks_like_one_of_them_switches_nothing_off(word):
    assert not search_words._is_not_an_opening(word)
    assert list(asked_for(pricing._words(f"{word} biaya buat PT PMA"))) == [NEW_PMA]


@pytest.mark.parametrize("phrase", search_words._OPEN_A_PT)
def test_every_phrase_names_a_company_and_finds_the_row(service, phrase):
    assert {"pt", "perusahaan", "company"} & set(phrase.split()) and len(phrase.split()) > 1
    assert [k for k, e in _rows(service, f"harga {phrase}").items() if "asked_as" in e] == [NEW_PMA]
    assert asked_for(f"x{phrase}".split()) == asked_for(f"{phrase}x".split()) == {}


@pytest.mark.parametrize("question", FOR_A_COMPANY)
def test_buat_that_means_for_does_not_ask_for_an_opening(service, question):
    assert asked_for(pricing._words(question)) == {}
    assert json.dumps(service.search_service(question)) == _without_opening(service, question)


def test_buat_is_make_at_the_start_and_after_its_words_only():
    assert search_words._BEFORE_MAKE == set(BEFORE_MAKE)
    for before in ("", *BEFORE_MAKE):
        assert list(asked_for(pricing._words(f"{before} buat PT"))) == [NEW_PMA], before


def test_the_table_holds_no_word_that_is_not_tested_here():
    assert sorted(search_words._NOT_AN_OPENING) == sorted(OFF)
    assert search_words._ENDINGS == ENDINGS
    assert len(search_words._NOT_AN_OPENING) == len(set(search_words._NOT_AN_OPENING))
    assert "pt pma" not in " ".join(
        search_words._OPEN_A_PT
    )  # the kind is a word of the list, not ours


def test_the_row_carries_our_phrase_and_never_the_text_of_the_client(service):
    question = "Someone Private, +62 811 000 000, berapa biaya pendirian PT PMA?"
    assert _rows(service, question)[NEW_PMA]["asked_as"] == "pendirian pt"
    assert not [
        line for line in _sealed(question).splitlines() if "Private" in line or "811" in line
    ]


def test_the_row_exists_and_the_list_is_not_changed(service):
    before = json.dumps(service.prices, sort_keys=True)
    entry = _listed(service)[NEW_PMA]
    assert not pricing._is_internal_service(service, NEW_PMA, entry)
    service.search_service("berapa biaya pendirian PT PMA?")
    assert json.dumps(service.prices, sort_keys=True) == before
