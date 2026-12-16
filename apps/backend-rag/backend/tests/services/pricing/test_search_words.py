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

# the question, and the rows that a phrase of ours finds, in the order of the list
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
    "How much to close my non-trading company?", "biaya tutup PT tanpa bank", "biaya tutup PT perorangannya",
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
    "bank account accounts rekening trademark merek brand website cabang branch office "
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


def _in_the_order_of_the_list(service, question: str) -> bool:
    """As the search always answered. The two blocks of tax tiers share their names, so they are left out."""
    order = [key for _c, key, _e in pricing._iter_service_entries(service.prices["services"])]
    places = [order.index(key) for key, _entry in _rows(service, question) if "::" not in key]
    return places == sorted(places)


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


@pytest.mark.parametrize(("question", "found"), ASKED.items())
def test_the_closing_is_found_and_the_sources_back_it(service, question, found):
    rows = _rows(service, question)
    assert tuple(key for key, entry in rows if "asked_as" in entry) == found
    assert _in_the_order_of_the_list(service, question)
    text = _sealed(question)
    source = {"collection": "pricing", "text": text, "score": 1.0}
    assert calculate_evidence_score([source], [text], question) >= 0.3, question


@pytest.mark.parametrize("question", ASKED)
def test_a_phrase_only_adds(service, question):
    """What the search found without the table is all there, in the same places, with the same prices."""
    bare = [(key, {k: v for k, v in entry.items() if k not in ("asked_as", "about")})
            for key, entry in _rows(service, question)]  # fmt: skip
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pricing, "asked_for", lambda _question: {})
        before = _rows(service, question)
    assert [row for row in bare if row in before] == before
    assert {key for key, _entry in bare} - {key for key, _entry in before} <= set(SEARCH_WORDS)


@pytest.mark.parametrize("question", NOT_ASKED)
def test_any_other_question_gets_the_same_answer_as_before(service, question):
    assert _same_as_without_the_table(service, question)
    assert _in_the_order_of_the_list(service, question)


def test_the_name_of_every_row_gets_the_same_answer_as_before(service):
    """ "Close PMA Company" and "Dissolving Company" too: their own names are not phrases of ours."""
    for _category, key, entry in pricing._iter_service_entries(service.prices["services"]):
        for question in (key, f"berapa harga {entry.get('name') or key}?"):
            assert _same_as_without_the_table(service, question), question
            assert _in_the_order_of_the_list(service, question), question


@pytest.mark.parametrize(
    ("key", "word"), [(k, w) for k, words in SWITCHED_OFF_BY.items() for w in words.split()]
)
def test_each_word_that_switches_the_phrases_off_does_it(service, key, word):
    """One by one, wherever it stands in the question (found by a reviewer: the table alone does not prove its use)."""
    for question in (
        f"biaya tutup PT {word}",
        f"biaya tutup PT {word}nya",
        f"{word}: how much to close my company?",
        f"biaya tutup PT tanpa {word}",
    ):
        assert key not in asked_for(pricing._words(question)), question
        assert "asked_as" not in dict(_rows(service, question)).get(key, {}), question
        if word in _OTHER_THINGS.split():
            assert _same_as_without_the_table(service, question), question


def test_no_other_word_switches_the_phrases_off():
    assert {key: others for key, (_phrases, others) in SEARCH_WORDS.items()} == {
        key: set(words.split()) for key, words in SWITCHED_OFF_BY.items()
    }


@pytest.mark.parametrize(
    "phrase", sorted({p for phrases, _others in SEARCH_WORDS.values() for p in phrases})
)
def test_every_phrase_names_a_company_and_finds_both_rows(service, phrase):
    assert {"pt", "perusahaan", "company"} & set(phrase.split()) and len(phrase.split()) > 1
    found = [key for key, entry in _rows(service, f"harga {phrase}") if "asked_as" in entry]
    assert found == [DISSOLVE, CLOSE_PMA]
    assert asked_for(f"x{phrase}".split()) == asked_for(f"{phrase}x".split()) == {}


def test_the_row_carries_our_phrase_and_never_the_text_of_the_client(service):
    question = "Someone Private, +62 811 000 000, berapa harga tutup perusahaan?"
    carried = [entry["asked_as"] for _key, entry in _rows(service, question) if "asked_as" in entry]
    assert carried == ["tutup perusahaan"] * 2
    lines = _sealed(question).splitlines()
    assert not [line for line in lines if "Private" in line or "811" in line]


def test_the_two_prices_can_be_told_apart(service):
    """Each line says what the list says about the row: one is for a PT PMA (found by a reviewer)."""
    lines = _sealed("berapa harga tutup perusahaan?").splitlines()[1:]
    entries = {key: e for _c, key, e in pricing._iter_service_entries(service.prices["services"])}
    assert len(lines) == 2
    for line, key in zip(lines, (DISSOLVE, CLOSE_PMA), strict=True):
        entry = entries[key]
        price = entry["price"] or " - ".join(entry["tier_range"])
        assert line == f"{key} (asked as: tutup perusahaan. {entry['description_en']}): {price}"
    assert "an existing Indonesian limited company" in lines[0] and "foreign-owned" not in lines[0]
    assert "foreign-owned limited company (PT PMA)" in lines[1]


def test_only_a_row_that_a_phrase_found_carries_its_description(service):
    """The descriptions of the other rows would triple the text of the sources."""
    for question, described in (("harga PT PMA", set()), ("harga tutup PT PMA", {CLOSE_PMA})):
        block = builder._sanitize_pricing_block(service.search_service(question))
        rows = {key: entry for items in block["results"].values() for key, entry in items.items()}
        assert len(rows) > 2 and CLOSE_PMA in rows
        assert {key for key, entry in rows.items() if "about" in entry} == described
        assert all("description_en" not in entry for entry in rows.values())
        assert ("Full closure and deregistration" in json.dumps(block)) == bool(described)


def test_the_question_was_refused_because_the_name_does_not_hold_its_words():
    question = "berapa harga tutup perusahaan?"
    text = _sealed(question)
    bare = text.replace("(asked as: tutup perusahaan. ", "(")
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
        assert {k: v for k, v in entry.items() if k not in ("asked_as", "about")} == entries[key]
    assert service.prices == before
