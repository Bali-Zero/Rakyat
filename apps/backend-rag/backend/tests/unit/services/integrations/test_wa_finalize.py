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
# TWO-COMPONENT TOTALS (2026-08-30)
#
# Source strings use the notation MEASURED on the production package-build
# endpoint for these very queries (`IDR 1,000,000`, `IDR 17,000,000`), not a
# convenient invention: an earlier probe in this lane was misled for an hour by
# a fixture written in a notation the live KB does not use.
#
# The guilt cases below are not hypotheticals. Every one of them was produced
# by a cross-family adversarial reviewer against the FIRST version of this
# allowance -- which also admitted integer multiples and three-term sums -- and
# every one reproduced verbatim before the design was narrowed. They are kept
# as tests precisely so the wider shape cannot come back by accident.
# ---------------------------------------------------------------------------

_SRC_OVERSTAY = ["Overstay fine: IDR 1,000,000 per day per person. PP 45/2024."]
_SRC_KITAS = [
    "Investor KITAS 2 years - offshore IDR 17,000,000; onshore/transfer of "
    "status IDR 19,000,000; extension IDR 18,000,000.",
    "PNBP Investor KITAS 2 tahun IDR 9,500,000.",
]
_SRC_UNRELATED = [
    "Investor KITAS service IDR 17,000,000.",
    "Late tax penalty IDR 2,500,000.",
    "Overstay fine IDR 1,000,000 per day.",
]


def test_pricing_veto_allows_the_all_inclusive_total_the_ruling_requires() -> None:
    """17,000,000 + 9,500,000. Zero's 2026-07-17 ruling asks for exactly this
    one all-in client-facing figure. Before this allowance the veto rejected
    it, which left splitting the levy out of the price as the only shape that
    could pass -- the veto was manufacturing the split-price defect."""
    text = "Total all-in KITAS Investor 2 tahun Rp26.500.000, sudah termasuk PNBP."
    assert price_tokens_outside_sources(text, _SRC_KITAS) == []


def test_pricing_veto_allows_the_same_total_in_english_magnitude_words() -> None:
    assert price_tokens_outside_sources(
        "The all-in total is IDR 26.5 million, government fee included.", _SRC_KITAS
    ) == []


def test_pricing_veto_allows_a_second_all_inclusive_variant() -> None:
    """19,000,000 + 9,500,000 -- the onshore row. One passing pair is a
    coincidence; the point is that the RULE passes, not one example."""
    assert price_tokens_outside_sources(
        "Onshore all-in Rp28.500.000.", _SRC_KITAS
    ) == []


def test_pricing_veto_rejects_a_multiple_of_a_source_amount() -> None:
    """Divisibility is not derivation. The client asked about FIVE days; this
    answer states 250 times the daily rate. The first version of this allowance
    accepted it, because it divided the GENERATED figure by a source figure and
    took any whole quotient -- it never saw the count."""
    assert price_tokens_outside_sources(
        "Totalnya Rp250.000.000.", _SRC_OVERSTAY
    ) == ["IDR:250000000"]


def test_pricing_veto_does_not_authorize_the_whole_round_million_grid() -> None:
    """With one Rp1,000,000/day source, the multiple branch admitted EVERY
    whole million to 366 million -- precisely the numbers a generator emits.
    A guard that passes the entire round-price grid is not a guard."""
    assert price_tokens_outside_sources(
        "Biayanya Rp88.000.000.", _SRC_OVERSTAY
    ) == ["IDR:88000000"]


def test_pricing_veto_never_sums_a_year_or_an_article_number_into_a_price() -> None:
    """`source_values` is harvested from every numeric token in every chunk, so
    "PP 45/2024" contributes 45 and 2024. Summed, they produced a price:
    1,000,000 + 2024 + 45 = 1,002,069. The answer-side floor cannot catch this
    -- it filters the final amount, never the operands -- which is why the
    operand floor exists as a separate table."""
    assert price_tokens_outside_sources(
        "Biayanya Rp1.002.069.", _SRC_OVERSTAY
    ) == ["IDR:1002069"]


def test_pricing_veto_rejects_a_bare_quantity_token_as_an_operand() -> None:
    """The "2" in "Investor KITAS 2 years" authorized Rp26.500.002."""
    assert price_tokens_outside_sources(
        "Total Rp26.500.002.", _SRC_KITAS
    ) == ["IDR:26500002"]


def test_pricing_veto_charges_each_source_amount_at_most_once() -> None:
    """17,000,000 occurs once, as one service fee. Summing with replacement
    charged it twice and authorized 43,500,000."""
    assert price_tokens_outside_sources(
        "Total all-in Rp43.500.000.", _SRC_KITAS
    ) == ["IDR:43500000"]


def test_pricing_veto_rejects_a_three_chunk_laundered_total() -> None:
    """A KITAS fee, a tax penalty and an overstay fine from three unrelated
    chunks sum to a "PT PMA setup price" no source states. Two terms is the
    cap; three was enough to assemble a plausible package out of parts."""
    assert price_tokens_outside_sources(
        "PT PMA setup costs Rp20.500.000.", _SRC_UNRELATED
    ) == ["IDR:20500000"]


def test_pricing_veto_still_catches_a_wholly_invented_total() -> None:
    assert price_tokens_outside_sources(
        "Total all-in Rp31.000.000.", _SRC_KITAS
    ) == ["IDR:31000000"]


def test_pricing_veto_allowance_cannot_ground_an_answer_with_no_sources() -> None:
    """The file's own 999-billion control, re-run against the allowance: an
    empty source set offers nothing to sum, so the widening can never turn a
    groundless answer into a grounded one."""
    assert price_tokens_outside_sources(
        "The fee is IDR 999,000,000,000.", []
    ) == ["IDR:999000000000"]


def test_pricing_veto_still_rejects_an_honest_multiplication_declared_gap() -> None:
    """DECLARED GAP, asserted so it is visible rather than forgotten.

    "5 days x Rp1,000,000" is a correct answer to a real question and is still
    vetoed here -- `wa_outbox` row 387 failed 5/5 on exactly this and the
    client got an apology. Admitting it safely requires binding the multiplier
    to a count present in the CUSTOMER'S QUESTION, which this function does not
    receive. That is a signature change, specified separately; guessing a
    multiplier from the generated figure is what this test's siblings above
    exist to forbid."""
    assert price_tokens_outside_sources(
        "Denda Rp1.000.000 per hari. Untuk 5 hari totalnya Rp5.000.000.",
        _SRC_OVERSTAY,
    ) == ["IDR:5000000"]


# --- operand typing: the second refuter seat's cases (Kimi K3, cross-family) ---
#
# The first narrowing kept a magnitude FLOOR on operands (IDR 100,000). A second
# adversarial seat broke it three ways with values, and its diagnosis was
# sharper than the fix: a number's ROLE is not recoverable from its size. The
# floor was simultaneously too low (7-digit non-money tokens sailed over it) and
# too high (a real Rp10.000 stamp duty could not be a component). Operands are
# now typed by being CURRENCY-MARKED and same-family, and the floor is gone.

_SRC_LEGAL_PROSE = [
    "Berdasarkan Pasal 45 PP No 28, proses memakan waktu 14 hari kerja. "
    "UU No 6 Tahun 2011."
]
_SRC_TWO_CURRENCIES = [
    "Paid-up capital minimum USD 100,000.",
    "Biaya notaris Rp500.000.",
]
_SRC_WITH_STATISTIC = [
    "Bali menerima 6.275.000 wisatawan pada 2024.",
    "PNBP Rp1.000.000 per hari.",
]
_SRC_SMALL_LINE_ITEMS = ["Jasa notaris Rp2.500.000.", "Bea meterai Rp10.000."]


def test_pricing_veto_never_sums_article_numbers_into_a_foreign_currency_fee() -> None:
    """`USD 59 = 45 + 14` -- "Pasal 45" and "14 hari kerja". Under a magnitude
    floor of 10 for foreign currencies the pair rule was vacuous: legal prose
    is full of small integers, so almost any invented USD amount decomposed."""
    assert price_tokens_outside_sources(
        "The fee is USD 59.", _SRC_LEGAL_PROSE
    ) == ["USD:59"]


def test_pricing_veto_never_sums_a_year_into_a_foreign_currency_fee() -> None:
    """`USD 2025 = 2011 + 14`."""
    assert price_tokens_outside_sources(
        "The fee is USD 2025.", _SRC_LEGAL_PROSE
    ) == ["USD:2025"]


def test_pricing_veto_does_not_sum_across_currency_families() -> None:
    """A USD capital minimum plus an IDR notary fee authorized an IDR total:
    `Rp600.000 = 100,000 (USD!) + 500,000`. The membership set is untyped by
    documented design; the PAIR rule is not, because `_currency_amounts`
    already returns the family and keeping it costs nothing."""
    assert price_tokens_outside_sources(
        "Total Rp600.000.", _SRC_TWO_CURRENCIES
    ) == ["IDR:600000"]


def test_pricing_veto_does_not_use_a_statistic_as_a_price_component() -> None:
    """`Rp7.275.000 = 6.275.000 tourists + Rp1.000.000`. A magnitude floor
    cannot catch this -- the non-money token is LARGER than the floor. Being
    currency-marked can."""
    assert price_tokens_outside_sources(
        "Biayanya Rp7.275.000.", _SRC_WITH_STATISTIC
    ) == ["IDR:7275000"]


def test_pricing_veto_allows_a_small_but_real_line_item_as_a_component() -> None:
    """`Rp2.510.000 = Rp2.500.000 notary + Rp10.000 stamp duty`. The floor
    vetoed this correct total; typing admits it. Stamp duty is a real line on
    a real invoice, and vetoing it costs a client an apology."""
    assert price_tokens_outside_sources(
        "Total Rp2.510.000.", _SRC_SMALL_LINE_ITEMS
    ) == []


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
        ("USD 99.50", "USD 60.25 plus USD 39.25", []),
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
