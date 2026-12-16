"""The price text that the WhatsApp assistant reads: official names, and no question that stops being answered.

The text used to print the KEY of a row. A key is an identity: it keeps old words ("ERP (Exit Re-entry Permit)" for the
TSP) and two rows can share one ("Tier 0-50", with and without LKPM). But a client may ask by a word of the key, and the
evidence gate refuses a question whose words are not in the text. So the properties here run over the WHOLE list.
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
BROAD = (
    "how much visa kitas tax",
    "price visa company tax kitas",
    "how much visa kitas tax IMTA",
)
HEADER = "Bali Zero official price list 2026"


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


def _text(block: dict | None, label: str = "") -> str:
    chunks: list[dict] = []
    builder._append_pricing_evidence_chunk(chunks, copy.deepcopy(block), label=label)
    return chunks[0]["text"] if chunks else ""


def _price(entry: dict) -> str:
    return entry.get("price") or " - ".join(entry.get("tier_range") or [])


def _entries(block: dict) -> list[tuple[str, dict]]:
    return [(k, e) for items in block["results"].values() for k, e in items.items() if _price(e)]


def _score(text: str, question: str) -> float:
    source = {"collection": "pricing", "text": text, "score": 1.0}
    return calculate_evidence_score(sources=[source], context_gathered=[text], query=question)


def test_no_question_that_passed_the_gate_with_the_keys_is_refused_with_the_names(service, rows):
    asked = passed = 0
    for key, entry in rows:
        for word in {key, entry.get("name") or key}:
            for question in (form.format(word) for form in ASKED):
                block = _block(service, question)
                if not block or "_" in word:  # nobody asks by a snake_case id
                    continue
                before = "\n".join([HEADER, *(f"{k}: {_price(e)}" for k, e in _entries(block))])
                asked += 1
                if _score(before[:4000], question) >= EvidenceScoreConstants.ABSTAIN_THRESHOLD:
                    passed += 1
                    score = _score(_text(block), question)
                    assert score >= EvidenceScoreConstants.ABSTAIN_THRESHOLD, question
    assert asked > 800 and passed > 600


@pytest.mark.parametrize(
    "question", ["how much is tier 0-50", "harga tier 200+", "price of the ERP permit"]
)
def test_a_question_by_a_word_of_the_key_is_answered(service, question):
    assert _score(_text(_block(service, question)), question) >= 0.6


def test_the_official_name_comes_first_and_the_key_stays_only_for_a_lost_word(rows):
    beside = {}
    for key, entry in rows:
        line, name = pricing.searchable_name(key, entry), entry.get("name") or key
        assert line.startswith(name)
        if line != name:
            beside[key] = line.removeprefix(name)
    tiers = {
        k: f" (also listed as: {k})"
        for k in ("Tier 0-50", "Tier 50-100", "Tier 100-200", "Tier 200+")
    }
    erp = "ERP (Exit Re-entry Permit)"
    assert beside == tiers | {erp: f" (earlier name: {erp})"}


def test_a_row_without_a_name_shows_its_key():
    assert pricing.searchable_name("An older row", {"price": "1 IDR"}) == "An older row"
    assert pricing.searchable_name("An older row", {"name": None}) == "An older row"


def test_the_two_rows_that_share_a_key_can_be_told_apart(service):
    lines = [
        line for line in _text(_block(service, "tier 0-50")).splitlines() if "Tier 0-50" in line
    ]
    assert len(lines) == len(set(lines)) == 2
    assert sum("without LKPM" in line for line in lines) == 1


@pytest.mark.parametrize("question", BROAD)
@pytest.mark.parametrize("label", ["", "Prices of our own services"])
def test_a_broad_question_leaves_out_whole_lines_and_says_how_many(
    service, caplog, question, label
):
    block = _block(service, question)
    whole = [f"{pricing.searchable_name(k, e)}: {_price(e)}" for k, e in _entries(block)]
    with caplog.at_level(logging.INFO, logger=builder.logger.name):
        text = _text(block, label)
    head, kept = text.splitlines()[: 2 if label else 1], text.splitlines()[2 if label else 1 :]
    assert head == ([HEADER, label] if label else [HEADER])
    assert len(text) <= builder._MAX_CHUNK_CHARS
    assert kept == [line for line in whole if line in set(kept)]  # whole lines, in their order
    out = len(whole) - len(kept)
    assert 0 < out < len(whole) / 4  # every row is still in the block that goes with the package
    assert re.search(rf"\b{out} price line\(s\) left out", caplog.text)


def test_the_row_a_client_asks_for_is_in_the_text_even_when_others_are_left_out(service, rows):
    seen = 0
    for key, entry in rows:
        for question in {key, f"how much is {entry.get('name') or key}"}:
            block = _block(service, question)
            if block and (key, entry.get("name")) in [
                (k, e.get("name")) for k, e in _entries(block)
            ]:
                seen += 1
                line = f"{pricing.searchable_name(key, entry)}: {_price(entry)}"
                assert line in _text(block).splitlines(), question
    assert seen > 200


def test_the_block_that_goes_with_the_package_is_not_touched(service):
    block = _block(service, "tier 0-50")
    before = copy.deepcopy(block)
    builder._append_pricing_evidence_chunk([], block)
    assert block == before
