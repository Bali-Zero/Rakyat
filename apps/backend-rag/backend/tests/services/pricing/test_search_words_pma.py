"""The price search finds the opening of a PT PMA only for a whole question of ours; any other answer is unchanged."""

from __future__ import annotations

import copy
import json

import pytest

from backend.services.pricing import pricing_service as pricing
from backend.services.pricing import search_words
from backend.services.pricing.search_words import asked_for
from backend.services.rag.agentic import wa_package_builder as builder
from backend.services.rag.agentic.reasoning_utils import calculate_evidence_score

NEW_PMA = "New Company (PT PMA)"

# written here too, so that a part that leaves or enters the code is seen
PLACES = "bali indonesia jakarta lombok denpasar canggu ubud sanur kuta seminyak".split()
ID_FRAMES = (
    "harga {}", "biaya {}", "berapa harga {}", "berapa biaya {}", "harga jasa {}", "biaya jasa {}",
    "{} berapa harganya", "{} berapa biayanya",
)  # fmt: skip
ID_PHRASES = (
    "pendirian pt", "pendirian perusahaan", "mendirikan pt", "mendirikan perusahaan", "dirikan pt",
    "dirikan perusahaan", "membuat pt", "membuat perusahaan", "bikin pt", "bikin perusahaan", "pembuatan pt",
    "pembuatan perusahaan", "buka pt", "buka perusahaan", "membuka pt", "membuka perusahaan",
)  # fmt: skip
VERB_FRAMES = (
    "how much to {}",
    "how much is it to {}",
    "how much does it cost to {}",
    "cost to {}",
    "price to {}",
)
VERB_PHRASES = (
    "set up a pt", "set up a company", "open a pt", "open a company", "register a pt", "register a company",
    "incorporate a pt", "incorporate a company",
)  # fmt: skip
NOUN_FRAMES = ("{} price", "{} cost", "price of {}", "cost of {}", "how much is {}")
NOUN_PHRASES = (
    "company formation", "company incorporation", "company setup", "pt formation", "pt incorporation", "pt setup",
)  # fmt: skip
TABLES = (
    (ID_FRAMES, ID_PHRASES, ("", " pma", " asing"), "di"),
    (VERB_FRAMES, VERB_PHRASES, ("", " pma"), "in"),
    (NOUN_FRAMES, NOUN_PHRASES, ("", " pma"), "in"),
)
# (frame, what goes in it, what the row says it was asked as) for every question of the set
PARTS = [
    (
        frame,
        f"{phrase}{kind}{place}",
        # "set up a pt" has no word that the judge of the sources counts: our question without the place
        frame.format(phrase) if phrase == "set up a pt" and not kind else phrase,
    )
    for frames, phrases, kinds, at in TABLES
    for frame in frames
    for phrase in phrases
    for kind in kinds
    for place in ["", *(f" {at} {name}" for name in PLACES)]
]
QUESTIONS = {frame.format(inside): asked for frame, inside, asked in PARTS}

OPEN = {
    "berapa harga pendirian perusahaan asing": "pendirian perusahaan",
    "harga pembuatan perusahaan": "pembuatan perusahaan",
    "harga pendirian PT": "pendirian pt",
    "biaya mendirikan perusahaan di Indonesia": "mendirikan perusahaan",
    "berapa biaya pendirian PT PMA?": "pendirian pt",
    "Harga bikin PT PMA di Bali": "bikin pt",
    "membuka PT asing di Canggu, berapa biayanya?": "membuka pt",
    "How much does it cost to set up a company in Bali?": "set up a company",
    "how much to register a PT PMA in Indonesia": "register a pt",
    "company formation price": "company formation",
    "How much to set up a PT?": "how much to set up a pt",
    "cost to set up a PT in Canggu": "cost to set up a pt",
    "how much does it cost to set up a PT in Jakarta": "how much does it cost to set up a pt",
    "price to set up a PT in Bali": "price to set up a pt",
}
UNCHANGED = (
    *"""Berapa biaya mendirikan perusahaan di AS?
Berapa biaya mendirikan perusahaan di AS an saya?
Berapa biaya mendirikan perusahaan di MY?
Berapa biaya IT untuk membuka perusahaan di Bali?
As a foreigner, berapa biaya mendirikan perusahaan di AS?
Berapa fee untuk saya kalau bantu buka perusahaan?
Kalau buka perusahaan asing bisa berapa %?
bikin perusahaan asing berapa %?
bikin perusahaan asing di Bali berapa
Berapa harga perusahaan di Bali? saya mau buka perusahaan
Halo kak, berapa biaya pendirian PT?
biaya buat PT
biaya pendirian PT lokal
biaya pendirian PT non PMA
how much to set up a company in the US
how much to register a foreign company in Indonesia
how much to start a company in Bali
How much can I charge for company formation?
berapa modal pendirian perusahaan asing
cara buka PT
can I open a company in Bali?
biaya tutup PT PMA
biaya tutup PT lalu buka PT PMA baru
harga pembuatan perusahaan bukan di Bali, di Singapura
biaya pendirian perusahaan Singapura
harga pendirian PT 100%
pendirian PT
PT
how much to set up a PT in Singapore
how much to set up a PT account
cost to set up a PT studio
how much is a PT
how much to set up a PT session""".splitlines(),
    "",
)
EXTRA_WORDS = "as my it an us kak bisa berapa fee bank please hi".split()


@pytest.fixture(scope="module")
def service() -> pricing.PricingService:
    out = pricing.PricingService()
    assert out.loaded
    return out


def _listed(service) -> dict[str, dict]:
    return {key: e for _c, key, e in pricing._iter_service_entries(service.prices["services"])}


def _without(function, *args):
    """What the module answers with an empty set of whole questions."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(search_words, "_WHOLE_QUESTIONS", {})
        return function(*args)


def _same_as_without(service, question: str) -> bool:
    ours = json.dumps(service.search_service(question))
    return ours == _without(lambda: json.dumps(service.search_service(question)))


def _sealed(question: str) -> str:
    """The price text of the sealed package: what the judge of the sources and the writer read."""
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


@pytest.mark.parametrize(("question", "phrase"), OPEN.items())
def test_the_opening_is_found_with_its_price_and_the_sources_back_it(service, question, phrase):
    prices = copy.deepcopy(service.prices)
    found = service.search_service(question)["results"]
    bare = _without(service.search_service, question).get("results", {})
    for category, items in bare.items():  # the row is only added: nothing else moves or changes
        assert [k for k in found[category] if k in items] == list(items)
        assert all(found[category][k] == v for k, v in items.items() if k != NEW_PMA)
    rows = {k: e for items in found.values() for k, e in items.items()}
    assert set(rows) - {k for items in bare.values() for k in items} <= {NEW_PMA}
    assert service.prices == prices
    assert [key for key, entry in rows.items() if "asked_as" in entry] == [NEW_PMA]
    entry, listed = rows[NEW_PMA], _listed(service)[NEW_PMA]
    assert (entry["asked_as"], entry["about"]) == (phrase, listed["description_en"])
    assert {k: v for k, v in entry.items() if k not in ("asked_as", "about")} == listed
    text = _sealed(question)
    assert f"{NEW_PMA} (asked as: {phrase}. {listed['description_en']}): {listed['price']}" in text
    source = {"collection": "pricing", "text": text, "score": 1.0}
    assert calculate_evidence_score([source], [text], question) >= 0.3, question


def test_the_set_is_the_one_written_here():
    assert search_words._PLACES == PLACES
    assert [(tuple(f), tuple(p), k, at) for f, p, k, at in search_words._OPENINGS] == list(TABLES)
    assert len(PARTS) == len(QUESTIONS) == 5764  # no question is written twice
    ours = {q: rows for q, rows in search_words._WHOLE_QUESTIONS.items() if NEW_PMA in rows}
    assert ours == {question: {NEW_PMA: asked} for question, asked in QUESTIONS.items()}
    phrases = {*ID_PHRASES, *VERB_PHRASES, *NOUN_PHRASES}
    whole = [question for question, asked in QUESTIONS.items() if asked not in phrases]
    assert (len(whole), len(QUESTIONS) - len(whole)) == (55, 5709)


def test_every_question_of_the_set_asks_for_that_row_alone():
    for question, asked in QUESTIONS.items():
        assert asked_for(pricing._words(question)) == {NEW_PMA: asked}, question
        words = question.split()
        assert "buat" not in words and words[-1] != "berapa", question
        assert not any(
            f" {closing} " in f" {question} " for closing in search_words._CLOSE_A_COMPANY
        )


def _score(question: str) -> float:
    text = _sealed(question)
    source = {"collection": "pricing", "text": text, "score": 1.0}
    return calculate_evidence_score([source], [text], question)


def test_the_sources_back_every_question_of_the_set():
    assert [q for q in QUESTIONS if _score(q) <= 0.15] == []
    own = [q for q in QUESTIONS if q.split(" in ")[0].endswith("set up a pt")]
    assert len(own) == 55
    for question in own:
        assert _score(question.replace("a pt", "a PT") + "?") >= 0.3, question


def test_one_more_word_gets_the_answer_of_the_module_without_the_set():
    sample = PARTS[::23]
    assert len(sample) > 250
    for frame, inside, _asked in sample:
        before, after = frame.split("{}")
        for word in EXTRA_WORDS:
            middle = f"{before}{word} {inside}{after}" if before else f"{inside} {word}{after}"
            for question in (
                f"{word} {before}{inside}{after}",
                middle,
                f"{before}{inside}{after} {word}",
            ):
                # "berapa" before "harga ..." or "biaya ..." is a frame of ours
                if question in QUESTIONS:
                    assert question.startswith(("berapa harga ", "berapa biaya ")), question
                    continue
                words = question.split()
                assert asked_for(words) == _without(asked_for, words), question


@pytest.mark.parametrize("question", UNCHANGED)
def test_any_other_question_gets_the_same_answer_as_before(service, question):
    assert _same_as_without(service, question)


def test_the_name_of_every_row_gets_the_same_answer_as_before(service):
    for key, entry in _listed(service).items():
        name = entry.get("name") or key
        for question in (name, f"berapa harga {name}?", f"how much is {name}"):
            assert " ".join(pricing._words(question)) not in QUESTIONS, question
            assert _same_as_without(service, question), question


def test_the_row_carries_our_phrase_and_never_the_text_of_the_client(service):
    question = "BERAPA   Harga -- PENDIRIAN pt, di BALI!!!"
    text = _sealed(question)
    assert f"{NEW_PMA} (asked as: pendirian pt. " in text
    assert not [part for part in ("PENDIRIAN", "BALI!!!", "--") if part in text]
