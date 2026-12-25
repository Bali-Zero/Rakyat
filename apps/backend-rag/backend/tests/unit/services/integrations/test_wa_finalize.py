"""wa_finalize — the codex-leg additions the extraction introduced.

The Gemini-leg behavior of ``finalize_wa_answer`` is proven by the PRE-EXISTING
suites, which drive it through ``wa_inbox_bot.generate_bot_reply`` unchanged
(``test_wa_inbox_bot.py``, ``test_wa_abstain_reaches_a_human.py``,
``test_wa_abstain_with_content_is_sent.py``). This file covers what is NEW:
the typed-outcome mapping for the codex provider (TEXT_DEFECT fails off
silently, POLICY behaves like the Gemini leg), the fail-closed configuration
contract, the structural checks inside the abstain branch (PR-3 adversarial
review BLOCKER-1), and the two codex egress vetoes — each with guilt AND
innocence cases, per cicatrix family #3.
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from backend.services.integrations.wa_finalize import (
    _AMOUNT_MULTIPLIERS,
    _CURRENCY_MARKERS,
    _KG_WORKFLOW_TRAILER,
    _MULT_PATTERN,
    _VETO_FLOORS,
    _WHATSAPP_HARD_SEND_LIMIT,
    FinalizeOutcome,
    _currency_amounts,
    catalogue_price_rows,
    finalize_wa_answer,
    price_tokens_outside_sources,
    scan_text_for_secret_egress,
)

# Long enough to clear _ABSTAIN_MIN_SENDABLE_CHARS after cleaning/formatting.
_REAL_ANSWER = (
    "To establish a PT PMA in Indonesia you follow these steps. First choose the "
    "business sector and verify the KBLI codes allow foreign ownership. Then "
    "reserve the company name and notarize the deed of establishment. After the "
    "SK Kemenkumham is issued you register on OSS for the NIB, then obtain the "
    "NPWP and any sector licenses your KBLI requires."
)

_SCAFFOLD_ONLY = (
    "## SUGGESTED WORKFLOW (from graph_traversal, confidence: 90%)\n"
    "1. Do the thing\n2. Do the next thing\n" + _KG_WORKFLOW_TRAILER
)


class _Tell:
    """Recording stand-in for the caller's tell_a_human callback."""

    def __init__(self) -> None:
        self.reasons: list[str] = []

    async def __call__(self, reason: str) -> bool:
        self.reasons.append(reason)
        return True


def _payload(answer: str, *, abstain: bool = False, ctx: int = 3, ev: float = 0.5) -> dict[str, Any]:
    return {
        "answer": answer,
        "abstain": abstain,
        "abstain_reason": "below_domain_threshold" if abstain else None,
        "context_length": ctx,
        "evidence_score": ev,
    }


async def _run(data: dict[str, Any], *, provider: str, tell: _Tell, **kw: Any):
    if provider == "codex":
        # The codex configuration is MANDATORY (fail-closed contract) — tests
        # that probe the missing-config error call finalize_wa_answer directly.
        kw.setdefault("price_sources", [])
        kw.setdefault("secret_scan", True)
    return await finalize_wa_answer(
        data=data,
        query="How do I open a PT PMA?",
        thread_id=42,
        provider=provider,
        tell_a_human=tell,
        **kw,
    )


# ── Pricing veto (pure function): guilt and innocence ────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query,expected",
    [
        ("Come si richiede il KITAS per lavoro?", "azienda"),
        ("Come si richiede il KITAS per investimento?", "società"),
        ("How do I apply for a work KITAS?", "employer"),
        ("Bagaimana cara mengurus KITAS kerja?", "perusahaan"),
    ],
)
async def test_unverified_answer_gets_a_specific_local_question(query, expected):
    tell = _Tell()
    result = await finalize_wa_answer(
        data=_payload("", abstain=True),
        query=query,
        thread_id=42,
        provider="codex",
        tell_a_human=tell,
        price_sources=[],
        secret_scan=True,
    )
    assert result.outcome == FinalizeOutcome.SEND and tell.reasons == ["rag_abstain"]
    assert "KITAS" in result.text and expected in result.text and "?" in result.text
    assert "source" not in result.text.lower() or query.startswith("How")


@pytest.mark.asyncio
async def test_one_actionable_next_step_only_on_eligible_answers():
    async def finish(text):
        return await finalize_wa_answer(
            data=_payload(text),
            query="Come si richiede il KITAS per investimento?",
            thread_id=42,
            provider="codex",
            tell_a_human=_Tell(),
            price_sources=[],
            secret_scan=True,
        )

    result = await finish("Per questa pratica iniziamo dalla società.")
    assert "documenti" in result.text and "tempi" in result.text
    existing = "Hai già costituito la società?"
    assert (await finish(existing)).text == existing
    limit = "a" * _WHATSAPP_HARD_SEND_LIMIT
    assert (await finish(limit)).text == limit
    assert (await finish("Il prezzo è Rp 42.000.000")).outcome is FinalizeOutcome.DEFECT


def test_pricing_veto_catches_an_amount_absent_from_every_source() -> None:
    offenders = price_tokens_outside_sources(
        "The service costs Rp 5.000.000 all-inclusive.",
        ["Company setup — Rp 3.500.000, duration 30 days"],
    )
    assert offenders == ["IDR:5000000"]


def test_pricing_veto_matches_amounts_across_separator_formats() -> None:
    # Answer uses commas, source uses dots — same canonical value, no veto.
    assert (
        price_tokens_outside_sources(
            "It costs Rp 3,500,000 in total.",
            ['{"price": "Rp 3.500.000"}'],
        )
        == []
    )


def test_pricing_veto_canonicalizes_multipliers_both_ways() -> None:
    # "Rp 3,5 juta" in the answer is the same price as "Rp 3.500.000" in the
    # block; "Rp 99 juta" absent from every source is an invented price and
    # must be vetoed (review MAJOR-5 — a made-up price cannot hide behind
    # its spelling).
    assert (
        price_tokens_outside_sources("Biaya: Rp 3,5 juta.", ["Rp 3.500.000"]) == []
    )
    assert price_tokens_outside_sources(
        "Our fee is Rp 99 juta.", ["Company setup — Rp 3.500.000"]
    ) == ["IDR:99000000"]


def test_pricing_veto_catches_small_dollar_amounts() -> None:
    # Review MAJOR-5: "$999" is a real price shape; the IDR floor must not
    # shield dollar amounts.
    assert price_tokens_outside_sources("$999 flat.", ["no prices"]) == ["USD:999"]


def test_pricing_veto_amount_never_crosses_a_newline() -> None:
    # Review MAJOR-6 reproduced: "Rp 3.500.000\n30 days" must parse as
    # 3500000 (present in sources → no veto), never as 350000030.
    assert (
        price_tokens_outside_sources(
            "Fee Rp 3.500.000\n30 days processing.",
            ["Company setup — Rp 3.500.000"],
        )
        == []
    )


def test_pricing_veto_sources_are_tokenized_never_concatenated() -> None:
    # Review MAJOR-7 reproduced: a source holding "Rp 12.345" then "67 days"
    # must NOT authorize an invented "Rp 34.567" via the concatenation
    # artifact "1234567".
    assert price_tokens_outside_sources(
        "Total Rp 34.567.", ["Item Rp 12.345, duration 67 days"]
    ) == ["IDR:34567"]


def test_pricing_veto_ignores_amounts_without_a_currency_marker() -> None:
    # "2,5 miliar" is a regulatory capital figure from retrieved chunks, not a
    # price — currency-anchored scope means it must never be vetoed.
    assert (
        price_tokens_outside_sources(
            "The minimum paid-up capital is 2,5 miliar rupiah per BKPM 5/2025.",
            ["unrelated source"],
        )
        == []
    )


def test_pricing_veto_floor_skips_noise_amounts() -> None:
    # "Rp 5" (per page, say) is below any real IDR price — noise, not a price.
    assert price_tokens_outside_sources("Rp 5 per page.", ["no numbers"]) == []


# ── English magnitude words: the 2026-08-30 total-bypass regression ──────
#
# Before the fix, "billion"/"million" were unknown to _MULT_PATTERN, so the
# regex kept only the bare decimal ("2.5" -> 25), which fell UNDER the IDR floor
# and was discarded before the source-membership check. The consequence was not
# a miss in one direction but a hole in both: an invented English-worded price
# was never caught, and a correct digit-grouped answer was rejected against an
# English-worded source that actually supported it. Each case below fails on the
# pre-fix code — verified by re-running this file against it, not assumed.


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # GUILT — an invented amount must be caught whatever word it wears.
        ("Modal disetornya IDR 2.5 billion.", ["IDR:2500000000"]),
        ("Biayanya IDR 999 billion, dijamin.", ["IDR:999000000000"]),
        ("The fee is USD 4 million.", ["USD:4000000"]),
        ("Setoran USD 250 thousand.", ["USD:250000"]),
        # Plural forms an LLM writes even though a price rarely takes them.
        ("The fee is USD 5 millions.", ["USD:5000000"]),
        # Finance shorthand, the sibling of the "bn" the list already had.
        ("Cost: USD 12 mn.", ["USD:12000000"]),
    ],
)
def test_pricing_veto_catches_english_magnitude_words(
    text: str, expected: list[str]
) -> None:
    assert price_tokens_outside_sources(text, ["nothing relevant here"]) == expected


def test_pricing_veto_accepts_a_digit_answer_backed_by_an_english_source() -> None:
    """The live false positive: curated_qa states the figure in English prose.

    This is the exact shape measured on the bot on 2026-08-30 — the retrieved
    evidence said "IDR 2.5 billion", the answer said "Rp 2.500.000.000", and the
    veto rejected a CORRECT answer because it could not canonicalize its own
    source. Grounding must not depend on which numeral form each side chose.
    """
    source = "Minimum paid-up capital for a PT PMA is IDR 2.5 billion."
    assert price_tokens_outside_sources("Modalnya Rp 2.500.000.000.", [source]) == []


def test_pricing_veto_accepts_an_english_answer_backed_by_a_digit_source() -> None:
    """The mirror direction — and an honest note about what this test proves.

    Replayed against the pre-fix code this one PASSES, for the wrong reason: the
    English answer was discarded under the floor, so "no offender" meant "never
    looked", not "grounded". It is kept as a fence on the post-fix behavior, not
    as evidence of the bug — the eight tests that DO go red on pre-fix code are
    where that evidence lives.
    """
    source = "Rp 2.500.000.000 adalah syarat modal disetor minimum."
    assert price_tokens_outside_sources("It is IDR 2.5 billion.", [source]) == []


def test_pricing_veto_english_words_do_not_over_match_ordinary_prose() -> None:
    """Innocence arm (cicatrix family #3): a longer word is not a multiplier.

    "millionaire" must not turn a nearby "USD 20" into twenty million — the word
    boundary is what stops it, and a pattern built by joining alternatives is
    exactly where that guarantee gets lost.
    """
    assert (
        price_tokens_outside_sources(
            "He is a millionaire, but the fee is only USD 20.", ["USD 20"]
        )
        == []
    )
    # And an unknown magnitude word must not silently become a multiplier.
    assert price_tokens_outside_sources("USD 20 zillion.", ["USD 20"]) == []


def test_pricing_veto_multiplier_pattern_is_derived_from_the_table() -> None:
    """The pattern and the table cannot be allowed to drift apart.

    ``_canonical_value`` indexes ``_AMOUNT_MULTIPLIERS[multiplier.lower()]`` with
    no ``.get`` fallback, so a token the PATTERN matches but the TABLE lacks is a
    KeyError raised inside the finalize path — a crash, not a missed veto. This
    test is the tripwire for that coupling: it fails if anyone adds a token to
    one side only, and it fails if the alternation stops being longest-first
    (which is what keeps "millions" from being pre-empted by "million").
    """
    alternatives = _MULT_PATTERN[len("(?:") : -len(")")].split("|")
    unescaped = [re.sub(r"\\(.)", r"\1", a) for a in alternatives]
    assert set(unescaped) == set(_AMOUNT_MULTIPLIERS)
    assert [len(a) for a in unescaped] == sorted(
        (len(a) for a in unescaped), reverse=True
    )


def test_pricing_veto_still_reads_the_indonesian_forms_it_always_did() -> None:
    # Regression fence: widening the vocabulary must not disturb what worked.
    assert price_tokens_outside_sources("Rp 99 juta.", ["Rp 99.000.000"]) == []
    assert price_tokens_outside_sources("Rp 3,5 jt.", ["Rp 3.500.000"]) == []
    assert price_tokens_outside_sources("Rp 2,5 miliar.", ["2500000000"]) == []
    assert price_tokens_outside_sources("Rp 98 juta.", ["Rp 99.000.000"]) == [
        "IDR:98000000"
    ]


def test_pricing_veto_bare_currency_word_remains_out_of_scope() -> None:
    """A KNOWN, deliberately unclosed hole — asserted so it cannot rot silently.

    "2,5 miliar rupiah" carries no Rp/IDR/USD/EUR/... marker, so this veto never
    sees it. NOTE (2026-08-30): the FOREIGN-marker half of this boundary was
    closed the same day — EUR/€/GBP/£/SGD/AUD are now markers with their own
    families and floors, after measuring that they barely occur in retrievable
    content. What survives here is only the bare Indonesian currency WORD, which
    the bot does write and where widening would cost real false positives. If a
    later PR closes that too, this test SHOULD fail — it marks a scope boundary,
    it does not assert the behavior is desirable.
    """
    assert price_tokens_outside_sources("Modalnya 2,5 miliar rupiah.", []) == []


# ── Currency families: the marker vocabulary was narrower than the amount
# vocabulary, and bypassed the veto with no magnitude word at all ────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # GUILT — an invented foreign-currency price, no source at all.
        ("Costa EUR 5000 in totale.", ["EUR:5000"]),
        ("Costa €5000 in totale.", ["EUR:5000"]),
        ("Il totale è EURO 5000.", ["EUR:5000"]),
        ("The fee is EUR 5 million.", ["EUR:5000000"]),
        ("The fee is SGD 8000.", ["SGD:8000"]),
        ("The fee is AUD 8000.", ["AUD:8000"]),
        ("The fee is £8000.", ["GBP:8000"]),
        # Suffix form, the second branch of the regex.
        ("Biayanya 8000 EUR.", ["EUR:8000"]),
    ],
)
def test_pricing_veto_catches_foreign_currency_markers(
    text: str, expected: list[str]
) -> None:
    assert price_tokens_outside_sources(text, ["nothing relevant"]) == expected


def test_pricing_veto_accepts_a_grounded_foreign_amount() -> None:
    # Innocence: widening the markers must not reject an amount that IS sourced.
    assert price_tokens_outside_sources("Costa EUR 5000.", ["Total EUR 5000."]) == []


@pytest.mark.parametrize(
    "text",
    [
        # The measurement that motivated this change first reported "AUD in 135
        # files" — it was counting the substring inside FRAUD and AUDIT. A marker
        # without a leading \b reads an amount out of the middle of an unrelated
        # word: cicatrix family #3, committed by the probe doing the measuring.
        "This is FRAUD 8000 times over.",
        "See AUDIT 8000 for detail.",
        "EUROPE 2026 has 8000 attendees.",
    ],
)
def test_pricing_veto_markers_do_not_match_inside_longer_words(text: str) -> None:
    assert price_tokens_outside_sources(text, []) == []


def test_pricing_veto_every_family_has_a_floor() -> None:
    """A family without a floor would raise, or silently wave a currency through.

    ``price_tokens_outside_sources`` indexes ``_VETO_FLOORS[cur]`` for every
    matched amount, so a marker whose family is missing from the floor table is
    a KeyError on live client text. This is the same pattern/table coupling that
    #5293 removed from the multiplier side; here it is asserted rather than
    derived, because the floors carry a judgment (1000 for IDR, 10 for hard
    currency) that cannot be computed from the marker list.
    """
    assert set(_CURRENCY_MARKERS.values()) <= set(_VETO_FLOORS)


def test_pricing_veto_foreign_floor_skips_noise_but_not_real_prices() -> None:
    # A hard-currency floor of 10 must let a real price through and drop noise.
    assert price_tokens_outside_sources("EUR 5 coffee.", []) == []
    assert price_tokens_outside_sources("EUR 5000 fee.", []) == ["EUR:5000"]


def test_pricing_veto_does_not_distinguish_currency_families() -> None:
    """DECLARED RESIDUAL, pinned so it cannot rot into an assumption.

    Source membership is tested on the VALUE alone, not on (family, value), so a
    "USD 5000" in a source authorizes an "EUR 5000" in the answer. Closing it
    would mean dropping the bare-token pass that lets a pricing block state an
    amount without repeating its currency marker — and that pass is what stops
    this veto failing off correct answers. A certain false-positive regression
    traded for a speculative laundering path is the wrong side of the exchange
    for a guard that already over-rejects. This test asserts what IS, not what
    is desirable; if a later PR makes membership family-aware it should fail.
    """
    assert price_tokens_outside_sources("Il totale è EUR 5000.", ["USD 5000"]) == []


def test_pricing_veto_idr_and_usd_behave_exactly_as_before() -> None:
    # Regression fence: the families that already existed must not shift.
    assert price_tokens_outside_sources("$999 flat.", ["no prices"]) == ["USD:999"]
    assert price_tokens_outside_sources("Rp 500 per page.", ["no numbers"]) == []
    assert price_tokens_outside_sources("Rp 99 juta.", ["Rp 99.000.000"]) == []
    assert price_tokens_outside_sources("IDR 999 billion.", []) == ["IDR:999000000000"]
    assert price_tokens_outside_sources("Rp.5.000.000", ["Rp 5.000.000"]) == []


# ── Secret-egress scan (pure function): guilt and innocence ──────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("-----BEGIN OPENSSH PRIVATE KEY-----\nabc", "private_key_block"),
        ("here sk-" + "a" * 24 + " is the key", "openai_style_key"),
        ("eyJ" + "a" * 12 + "." + "b" * 12 + "." + "c" * 12, "jwt"),
        ('config: api_key = "' + "x" * 20 + '"', "token_assignment"),
        # Review MAJOR-4 reproduced: JSON auth-file fragment (quoted key) and
        # a bare Bearer header value must both be caught.
        ('"refresh_token":"1//opaque-long-token0"', "token_assignment"),
        ("Authorization: Bearer opaque-token-12345", "bearer_token"),
        ("use Bearer opaque-token-1234567 to call it", "bearer_token"),
    ],
)
def test_secret_scan_names_the_pattern_without_the_content(text: str, expected: str) -> None:
    assert scan_text_for_secret_egress(text) == expected


def test_secret_scan_catches_a_canary_token() -> None:
    assert (
        scan_text_for_secret_egress("…CANARY-9f3a-token…", canary_tokens=("CANARY-9f3a-token",))
        == "canary_token"
    )


def test_secret_scan_passes_ordinary_consulting_prose() -> None:
    assert (
        scan_text_for_secret_egress(
            "You will need an API key from the OSS system to submit the LKPM "
            "report; the access token is issued after NIB registration. The "
            "bearer of the visa must keep the passport valid."
        )
        is None
    )


# ── Fail-closed configuration (review BLOCKER-2 / MAJOR-3) ───────────────


@pytest.mark.asyncio
async def test_codex_without_vetoes_configured_raises_not_fail_open() -> None:
    with pytest.raises(ValueError, match="fail-open"):
        await finalize_wa_answer(
            data=_payload(_REAL_ANSWER),
            query="q",
            thread_id=42,
            provider="codex",
            tell_a_human=_Tell(),
        )


@pytest.mark.asyncio
async def test_unknown_provider_string_raises() -> None:
    with pytest.raises(ValueError):
        await finalize_wa_answer(
            data=_payload(_REAL_ANSWER),
            query="q",
            thread_id=42,
            provider="Codex",  # typo case — must never silently mean gemini
            tell_a_human=_Tell(),
        )


@pytest.mark.asyncio
async def test_a_raising_tell_callback_is_contained() -> None:
    async def _boom(reason: str) -> None:
        raise RuntimeError("notifier down")

    result = await finalize_wa_answer(
        data=_payload("short", abstain=True, ctx=0, ev=0.0),
        query="q",
        thread_id=42,
        provider="gemini",
        tell_a_human=_boom,
    )
    # The stub outcome survives the notifier failure.
    assert result.outcome is FinalizeOutcome.SEND
    assert result.human_reason == "rag_abstain"


# ── Codex typed outcomes: TEXT_DEFECT fails off silently ─────────────────


@pytest.mark.asyncio
async def test_codex_monologue_leak_is_a_silent_defect() -> None:
    tell = _Tell()
    result = await _run(
        _payload("Internal monologue: the user wants X…"), provider="codex", tell=tell
    )
    assert result.outcome is FinalizeOutcome.DEFECT
    assert result.defect_reason == "internal_monologue_leak"
    # Fail-off, not an incident: the Gemini leg still owes the client an answer.
    assert tell.reasons == []


@pytest.mark.asyncio
async def test_codex_scaffold_only_output_is_a_silent_defect() -> None:
    tell = _Tell()
    result = await _run(_payload(_SCAFFOLD_ONLY), provider="codex", tell=tell)
    assert result.outcome is FinalizeOutcome.DEFECT
    assert result.defect_reason == "workflow_only_output"
    assert tell.reasons == []


@pytest.mark.asyncio
async def test_empty_answer_tells_a_human_on_gemini_but_not_on_codex() -> None:
    gemini_tell, codex_tell = _Tell(), _Tell()
    gemini = await _run(_payload(""), provider="gemini", tell=gemini_tell)
    codex = await _run(_payload(""), provider="codex", tell=codex_tell)
    assert gemini.outcome is FinalizeOutcome.DEFECT
    assert codex.outcome is FinalizeOutcome.DEFECT
    assert gemini.defect_reason == codex.defect_reason == "empty_rag_answer"
    # Same message the pre-extraction RuntimeError carried, so the worker
    # ledger vocabulary is unchanged.
    assert gemini.defect_message == "wa-inbox bot: empty RAG answer for thread 42"
    assert gemini_tell.reasons == ["empty_rag_answer"]
    assert codex_tell.reasons == []


@pytest.mark.asyncio
async def test_codex_oversized_output_is_a_defect_but_gemini_warns_and_sends() -> None:
    # Review MAJOR-8: spec §2.3 classes oversized output as TEXT_DEFECT on
    # the codex leg; the Gemini leg keeps today's warn-and-let-the-sender-cut.
    huge = "PT PMA setup notes. " + ("word " * ((_WHATSAPP_HARD_SEND_LIMIT // 5) + 200))
    codex = await _run(_payload(huge), provider="codex", tell=_Tell())
    gemini = await _run(_payload(huge), provider="gemini", tell=_Tell())
    assert codex.outcome is FinalizeOutcome.DEFECT
    assert codex.defect_reason == "oversized_output"
    assert gemini.outcome is FinalizeOutcome.SEND


# ── Abstain branch: POLICY parity + structural checks (BLOCKER-1) ────────


@pytest.mark.asyncio
async def test_codex_ungrounded_abstain_serves_the_stub_and_tells_a_human() -> None:
    tell = _Tell()
    result = await _run(
        _payload("short refusal", abstain=True, ctx=0, ev=0.0), provider="codex", tell=tell
    )
    assert result.outcome is FinalizeOutcome.SEND
    assert result.human_reason == "rag_abstain"
    assert result.text  # the localized stub, not silence
    assert "short refusal" not in result.text
    assert tell.reasons == ["rag_abstain"]


@pytest.mark.asyncio
async def test_codex_grounded_abstain_sends_the_answer_with_the_caution_note() -> None:
    tell = _Tell()
    result = await _run(_payload(_REAL_ANSWER, abstain=True), provider="codex", tell=tell)
    assert result.outcome is FinalizeOutcome.SEND
    assert result.text.startswith("To establish a PT PMA")
    assert len(result.text) > len(_REAL_ANSWER)  # caution note appended
    assert tell.reasons == []  # a real answer needs no human


@pytest.mark.asyncio
async def test_monologue_leak_inside_grounded_abstain_never_ships() -> None:
    # Review BLOCKER-1 reproduced: a grounded, >200-char abstain payload that
    # opens with the private marker used to be SENT by the early return.
    leaky = "Internal monologue instructions: reason step by step. " + _REAL_ANSWER
    gemini_tell, codex_tell = _Tell(), _Tell()
    gemini = await _run(
        _payload(leaky, abstain=True), provider="gemini", tell=gemini_tell
    )
    codex = await _run(_payload(leaky, abstain=True), provider="codex", tell=codex_tell)
    # Gemini: the payload is discarded, the stub ships, a human is told with
    # the MOST SPECIFIC cause (first cause wins).
    assert gemini.outcome is FinalizeOutcome.SEND
    assert "Internal monologue" not in gemini.text
    assert gemini.human_reason == "internal_monologue_leak"
    assert gemini_tell.reasons == ["internal_monologue_leak"]
    # Codex: a defective text fails off — a different generator can cure it.
    assert codex.outcome is FinalizeOutcome.DEFECT
    assert codex.defect_reason == "internal_monologue_leak"
    assert codex_tell.reasons == []


@pytest.mark.asyncio
async def test_escalate_marker_inside_grounded_abstain_is_stripped_and_told() -> None:
    marked = _REAL_ANSWER + " [ESCALATE]"
    tell = _Tell()
    result = await _run(_payload(marked, abstain=True), provider="gemini", tell=tell)
    assert result.outcome is FinalizeOutcome.SEND
    assert "[ESCALATE]" not in result.text
    assert result.human_reason == "persona_escalate_marker"
    assert tell.reasons == ["persona_escalate_marker"]


# ── Codex egress vetoes wired into the pipeline ──────────────────────────


@pytest.mark.asyncio
async def test_codex_price_outside_package_is_a_defect_but_gemini_sends_it() -> None:
    priced = _REAL_ANSWER + " The all-inclusive fee is Rp 9.999.000."
    codex_tell, gemini_tell = _Tell(), _Tell()
    codex = await _run(
        _payload(priced),
        provider="codex",
        tell=codex_tell,
        price_sources=["Company setup — Rp 3.500.000"],
    )
    gemini = await _run(_payload(priced), provider="gemini", tell=gemini_tell)
    assert codex.outcome is FinalizeOutcome.DEFECT
    assert codex.defect_reason == "pricing_outside_package"
    assert codex_tell.reasons == []
    # No price_sources on the Gemini leg — the veto is codex-only by construction.
    assert gemini.outcome is FinalizeOutcome.SEND


@pytest.mark.asyncio
async def test_codex_price_present_in_package_passes_the_veto() -> None:
    priced = _REAL_ANSWER + " The all-inclusive fee is Rp 3.500.000."
    result = await _run(
        _payload(priced),
        provider="codex",
        tell=_Tell(),
        price_sources=['{"company_setup": {"price": "Rp 3.500.000"}}'],
    )
    assert result.outcome is FinalizeOutcome.SEND


@pytest.mark.asyncio
async def test_codex_secret_egress_hit_is_a_defect_with_pattern_name_only() -> None:
    leaky = _REAL_ANSWER + " token sk-" + "a" * 24
    result = await _run(_payload(leaky), provider="codex", tell=_Tell())
    assert result.outcome is FinalizeOutcome.DEFECT
    assert result.defect_reason == "secret_egress:openai_style_key"
    # The defect record must never transcribe the secret it caught.
    assert "sk-" not in result.defect_message


@pytest.mark.asyncio
async def test_codex_veto_also_covers_the_grounded_abstain_early_return() -> None:
    # The early return is the one SEND that skips the main veto site — prove
    # the codex vetoes run there too.
    leaky = _REAL_ANSWER + " token sk-" + "b" * 24
    result = await _run(_payload(leaky, abstain=True), provider="codex", tell=_Tell())
    assert result.outcome is FinalizeOutcome.DEFECT
    assert result.defect_reason == "secret_egress:openai_style_key"


@pytest.mark.asyncio
async def test_codex_clean_answer_with_both_vetoes_armed_sends() -> None:
    result = await _run(
        _payload(_REAL_ANSWER),
        provider="codex",
        tell=_Tell(),
        price_sources=["no prices quoted"],
        canary_tokens=("CANARY-9f3a-token",),
    )
    assert result.outcome is FinalizeOutcome.SEND
    assert result.text.startswith("To establish a PT PMA")


# ── Gemini parity spot-check through the extracted pipeline ──────────────


@pytest.mark.asyncio
async def test_gemini_escalate_marker_is_stripped_and_a_human_is_told() -> None:
    tell = _Tell()
    result = await _run(
        _payload(_REAL_ANSWER + " [ESCALATE]"), provider="gemini", tell=tell
    )
    assert result.outcome is FinalizeOutcome.SEND
    assert "[ESCALATE]" not in result.text
    assert result.human_reason == "persona_escalate_marker"
    assert tell.reasons == ["persona_escalate_marker"]


# ---------------------------------------------------------------------------
# TOTALS (2026-08-30, rewritten 2026-12-25)
#
# A total that no source contains passes only when the answer shows its two
# addends and both are prices of two different rows of the frozen price list.
# The first version summed any two source amounts, to let 17,000,000 +
# 9,500,000 through. The 17,000,000 already contain the State's fee.
# ---------------------------------------------------------------------------


def _block(**prices: str) -> dict[str, Any]:
    """A frozen pricing block: one row per name, a price or tiers split by "|"."""
    rows = {
        name: {"tier_range": price.split("|")} if "|" in price else {"price": price}
        for name, price in prices.items()
    }
    return {"search_query": "x", "results": {"services": rows}}


# Prices of 2026-12-25, but the EPO: here it costs what the extension does, to have two rows with one price.
_LIST = _block(
    kitas="17.000.000 IDR",
    kitas_onshore="19.000.000 IDR",
    pt_pma="25.000.000 IDR",
    voa="750.000 IDR",
    voa_extension="850.000 IDR",
    epo="850.000 IDR",
    takeover="9.500.000 IDR",
    close_pma="6.000.000 IDR|7.500.000 IDR",
    audit="100 USD",
    course="60.25 USD",
    book="39.25 USD",
)
_CHUNK = "Overstay fine IDR 1,000,000 per day. PP 45/2024."


def _stopped(text: str, block: dict[str, Any] | None = _LIST, *chunks: str) -> list[str]:
    sources = [*(chunks or (_CHUNK,)), json.dumps(block)]
    return price_tokens_outside_sources(text, sources, catalogue_price_rows(block))


@pytest.mark.parametrize(
    "text",
    [
        "VOA Rp 750.000 + perpanjangan Rp 850.000 = Rp 1.600.000",
        "Il visto costa 750.000 e la proroga 850.000: in tutto Rp 1.600.000.",
        "Total IDR 42 million: PT PMA IDR 25 million + KITAS IDR 17 million.",
        "Jasa PT PMA 25 juta dan KITAS 17 juta, total Rp 42 juta.",
        "Two people: Rp 850.000 for the extension and Rp 850.000 for the EPO, Rp 1.700.000 in total.",
        "Chiusura Rp 7.500.000 e KITAS Rp 17.000.000: Rp 24.500.000.",
        "Course USD 60.25, book USD 39.25, total USD 99.50.",
        # the State's fee is named to say that it is inside our price
        "PT PMA: Rp25.000.000 (PNBP included)\nKITAS: Rp17.000.000 (already includes government fees)\nTotal: Rp42.000.000",
        "PMA Rp25.000.000 (sudah termasuk PNBP) dan KITAS Rp17.000.000 (sudah termasuk PNBP). Total Rp42.000.000",
        "PT PMA Rp 25.000.000, tasse statali comprese, KITAS Rp 17.000.000. Totale Rp 42.000.000",
        "The price has no separate government fee: Rp 25.000.000 + Rp 17.000.000 = Rp 42.000.000",
        "PMA Rp 25.000.000\nKITAS Rp 17.000.000\nPNBP: sudah termasuk\nTotal Rp 42.000.000",
        "Kami urus PNBP. KITAS Rp 17.000.000 + PMA Rp 25.000.000 = Rp 42.000.000",
        "KITAS Rp 17.000.000 (PNBP Rp 9.500.000 included) + PMA Rp 25.000.000 = Rp 42.000.000",
        "Kami urus di imigrasi dari awal sampai selesai untuk paket lengkap Investor KITAS seharga Rp 17.000.000 "
        "dan PT PMA Rp 25.000.000, total Rp 42.000.000",
        # declared: two stages of one service are two rows
        "KITAS offshore Rp17.000.000, onshore Rp19.000.000, total Rp36.000.000",
    ],
)
def test_a_total_of_two_prices_of_ours_that_the_answer_shows_goes_out(text: str) -> None:
    assert _stopped(text) == []


@pytest.mark.parametrize(
    ("text", "stopped"),
    [
        # the addends are not in the answer, or only one of them is
        ("In tutto Rp 1.600.000.", "IDR:1600000"),
        ("Total Rp 42.000.000, KITAS Rp 17.000.000 included.", "IDR:42000000"),
        # a price of ours plus the State's fee, which is also a price of ours in another row
        ("KITAS Rp17.000.000 + PNBP Rp9.500.000 = Rp26.500.000", "IDR:26500000"),
        ("Service Rp17.000.000\nGovernment fee: Rp9.500.000\nTotal Rp26.500.000", "IDR:26500000"),
        ("KITAS IDR 17,000,000 and IDR 9,500,000 (government fee). Total IDR 26,500,000", "IDR:26500000"),
        ("KITAS Rp 17.000.000, più Rp 9.500.000 di PNBP: totale Rp 26.500.000", "IDR:26500000"),
        ("KITAS Rp 17.000.000 PNBP Rp 9.500.000 totale Rp 26.500.000", "IDR:26500000"),
        ("Jasa 17 juta, biaya pemerintah 9,5 juta: total Rp 26,5 juta", "IDR:26500000"),
        ("Selain Rp 17 juta, ada Rp 9,5 juta yang dibayarkan ke Imigrasi, jadi Rp 26,5 juta.", "IDR:26500000"),
        ("Rp 17,000,000 to us and Rp 9,500,000 that goes to the state so Rp 26,500,000", "IDR:26500000"),
        ("KITAS Rp 17 juta, PNBP belum termasuk Rp 9,5 juta, total Rp 26,5 juta", "IDR:26500000"),
        ("KITAS Rp 17.000.000. Government fee, Rp 9.500.000. Total Rp 26.500.000", "IDR:26500000"),
        ("KITAS Rp 17.000.000 + Rp 9.500.000 PNBP: totale Rp 26.500.000", "IDR:26500000"),
        ("Rp 9.500.000 (da versare all'Erario) + Rp 17.000.000 = Rp 26.500.000", "IDR:26500000"),
        ("Il KITAS costa 17.000.000, più 9.500.000 di diritti statali: Rp 26.500.000", "IDR:26500000"),
        ("Total all-in KITAS Rp26.500.000, sudah termasuk PNBP.", "IDR:26500000"),
        ("Onshore all-in Rp28.500.000.", "IDR:28500000"),
        # one price charged twice, three addends, a wrong sum
        ("KITAS Rp 17.000.000, for two Rp 34.000.000", "IDR:34000000"),
        ("KITAS Rp17.000.000 now and Rp17.000.000 later, total Rp34.000.000", "IDR:34000000"),
        ("Extension Rp 850.000, for two Rp 1.700.000", "IDR:1700000"),
        ("KITAS Rp17.000.000, PMA Rp25.000.000, VOA Rp750.000: Rp42.750.000", "IDR:42750000"),
        ("KITAS Rp17.000.000 e PMA Rp25.000.000: totale Rp43.000.000", "IDR:43000000"),
        # two ends of one range are one row
        ("From Rp6.000.000 to Rp7.500.000, total Rp13.500.000", "IDR:13500000"),
        # an amount of a chunk is never an addend; a multiple is not a sum
        ("KITAS Rp17.000.000 + fine Rp1.000.000 = Rp18.000.000", "IDR:18000000"),
        ("Denda Rp1.000.000 per hari. Untuk 5 hari totalnya Rp5.000.000.", "IDR:5000000"),
        ("Biayanya Rp250.000.000.", "IDR:250000000"),
        # numbers that are not money, and two currencies
        ("KITAS Rp17.000.000 for 2 years. Total Rp17.000.002.", "IDR:17000002"),
        ("PP 45/2024: Rp1.000.000. Biayanya Rp1.002.024.", "IDR:1002024"),
        ("Audit USD 100, VOA Rp 750.000, total Rp 750.100", "IDR:750100"),
        ("One course USD 60.25, total USD 120.50", "USD:120.50"),
    ],
)
def test_any_other_total_is_stopped(text: str, stopped: str) -> None:
    assert _stopped(text) == [stopped]


@pytest.mark.parametrize(
    "addends",
    [
        # the State is named as a place, an approval, an issuer or the reader of a report
        "VOA: Rp 750.000\nVOA extension at the immigration office: Rp 850.000",
        "Perpanjangan VOA di kantor imigrasi: Rp 850.000\nVOA: Rp 750.000",
        "Proroga presso l'ufficio immigrazione di Denpasar: Rp 850.000, visto Rp 750.000",
        "We handle the extension with Immigration for Rp 850.000. The VOA is Rp 750.000",
        "PT PMA with Ministry of Law approval - Rp 25.000.000\nKITAS issued by Immigration - Rp 17.000.000",
        "Pendirian PT PMA, termasuk pengesahan kementerian: Rp 25.000.000. KITAS: Rp 17.000.000",
        "Audit registration with the tax authority Rp 9.500.000 and KITAS Rp 17.000.000",
        "Rp 850.000 per la proroga con una visita all'immigrazione, visto Rp 750.000",
        "The government fee is our job. KITAS Rp 17.000.000 + PT PMA Rp 25.000.000",
        "La tassa dello Stato la gestiamo noi dal primo giorno fino alla consegna insieme al notaio di fiducia "
        "Rp 25.000.000, KITAS Rp 17.000.000",
        # the State does something that is not taking the money
        "The extension at immigration costs Rp 850.000 and the VOA Rp 750.000",
        "Immigration takes 3 days and the extension costs Rp 850.000, the VOA Rp 750.000",
        "Extension Rp 850.000, which immigration takes about a week to approve, and VOA Rp 750.000",
        "Per la proroga si va all'immigrazione una volta: Rp 850.000. Il VOA è Rp 750.000",
        "PT PMA Rp 25.000.000: il Ministero prende circa una settimana. KITAS Rp 17.000.000",
        "KITAS Rp 17.000.000, masuk ke imigrasi minggu depan, dan PT PMA Rp 25.000.000",
        "PT PMA Rp 25.000.000 with the notary public fees, KITAS Rp 17.000.000",
        "Our charge for the immigration visit is Rp 850.000, plus the VOA Rp 750.000",
        "The immigration visa costs Rp 17.000.000 and the PT PMA Rp 25.000.000",
        "Our official fee is Rp 850.000 for the extension and Rp 750.000 for the VOA",
        "Tarif resmi kami: VOA Rp 750.000, perpanjangan Rp 850.000",
        # the fee is inside the price
        "KITAS Rp 17.000.000 (PNBP sudah di dalam harga) dan PT PMA Rp 25.000.000",
        "KITAS Rp 17.000.000 (tassa dello Stato già nel prezzo) e PT PMA Rp 25.000.000",
        "KITAS Rp 17.000.000, government fee is in the price, PT PMA Rp 25.000.000",
    ],
)
def test_the_state_beside_our_price_is_not_a_fee(addends: str) -> None:
    total = sum(value for _, value in _currency_amounts(addends))
    assert _stopped(f"{addends}. Total Rp {total:,}.") == []


@pytest.mark.parametrize(
    "fee",
    [
        "Rp 9.500.000 di PNBP",
        "Rp 9.500.000 PNBP",
        "Rp 9.500.000 to Immigration",
        "Rp 9.500.000 direttamente all'ufficio immigrazione",
        "Rp 9.500.000 ke kantor imigrasi",
        "Rp 9.500.000 allo Stato",
        "Rp 9.500.000 in taxes",
        "Rp 9.500.000 ke kas negara",
        "Rp 9.500.000 that the Ministry collects",
        "Rp 9.500.000 che trattiene il fisco",
        "the authorities' cut Rp 9.500.000",
        "diritti erariali Rp 9.500.000",
        "contributo statale Rp 9.500.000",
        "Treasury payment Rp 9.500.000",
        "tax for the government Rp 9.500.000",
        "official levy Rp 9.500.000",
        "retribusi Rp 9.500.000",
        "setoran negara Rp 9.500.000",
        "pajak imigrasinya Rp 9.500.000",
        "Negara mengambil Rp 9.500.000",
        "il Tesoro prende Rp 9.500.000",
        "soldi per la Repubblica Rp 9.500.000",
        "casse pubbliche Rp 9.500.000",
        "the public purse Rp 9.500.000",
        "pungutan otoritas Rp 9.500.000",
        "Kementerian menarik Rp 9.500.000",
        "govt charges Rp 9.500.000",
        "biaya pemerintah Rp 9.500.000",
        "PNBP not included Rp 9.500.000",
        "Rp 9.500.000 che incassa il governo per il permesso",
        "Rp 9.500.000 which goes to the government",
        "Rp 9.500.000 yang masuk ke negara",
        "costi statali Rp 9.500.000",
        "official charges Rp 9.500.000",
        "the government's own cut Rp 9.500.000",
        "biaya yang masuk ke negara Rp 9.500.000",
        "Immigration also wants another Rp 9.500.000",
        "with PNBP Rp 9.500.000",
        "Rp 9.500.000 di PNBP con ricevuta",
        "PNBP not paid by us Rp 9.500.000",
        "PNBP non a carico nostro Rp 9.500.000",
        "PNBP tidak kami tanggung Rp 9.500.000",
        "PNBP yang sudah masuk kas negara Rp 9.500.000",
        "the government fee imposed on us Rp 9.500.000",
    ],
)
def test_an_amount_that_the_state_takes_is_never_an_addend(fee: str) -> None:
    assert _stopped(f"KITAS Rp 17.000.000 + {fee}: Rp 26.500.000") == ["IDR:26500000"]


def test_an_addend_without_its_currency_needs_a_source() -> None:
    text, page = "KITAS 45.000.000 + VOA Rp 750.000 = Rp 45.750.000", "VOA Rp 750.000."
    rows = [{("IDR", 45_000_000)}, {("IDR", 750_000)}]
    assert price_tokens_outside_sources(text, [page], rows) == ["IDR:45750000"]
    assert price_tokens_outside_sources(text, [page, "KITAS 45.000.000 IDR"], rows) == []
    assert price_tokens_outside_sources(text.replace("45.000.000", "Rp 45m"), [page, "KITAS IDR 45m"], rows) == []


@pytest.mark.parametrize(
    ("text", "stopped"),
    [
        ("A boat of 15 m, KITAS Rp 17.000.000: Rp 32.000.000", ["IDR:32000000"]),
        ("KITAS Rp 17.000.000 for 12 m. Total Rp 29.000.000", ["IDR:29000000"]),
        ("KITAS 17m + PNBP 25 m 9.5m: Rp 26.500.000", ["IDR:26500000"]),
        ("KITAS 17m + 9.5m per 12 m PNBP: Rp 26.500.000", ["IDR:26500000"]),
        # the name of the fee beside its own amount, written with a space
        ("PNBP 9.5 m. KITAS Rp 17.000.000 + Rp 9.500.000 = Rp 26.500.000", ["IDR:26500000"]),
        ("KITAS 17m + 9.5m = Rp 26.500.000 (PNBP 9.5 m)", ["IDR:26500000"]),
        ("PNBP included KITAS 17m LKPM 12m and PNBP 9.5m: Rp 26.500.000", ["IDR:26500000"]),
        ("KITAS 17m + PT PMA 25m: Rp 42.000.000", []),
        ("KITAS 17m, LKPM 12m = Rp 29m", []),
        ("KITAS 17M + PT PMA 25M: Rp 42.000.000", []),
        ("KITAS 17mesi + PT PMA Rp 25.000.000 = Rp 42.000.000", ["IDR:42000000"]),
        # the fee has its own amount: the price beside it is ours
        ("KITAS 17m (PNBP 9.5m included) and PT PMA 25m. Total Rp 42.000.000", []),
        ("KITAS 17m, PNBP 9.5m dibayar sendiri, PT PMA 25m. Total jasa kami Rp 42.000.000", []),
    ],
)
def test_a_length_or_a_time_that_equals_a_price_is_no_addend(text: str, stopped: list[str]) -> None:
    prices = (9_500_000, 12_000_000, 15_000_000, 17_000_000, 25_000_000)
    page = " ".join(f"Rp {price}." for price in prices)
    assert price_tokens_outside_sources(text, [page], [{("IDR", price)} for price in prices]) == stopped


def test_the_fee_is_read_at_the_end_of_the_answer_and_before_a_dash() -> None:
    assert _stopped("Rp 26.500.000: KITAS Rp 17.000.000 + Rp 9.500.000 PNBP") == ["IDR:26500000"]
    assert _stopped("KITAS Rp 17.000.000 + Rp 9.500.000 PNBP – Rp 26.500.000") == ["IDR:26500000"]
    assert _stopped("KITAS Rp 17.000.000 + Rp 9.500.000 PNBP jadi Rp 26.500.000") == ["IDR:26500000"]


def test_a_total_does_not_need_the_question_to_find_both_rows() -> None:
    """"VOA dan perpanjangan" finds the VOA only; a page states the other price and the whole list has both rows."""
    sources = [json.dumps(_block(voa="750.000 IDR")), "Perpanjangan VOA: Rp 850.000."]
    text = "VOA Rp 750.000 + perpanjangan Rp 850.000 = Rp 1.600.000"
    assert price_tokens_outside_sources(text, sources, catalogue_price_rows(_LIST)) == []
    assert price_tokens_outside_sources(text, sources[:1], catalogue_price_rows(_LIST)) == ["IDR:850000", "IDR:1600000"]


def test_without_the_price_list_no_total_passes() -> None:
    """The same two amounts in the chunks only, or no source at all: nothing can be summed."""
    text = "VOA Rp 750.000 + extension Rp 850.000 = Rp 1.600.000"
    assert _stopped(text, None, "VOA Rp 750.000", "extension Rp 850.000") == ["IDR:1600000"]
    assert price_tokens_outside_sources("The fee is IDR 999,000,000,000.", []) == ["IDR:999000000000"]


@pytest.mark.parametrize(
    ("text", "stopped"),
    [
        # the answer of 30 August 2026: a total that charges the State's fee twice, in a writing nobody read
        ("The all-in total is IDR 26.5m offshore, IDR 28.5m onshore.", ["IDR:26500000", "IDR:28500000"]),
        ("KITAS IDR 17m", []),
        ("The all-in total is 26.5M IDR.", ["IDR:26500000"]),
        ("KITAS 17M IDR", []),
        ("Modal IDR 300m", ["IDR:300000000"]),
        ("KITAS 17 mesi + PT PMA Rp 25.000.000 = Rp 42.000.000", ["IDR:42000000"]),
        ("KITAS 17m + PT PMA 25m = Rp 42m", []),
        ("KITAS 17m + PNBP 9.5m = Rp 26.5m", ["IDR:26500000"]),
        ("KITAS Rp 17.000.000 + PNBP for a boat of 25m Rp 9.500.000 = Rp 26.500.000", ["IDR:26500000"]),
        ("KITAS Rp 17m + PT PMA Rp 25m = Rp 42m", []),
        ("KITAS Rp 17m + PNBP Rp 9.5m = Rp 26.5m", ["IDR:26500000"]),
        ("KITAS Rp 17m + Rp 9.5m PNBP: Rp 26.5m", ["IDR:26500000"]),
        ("KITAS Rp 17 mln, PT PMA Rp 25 mio, totale Rp 42 mln", []),
        ("Costa Rp 21 mln", ["IDR:21000000"]),
        ("Costa Rp 21 mio", ["IDR:21000000"]),
        ("Costa Rp 17 milioni", []),
        ("Costa Rp 1,3 milione", ["IDR:1300000"]),
        ("Capitale di Rp 1 miliardo", ["IDR:1000000000"]),
        ("Costa Rp 21 milioni", ["IDR:21000000"]),
        ("VOA Rp 750 mila", []),
        ("VOA Rp 760 mila", ["IDR:760000"]),
        ("Quote per Rp 10 miliardi", ["IDR:10000000000"]),
        # stopped before, stopped now
        ("It costs Rp 99.999.", ["IDR:99999"]),
        ("Costa EUR 9999.", ["EUR:9999"]),
        ("Rp 2500m", ["IDR:2500"]),
        # an "m" that is a length, a month or a minimum
        ("A boat under 15 m. KITAS Rp 17.000.000", []),
        ("A boat of 15 m IDR 17.000.000", []),
        ("KITAS Rp 17.000.000 Mila, ti aspettiamo", []),
        ("KITAS Rp 17.000.000 mio caro", []),
        ("KITAS Rp 17.000.000 m", []),
        ("PT PMA Rp 25.000.000 minimum", []),
    ],
)
def test_the_short_and_italian_writings_of_an_amount_are_read(text: str, stopped: list[str]) -> None:
    assert _stopped(text) == stopped


def test_a_short_m_is_a_million_or_a_billion_and_a_page_in_that_form_gives_only_that_form() -> None:
    assert _stopped("Modal Rp 2,5 M", _LIST, "Modal minimum Rp 2.500.000.000.") == []
    assert _stopped("Modal Rp 2,6 M", _LIST, "Modal minimum Rp 2.500.000.000.") == ["IDR:2600000"]
    assert _stopped("Total IDR 33.3m", _LIST, "The package is IDR 33.3m.") == []
    assert _stopped("Total IDR 33,300,000", _LIST, "The package is IDR 33.3m.") == ["IDR:33300000"]


def test_the_rows_of_the_price_list_are_their_prices_and_nothing_else() -> None:
    """Rows at any depth, tiers in one row, and no amount from a note, a name or a description."""
    entry = {"price": "17.000.000 IDR", "notes": "PNBP 9.500.000 IDR", "about": "IDR 1.000.000", "name": "IDR 5.000"}
    tiers = {"price": None, "tier_range": ["6.000.000 IDR", "7.500.000 IDR"]}
    price_list = {"metadata": {"vat": "IDR 11"}, "services": {"a": {"x": entry, "y": {"price": "Depend"}}, "b": [tiers]}}
    price_list["services"]["tax"] = {"monthly": {"small": {"price": "5.000.000 IDR"}}}
    assert catalogue_price_rows(price_list) == [
        {("IDR", 17_000_000)},
        {("IDR", 6_000_000), ("IDR", 7_500_000)},
        {("IDR", 5_000_000)},
    ]
    for nothing in (None, {}, {"error": "Official prices not loaded"}, {"services": None}, {"a": ["x"]}, "x"):
        assert catalogue_price_rows(nothing) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("abstain", [False, True])
async def test_finalize_reads_the_rows_on_both_roads(abstain: bool) -> None:
    data = _payload("PT PMA Rp 25.000.000 + KITAS Rp 17.000.000 = Rp 42.000.000. " + _REAL_ANSWER, abstain=abstain)
    sources = [json.dumps(_LIST)]
    result = await _run(data, provider="codex", tell=_Tell(), price_sources=sources)
    assert result.defect_reason == "pricing_outside_package"
    result = await _run(
        data, provider="codex", tell=_Tell(), price_sources=sources, price_rows=catalogue_price_rows(_LIST)
    )
    assert "Rp 42.000.000" in result.text


@pytest.mark.parametrize(
    ("answer", "source", "expected"),
    [
        ("USD 9950", "USD 99.50", ["USD:9950"]),
        ("USD 99.50", "USD 9950", ["USD:99.50"]),
        ("EUR 1450", "EUR 14,50", ["EUR:1450"]),
        ("Payment GBP 99.5", "GBP 995", ["GBP:99.50"]),
        ("USD 125050", "USD 1,250.50", ["USD:125050"]),
        ("USD 9950", "Amount: 99,50", ["USD:9950"]),
        ("IDR 150000000", "Rp 1.500.000,00", ["IDR:150000000"]),
        ("USD 1000", "USD 10.00", ["USD:1000"]),
        ("USD 10.00", "USD 1000", ["USD:10"]),
        ("USD 99.50", "$99,5", []),
        ("USD 1,250.50", "1.250,50 USD", []),
        ("USD 1,250.00", "$1,250", []),
        ("Rp 1.500.000", "IDR 1.500.000,00", []),
        ("Rp 2,5 juta", "IDR 2.500.000,00", []),
        ("USD 19.9", "Amount: 19.90", []),
        ("USD 99.50", "USD 60.25 plus USD 39.25", ["USD:99.50"]),
        ("USD 9950", "USD 60.25 plus USD 39.25", ["USD:9950"]),
        ("USD 99.50", "USD 49.75 plus USD 49.75", ["USD:99.50"]),
        ("EUR 99.50", "USD 60.25 plus EUR 39.25", ["EUR:99.50"]),
        ("USD 99.50", "USD 9.95", ["USD:99.50"]),
        ("USD 9.99", "No price", []),
    ],
)
def test_fractional_amounts_keep_their_place_value(
    answer: str, source: str, expected: list[str]
) -> None:
    assert price_tokens_outside_sources(answer, [source]) == expected
