"""The price search finds the Indonesian electronic passport only for a whole question of ours."""

from __future__ import annotations

import copy
import json

import pytest

from backend.services.pricing import pricing_service as pricing
from backend.services.pricing import search_words
from backend.services.pricing.search_words import asked_for
from backend.services.rag.agentic.reasoning_utils import calculate_evidence_score
from backend.tests.services.pricing.test_search_words_pma import (
    _listed,
    _same_as_without,
    _sealed,
    _without,
    service,  # noqa: F401  (the fixture)
)

FIVE, TEN = "Electronic Passport 5 Years", "Electronic Passport 10 Years"

# written here too, so that a part that leaves or enters the code is seen
TABLES = (
    (
        (
            "harga {}", "biaya {}", "berapa harga {}", "berapa biaya {}", "harga bikin {}", "biaya bikin {}",
            "berapa biaya bikin {}", "biaya pembuatan {}", "berapa biaya pembuatan {}", "{} berapa harganya",
            "{} berapa biayanya",
        ),
        ("paspor elektronik", "e-paspor", "epaspor"),
        "tahun",
    ),
    (
        (
            "{} price", "{} cost", "price of {}", "cost of {}", "how much is {}", "price of an {}",
            "cost of an {}", "how much is an {}",
        ),
        ("indonesian electronic passport", "indonesian e-passport"),
        "years",
    ),
)  # fmt: skip
QUESTIONS = {
    frame.format(phrase + duration).replace("-", " "): dict.fromkeys(rows, phrase)
    for frames, phrases, unit in TABLES
    for frame in frames
    for phrase in phrases
    for duration, rows in (("", (FIVE, TEN)), (f" 5 {unit}", (FIVE,)), (f" 10 {unit}", (TEN,)))
}

OPEN = {
    "Harga paspor elektronik": (FIVE, TEN),
    "biaya e-paspor?": (FIVE, TEN),
    "Berapa harga E-Paspor 5 tahun?": (FIVE,),
    "berapa biaya bikin epaspor 10 tahun": (TEN,),
    "biaya pembuatan paspor elektronik 10 tahun": (TEN,),
    "Paspor Elektronik berapa harganya?": (FIVE, TEN),
    "Indonesian electronic passport price": (FIVE, TEN),
    "How much is an Indonesian e-passport?": (FIVE, TEN),
    "cost of an Indonesian electronic passport 5 years": (FIVE,),
    "price of Indonesian e-passport 10 years": (TEN,),
}
UNCHANGED = """harga paspor
berapa biaya bikin paspor
biaya perpanjangan paspor elektronik
harga paspor elektronik anak
biaya paspor elektronik hilang
how much is an electronic passport
cost of electronic passport
harga paspor elektronik 5
berapa lama paspor elektronik
paspor elektronik
paspor elektronik berapa
harga paspor elektronik Singapura
harga paspor elektronik 3 tahun
harga paspor elektronik WNA
biaya buat paspor elektronik
Halo kak, berapa harga paspor elektronik?
Mutation Passport
harga paspor elektronik bukan Singapura
Indonesian e-passport renewal price""".splitlines()
EXTRA_WORDS = "my an saya kak anak hilang ganti rusak perpanjang buat berapa singapura 5".split()


@pytest.mark.parametrize(("question", "keys"), OPEN.items())
def test_the_passport_is_found_with_its_price_and_the_sources_back_it(service, question, keys):
    prices = copy.deepcopy(service.prices)
    found = service.search_service(question)["results"]
    bare = _without(service.search_service, question).get("results", {})
    for category, items in bare.items():  # the rows are only added: nothing else moves or changes
        assert [k for k in found[category] if k in items] == list(items)
        assert all(found[category][k] == v for k, v in items.items() if k not in keys)
    rows = {k: e for items in found.values() for k, e in items.items()}
    assert set(rows) - {k for items in bare.values() for k in items} <= set(keys)
    assert sorted(k for k, e in rows.items() if "asked_as" in e) == sorted(keys)
    text = _sealed(question)
    for key in keys:
        entry, listed = rows[key], _listed(service)[key]
        assert entry["about"] == listed["description_en"]
        assert {k: v for k, v in entry.items() if k not in ("asked_as", "about")} == listed
        line = f"{key} (asked as: {entry['asked_as']}. {entry['about']}): {listed['price']}"
        assert line in text
    source = {"collection": "pricing", "text": text, "score": 1.0}
    assert calculate_evidence_score([source], [text], question) >= 0.3, question
    assert service.prices == prices


def test_the_set_is_the_one_written_here():
    assert [(tuple(f), tuple(p), u) for f, p, u in search_words._PASSPORTS] == list(TABLES)
    assert len(QUESTIONS) == 147  # no question is written twice
    ours = {
        q: rows for q, rows in search_words._WHOLE_QUESTIONS.items() if FIVE in rows or TEN in rows
    }
    assert ours == QUESTIONS
    assert len(search_words._WHOLE_QUESTIONS) == 5764 + 147


def test_every_question_of_the_set_asks_for_its_rows_alone():
    for question, rows in QUESTIONS.items():
        answer = asked_for(pricing._words(question))
        assert list(answer.items()) == list(rows.items()), question
        answer.clear()  # a copy: the set stays as it is
        assert asked_for(pricing._words(question)) == rows, question


def test_one_more_word_gets_the_answer_of_the_module_without_the_set():
    for question in QUESTIONS:
        words = question.split()
        for word in EXTRA_WORDS:
            for at in (0, len(words) // 2, len(words)):
                longer = [*words[:at], word, *words[at:]]
                if " ".join(longer) not in QUESTIONS:
                    assert asked_for(longer) == _without(asked_for, longer), longer


@pytest.mark.parametrize("question", UNCHANGED)
def test_any_other_question_gets_the_same_answer_as_before(service, question):
    assert _same_as_without(service, question)


def test_the_name_of_every_row_and_the_list_stay_as_they_are(service):
    prices = json.dumps(service.prices)
    for key, entry in _listed(service).items():
        name = entry.get("name") or key
        for question in (name, f"berapa harga {name}?", f"how much is {name}"):
            assert " ".join(pricing._words(question)) not in QUESTIONS, question
            assert _same_as_without(service, question), question
    for question in OPEN:
        service.search_service(question)
    assert json.dumps(service.prices) == prices
