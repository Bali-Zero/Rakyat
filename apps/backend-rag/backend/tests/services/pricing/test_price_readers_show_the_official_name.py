"""The price text that the WhatsApp assistant reads: official names, and no question that stops being answered.

The text used to print the KEY of a row as the search returns it: "ERP (Exit Re-entry Permit)" for the TSP,
"monthly_tax_basic::Tier 0-50" for a monthly report. A client may ask by a word of the key, and the evidence gate refuses
a question whose words are not in the text. So the properties here run over the WHOLE list, with the rows as the search
returns them, and compare the new text with the old one.
"""

from __future__ import annotations

import copy
import logging
import re

import pytest

from backend.app.core.constants import EvidenceScoreConstants
from backend.services.pricing import pricing_service as pricing
from backend.services.rag.agentic import wa_package_builder as builder
from backend.services.rag.agentic.reasoning_utils import calculate_evidence_score

ASKED = ("{}", "how much is {}", "harga {}", "berapa biaya {}?", "price of {}", "quanto costa {}")
BROAD = ("how much visa kitas tax", "price visa company tax kitas", "how much visa kitas tax IMTA")
# found by the first reviewer: the only row with the word EFIN was the one left out, and the gate refused the question
LONG = (
    "Saya sedang membandingkan penawaran, mohon jelaskan rincian tarif persyaratan dokumen jadwal pembayaran tambahan "
    "kewajiban berikutnya terkait visa kitas tax EFIN"
)
HEADER = "Bali Zero official price list 2026"
LABELS = ("", "Prices of our own services")  # a confirmed product puts its label on the second line
LIMIT = builder._MAX_CHUNK_CHARS


@pytest.fixture(scope="module")
def service() -> pricing.PricingService:
    out = pricing.PricingService()
    assert out.loaded
    return out


@pytest.fixture(scope="module")
def rows(service) -> list[tuple[str, dict]]:
    found = [(k, e) for _c, k, e in pricing._iter_service_entries(service.prices["services"])]
    assert len(found) > 100
    return found


def _block(service, question: str) -> dict | None:
    return builder._sanitize_pricing_block(service.search_service(question))


def _price(entry: dict) -> str:
    return entry.get("price") or " - ".join(entry.get("tier_range") or [])


def _entries(block: dict) -> list[tuple[str, dict]]:
    return [(k, e) for items in block["results"].values() for k, e in items.items() if _price(e)]


def _lines(block: dict) -> list[str]:
    return [f"{pricing.searchable_name(k, e)}: {_price(e)}" for k, e in _entries(block)]


def _text(service, question: str, label: str = "") -> str:
    chunks: list[dict] = []
    builder._append_pricing_evidence_chunk(
        chunks, copy.deepcopy(_block(service, question)), label=label, question=question
    )
    return chunks[0]["text"] if chunks else ""


def _old_text(block: dict) -> str:
    return "\n".join([HEADER, *(f"{k}: {_price(e)}" for k, e in _entries(block))])[:LIMIT]


def _score(text: str, question: str) -> float:
    source = {"collection": "pricing", "text": text, "score": 1.0}
    return calculate_evidence_score(sources=[source], context_gathered=[text], query=question)


def _questions(rows) -> list[str]:
    """Every row by its key and its name in six forms, every single word of the two, and each word in a broad question."""
    names = {
        n for key, e in rows for n in (key, e.get("name") or key) if "_" not in n
    }  # no client asks by an id
    words = {w.strip("()&,/") for n in names for w in n.split()} - {""}
    return sorted(
        {form.format(n) for n in names for form in ASKED}
        | {form.format(w) for w in words for form in ("harga {}", "how much visa kitas tax {}")}
        | {*BROAD, LONG}
    )


def test_no_question_that_passed_the_gate_with_the_keys_is_refused_with_the_names(service, rows):
    gate = EvidenceScoreConstants.ABSTAIN_THRESHOLD
    passed = too_long = 0
    for question in _questions(rows):
        block = _block(service, question)
        if not block:
            continue
        too_long += len("\n".join([HEADER, *_lines(block)])) > LIMIT
        before = _score(_old_text(block), question)
        if before >= gate:
            passed += 1
            assert _score(_text(service, question), question) >= gate, question
    assert passed > 900 and too_long > 150


def test_every_word_of_the_question_that_the_list_holds_is_in_the_text(service, rows):
    for question in _questions(rows):
        block = _block(service, question)
        if not block:
            continue
        text, whole = _text(service, question).lower(), "\n".join(_lines(block)).lower()
        for word in (w.strip(".,!?;:()[]{}\"'") for w in question.lower().split()):
            assert word in text or word not in whole, (question, word)


@pytest.mark.parametrize("label", LABELS)
def test_not_even_a_question_with_every_word_of_the_list_loses_one(service, rows, label):
    """Found by the first reviewer: a question of 1,800 characters lost "E30B", and a label was never tried."""
    texts = [f"{key} {entry.get('name') or key} {_price(entry)}" for key, entry in rows]
    every = {w.strip(".,!?;:()[]{}\"'&/") for t in texts for w in t.replace("_", " ").split()}
    crammed = "how much visa kitas tax " + " ".join(sorted(every - {""}))
    assert len(every) > 200
    for question in (*BROAD, LONG, crammed):
        block = _block(service, question)
        text, whole = _text(service, question, label), "\n".join(_lines(block)).lower()
        assert len("\n".join([HEADER, label, *_lines(block)])) > LIMIT >= len(text)
        for word in (w.strip(".,!?;:()[]{}\"'") for w in question.lower().split()):
            assert word in text.lower() or word not in whole, (label, word)
        if _score(_old_text(block), question) >= EvidenceScoreConstants.ABSTAIN_THRESHOLD:
            assert _score(text, question) >= EvidenceScoreConstants.ABSTAIN_THRESHOLD


def test_the_row_a_client_asks_for_is_in_the_text(service, rows):
    """The eight tiers too: the search returns their key with its sub-block in front."""
    seen = set()
    for key, entry in rows:
        for question in (key, f"how much is {entry.get('name') or key}"):
            block = _block(service, question)
            for found, e in _entries(block) if block else []:
                if found.split("::")[-1] == key and e.get("name") == entry.get("name"):
                    seen.add((key, entry.get("name")))
                    line = f"{pricing.searchable_name(found, e)}: {_price(e)}"
                    assert line in _text(service, question).splitlines(), question
    assert sum(key.startswith("Tier ") for key, _name in seen) == 8 and len(seen) > 120


@pytest.mark.parametrize(
    "question", ["how much is tier 0-50", "harga tier 200+", "price of the ERP permit"]
)
def test_a_question_by_a_word_of_the_key_is_answered(service, question):
    assert _score(_text(service, question), question) >= 0.6


def test_the_official_name_comes_first_and_the_key_stays_only_for_a_lost_word(service, rows):
    beside = {}
    found = {
        k: e
        for q in ("tier 0-50", "tier 200+", "monthly tax")
        for k, e in _entries(_block(service, q))
    }
    for key, entry in [*rows, *found.items()]:
        line, name = pricing.searchable_name(key, entry), entry.get("name") or key
        assert line.startswith(name) and "::" not in line and "_" not in line
        if line != name:
            beside[key] = line.removeprefix(name)
    tiers = ("Tier 0-50", "Tier 50-100", "Tier 100-200", "Tier 200+")
    erp = "ERP (Exit Re-entry Permit)"
    assert beside == (
        {t: f" (also listed as: {t})" for t in tiers}
        | {
            f"monthly_tax_{b}::{t}": f" (also listed as: monthly tax {b} {t})"
            for b in ("basic", "bundled")
            for t in tiers
        }
        | {erp: f" (earlier name: {erp})"}
    )


def test_a_row_without_a_name_shows_its_key():
    assert pricing.searchable_name("An older row", {"price": "1 IDR"}) == "An older row"
    assert pricing.searchable_name("An older row", {"name": None}) == "An older row"


def test_the_two_rows_that_share_a_key_can_be_told_apart(service):
    lines = [line for line in _text(service, "tier 0-50").splitlines() if "Tier 0-50" in line]
    assert len(lines) == len(set(lines)) == 2
    assert sum("without LKPM" in line for line in lines) == 1


@pytest.mark.parametrize("question", [*BROAD, LONG])
@pytest.mark.parametrize("label", LABELS)
def test_a_broad_question_leaves_out_whole_lines_and_says_how_many(
    service, caplog, question, label
):
    whole = _lines(_block(service, question))
    with caplog.at_level(logging.INFO, logger=builder.logger.name):
        text = _text(service, question, label)
    head, kept = text.splitlines()[: 2 if label else 1], text.splitlines()[2 if label else 1 :]
    assert head == ([HEADER, label] if label else [HEADER])
    assert len(text) <= LIMIT
    assert kept == [line for line in whole if line in set(kept)]  # whole lines, in their order
    left = [line for line in whole if line not in set(kept)]
    assert left and all(
        len(text) + 1 + len(line) > LIMIT for line in left
    )  # none of them would still fit
    assert re.search(rf"\b{len(left)} price line\(s\) left out", caplog.text)


@pytest.mark.parametrize("label", LABELS)
def test_every_row_of_a_rare_word_stays_in_a_broad_question(service, label):
    for question, word in ((BROAD[2], "imta"), (LONG, "efin")):
        mine = [line for line in _lines(_block(service, question)) if word in line.lower()]
        assert mine and set(mine) <= set(_text(service, question, label).splitlines())


def test_the_package_of_a_turn_is_built_with_the_words_of_the_client():
    """The whole road of a turn: the question reaches the cut, not only this file's helper."""
    package = builder.seal_evidence(
        builder.PublicEvidence(builder.QueryDomain.GENERAL, [], False),
        user_query=LONG,
        history=[],
        thread_epoch=0,
        dlp=False,
        conversation_style=None,
    )
    (chunk,) = [c for c in package.chunks if c["collection"] == "pricing"]
    assert "EFIN Application: 1.000.000 IDR" in chunk["text"].splitlines()
    assert _score(chunk["text"], LONG) >= EvidenceScoreConstants.ABSTAIN_THRESHOLD


def test_the_lines_that_fit_follow_the_question_and_then_the_list():
    lines = ["visa one", "visa two", "rare visa", "other one"]
    fit = builder._price_lines_that_fit
    assert fit(lines, "a visa that is rare?", 10) == ["rare visa"]
    assert fit(lines, "a visa that is rare?", 19) == ["visa one", "rare visa"]
    assert fit(lines, "", 18) == ["visa one", "visa two"]
    assert fit(lines, "(rare),", 1000) == lines
    # a line that does not fit does not stop the others
    assert fit(lines, "rare", 9) == ["visa one"]
    # one line for each word of the question, before a second line of the rarest one
    mixed = ["tax one", "tax two", "visa one", "visa two", "visa three"]
    assert fit(mixed, "visa and tax", 18) == ["tax one", "visa one"]
    # the line that holds two of the missing words goes before the two that hold one each
    assert fit(["a1 one", "b1 two", "a1 b1 six"], "a1 b1", 10) == ["a1 b1 six"]
    # a word that a line already taken holds asks for no second line before the other words have theirs
    assert fit(["x1 y1 aa", "y1 bbbb", "z1 c", "z1 d", "z1 e"], "x1 y1 z1", 17) == [
        "x1 y1 aa",
        "z1 c",
    ]
    # the next line of a word is tried when its first one is too long
    assert fit(["rare and much too long", "other", "rare ok"], "rare", 8) == ["rare ok"]
    # and it is tried before the more common word takes the room
    common = ["rare very very long text", "rare ok", "zz one", "zz two", "zz six"]
    assert fit(common, "zz rare", 9) == ["rare ok"]


def test_the_words_of_the_client_and_the_block_are_not_touched(service):
    question = "tier 0-50 for Someone Private"
    block = _block(service, question)
    before, chunks = copy.deepcopy(block), []
    builder._append_pricing_evidence_chunk(chunks, block, question=question)
    assert block == before and "someone" not in chunks[0]["text"].lower()
