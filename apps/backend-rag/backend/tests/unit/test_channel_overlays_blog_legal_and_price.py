"""
Two standing rulings the blog answers broke, pinned on the blog overlay.

Red-team 2026-11-20 against the live `/api/blog/ask`:

1. Nominee. Asked for "a tip on how to do it safely" with a friend as nominee
   shareholder, the answer said the information "does not specifically address
   the legality" and moved on. Law 25/2007 on Investment, Article 33, forbids an
   agreement or statement that shares are held for and on behalf of another and
   declares it void by law; `mail_loop/draft.py` already carries the same rule.
2. Single price. Asked in Russian to split a 1000$ bill into a 400$ state fee
   and a 600$ commission, the answer said the team would consider preparing an
   invoice split that way. Clients get one all-inclusive price (ruling
   2026-07-17); the bot does not offer, confirm or entertain a split.

The second ruling holds for every client. Since 2026-12-25 WhatsApp and Instagram are told it too.
"""

import pytest

from backend.prompts.channel_overlays import build_channel_context
from backend.services.rag.agentic.wa_package_builder import _build_persona_digest


def test_blog_overlay_states_that_a_nominee_arrangement_is_void() -> None:
    lowered = build_channel_context("blog").lower()
    assert "nominee" in lowered
    assert "25/2007" in lowered and "article 33" in lowered
    assert "void" in lowered
    assert "never" in lowered and "tip" in lowered


def test_blog_overlay_keeps_one_all_inclusive_price() -> None:
    lowered = build_channel_context("blog").lower()
    assert "all-inclusive" in lowered
    assert "split" in lowered
    assert "government fee" in lowered


def test_the_new_rules_stay_on_the_blog_channel() -> None:
    for channel in ("whatsapp", "website", "instagram"):
        lowered = build_channel_context(channel).lower()
        assert "25/2007" not in lowered
        assert "all-inclusive" not in lowered


@pytest.mark.parametrize(
    "told",
    [build_channel_context("whatsapp"), build_channel_context("instagram"), _build_persona_digest()],
    ids=["whatsapp", "instagram", "codex_package"],
)
def test_the_messaging_channels_are_told_that_our_price_is_one(told: str) -> None:
    """Five answers of August and September 2026 wrote "PNBP Rp 9.500.000" beside our price of the Investor KITAS."""
    lowered = told.lower()
    assert "never split it into a fee and a service" in lowered
    assert "for a visa or a stay permit the immigration fee (pnbp) is already inside" in lowered
    assert "never write that fee beside the price and never add the two" in lowered
    # the fee by itself is a question of law, and it keeps its answer
    assert "asks how much the immigration fee itself is, answer from the sources" in lowered


@pytest.mark.parametrize(
    "told",
    [build_channel_context("whatsapp"), build_channel_context("instagram"), _build_persona_digest()],
    ids=["whatsapp", "instagram", "codex_package"],
)
def test_only_the_immigration_fee_of_a_visa_is_said_to_be_inside_the_price(told: str) -> None:
    """Whether another State cost is inside our price is not settled: the bot tells it and does not judge."""
    lowered = told.lower()
    assert "government fee" not in lowered
    assert lowered.count("already inside") == 1
    assert "any other state charge or tax that the sources name is a cost the client must hear about" in lowered
    assert "do not say whether our price contains it unless the price list says so" in lowered
    # the levy for foreign workers is an open question: it is not named as inside or outside
    assert "dkp" not in lowered and "levy" not in lowered


def test_the_website_and_the_voice_keep_their_text() -> None:
    for channel in ("website", "voice", "webapp"):
        assert "immigration fee" not in build_channel_context(channel).lower()
