"""The price text that the WhatsApp assistant reads: official names, and no question that stops being answered.

The text used to print the KEY of a row as the search returns it: "ERP (Exit Re-entry Permit)" for the TSP,
"monthly_tax_basic::Tier 0-50" for a monthly report. A client may ask by a word of the key, and the evidence gate refuses
a question whose words are not in the text. After the gate a second judge reads this text alone, so a row that is left out
is a question refused too, also when the client asked for it by a synonym. So every row that the search found is written,
and the properties here run over the WHOLE list, with the rows as the search returns them, against the old text.
"""

from __future__ import annotations

import copy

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
# found by the final signer of the earlier attempt: the row is asked for by a word that is in neither its name nor its key
SYNONYMS = {
    "I have an investor KITAS and I pay annual tax. How much is a police certificate?": ("SKCK",),
    "Saya punya visa, KITAS dan bayar tax. Berapa biaya tutup perusahaan?": ("Close PMA Company",),
    "How much for PT PMA, investor KITAS, tax and a liquor permit?": ("Alcohol License",) * 3,
}
HEADER = "Bali Zero official price list 2026"
LABELS = ("", "Prices of our own services")  # a confirmed product puts its label on the second line
OLD_LIMIT = builder._MAX_CHUNK_CHARS  # the old text was cut here, in the middle of a row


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
        chunks, copy.deepcopy(_block(service, question)), label=label
    )
    return chunks[0]["text"] if chunks else ""


def _old_text(block: dict) -> str:
    return "\n".join([HEADER, *(f"{k}: {_price(e)}" for k, e in _entries(block))])[:OLD_LIMIT]


def _score(text: str, question: str) -> float:
    source = {"collection": "pricing", "text": text, "score": 1.0}
    return calculate_evidence_score(sources=[source], context_gathered=[text], query=question)


def _questions(rows) -> list[str]:
    """Every row by its key and its name in six forms, every single word of the two, and each word in a broad question."""
    names = {
        n for key, e in rows for n in (key, e.get("name") or key)
    }  # ids with an underscore too
    words = {w.strip("()&,/") for n in names for w in n.split()} - {""}
    return sorted(
        {form.format(n) for n in names for form in ASKED}
        | {form.format(w) for w in words for form in ("harga {}", "how much visa kitas tax {}")}
        | {*BROAD, LONG, *SYNONYMS}
    )


def test_no_question_that_passed_the_gate_with_the_keys_is_refused_with_the_names(service, rows):
    gate = EvidenceScoreConstants.ABSTAIN_THRESHOLD
    passed = too_long = 0
    for question in _questions(rows):
        block = _block(service, question)
        if not block:
            continue
        too_long += len("\n".join([HEADER, *_lines(block)])) > OLD_LIMIT
        before = _score(_old_text(block), question)
        if before >= gate:
            passed += 1
            assert _score(_text(service, question), question) >= gate, question
    assert passed > 900 and too_long > 150


@pytest.mark.parametrize("label", LABELS)
def test_every_row_that_the_search_found_is_in_the_text_whole_and_in_order(service, rows, label):
    texts = [f"{key} {entry.get('name') or key} {_price(entry)}" for key, entry in rows]
    crammed = " ".join(sorted({w for t in texts for w in t.replace("_", " ").split()}))
    head = [HEADER, label] if label else [HEADER]
    longest = 0
    for question in (*_questions(rows), crammed):
        if block := _block(service, question):
            text = _text(service, question, label)
            assert text.splitlines() == [*head, *_lines(block)], question
            longest = max(longest, len(text))
    assert longest > OLD_LIMIT + 1000  # the broadest one: far over the old cut, nothing lost


def test_every_word_of_the_old_line_is_in_the_new_one_as_it_was_written(service, rows):
    """The gate matches characters: "compliance_takeover" is not found in "Compliance Takeover" (found by a reviewer)."""
    seen = set()
    for question in _questions(rows):
        block = _block(service, question)
        for (key, entry), line in zip(_entries(block), _lines(block), strict=True) if block else []:
            seen.add(key)
            for word in (*key.split(), _price(entry)):
                assert word.lower() in line.lower(), (key, word)
    assert len(seen) > 120 and sum("_" in key for key in seen) >= 5


@pytest.mark.parametrize(("question", "services"), SYNONYMS.items())
def test_a_row_asked_for_by_a_synonym_in_a_broad_question_reaches_the_judge(
    service, question, services
):
    """The whole road of a turn: what the judge of the sources reads is the text of the sealed package."""
    package = builder.seal_evidence(
        builder.PublicEvidence(builder.QueryDomain.GENERAL, [], False),
        user_query=question,
        history=[],
        thread_epoch=0,
        dlp=False,
        conversation_style=None,
    )
    (chunk,) = [c for c in package.chunks if c["collection"] == "pricing"]
    assert len("\n".join(_lines(_block(service, question)))) > OLD_LIMIT
    found = [line for line in chunk["text"].splitlines() if services[0] in line]
    assert len(found) >= len(services) and all(line.split(": ")[-1] for line in found)


def test_the_broadest_question_stays_a_size_that_can_be_sent(service, rows):
    """Nothing is cut in production: when the list outgrows this, a person decides, not the client's answer."""
    texts = [f"{key} {entry.get('name') or key} {_price(entry)}" for key, entry in rows]
    question = " ".join(sorted({w for t in texts for w in t.split()}))
    text = _text(service, question, LABELS[1])
    assert (
        len(text.splitlines()) > 125
    )  # nearly every row of the list: what is sent, header and label included
    assert OLD_LIMIT + 1000 < len(text) < 8000


def test_a_longer_list_is_not_cut_in_silence():
    items = {
        f"Service number {n}": {"name": f"Service number {n}", "price": f"{n}.000 IDR"}
        for n in range(600)
    }
    chunks: list[dict] = []
    builder._append_pricing_evidence_chunk(chunks, {"results": {"other": items}}, label="")
    assert len(chunks[0]["text"]) > 16000 and chunks[0]["text"].endswith(
        "Service number 599: 599.000 IDR"
    )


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
        assert line.startswith(name)
        if line != name:
            beside[key] = line.removeprefix(name)
    tiers = ("Tier 0-50", "Tier 50-100", "Tier 100-200", "Tier 200+")
    ids = (
        "compliance_takeover",
        "compliance_core_retainer_monthly",
        "compliance_employer_retainer_monthly",
        "pse_registration_fixed",
        "pmse_vat_assessment",
    )
    reports = [f"monthly_tax_{kind}::{tier}" for kind in ("basic", "bundled") for tier in tiers]
    renamed = (
        "ERP (Exit Re-entry Permit)",
        "Process IMTA & RPTKA Only (12 Months)",
        "Process IMTA & RPTKA Only (6 Months or Less)",
    )
    assert beside == {key: f" (also listed as: {key})" for key in (*tiers, *reports, *ids)} | {
        key: f" (earlier name: {key})" for key in renamed
    }


def test_a_row_without_a_name_shows_its_key():
    assert pricing.searchable_name("An older row", {"price": "1 IDR"}) == "An older row"
    assert pricing.searchable_name("An older row", {"name": None}) == "An older row"


def test_the_two_rows_that_share_a_key_can_be_told_apart(service):
    lines = [line for line in _text(service, "tier 0-50").splitlines() if "Tier 0-50" in line]
    assert len(lines) == len(set(lines)) == 2
    assert sum("without LKPM" in line for line in lines) == 1


def test_the_words_of_the_client_and_the_block_are_not_touched(service):
    question = "tier 0-50 for Someone Private"
    block = _block(service, question)
    before, chunks = copy.deepcopy(block), []
    builder._append_pricing_evidence_chunk(chunks, block)
    assert block == before and "someone" not in chunks[0]["text"].lower()
