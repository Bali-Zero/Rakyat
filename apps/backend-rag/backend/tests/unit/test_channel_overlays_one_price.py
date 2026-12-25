"""One text on our price for WhatsApp, Instagram, the site chat and the blog (owner, 2026-07-17 and 2026-12-25)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from backend.prompts import few_shot_examples, whatsapp_persona
from backend.prompts.channel_overlays import ONE_PRICE, build_channel_context
from backend.services.rag.agentic import fast_answer
from backend.services.rag.agentic.wa_package_builder import _build_persona_digest

_LIST = Path(__file__).resolve().parents[2] / "data" / "bali_zero_official_prices_2026.json"
_SENTENCES = re.split(r"(?<=\.) (?=[A-Z])", ONE_PRICE)


def _sentence(words: str) -> str:
    (found,) = [sentence for sentence in _SENTENCES if words in sentence]
    return found


def _rows(node: object) -> list[dict]:
    if not isinstance(node, dict):
        return []
    own = [node] if "description_en" in node and "name" in node else []
    return own + [row for child in node.values() for row in _rows(child)]


@pytest.mark.parametrize(
    "told",
    [
        build_channel_context("whatsapp"),
        build_channel_context("instagram"),
        build_channel_context("blog"),
        _build_persona_digest(),
        fast_answer._RULES.format(today="2026-01-01", one_price=fast_answer.ONE_PRICE),
    ],
    ids=["whatsapp", "instagram", "blog", "codex_package", "site_chat"],
)
def test_every_channel_that_gives_a_price_is_told_the_same(told: str) -> None:
    assert told.count(ONE_PRICE) == 1
    assert "all-inclusive" not in told  # the older wording, which forbade every government fee


def test_the_government_fees_of_the_service_are_inside() -> None:
    assert "never split it into a government fee and a service" in _SENTENCES[0]
    inside = _sentence("already inside it")
    assert "PNBP" in inside
    assert (
        "for a working KITAS or the stand-alone RPTKA also the DKP-TKA of USD 100 a month" in inside
    )
    assert "never write such a fee beside the price and never add the two" in inside


def test_the_exceptions_are_the_rows_whose_text_excludes_government_fees() -> None:
    rows = _rows(json.loads(_LIST.read_text(encoding="utf-8"))["services"])
    excluded = [row["name"] for row in rows if "government fees excluded" in row["description_en"]]
    assert len(excluded) == 5
    exception = _sentence("government fees are extra")
    assert "say so whenever you give one of these five prices" in exception
    names = re.split(r", | and ", exception.split(": ", 1)[1].split(", where ")[0])
    assert sorted(names) == sorted(name.split(" (")[0] for name in excluded)


def test_no_price_is_left_to_a_colleague() -> None:
    """The owner closed the stand-alone RPTKA on 2026-12-25: its price is complete too."""
    assert "colleague" not in ONE_PRICE
    assert ONE_PRICE.count("RPTKA") == 1


@pytest.mark.parametrize(
    "examples",
    [
        whatsapp_persona.FEW_SHOT_EXAMPLES,
        few_shot_examples.WHATSAPP_FEW_SHOT_EXAMPLES,
        few_shot_examples.GENERAL_FEW_SHOT_EXAMPLES,
    ],
    ids=["whatsapp_persona", "whatsapp", "general"],
)
def test_no_example_chat_asks_for_the_levy_beside_the_price(examples: list[dict]) -> None:
    said = " ".join(turn["content"] for turn in examples if turn["role"] == "assistant")
    assert len(said) > 500
    assert not re.search(r"\b(?:DPKK|DKP-?TKA)\b|\$ ?1[.,]?200", said, re.IGNORECASE)


def test_what_the_client_owes_is_never_said_to_be_inside() -> None:
    owed = _sentence("Taxes (")
    for word in ("income tax", "VAT", "BPHTB", "fines", "deposits", "company capital"):
        assert word in owed
    assert (
        "are never inside our price: never say that they are, and mention them when the sources do"
        in owed
    )


def test_a_question_on_the_fee_itself_keeps_its_answer() -> None:
    assert _SENTENCES[-1] == (
        "If the client asks how much a government fee itself is, answer from the sources, with no Bali Zero price in "
        "that answer."
    )


def test_the_channels_that_carry_no_price_text_keep_theirs() -> None:
    for channel in ("website", "voice", "webapp"):
        assert "government fee" not in build_channel_context(channel).lower()
