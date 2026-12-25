"""The price search finds the closing of a company in the words of the clients, and nothing else changes."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from backend.services.pricing import pricing_service as pricing
from backend.services.pricing import search_words
from backend.services.pricing.search_words import asked_for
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
    "berapa biaya tutup PT PMA?": (DISSOLVE, CLOSE_PMA),
    "biaya penutupan perusahaan asing": (DISSOLVE, CLOSE_PMA),
    "how much to close my PT PMA": (DISSOLVE, CLOSE_PMA),
    "biaya likuidasi PT PMA": (DISSOLVE, CLOSE_PMA),
    "biaya tutup PT PMDN": (DISSOLVE,),
    "harga tutup PT lokal": (DISSOLVE,),
    "biaya tutup PT PMA yang sudah tidak aktif": (DISSOLVE, CLOSE_PMA),
    # the kind of company is not right after the phrase, or both kinds are there: both rows too, each with its description
    # (a reviewer found the first seven)
    "biaya penutupan perusahaan non PMA": (DISSOLVE, CLOSE_PMA),
    "berapa biaya tutup PT non-PMA?": (DISSOLVE, CLOSE_PMA),
    "biaya tutup PT tanpa modal asing": (DISSOLVE, CLOSE_PMA),
    "biaya tutup PT yang tidak ada saham asing": (DISSOLVE, CLOSE_PMA),
    "berapa biaya tutup PT bukan PMA?": (DISSOLVE, CLOSE_PMA),
    "harga tutup PT non lokal": (DISSOLVE, CLOSE_PMA),
    "how much to close my company, it is not a PMA": (DISSOLVE, CLOSE_PMA),
    "cost to close a company without foreign shareholders": (DISSOLVE, CLOSE_PMA),
    "how much to close my company? It isn't foreign": (DISSOLVE, CLOSE_PMA),
    "biaya tutup PT PMA atau PT lokal": (DISSOLVE, CLOSE_PMA),
    "biaya tutup PT PMA dan tutup PT biasa": (DISSOLVE, CLOSE_PMA),
    "berapa biaya tutup PT pmdn dan tutup PT pma": (DISSOLVE, CLOSE_PMA),
    "biaya tutup PT dengan karyawan asing": (DISSOLVE, CLOSE_PMA),
    "biaya tutup PT lalu buka PT PMA baru": (DISSOLVE, CLOSE_PMA),
    "we have local staff, how much to close our company?": (DISSOLVE, CLOSE_PMA),
    # "mereka" begins like "merek" and "bankrupt" like "bank": neither is about that thing
    "berapa biaya tutup PT mereka": (DISSOLVE, CLOSE_PMA),
    "biaya penutupan perusahaan mereka": (DISSOLVE, CLOSE_PMA),
    "mereka mau bubarkan perusahaan, harganya berapa?": (DISSOLVE, CLOSE_PMA),
    "berapa biaya tutup PT PMA mereka?": (DISSOLVE, CLOSE_PMA),
    "biaya tutup PT PMDN mereka": (DISSOLVE,),
    "my company is bankrupt, how much to close my company?": (DISSOLVE, CLOSE_PMA),
    "we are bankrupt, what is the cost to close our company": (DISSOLVE, CLOSE_PMA),
    "bankrupt: company liquidation price": (DISSOLVE, CLOSE_PMA),
    "we are bankrupt, how much to close my PT PMA": (DISSOLVE, CLOSE_PMA),
}
# no phrase of ours, or a word that switches the phrases off. Most of them are questions that the reviews of the wider
# table found: they share a word with the closing of a company, or with another service that we sell
NOT_ASKED = (
    "How much to close my non-trading company?", "biaya tutup PT tanpa bank", "biaya tutup PT perorangannya",
    "close the company bank account price", "how much to close my company bank account", "tutup rekening perusahaan biaya",
    "biaya tutup PT perorangan", "harga tutup PT perseorangan", "biaya tutup CV", "biaya pembubaran yayasan",
    "biaya penutupan kantor cabang perusahaan", "likuidasi aset harga", "harga jual perusahaan", "jam tutup kantor",
    "biaya pendirian PT perorangan", "harga buka PT baru",
    "how much to open a company bank account?", "how much to register a company trademark?", "harga merek perusahaan",
    "biaya SPT tahunan sebelum tutup perusahaan", "berapa pesangon karyawan kalau tutup PT?",
    "berapa denda kalau tutup PT?", "severance cost if I close my company", "penalty to close my company",
    "berapa biaya SPT tahunan karyawan?", "biaya SPT tahunan suami istri", "biaya SPT tahunan badan",
    "biaya pajak tahunan mobil", "biaya pajak kendaraan", "biaya surat domisili perusahaan", "biaya mutasi alamat STNK",
    "biaya pembuatan SIM internasional", "harga paspor Amerika", "renew my passport price",
    "how much is a police clearance", "how much is a police clearance from Australia?", "berapa biaya pasang AC?",
    "harga kitas istri", "harga visa anak", "biaya visa anak untuk liburan", "harga perpanjang visa", "harga visa bisnis",
    "harga KITAS investor", "harga PT PMA", "company", "PT", "tutup", "",
    # only the two whole words are let through, and another word beside them still switches the phrases off
    "biaya tutup PT merek", "biaya tutup PT mereknya", "biaya tutup PT merekanya", "biaya tutup PT bank",
    "biaya tutup PT banknya", "how much to close my company in bankruptcy",
    "mereka tanya biaya tutup PT dan daftar merek",
    "biaya tutup PT merekalah", "the company was bankrupted, how much to close my company",
    "how much to set up a PT not PMA", "how much to set up a PT without capital",
)  # fmt: skip

# written here too, so that a word that leaves the table is seen
OTHER_THINGS = (
    "bank account rekening trademark merek brand website cabang branch office perorangan perseorangan cv yayasan "
    "koperasi firma spt pesangon severance denda penalt"
).split()
KINDS = {"local": ["pmdn", "lokal", "local"], "foreign": ["pma", "asing", "foreign"]}


@pytest.fixture(scope="module")
def service() -> pricing.PricingService:
    out = pricing.PricingService()
    assert out.loaded
    return out


def _rows(service, question: str) -> list[tuple[str, dict]]:
    found = service.search_service(question).get("results") or {}
    return [(key, entry) for items in found.values() for key, entry in items.items()]


def _in_the_order_of_the_list(service, question: str, but: str = "") -> bool:
    """As the search always answered. The two blocks of tax tiers share their names, so they are left out."""
    order = [key for _c, key, _e in pricing._iter_service_entries(service.prices["services"])]
    places = [
        order.index(key)
        for key, _entry in _rows(service, question)
        if "::" not in key and key != but
    ]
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
    assert {key for key, _entry in bare} - {key for key, _entry in before} <= {DISSOLVE, CLOSE_PMA}


@pytest.mark.parametrize("question", ASKED)
def test_a_row_of_a_phrase_has_the_price_of_the_official_list(service, question):
    """Read from the file itself, not from the service that answered."""
    path = Path(pricing.__file__).parents[2] / "data" / pricing._PRICING_FILENAME
    listed = json.loads(path.read_text(encoding="utf-8"))["services"]
    official = {key: entry for _c, key, entry in pricing._iter_service_entries(listed)}
    added = [(key, entry) for key, entry in _rows(service, question) if "asked_as" in entry]
    assert added
    for key, entry in added:
        for field in ("price", "tier_range"):
            assert entry.get(field) == official[key].get(field), (key, field)


@pytest.mark.parametrize("question", NOT_ASKED)
def test_any_other_question_gets_the_same_answer_as_before(service, question):
    assert _same_as_without_the_table(service, question)
    assert _in_the_order_of_the_list(service, question, but=DISSOLVE)


def test_the_name_of_every_row_gets_the_same_answer_as_before(service):
    """ "Close PMA Company" and "Dissolving Company" too: their own names are not phrases of ours."""
    for _category, key, entry in pricing._iter_service_entries(service.prices["services"]):
        for question in (key, f"berapa harga {entry.get('name') or key}?"):
            assert _same_as_without_the_table(service, question), question
            assert _in_the_order_of_the_list(service, question, but=DISSOLVE), question


@pytest.mark.parametrize("word", OTHER_THINGS)
def test_each_word_for_something_else_switches_the_phrases_off(service, word):
    """One by one, wherever it stands, with an ending, beside the kind of company and after a negation."""
    for question in (
        f"biaya tutup PT {word}",
        f"biaya tutup PT PMA {word}nya",
        f"{word}: how much to close my company?",
        f"biaya tutup PT tanpa {word}",
    ):
        assert asked_for(pricing._words(question)) == {}, question
        assert _same_as_without_the_table(service, question), question


@pytest.mark.parametrize("word", ["mereka", "bankrupt"])
def test_a_word_that_only_looks_alike_is_let_through_whole(word):
    assert list(asked_for(["tutup", "pt", word])) == [DISSOLVE, CLOSE_PMA]
    for ending in ("a", "s", "ed", "cy", "cies", "lah", "nya", "2"):
        assert asked_for(["tutup", "pt", word + ending]) == {}, ending


@pytest.mark.parametrize(("kind", "word"), [(k, w) for k, words in KINDS.items() for w in words])
def test_only_a_local_company_right_after_the_phrase_gets_one_row(kind, word):
    """Anywhere else the word may belong to something else: "PT non lokal" is a PT PMA (found by a reviewer)."""
    both = [DISSOLVE, CLOSE_PMA]
    for question in (
        f"biaya tutup PT {word}",
        f"biaya tutup PT {word}nya",
        f"{word} x, menutup perusahaan {word}",
    ):
        found = [DISSOLVE] if kind == "local" else both
        assert list(asked_for(pricing._words(question))) == found, question
    for between in (
        "non",
        "non-",
        "bukan",
        "tanpa",
        "yang tidak ada saham",
        "not a",
        "without",
        "dan buka",
        "x",
    ):
        assert list(asked_for(pricing._words(f"biaya tutup PT {between} {word}"))) == both, between
    for question in (
        f"{word}: close my company",
        f"tutup PT x{word}",
        f"tutup PT {word}, tutup PT",
        f"tutup PT, tutup PT {word}",
    ):
        assert list(asked_for(pricing._words(question))) == both, question
    for other in KINDS["foreign" if kind == "local" else "local"]:
        for question in (f"tutup PT {word} atau {other}nya", f"{other}, tutup PT {word}"):
            assert list(asked_for(pricing._words(question))) == both, question


def test_the_table_holds_no_other_word():
    assert sorted(search_words._SOMETHING_ELSE) == sorted(OTHER_THINGS)
    assert {"local": [*search_words._LOCAL], "foreign": [*search_words._FOREIGN]} == KINDS
    assert search_words._ONLY_LOOK_ALIKE == ("mereka", "bankrupt")


@pytest.mark.parametrize("phrase", search_words._CLOSE_A_COMPANY)
def test_every_phrase_names_a_company_and_finds_both_rows(service, phrase):
    assert {"pt", "perusahaan", "company"} & set(phrase.split()) and len(phrase.split()) > 1
    found = [key for key, entry in _rows(service, f"harga {phrase}") if "asked_as" in entry]
    assert found == [DISSOLVE, CLOSE_PMA]
    assert asked_for(f"x{phrase}".split()) == asked_for(f"{phrase}x".split()) == {}


def _company_rows(service, question):
    """(the categories of the answer, the company rows of the answer), in the order they are read."""
    results = service.search_service(question)["results"]
    return list(results), list(results.get("company_services", {}))


@pytest.mark.parametrize(
    "question",
    ["price for a local guide", "local staff payroll price", "harga PT PMA", "harga PT PMDN", "open a PT PMA price",
     "PMDN", "company price", "how much is the notary deed for my company?", "price of a window for my company",
     "I want to get rid of my company, price?"],
)  # fmt: skip
def test_without_a_word_of_closing_the_company_process_is_read_last_and_never_dropped(
    service, question
):
    categories, rows = _company_rows(service, question)
    assert rows[-1] == DISSOLVE
    assert len(rows) > 1 or categories[-1] == "company_services"


def test_a_better_row_comes_before_the_company_process(service):
    guide = [key for key, _entry in _rows(service, "price for a local guide")]
    assert len(guide) > 1 and guide[-1] == DISSOLVE
    opening = [key for key, _entry in _rows(service, "harga PT PMA")]
    assert opening.index("New Company (PT PMA)") < opening.index(DISSOLVE)


@pytest.mark.parametrize(
    "question",
    ["tutup PT PMA berapa", "tutup PT lokal", "how much to close my PT PMA", "quanto costa chiudere una PT PMA",
     "chiusura società PT PMA prezzo", "scioglimento PT prezzo", "wind up my company price", "company is closed, price?",
     "biaya melikuidasi PT", "PT saya sudah ditutup, biayanya?", "fermeture PT PMA prix", "закрыть PT PMA цена",
     "My company has been wound up, what is the price?", "What is the price of terminating my company?",
     "How much to strike off my company?", "Berapa biaya penghentian kegiatan PT PMA?",
     "Quanto costa la cessazione della società PT PMA?", "Quel est le prix pour ma société PT PMA fermée ?",
     "Как закроем PT PMA, цена?"],
)  # fmt: skip
def test_with_a_word_of_closing_the_rows_keep_the_order_of_the_list(service, question):
    listed = list(service.prices["services"])
    categories, rows = _company_rows(service, question)
    assert DISSOLVE in rows
    assert rows == [key for key in service.prices["services"]["company_services"] if key in rows]
    assert categories == [category for category in listed if category in categories]


def test_the_words_of_closing_and_those_that_only_look_like_one():
    known = "close closure wound terminating strike dissolve ditutup bubar penghentian likuidasi chiudere cessazione"
    known += " scioglimento fermeture fermée закрыть закроем ликвидация"
    assert not [word for word in known.split() if not search_words._CLOSING_WORD.search(word)]
    others = (
        "window winds enclosed disclosure process access confirm conferma structure street закон"
    )
    assert not [word for word in others.split() if search_words._CLOSING_WORD.search(word)]


def test_the_row_carries_our_phrase_and_never_the_text_of_the_client(service):
    question = "Someone Private, +62 811 000 000, berapa harga tutup perusahaan?"
    carried = [entry["asked_as"] for _key, entry in _rows(service, question) if "asked_as" in entry]
    assert carried == ["tutup perusahaan"] * 2
    lines = _sealed(question).splitlines()
    assert not [line for line in lines if "Private" in line or "811" in line]


def test_the_two_prices_can_be_told_apart(service):
    """Two services, not two prices for one (owner, 2026-12-25): neither line says that it contains the other."""
    lines = _sealed("berapa harga tutup perusahaan?").splitlines()[1:]
    entries = {key: e for _c, key, e in pricing._iter_service_entries(service.prices["services"])}
    assert len(lines) == 2
    for line, key in zip(lines, (DISSOLVE, CLOSE_PMA), strict=True):
        entry = entries[key]
        price = entry["price"] or " - ".join(entry["tier_range"])
        assert line == f"{key} (asked as: tutup perusahaan. {entry['description_en']}): {price}"
    process, tax = lines
    assert (
        "local (PMDN) or foreign-owned (PT PMA)" in process
        and "notarial dissolution deed" in process
    )
    assert "The tax closure is a separate service" in process
    assert (
        "foreign-owned limited company (PT PMA)" in tax
        and "deregistration with the tax authority" in tax
    )
    assert "The notarial deed and the closing of the licences are a separate service" in tax


def test_only_a_row_that_a_phrase_found_carries_its_description(service):
    """The descriptions of the other rows would triple the text of the sources."""
    for question, described in (
        ("harga PT PMA", set()),
        ("harga tutup PT PMA", {DISSOLVE, CLOSE_PMA}),
    ):
        block = builder._sanitize_pricing_block(service.search_service(question))
        rows = {key: entry for items in block["results"].values() for key, entry in items.items()}
        assert len(rows) > 2 and CLOSE_PMA in rows
        assert {key for key, entry in rows.items() if "about" in entry} == described
        assert all("description_en" not in entry for entry in rows.values())
        assert ("Tax closure of an Indonesian" in json.dumps(block)) == bool(described)


def test_the_question_was_refused_because_the_name_does_not_hold_its_words():
    question = "berapa harga tutup perusahaan?"
    text = _sealed(question)
    bare = text.replace("(asked as: tutup perusahaan. ", "(")
    assert bare != text
    for shown, low, high in ((text, 0.3, 1.0), (bare, 0.0, 0.14)):
        source = {"collection": "pricing", "text": shown, "score": 1.0}
        assert low <= calculate_evidence_score([source], [shown], question) <= high


def test_the_rows_exist_and_the_list_is_not_changed(service):
    before = copy.deepcopy(service.prices)
    entries = {key: e for _c, key, e in pricing._iter_service_entries(before["services"])}
    for key in (DISSOLVE, CLOSE_PMA):
        assert not pricing._is_internal_service(service, key, entries[key]), key
    for key, entry in _rows(service, "berapa harga tutup perusahaan?"):
        assert {k: v for k, v in entry.items() if k not in ("asked_as", "about")} == entries[key]
    assert service.prices == before
