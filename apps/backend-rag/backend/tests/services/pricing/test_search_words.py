"""The price search finds the closing of a company in the words of the clients, and nothing else changes."""

from __future__ import annotations

import copy
import json

import pytest

from backend.services.pricing import pricing_service as pricing
from backend.services.pricing.search_words import SEARCH_WORDS, asked_for
from backend.services.rag.agentic import wa_package_builder as builder
from backend.services.rag.agentic.reasoning_utils import calculate_evidence_score

DISSOLVE, CLOSE_PMA = "Dissolving Company", "Close PMA Company"

# the question, and the rows that must come first, in this order
ASKED = {
    "berapa harga tutup perusahaan?": (DISSOLVE, CLOSE_PMA),
    "Berapa biaya tutup PT saya?": (DISSOLVE, CLOSE_PMA),
    "mau nutup PT, biayanya berapa ya": (DISSOLVE, CLOSE_PMA),
    "biaya likuidasi PT": (DISSOLVE, CLOSE_PMA),
    "biaya pembubaran perusahaan": (DISSOLVE, CLOSE_PMA),
    "how much to close my company?": (DISSOLVE, CLOSE_PMA),
    "how much does it cost to close down my company": (DISSOLVE, CLOSE_PMA),
    "company liquidation price": (DISSOLVE, CLOSE_PMA),
    "cost to dissolve a company": (DISSOLVE, CLOSE_PMA),
    "berapa biaya tutup PT PMA?": (CLOSE_PMA,),
    "biaya penutupan perusahaan asing": (CLOSE_PMA,),
    "how much to close my PT PMA": (CLOSE_PMA,),
    "biaya likuidasi PT PMA": (CLOSE_PMA,),
    "biaya tutup PT PMDN": (DISSOLVE,),
    "harga tutup PT lokal": (DISSOLVE,),
}
# no phrase of ours, or a word that switches the phrases off. Most of them are questions that the reviews of the wider
# table found: they share a word with the closing of a company, or with another service that we sell
NOT_ASKED = (
    "close the company bank account price", "how much to close my company bank account", "tutup rekening perusahaan biaya",
    "biaya tutup PT perorangan", "harga tutup PT perseorangan", "biaya tutup CV", "biaya pembubaran yayasan",
    "biaya penutupan kantor cabang perusahaan", "likuidasi aset harga", "harga jual perusahaan", "jam tutup kantor",
    "berapa biaya pendirian PT?", "berapa biaya pendirian PT PMA?", "biaya pendirian PT perorangan", "harga buka PT baru",
    "how much to open a company bank account?", "how much to register a company trademark?", "harga merek perusahaan",
    "berapa biaya SPT tahunan karyawan?", "biaya SPT tahunan suami istri", "biaya SPT tahunan badan",
    "biaya pajak tahunan mobil", "biaya pajak kendaraan", "biaya surat domisili perusahaan", "biaya mutasi alamat STNK",
    "biaya pembuatan SIM internasional", "harga paspor elektronik", "harga paspor Amerika", "renew my passport price",
    "how much is a police clearance", "how much is a police clearance from Australia?", "berapa biaya pasang AC?",
    "harga kitas istri", "harga visa anak", "biaya visa anak untuk liburan", "harga perpanjang visa", "harga visa bisnis",
    "harga KITAS investor", "harga PT PMA", "company", "PT", "tutup", "",
)  # fmt: skip

# written here too, so that a word that leaves the table is seen
_OTHER_THINGS = (
    "bank account accounts rekening trademark merek brand website cabang branch kantor office "
    "perorangan perseorangan cv yayasan koperasi firma "
)
SWITCHED_OFF_BY = {
    DISSOLVE: _OTHER_THINGS + "pma asing foreign",
    CLOSE_PMA: _OTHER_THINGS + "pmdn lokal local",
}


@pytest.fixture(scope="module")
def service() -> pricing.PricingService:
    out = pricing.PricingService()
    assert out.loaded
    return out


def _rows(service, question: str) -> list[tuple[str, dict]]:
    found = service.search_service(question).get("results") or {}
    return [(key, entry) for items in found.values() for key, entry in items.items()]


def _tops(service, question: str) -> list[tuple[str, bool]]:
    """The first row of each category, in the order of the answer, and whether a phrase of ours found it."""
    found = service.search_service(question).get("results") or {}
    tops = [next(iter(items.items())) for items in found.values()]
    return [(key, "asked_as" in entry) for key, entry in tops]


def _same_as_without_the_table(service, question: str) -> bool:
    """The whole answer, with its order, against the one of a search that has no phrases."""
    ours = json.dumps(service.search_service(question))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pricing, "asked_for", lambda _question: {})
        return ours == json.dumps(service.search_service(question))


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
def test_the_closing_comes_first_and_the_sources_back_it(service, question, first):
    """The answer is grouped by category: those of the two rows come first, and each starts with its row."""
    tops = _tops(service, question)
    assert tops[: len(first)] == [(key, True) for key in first]
    assert [key for key, entry in _rows(service, question) if "asked_as" in entry] == list(first)
    text = _sealed(question)
    source = {"collection": "pricing", "text": text, "score": 1.0}
    assert calculate_evidence_score([source], [text], question) >= 0.3, question


@pytest.mark.parametrize("question", NOT_ASKED)
def test_any_other_question_gets_the_same_answer_as_before(service, question):
    assert _same_as_without_the_table(service, question)


def test_the_name_of_every_row_gets_the_same_answer_as_before(service):
    """ "Close PMA Company" and "Dissolving Company" too: their own names are not phrases of ours."""
    for _category, key, entry in pricing._iter_service_entries(service.prices["services"]):
        for question in (key, f"berapa harga {entry.get('name') or key}?"):
            assert _same_as_without_the_table(service, question), question


@pytest.mark.parametrize(
    ("key", "word"), [(k, w) for k, words in SWITCHED_OFF_BY.items() for w in words.split()]
)
def test_each_word_that_switches_the_phrases_off_does_it(service, key, word):
    """One by one, wherever it stands in the question (found by a reviewer: the table alone does not prove its use)."""
    for question in (f"biaya tutup PT {word}", f"{word}: how much to close my company?"):
        assert key not in asked_for(pricing._words(question))
        assert "asked_as" not in dict(_rows(service, question)).get(key, {})


def test_no_other_word_switches_the_phrases_off():
    assert {key: others for key, (_phrases, others) in SEARCH_WORDS.items()} == {
        key: set(words.split()) for key, words in SWITCHED_OFF_BY.items()
    }


@pytest.mark.parametrize(
    "phrase", sorted({p for phrases, _others in SEARCH_WORDS.values() for p in phrases})
)
def test_every_phrase_names_a_company_and_finds_both_rows(service, phrase):
    assert {"pt", "perusahaan", "company"} & set(phrase.split()) and len(phrase.split()) > 1
    assert _tops(service, f"harga {phrase}")[:2] == [(DISSOLVE, True), (CLOSE_PMA, True)]
    assert asked_for(f"x{phrase}".split()) == asked_for(f"{phrase}x".split()) == {}


def test_only_the_rows_asked_for_move(service):
    """ "harga tutup PT PMA" finds other rows by "PMA": they stay, behind, in the order of the list."""
    question = "harga tutup PT PMA"
    keys = [key for key, _entry in _rows(service, question)]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pricing, "asked_for", lambda _question: {})
        before = [key for key, _entry in _rows(service, question)]
    assert before.index(CLOSE_PMA) > 0 and len(before) > 2
    assert keys[0] == CLOSE_PMA and sorted(keys) == sorted(before)
    order = [key for _c, key, _e in pricing._iter_service_entries(service.prices["services"])]
    category = {key: c for c, key, _e in pricing._iter_service_entries(service.prices["services"])}
    rest = [key for key in keys if category[key] != category[CLOSE_PMA]]
    assert rest == sorted(rest, key=order.index)


def test_the_row_carries_our_phrase_and_never_the_text_of_the_client(service):
    question = "Someone Private, +62 811 000 000, berapa harga tutup perusahaan?"
    carried = [entry["asked_as"] for _key, entry in _rows(service, question) if "asked_as" in entry]
    assert carried == ["tutup perusahaan"] * 2
    lines = _sealed(question).splitlines()
    assert "Dissolving Company (asked as: tutup perusahaan): 13.000.000 IDR" in lines
    assert not [line for line in lines if "Private" in line or "811" in line]


def test_the_question_was_refused_because_the_name_does_not_hold_its_words():
    question = "berapa harga tutup perusahaan?"
    text = _sealed(question)
    bare = text.replace(" (asked as: tutup perusahaan)", "")
    assert bare != text
    for shown, low, high in ((text, 0.3, 1.0), (bare, 0.0, 0.29)):
        source = {"collection": "pricing", "text": shown, "score": 1.0}
        assert low <= calculate_evidence_score([source], [shown], question) <= high


def test_the_rows_exist_and_the_list_is_not_changed(service):
    before = copy.deepcopy(service.prices)
    entries = {key: e for _c, key, e in pricing._iter_service_entries(before["services"])}
    for key in SEARCH_WORDS:
        assert not pricing._is_internal_service(service, key, entries[key]), key
    for key, entry in _rows(service, "berapa harga tutup perusahaan?"):
        assert {k: v for k, v in entry.items() if k != "asked_as"} == entries[key]
    assert service.prices == before
