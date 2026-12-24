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
    "how much do you charge to set up a company?": "set up a company",
    "bisa bantu saya bikin perusahaan, berapa biayanya?": "bikin perusahaan",
    "Saya mau membuat PT PMA, berapa?": "membuat pt",
    "apakah bisa buka PT di Bali, berapa biayanya?": "buka pt",
    "Halo kak, mau tanya harga buka PT di Canggu": "buka pt",
    "Hi, how much is it to open a company in Bali? Thank you": "open a company",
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
    "Berapa biaya mendirikan perusahaan di AS?", "berapa harga buka perusahaan di AS?", "Jasa pendirian perusahaan di AS berapa?",
    "Kalau saya mau buka perusahaan di AS, berapa biayanya?", "biaya bikin perusahaan AS berapa?", "harga bikin PT di AS",
    "Mau bikin perusahaan asing di Bali, min berapa kak?",
    "Halo kak selamat pagi saya mau tanya info kisaran biaya pendirian perusahaan asing di Bali untuk pembukuan",
)  # fmt: skip
# a phrase of ours beside another service, another kind of company or a company that exists: not an opening
ANOTHER_THING = (
    "biaya pembukuan setelah pendirian perusahaan", "How much is bookkeeping after company formation?",
    "berapa biaya pendirian perusahaan dalam negeri?", "How much to register a company for payroll?",
    "Biaya mendirikan perusahaan dengan semua pemegang saham WNI berapa?", "harga visa untuk orang yang mendirikan perusahaan",
    "how much is the investor KITAS if I set up a company", "harga buka PT dan KITAS investor",
    "I work for a company formation agency, how much is a visa", "berapa biaya pendirian perusahaan dan pajak tahunan?",
    "can I open a company in Bali?", "can foreigner open a company in Bali", "apakah saya bisa mendirikan PT", "bisa buka PT",
    "cara buka PT", "proses pendirian PT", "berapa cara mendirikan perusahaan?", "berapa proses pendirian PT", "how to set up a company in Bali", "what is a company formation", "info buka PT",
    "how much does it cost to set up a company in the US", "company formation price in the us", "mereka buka PT",
    "berapa orang untuk buka PT", "Berapa modal pendirian perusahaan asing?", "Halo kak, saya baru buka PT di Bali, berapa biayanya?",
    "Kami baru mendirikan perusahaan, berapa biayanya?", "Mereka kasih harga berapa untuk pendirian perusahaan?",
    "Berapa biaya mereka buka PT?", "Is it a good price to open a company?", "modal buat perusahaan asing berapa?", "berapa modal untuk bikin PT",
    "How much do I need to open a company in Bali?", "berapa lama pendirian PT", "harga konsultasi sebelum buka PT", "how much to set up a company in Singapore", "sewa kantor untuk buka PT berapa",
)  # fmt: skip
# "buat" is "for" and "make": no question with it changes, also when it is "make".
BUAT = (
    "biaya buat PT", "Mau buat PT PMA, berapa biayanya?", "bisa bantu saya buat perusahaan, berapa biayanya?",
    "Bisa bantu buat perusahaan asing kami, berapa biayanya?", "Berapa harganya, bisa bantu buat perusahaan asing kami?",
    "biaya untuk buat PT di Bali", "Mau langsung buat PT PMA, berapa biayanya?", "mereka buat PT PMA berapa",
    "jasa pembukuan buat perusahaan kecil", "KITAS buat PT saya berapa?", "harga KITAS investor buat PT PMA",
    "visa kerja buat perusahaan saya berapa", "harga RPTKA buat PT kami", "konsultasi hukum buat PT",
    "laporan keuangan buat perusahaan", "payroll buat PT berapa", "sewa mobil buat perusahaan",
    "Jasa pembukuan, berapa harganya buat perusahaan?", "Pembukuan bulanan berapa biayanya buat perusahaan kecil?",
    "KITAS kerja berapa harganya buat perusahaan saya?", "berapa harganya buat perusahaan?", "biayanya buat PT berapa",
    "Berapa harganya ya buat perusahaan?", "Berapa biayanya sih buat perusahaan?", "kalau buat perusahaan berapa?",
    "buat perusahaan berapa?", "harga buat perusahaan", "biaya buat perusahaan berapa ya", "harga buat PT berapa",
    "berapa ya kak buat PT", "mau buat PT saya berapa", "berapa buat perusahaan", "jasa buat perusahaan", "harga buat perusahaan saya", "biaya buat PT kami",
)  # fmt: skip
# written here too, so that a phrase or a word that leaves or enters the code is seen
PHRASES = (
    "pendirian pt", "pendirian perusahaan", "mendirikan pt", "mendirikan perusahaan", "dirikan pt",
    "dirikan perusahaan", "membuat pt", "membuat perusahaan", "bikin pt",
    "bikin perusahaan", "pembuatan pt", "pembuatan perusahaan", "buka pt", "membuka pt", "buka perusahaan",
    "membuka perusahaan", "set up a pt", "set up my pt", "set up a company", "set up my company",
    "set up a foreign company", "setting up a company", "setting up a pt", "setting up a foreign company",
    "open a pt", "open a company", "open a foreign company", "open a foreign owned company", "start a company",
    "start a pt", "register a pt", "register a company", "incorporate a pt", "incorporate a company",
    "company formation", "company incorporation", "company setup", "form a company", "pt formation",
    "pt incorporation", "pt setup",
)  # fmt: skip
BESIDE = (
    "a admin afternoon akan aku an apakah are asing bali bantu bapak berapa biaya biayanya bisa boleh brp bu can "
    "canggu charge company cost costs could denpasar di do does dong estimasi evening fee for foreign foreigner "
    "foreigners hai halo harga harganya hello help here hi how i ibu if in indonesia info ingin is it jakarta "
    "jasa jika kak kalau kalo kami kasih kisaran kita know kuta langsung like lombok malam mas mau mbak me minta "
    "mo morning much my new nih of ongkos owned pagi pak pengen pengin perusahaan pingin please pma price prices "
    "pricing pt rencana s sanur saya selamat seminyak siang sih sore tahu tanya tarif tau terima thank thanks the "
    "to tolong total ubud untuk want we what will would ya you your"
).split()
# questions with a phrase for the closing: the closing answers, whatever else they ask
CLOSING_AND_OPENING = (
    "biaya tutup PT lalu buka PT PMA baru", "close my PT and set up a company", "biaya tutup perusahaan dan pendirian PT PMA",
    "biaya tutup PT bank dan buat PT PMA", "how much to close my company and open a foreign company",
    "berapa biaya tutup PT PMA", "biaya tutup PT non PMA", "tutup PT dan bikin perusahaan asing",
)  # fmt: skip
# a sample of the words that are not harmless: whatever is not in the list behaves like them
OFF = (
    "tutup close pmdn lokal local domestic cv perorangan yayasan koperasi non bukan tanpa tidak not without no bank account "
    "rekening trademark merek website cabang branch office kantor virtual spt pajak tax denda ubah perubahan ganti change "
    "direktur director alamat address izin license alkohol halal pembukuan bookkeeping payroll kitas visa setelah after "
    "wni negeri lalu dan and or atau kecil modal capital need butuh lama us orang buat cara proses baru mereka good as min xyz"
).split()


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
def test_a_word_that_is_not_harmless_switches_the_opening_off(word):
    for question in (
        f"biaya pendirian PT PMA {word}",
        f"{word}: how much to set up a PT PMA?",
        f"berapa biaya bikin PT {word} asing",
    ):
        assert NEW_PMA not in asked_for(pricing._words(question)), question


def test_as_counts_only_as_the_english_as_a_or_as_an():
    """In Indonesian "AS" is the United States: only "as a" and "as an" leave the opening on."""
    for question in (
        "how much to set up a company in Bali as a foreigner",
        "As a foreigner, berapa biaya pendirian PT?",
        "how much is it as a foreigner to set up a company",
    ):
        assert list(asked_for(pricing._words(question))) == [NEW_PMA], question
    for question in (
        "Berapa biaya mendirikan perusahaan di AS?",
        "biaya bikin perusahaan AS berapa?",
        "harga bikin PT di AS",
        "berapa biaya pendirian PT as",
        "as biaya pendirian PT",
        "how much to set up a company as",
    ):
        assert asked_for(pricing._words(question)) == {}, question
    assert search_words._beside(["as", "an", "pt"], 2, 3) and search_words._beside(
        ["as", "a", "pt"], 2, 3
    )
    assert not search_words._beside(["as", "pt"], 1, 2) and not search_words._beside(
        ["pt", "as"], 0, 1
    )


@pytest.mark.parametrize("word", BESIDE)
def test_a_harmless_word_leaves_the_opening_on(word):
    assert list(asked_for(pricing._words(f"{word} biaya pendirian PT"))) == [NEW_PMA]
    assert list(asked_for(pricing._words(f"company formation price {word}"))) == [NEW_PMA]


@pytest.mark.parametrize("phrase", PHRASES)
def test_every_phrase_names_a_company_and_finds_the_row(service, phrase):
    assert {"pt", "perusahaan", "company"} & set(phrase.split()) and len(phrase.split()) > 1
    assert "buat" not in phrase.split()
    assert [k for k, e in _rows(service, f"harga {phrase}").items() if "asked_as" in e] == [NEW_PMA]
    assert asked_for(f"harga mau x{phrase}".split()) == {}
    assert asked_for(f"harga mau {phrase}x".split()) == {}


@pytest.mark.parametrize("question", ANOTHER_THING)
def test_a_phrase_beside_another_thing_does_not_ask_for_an_opening(service, question):
    assert asked_for(pricing._words(question)) == {}
    assert json.dumps(service.search_service(question)) == _without_opening(service, question)


@pytest.mark.parametrize("question", BUAT)
def test_a_question_with_buat_gets_the_same_answer_as_before(service, question):
    assert asked_for(pricing._words(question)) == {}
    assert json.dumps(service.search_service(question)) == _without_opening(service, question)


def test_only_a_question_for_a_price_asks_for_an_opening():
    price = "harga harganya biaya biayanya berapa brp ongkos tarif fee price prices pricing cost costs much".split()
    assert sorted(search_words._PRICE) == sorted(price) and set(price) <= set(BESIDE)
    for word in BESIDE:
        found = asked_for(pricing._words(f"{word} pendirian PT"))
        assert list(found) == ([NEW_PMA] if word in price else []), word


def test_the_code_holds_the_phrases_and_the_words_that_are_tested_here():
    assert sorted(search_words._OPEN_A_PT) == sorted(PHRASES)
    assert sorted(search_words._BESIDE_AN_OPENING) == sorted(BESIDE)
    assert "pt pma" not in " ".join(PHRASES)  # the kind is a word of the list, not ours


def test_the_row_carries_our_phrase_and_never_the_text_of_the_client(service):
    question = "Halo mbak, berapa biaya pendirian PT PMA?"
    assert _rows(service, question)[NEW_PMA]["asked_as"] == "pendirian pt"
    assert "mbak" not in _sealed(question).lower()
    private = "Someone Private, +62 811 000 000, berapa biaya pendirian PT PMA?"
    assert not [x for x in _sealed(private).splitlines() if "Private" in x or "811" in x]


def test_the_row_exists_and_the_list_is_not_changed(service):
    before = json.dumps(service.prices, sort_keys=True)
    entry = _listed(service)[NEW_PMA]
    assert not pricing._is_internal_service(service, NEW_PMA, entry)
    service.search_service("berapa biaya pendirian PT PMA?")
    assert json.dumps(service.prices, sort_keys=True) == before
