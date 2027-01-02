"""WA answer finalization pipeline — ONE sequence, used by BOTH generation legs.

Extracted 2026-08-19 from ``wa_inbox_bot.generate_bot_reply``'s post-generation
tail (BOT-V4 S2, spec
``research/operations/2026-08-19-bot-chatgpt-provider-broker-spec.md`` §2.3):
the sequence that turns a raw RAG/LLM payload into either "text safe to send on
WhatsApp" or a typed defect. Before this module, that sequence lived inline in
the Gemini leg only; the codex broker leg (S2 PR-5) needs the SAME pipeline, and
two hand-maintained copies of a safety sequence is how ``wa_inbox_bot`` and
``whatsapp_chat`` drifted apart on the ``[ESCALATE]`` marker in the first place.

Behavior contract:
    * ``provider="gemini"`` is BEHAVIOR-PRESERVING against the pre-extraction
      ``generate_bot_reply`` tail: same branch order, same log lines, same
      human-notification points, same returned text, and the same
      ``RuntimeError`` messages (the caller raises them from
      ``FinalizeResult.defect_message`` so the worker's retry ladder sees
      identical exceptions).
    * ``provider="codex"`` maps the spec's typed outcomes onto the same
      sequence: every branch where the TEXT ITSELF is defective (empty payload,
      internal-monologue leak — including inside a grounded abstain answer,
      scaffold-only output, empty after strip/format, oversized output,
      pricing veto, secret-egress hit) returns ``DEFECT`` WITHOUT serving a stub
      and WITHOUT telling a human — the caller (``wa_codex_leg.attempt``) falls
      off into the WORKER's retry ladder, not to a second generator (Gemini was
      retired from this worker 2026-08-27, Zero: "spegni gemini e collega
      chatgpt"): a LATER codex-leg attempt against a fresh claim re-enters this
      same pipeline, so the client still gets an answer once a clean attempt
      lands, and the silent-client alarm stays with the leg that owns it (spec
      §2.3 TEXT_DEFECT). The abstain-label branch is the one POLICY branch:
      its verdict derives from the frozen evidence, not from who wrote the
      text, so it behaves identically on both providers (stub + tell a human —
      failing off could not change the verdict, spec §2.3 POLICY).

Codex-only egress vetoes (inert on the Gemini leg by construction):
    * Pricing veto — every currency-marked amount in the answer must appear in
      at least one of the caller-supplied ``price_sources`` (the package's
      PricingTool block plus its retrieved chunks). Runs only when
      ``price_sources`` is provided, which only the codex worker leg does.
    * Secret-egress scan — pattern scan (key blocks, JWT shapes, token
      assignments, caller-supplied canary tokens) on text produced by the
      sandboxed executor. Runs only when ``secret_scan=True``. Never logs or
      returns the matched content — pattern NAME only (CLAUDE.md §14).

This module never talks to Telegram itself: the caller passes ``tell_a_human``
(a one-argument async callable) so ``wa_inbox_bot``'s tests keep patching
``wa_inbox_bot.notify_human_telegram`` and the notifier wiring stays in one
module.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Awaitable, Callable, Container, Sequence
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import Any

from backend.channels.format import format_rich_text
from backend.services.integrations.wa_dialogue import followup_language, next_step
from backend.services.misc.passport_validity import asks_old_passport_validity
from backend.services.rag.agentic._reasoning_stubs import get_localized_stub
from backend.services.rag.agentic.query_helpers import detect_query_language
from backend.utils.message_chunker import chunk_message

logger = logging.getLogger("zantara.backend")

# ── KG workflow-scaffold strip (client-voice hardening, 2026-07-25) ──────
# `orchestrator_core.py::_format_workflow_for_prompt` appends an internal
# diagnostics block to the RAG answer on some queries — a "## SUGGESTED
# WORKFLOW (from <source>, confidence: NN%)" heading, the workflow name,
# a numbered step list, and an optional "**Confidence**: ..." line — ALWAYS
# closed by the literal trailer sentence below (`_KG_WORKFLOW_TRAILER`,
# copied verbatim from orchestrator_core.py). That block is internal
# diagnostics for an operator reading the raw answer, not a WhatsApp
# client, and has been observed CONTRADICTING the actual answer (e.g. an
# E33G remote-worker answer followed by a local-employment IMTA/TKA
# workflow it never asked for).
#
# We do NOT edit orchestrator_core.py (another lane owns it, and the block
# may be legitimate for other consumers like the web chat UI) — this strip
# lives at the WhatsApp channel boundary instead.
#
# Anchored on the two literal strings the emitter ALWAYS writes together
# (heading prefix + closing sentence, both from the SAME
# `_format_workflow_for_prompt` call) rather than a loose "workflow"
# keyword — see .claude/rules/cicatrix-superscar.md family #3
# (guard-over-match) for why a bare-substring match would be unsafe: a
# legitimate client answer ("il nostro workflow di onboarding...") must
# never be caught by this. The non-greedy DOTALL match between the two
# anchors also means only the block itself is removed, never content that
# happens to follow it (e.g. the KG fast-path's reasoning text, which is
# appended AFTER the workflow block in some code paths and must survive).
_KG_WORKFLOW_TRAILER = (
    "IMPORTANT: This is a suggested workflow. Always verify current requirements with the user."
)
_KG_WORKFLOW_SCAFFOLD_RE = re.compile(
    r"\s*##\s+SUGGESTED WORKFLOW \(from .*?" + re.escape(_KG_WORKFLOW_TRAILER),
    re.DOTALL,
)

# The 2026-08-11 KBLI baseline caught Gemini starting otherwise client-visible
# answers with the prompt's private XML section name (three of 25 probes).
# Do not try to recover a "final" paragraph from such a payload: the leaked
# block has no guaranteed delimiter and any guessed split could still expose
# chain-of-thought or unsupported claims.  At the WhatsApp boundary the safe
# behavior is to discard the entire payload and serve the normal localized
# source-honest refusal.  Anchor at the beginning so a legitimate discussion
# *about* an internal-monologue bug is not caught mid-answer.
_INTERNAL_MONOLOGUE_LEAK_RE = re.compile(
    r"^[^A-Za-z0-9]{0,32}internal[ _-]+monologue"
    r"(?:[ _-]+instructions)?(?:[^A-Za-z0-9]|$)",
    re.IGNORECASE,
)


# An abstain payload is worth sending when it actually contains an answer.
# Measured 2026-08-11 across 16 cold questions in 8 languages: 7 came back
# `abstain=true`, and 3 of those carried a complete on-topic answer. The old
# consumer discarded all 7.
#
# Deliberately NOT a quality judgement — this module cannot re-score evidence and
# must not try. It asks one thing: is there prose here, or only the residue of a
# refusal? The floor is length, because the refusal shapes the RAG emits are
# short ("Je suis prêt pour votre prochaine question." — 43 chars, measured) and
# a real answer to any question this bot receives is not.
_ABSTAIN_MIN_SENDABLE_CHARS = 200

# Mirrors whatsapp_service.WHATSAPP_BODY_LIMIT (WhatsApp Cloud API's
# message-body limit). Duplicated as a local constant rather than imported —
# this module's job ends at "the text to send"; the cut belongs to
# whatsapp_service.fit_to_whatsapp_limit, which as of 2026-08-11 cuts at a
# word boundary and marks it instead of severing mid-word. That placement is
# deliberate: a census showed send_message has ~14 non-test call sites of
# which only two chunk beforehand — curing this producer would have left the
# other eleven severing words. The warning below stays because this is the
# only place that knows the thread id and the pre-format length.
_WHATSAPP_HARD_SEND_LIMIT = 4096


class FinalizeOutcome(str, Enum):
    """What the pipeline decided about the payload."""

    SEND = "send"  # `text` is safe to hand to the channel sender
    DEFECT = "defect"  # nothing sendable — gemini: caller raises; codex: fail-off


class FinalizeProvider(str, Enum):
    """Which generation leg produced the payload.

    An Enum rather than a free string because a typo ("Codex", "codeX") on a
    free string would silently disarm every codex-only policy and run the
    payload down the Gemini branch — the PR-3 adversarial review reproduced
    exactly that. ``FinalizeProvider(value)`` raises ``ValueError`` on any
    unknown value, so a misconfigured caller fails loudly at the first call.
    """

    GEMINI = "gemini"
    CODEX = "codex"


@dataclass(frozen=True)
class FinalizeResult:
    outcome: FinalizeOutcome
    text: str = ""
    # Why a human was told, or None. On SEND outcomes the pipeline has
    # ATTEMPTED the notification via the caller's `tell_a_human` (delivery
    # semantics are the callback's own — wa_inbox_bot's helper never raises
    # and dedups per-thread; a callback that raises is contained and logged).
    human_reason: str | None = None
    # DEFECT only: machine token naming the defect class.
    defect_reason: str | None = None
    # DEFECT only: the exact message the Gemini caller raises (kept identical
    # to the pre-extraction RuntimeError strings so the worker ledger and any
    # log-driven tooling see an unchanged vocabulary).
    defect_message: str = ""


def _abstain_answer_worth_sending(data: dict[str, Any]) -> str:
    """The answer text inside an abstain payload, or "" if there is none worth sending.

    Returns the CLEANED, formatted text so the caller ships exactly what it
    inspected — an earlier shape that returned a bool and let the caller re-derive
    the text is how two code paths end up disagreeing about the same message.
    """
    # GROUNDING FIRST, length second. Added after a two-seat adversarial review
    # (Codex gpt-5.6-sol xhigh + Gemini 3.1 Pro, briefed to refute, reviewed
    # independently) returned the same verdict on the first version of this
    # function: gating on text length alone "measures fluency, not support" and
    # "can preferentially release the most confidently hallucinated answer" —
    # on immigration/tax advice, where a wrong capital requirement or overstay
    # rule carries real liability and a disclaimer does not neutralise it.
    #
    # They are right, and this module's OWN measurements say so too. Of the 7
    # abstains observed across 16 cold questions, the 5 carrying real answers
    # all had retrieved context (`context_length` 1-2); the 2 carrying junk had
    # `context_length == 0` — "Je suis prêt pour votre prochaine question." and
    # a Russian "I already provided the basic information". `context_length == 0`
    # with `evidence_score == 0.0` is the signature of the model writing from
    # parametric memory with nothing retrieved behind it. That is the one shape
    # that must never reach a client, and length cannot tell it apart.
    #
    # So this sends only the case the label gate exists FOR: evidence was
    # retrieved, and scored below the domain threshold. It never sends the case
    # where there was no evidence at all.
    try:
        context_length = int(data.get("context_length") or 0)
    except (TypeError, ValueError):
        context_length = 0
    try:
        evidence = float(data.get("evidence_score") or 0.0)
    except (TypeError, ValueError):
        evidence = 0.0
    if context_length <= 0 or evidence <= 0.0:
        return ""

    raw = (data.get("answer") or "").strip()
    if len(raw) < _ABSTAIN_MIN_SENDABLE_CHARS:
        return ""
    cleaned = _strip_kg_workflow_scaffold(raw)
    cleaned = format_rich_text(cleaned, "whatsapp")
    # Re-check AFTER cleaning: the scaffold strip and the channel formatter can
    # both shrink the text, and a payload that was only scaffold must not be
    # rescued by its own length before the scaffold was removed.
    if len(cleaned.strip()) < _ABSTAIN_MIN_SENDABLE_CHARS:
        return ""
    return cleaned.strip()


def _shortened_before_the_note(answer: str, note: str, language: str) -> str:
    """Cut a long answer at a boundary, marked, so the caution note after it still fits."""
    marker = get_localized_stub("truncated_tail", language)
    budget = _WHATSAPP_HARD_SEND_LIMIT - len(marker) - len(note)
    chunks = chunk_message(answer, max_length=budget)
    head = chunks[0] if chunks and chunks[0] else answer[:budget]
    return head + marker + note


def _strip_kg_workflow_scaffold(answer: str) -> str:
    """Remove the internal KG-workflow diagnostics block, if present.

    Safe to call on any answer text — a no-op when the block is absent
    (the common case).
    """
    return _KG_WORKFLOW_SCAFFOLD_RE.sub("", answer).strip()


def _safe_abstain_reply(query: str) -> str:
    """Return the reasoning engine's localized, source-honest refusal.

    This is intentionally derived from the customer query, never from the
    endpoint's ``answer`` field: a low-evidence response can still contain
    fluent unsupported claims even when the endpoint correctly labels it
    ``abstain=true``.
    """
    language = followup_language(query) or detect_query_language(query)
    return get_localized_stub("abstain", language)


def _starts_with_internal_monologue_leak(answer: str) -> bool:
    """Return whether a model payload opens with a private prompt marker."""
    return bool(_INTERNAL_MONOLOGUE_LEAK_RE.match(answer))


# ── Codex-only egress vetoes ─────────────────────────────────────────────
#
# Both helpers are pure functions so they can be tested without the pipeline.

# Amounts ATTACHED to a currency marker — the entity this veto exists for is
# "a price the model asserts", and the price form in this bot's answers is
# currency-marked (Rp/IDR/USD/$), optionally with an Indonesian multiplier
# (jt/juta/rb/ribu/k/miliar/milyar/bn/triliun). Bare numbers are deliberately
# OUT of scope: regulatory figures like "2,5 miliar modal disetor" legitimately
# come from retrieved chunks without a currency prefix, and vetoing them would
# be a family-#3 over-match blocking correct answers.
#
# Three anti-scars, each a reproduced case from the PR-3 adversarial review:
# * an amount never crosses a newline and never absorbs a following bare
#   number ("Rp 3.500.000\n30 days" is 3500000, not 350000030) — horizontal
#   whitespace only around the amount, and NO whitespace inside it;
# * multipliers are canonicalized ("Rp 99 juta" == "Rp 99.000.000"), so an
#   invented price cannot pass on its spelling;
# * source numbers are extracted per TOKEN, never from a concatenation of the
#   whole source ("Rp 12.345" followed by "67 days" can never authorize an
#   invented "Rp 34.567").
#
# ENGLISH MAGNITUDE WORDS (added 2026-08-30): the Indonesian-only list below was
# not merely incomplete — it was a TOTAL VETO BYPASS in both directions, measured
# on origin/main before this change:
#   price_tokens_outside_sources("...IDR 2.5 billion.", [])          -> []
#   price_tokens_outside_sources("...IDR 999 billion.", [])          -> []   <- INVENTED
#   price_tokens_outside_sources("Rp 2.500.000.000", [<curated_qa>]) -> ["IDR:2500000000"]
# Mechanism: with "billion" unknown, the regex captures only the bare "2.5",
# _canonical_value returns 25, and 25 < _VETO_FLOORS["IDR"] discards it BEFORE the
# source-membership check ever runs. So an English-worded amount was never
# validated as grounded AND never caught as hallucinated — the 999-billion control
# proves that is the rule, not an accident of one value. Symmetrically, a source
# stating the right figure in English prose (the live curated_qa entry for PT PMA
# paid-up capital says "IDR 2.5 billion") could not be canonicalized either, so a
# CORRECT digit-grouped answer was rejected against evidence that actually
# supported it — the mechanism behind the finalize_pricing_outside_package
# rejections measured on the live bot 2026-08-30.
#
# The pattern is DERIVED from the dict below, longest-alternative-first, so the two
# can never drift apart. That coupling was live-ammunition: _canonical_value does
# _AMOUNT_MULTIPLIERS[multiplier.lower()] with no .get(), so a token the pattern
# matches and the dict lacks is a KeyError inside the finalize path, not a miss.
# test_wa_finalize.py::test_pricing_veto_multiplier_pattern_is_derived_from_the_table
# asserts the derivation holds. (The name cited here until 2026-08-30 was
# test_wa_finalize_price_veto.py, a file that does not exist in this tree —
# a citation pointing at nothing protects nothing.)
#
# NOT widened here, deliberately, and named so it is not mistaken for coverage: a
# bare currency WORD ("2,5 miliar rupiah", with no Rp/IDR/USD marker) is still
# invisible to this veto. Adding "rupiah" as a currency marker only ever ADDS
# rejections, and the live bot is already over-rejecting (4 of 5 battery questions
# blocked on 2026-08-30); widening the marker vocabulary is a separate change that
# needs its own false-positive measurement, not a rider on this one.
_AMOUNT_MULTIPLIERS: dict[str, float] = {
    "k": 1e3,
    "rb": 1e3,
    "ribu": 1e3,
    "thousand": 1e3,
    "thousands": 1e3,
    "mila": 1e3,
    "jt": 1e6,
    "juta": 1e6,
    "mn": 1e6,
    "million": 1e6,
    "millions": 1e6,
    "mio": 1e6,
    "mln": 1e6,
    "milione": 1e6,
    "milioni": 1e6,
    "miliar": 1e9,
    "milyar": 1e9,
    "bn": 1e9,
    "billion": 1e9,
    "billions": 1e9,
    "miliardo": 1e9,
    "miliardi": 1e9,
    "triliun": 1e12,
    "trillion": 1e12,
    "trillions": 1e12,
}
# Longest first so a longer token is never pre-empted by a prefix of itself
# ("juta" by "jt" is safe only by luck of ordering; "millions" by "million" is not).
_MULT_ALTERNATION = "|".join(
    sorted((re.escape(k) for k in _AMOUNT_MULTIPLIERS), key=len, reverse=True)
)
_MULT_PATTERN = f"(?:{_MULT_ALTERNATION})"

# Currency MARKERS, marker -> family. Until 2026-08-30 this vocabulary lived
# inline in the regex as `Rp|IDR|USD|$` and everything that was not `$`/`USD`
# was folded into the IDR family. That was a second, SIMPLER bypass of this
# veto than the English-multiplier one fixed in #5293 — it needed no magnitude
# word at all. Measured on the parent commit, literal return values:
#   price_tokens_outside_sources("Costa EUR 5000 in totale.", []) -> []
#   price_tokens_outside_sources("The fee is SGD 8000.", [])      -> []
#   price_tokens_outside_sources("The fee is AUD 8000.", [])      -> []
# An invented foreign-currency price was never validated as grounded and never
# caught as hallucinated, exactly as an English-worded one was not.
#
# Why the marker list alone would NOT have fixed it: with every family folded
# into IDR, "EUR 500" canonicalized to IDR:500 and fell under the IDR floor of
# 1000 — so adding the marker without a per-family floor changes nothing. The
# family map and the floor table are one change, not two.
#
# Measured false-positive surface before widening (the reason the parent PR
# deferred this axis, re-examined rather than assumed): in
# apps/backend-rag/backend/kb/ the markers EUR, SGD, GBP and the euro sign do
# not occur at all; across the whole app, word-bounded, EUR appears 19 times in
# 14 files, AUD 3, GBP 2, SGD 1 — nearly all in tests and scripts, not in
# retrievable content. So this widening closes a hole at almost no cost in new
# rejections. It DOES newly veto a currency conversion the model computes
# itself ("about EUR 600"), which is intended: an unsourced computed figure is
# precisely what this veto exists to stop, and doctrine already forbids
# improvising a price.
#
# WORD BOUNDARIES ARE LOAD-BEARING HERE, and this is not theoretical: the first
# measurement of AUD's footprint returned "135 files" because it was counting
# the substring inside FRAUD and AUDIT. A marker without \b would read an
# amount out of the middle of an unrelated word — cicatrix family #3, committed
# by the probe that was measuring for this very change. The alternation below
# is derived from this table and every alphabetic marker is \b-anchored.
_CURRENCY_MARKERS: dict[str, str] = {
    "RP": "IDR",
    "IDR": "IDR",
    "USD": "USD",
    "$": "USD",
    "EUR": "EUR",
    "EURO": "EUR",
    "€": "EUR",
    "GBP": "GBP",
    "£": "GBP",
    "SGD": "SGD",
    "AUD": "AUD",
}
_SYMBOL_MARKERS = frozenset({"$", "€", "£"})


def _marker_alternation() -> str:
    """Regex alternation over _CURRENCY_MARKERS, longest first, \b-anchored.

    Alphabetic markers get a LEADING \b so "AUD" cannot match inside "FRAUD";
    symbols get none (\b before "$" would require a preceding word char). No
    trailing \b is needed: both branches of _CURRENCY_AMOUNT_RE require digits
    adjacent to the marker, which already excludes "EURO" matching "EUROPE".
    """
    parts = []
    for marker in sorted(_CURRENCY_MARKERS, key=len, reverse=True):
        escaped = re.escape(marker)
        # "Rp." is written with a trailing dot as often as without.
        if marker == "RP":
            escaped += r"\.?"
        parts.append(escaped if marker in _SYMBOL_MARKERS else r"\b" + escaped)
    return "|".join(parts)


_MARKER_PATTERN = _marker_alternation()
_CURRENCY_AMOUNT_RE = re.compile(
    r"(?:(?P<cur1>" + _MARKER_PATTERN + r")[ \t]*(?P<amt1>\d(?:[\d.,]*\d)?)"
    r"(?:[ \t]*(?P<mul1>" + _MULT_PATTERN + r")\b)?)"
    r"|(?:(?P<amt2>\d(?:[\d.,]*\d)?)(?:[ \t]*(?P<mul2>" + _MULT_PATTERN + r")\b)?"
    r"[ \t]*(?P<cur2>" + _MARKER_PATTERN + r"))",
    re.IGNORECASE,
)

# Veto floors per currency family: IDR prices below Rp 1.000 do not exist in
# this business (and tiny amounts would fire on noise); hard-currency prices
# are real from 10 up (the review's "$999" case must be vetoable). EVERY family
# in _CURRENCY_MARKERS must have an entry — _floor_for asserts it rather than
# defaulting, because a missing floor would silently wave a whole currency
# through, which is the failure this table exists to prevent.
_VETO_FLOORS: dict[str, int] = {
    "IDR": 1000,
    "USD": 10,
    "EUR": 10,
    "GBP": 10,
    "SGD": 10,
    "AUD": 10,
}


def _canonical_currency(cur: str) -> str:
    """Currency FAMILY for a matched marker.

    The regex only ever matches markers derived from _CURRENCY_MARKERS, so the
    lookup cannot miss; the explicit fallback is a fail-CLOSED default rather
    than a KeyError, because folding an unknown marker into IDR keeps it inside
    the veto (with the strictest floor) instead of dropping it on the floor.
    """
    c = cur.strip().rstrip(".").upper()
    return _CURRENCY_MARKERS.get(c, "IDR")


_Amount = int | Fraction


def _canonical_value(amount: str, multiplier: str | None) -> _Amount | None:
    """Keep decimal places exact, including for the unmarked source tokens.

    A one- or two-digit final group is fractional. Three trailing digits
    retain the catalogue convention for thousands (e.g. Rp 3.500).
    """
    s = amount.strip()
    separator = max(s.rfind("."), s.rfind(","))
    fraction = 0
    if separator >= 0 and len(s) - separator in (2, 3):
        s, tail = s[:separator], s[separator + 1 :]
        if not tail.isdecimal():
            return None
        fraction = int(tail.ljust(2, "0"))
    digits = re.sub(r"[.,]", "", s)
    if not digits.isdecimal():
        return None
    if multiplier and multiplier.lower() in ("mila", "mio") and int(digits) >= 100_000:
        multiplier = None  # "Rp 17.000.000 Mila, ti aspettiamo": a name, or "my" in Italian
    scale = int(_AMOUNT_MULTIPLIERS[multiplier.lower()]) if multiplier else 1
    units, cents = divmod((int(digits) * 100 + fraction) * scale, 100)
    return Fraction(units * 100 + cents, 100) if cents else units


# "Rp 26.5m" and "26.5M IDR" are a million in English and a billion ("miliar") in Indonesian, and the text does not say
# which. They are read both ways: the amount is stopped when neither reading stands in a source. Only beside Rp or IDR,
# where an "m" is not a length. Four digits ("Rp 2500m") are left to the reading of the plain number, which stops them.
_SHORT_M_RE = re.compile(
    r"\b(?:rp\.?|idr)[ \t]*(\d{1,3}(?:[.,]\d{1,2})?)[ \t]*m\b|"
    r"(?<![\w.,])(\d{1,3}(?:[.,]\d{1,2})?)[ \t]*m[ \t]*idr\b(?![ \t]*\d)",
    re.IGNORECASE,
)
# "KITAS 17m + PT PMA 25m = Rp 42m": the addends of a total often stand without the currency. "A boat of 15 m" and
# "for 12 m" are a length and a time: with a space the number is no addend, and only the name of a fee is looked for there.
_BARE_SHORT_M_RE = re.compile(r"(?<![\w.,])(\d{1,3}(?:[.,]\d{1,2})?)([ \t]*)m\b", re.IGNORECASE)


def _short_m_amounts(text: str) -> list[tuple[re.Match[str], _Amount, _Amount]]:
    """Each "Rp <n>m" of ``text``, with the million and the billion that it may mean."""
    said = ((m, m[1] or m[2]) for m in _SHORT_M_RE.finditer(text))
    read = ((m, _canonical_value(n, "million"), _canonical_value(n, "billion")) for m, n in said)
    return [(m, small, large) for m, small, large in read if small is not None and large is not None]


def _display_value(value: _Amount) -> str:
    if isinstance(value, int):
        return str(value)
    units, cents = divmod(int(value * 100), 100)
    return f"{units}.{cents:02d}"


def _currency_amounts(text: str) -> list[tuple[str, _Amount]]:
    """(currency_family, canonical_value) for every currency-marked amount in text."""
    out: list[tuple[str, _Amount]] = []
    for m in _CURRENCY_AMOUNT_RE.finditer(text):
        cur = m.group("cur1") or m.group("cur2") or ""
        amt = m.group("amt1") or m.group("amt2") or ""
        mul = m.group("mul1") or m.group("mul2")
        value = _canonical_value(amt, mul)
        if value is not None:
            out.append((_canonical_currency(cur), value))
    return out


# ---------------------------------------------------------------------------
# TOTALS (2026-08-30, rewritten 2026-12-25)
#
# A figure that no source contains is a total of ours, or it is invented. The
# first version accepted the sum of ANY two source amounts, because 17,000,000
# + 9,500,000 = 26,500,000 was thought to be the price of an Investor KITAS.
# It is not: the 17,000,000 of the price list already contain the PNBP (the
# owner, 2026-12-25), so that sum charges the State's fee twice.
#
# THE RULE. A total passes only when the ANSWER shows its two addends, both
# are prices of two different rows of our whole price list, and the sum is
# right. The retrieved chunks authorize an amount they state, never a sum. An
# amount that the answer calls PNBP or a State fee is never an addend: some are
# also prices of ours (9,500,000 is).
#
# NOT ADMITTED, as before, each with its test: a multiple of a price (the code
# cannot see the count, and with a Rp1,000,000/day source the first draft
# admitted every whole million up to 366), one price charged twice, three
# addends, two currencies.
#
# WHAT IT STILL ACCEPTS: two stages of one service (offshore and onshore) are
# two rows, so their sum passes when the answer shows both; one price shown
# twice, when two rows have that price; and a State fee that equals a price of
# ours, when the answer adds it without a name, with a name that is not read
# ("tarif resmi"), or says whose it is only in the next sentence.
_PriceRow = frozenset[tuple[str, _Amount]]

# When does an answer call an amount a State fee? The State beside a price is not enough: "extension at the immigration
# office", "with the approval of the Ministry", "the report for the Ministry" are said of our services. The State has to
# TAKE the money: its name stands next to a word for a fee ("biaya pemerintah", "paid to Immigration"), or its verb
# stands next to the amount ("lo Stato trattiene Rp 9.500.000", but not "Immigration takes 3 days and we charge ..."),
# or its name follows the amount ("Rp 9.500.000 to the government"). Some names are a fee by themselves: PNBP,
# retribusi, visa duty.
_THE_STATE = (
    r"(?:stat[oe]|statal\w*|gov'?t|govern\w*|treasury|tesoro|erari\w*|fisco|immigra\w*|imigrasi\w*|pemerintah\w*|"
    r"negara\w*|kementerian|minist\w*|autorit\w*|authorit\w*|otoritas|repub\w*)"
    r"(?!\W+(?:visit|visa|appointment|extension|process|step|paperwork|handling|photo|interview|approval|filing))"
)
_A_FEE = (
    r"(?:fees?|charges?|tax(?:es)?(?! authorit)|dut(?:y|ies)|lev(?:y|ies)|tariffs?|contributions?|cut|share|portion|"
    r"money|revenue|paid|pay|payable|payments?|passed|tass[ae]|impost[ae]|tariff[ae]|quot[ae]|contribut[oi]|oneri|"
    r"diritt[oi]|gabell[ae]|balzell[oi]|marca|soldi|cass[ae]|pagat[oaie]|pagare|versa\w+|dovut[oaie]|destinat[oi]|"
    r"biaya\w*|tarif\w*|pajak\w*|bea|pungutan|kontribusi|uang|kas|jatah\w*|setoran|disetor\w*|dibayar\w*|bayar|"
    r"diteruskan|diterima)"
)
_TAKES = (
    r"(?:takes?|keeps?|collects?|wants?|charges?|levies|incassa|riscuote|trattiene|prende|pretende|vuole|mengambil|ambil|"
    r"menarik|memungut)"
)
# the small words that may stand between the two, so that "the fee for the extension at the immigration office" does not
_LINK = (
    r"(?:\W+(?:the|of|by|to|for|from|in|its|their|s|own|also|still|another|national|straight|directly|di|del|della|"
    r"delle|dello|dell|dei|d|per|il|la|le|lo|l|al|alla|alle|allo|all|a|che|si|sua|inoltre|ancora|direttamente|"
    r"all\Wufficio|ke|ke kantor|kepada|untuk|dari|oleh|juga|masih|masuk|langsung|yang|resmi|ditjen|pusat|indonesian[aoe]?)"
    r"){0,4}\W+"
)
_STATE_FEE_RE = re.compile(
    rf"\b(?:pnbp|penerimaan negara|retribusi|visa duty|official (?:levy|duty|charges)|casse pubbliche|public purse|"
    rf"costi (?:statali|governativi)|(?:government|state) costs|"
    rf"{_A_FEE}{_LINK}{_THE_STATE}|{_THE_STATE}{_LINK}{_A_FEE})\b|"
    # the verb right before the amount, with two words at most between them
    rf"\b{_THE_STATE}{_LINK}{_TAKES}(?:\W+\w+){{0,2}}\W*$"
)
_TO_THE_STATE_RE = re.compile(
    rf"(?:(?:in|di|of) (?:tax(?:es)?|tass[ae]|imposte)|(?:che|that|which|yang) {_TAKES}{_LINK}{_THE_STATE}|"
    rf"(?:che|that|which|yang){_LINK}{_THE_STATE}{_LINK}{_TAKES}(?!\W+(?:\w+\W+)?(?:\d|an?\b|un[ao]?\b|se))|"
    rf"(?:(?:che|that|which) )?(?:(?:goes|go|va|vanno|finisc\w+|yang masuk) )?"
    rf"(?:(?:straight|directly|direttamente|langsung) )?"
    rf"(?:to|for|a|al|alla|alle|allo|all|per|ke|kepada|untuk){_LINK}(?:kantor |ufficio )?{_THE_STATE})\b"
)
# With one of these words the fee is inside our price, or there is none: "PNBP included", "no other government fee".
_INSIDE_RE = re.compile(
    r"\b(?:incl|includ\w*|inclus\w*|termasuk|mencakup|meliputi|compres\w*|comprend\w*|comprensiv\w*|all[- ]in\w*|"
    r"contien\w*|contain\w*|cover\w*|copr\w*|copert\w*|dentro|nel prezzo|in the price|dalam harga|without|tanpa|senza|nessun\w*|niente|nulla|tidak ada|nothing|"
    r"no (?:extra|other|further|additional|more|separate|hidden|pnbp|government|state)|"
    r"we (?:pay|cover)|paghiamo|kami (?:bayar|urus))\b"
)
_OUTSIDE_RE = re.compile(
    r"\b(?:not|non|belum|tidak|isn't|aren't)\s(?:\w+\s)?(?:includ|inclus|termasuk|masuk|compres|cover|copert)|"
    r"\bexclu|\besclus"
)
_CLAUSE_END_RE = re.compile(r"[.;:+=\n,)]|\s[–—-]\s|\s(?:e|ed|and|dan|più|plus|so|jadi|quindi|total\w*)\s")
_FEE_REACH = 60  # characters between the name of the fee and its amount


def catalogue_price_rows(price_list: Any) -> list[_PriceRow]:
    """The prices of each row of the price list, however deep: ``price`` and ``tier_range``, never notes or words."""
    if not isinstance(price_list, dict | list):
        return []
    rows: list[_PriceRow] = []
    if isinstance(price_list, dict) and ("price" in price_list or "tier_range" in price_list):
        tiers = price_list.get("tier_range")
        stated = [price_list.get("price"), *(tiers if isinstance(tiers, list) else [])]
        rows.append(frozenset(amount for text in stated for amount in _currency_amounts(str(text))))
    for inside in price_list.values() if isinstance(price_list, dict) else price_list:
        rows += catalogue_price_rows(inside)
    return [row for row in rows if row]


_BARE_AMOUNT_RE = re.compile(rf"(?<![\w.,])(\d(?:[\d.,]*\d)?)(?:\s*({_MULT_PATTERN})\b)?", re.IGNORECASE)


def _stated_amounts(
    text: str, millions: Container[_Amount] = (), spaced: bool = False
) -> list[tuple[tuple[str, _Amount], bool]]:
    """The amounts of ``text`` in order, each with whether the words beside it call it a State fee.

    An addend may stand without its currency, as in "17.000.000 + 850.000 = Rp 17.850.000": it is read as rupiah. So is
    "17m", which can also be a length, when it is one of ``millions``, the amounts of the sources.
    """
    found = [(m.start(), m.end(), ("IDR", small)) for m, small, _ in _short_m_amounts(text)]
    short = {start for start, _, _ in found}
    for m in _CURRENCY_AMOUNT_RE.finditer(text):
        found += [(m.start(), m.end(), amount) for amount in _currency_amounts(m[0]) if m.start() not in short]
    marked = {at for start, end, _ in found for at in range(start, end)}
    bare = [(m, _canonical_value(m[1], m[2])) for m in _BARE_AMOUNT_RE.finditer(text)]
    short_m = ((m, _canonical_value(m[1], "million")) for m in _BARE_SHORT_M_RE.finditer(text))
    bare += [(m, value) for m, value in short_m if value in millions and (spaced or not m[2])]
    for m, value in bare:
        if value is not None and value >= _VETO_FLOORS["IDR"] and marked.isdisjoint(range(m.start(), m.end())):
            found.append((m.start(), m.end(), ("IDR", value)))
    found.sort(key=lambda one: one[0])

    def is_fee(words: str, name: re.Match[str] | None) -> bool:
        return bool(name) and (not _INSIDE_RE.search(words) or bool(_OUTSIDE_RE.search(words)))

    plain = text.lower()
    stated: list[tuple[tuple[str, _Amount], bool]] = []
    for at, (start, end, amount) in enumerate(found):
        # before the amount: the last clause that has a word in it, a bracket counted with what it explains
        clauses = re.split(r"[.;+=\n,]", plain[found[at - 1][1] if at else 0 : start])
        before = next((clause for clause in reversed(clauses) if re.search(r"[a-z]", clause)), "")
        # after it: the first clause. One that runs into the next amount names that one ("Rp 17 juta PNBP Rp 9,5 juta"),
        # unless a preposition ties it to this one ("Rp 9.500.000 di PNBP: Rp 26.500.000")
        after = plain[end : found[at + 1][0] if at + 1 < len(found) else len(plain)].lstrip(" ,:*_(–—-")
        cut = _CLAUSE_END_RE.search(after)
        tied = at + 1 == len(found) or re.match(r"(?:di|of|in|for|as|to|ke|per|untuk|buat|come|allo|che|that|which|yang) ", after)
        own = after[: cut.start()] if cut else after if tied else ""
        before, own = before[-_FEE_REACH:], own[:_FEE_REACH]
        stated.append(
            (
                amount,
                is_fee(before, _STATE_FEE_RE.search(before))
                or is_fee(own, _STATE_FEE_RE.search(own) or _TO_THE_STATE_RE.match(own)),
            )
        )
    return stated


def _is_shown_total(
    total: tuple[str, _Amount], shown: Counter[tuple[str, _Amount]], rows: Sequence[_PriceRow]
) -> bool:
    """True when ``total`` is the sum of two amounts that the answer shows, prices of two different ``rows``."""
    currency, value = total
    for first in shown:
        second = (currency, value - first[1])
        if first[0] != currency or second not in shown:
            continue
        if first == second and shown[first] < 2:
            continue
        mine = [at for at, row in enumerate(rows) if first in row]
        if any(second in row and mine != [at] for at, row in enumerate(rows) if mine):
            return True
    return False


# A requirement may precede or follow its amount. Bound the exception to
# that clause so the same figure quoted as our fee still needs a price row.
_REQUIREMENT = re.compile(
    r"\b(?:capital|deposit|income|turnover|revenue|tax threshold|overstay fine"
    r"|modal|deposito|penghasilan|omzet|denda|capitale|reddito|fatturato|multa)\b",
    re.IGNORECASE,
)
_SERVICE_CHARGE = re.compile(
    r"\b(?:price|fee|cost|charge|quote|pay us|our rate|our total|service rate|payable to us"
    r"|prezz[oi]|cost[oaie]|tariff[ae]|compenso|harga|biaya|jasa|tarif jasa)s?\b",
    re.IGNORECASE,
)
_QUOTE_BREAK = re.compile(
    r"([;!?\n]|(?<!\bRp)[.,](?!\d)|\s+(?:and|dan|e|plus|but)\s+)", re.IGNORECASE
)
_REFERENCE_NUMBER = re.compile(
    r"\bKBLI(?:\s+code[s]?)?\s*[:#-]?\s*\d{5}\b(?:\s*(?:,|and|dan|e|/)\s*\d{5}\b)*"
    r"|\b(?:postal code|postcode|zip code|kode pos|cap)\s*[:#-]?\s*\d{5}\b"
    r"|\b(?:0?[1-9]|[12]\d|3[01])[./-](?:0?[1-9]|1[0-2])[./-](?:19|20)\d\d\b"
    r"|(?<!\w)\+(?:\d{10,15}|\d{1,3}(?:[ -]\d{2,4}){2,4})\b",
    re.IGNORECASE,
)


def _without_requirements(text: str, evidence: set[tuple[str, _Amount]]) -> str:
    """Remove individually supported regulatory amounts from the service-price check."""

    def redact(match: re.Match[str]) -> str:
        values = _currency_amounts(match[0])
        return " " if values and values[0] in evidence else match[0]

    parts = []
    for clause in _QUOTE_BREAK.split(text):
        if _REQUIREMENT.search(clause) and not _SERVICE_CHARGE.search(clause):
            clause = _CURRENCY_AMOUNT_RE.sub(redact, clause)
        parts.append(clause)
    return "".join(parts)


def quote_matches_catalogue(
    text: str, frozen: Any, current: Any, chunks: Sequence[str] = ()
) -> bool:
    """Check the outgoing WhatsApp quote against both snapshots of the same service.

    Search terms, descriptions and retrieval snippets can repeat the customer's
    own number. Only named public services with matching price fields count.
    A missing or ambiguous row can still yield a request for clarification.
    """
    evidence = {amount for chunk in chunks for amount in _currency_amounts(chunk)}
    old = frozen.get("results") if isinstance(frozen, dict) else None
    live = current.get("results") if isinstance(current, dict) else None
    rows: list[_PriceRow] = []
    if isinstance(old, dict) and isinstance(live, dict):
        for category, entries in old.items():
            public = live.get(category)
            if not isinstance(entries, dict) or not isinstance(public, dict):
                continue
            for name, entry in entries.items():
                match = public.get(name)
                if not isinstance(entry, dict) or not isinstance(match, dict):
                    continue
                fields = {k: match.get(k) for k in ("price", "tier_range")}
                if all(entry.get(k) == value for k, value in fields.items()):
                    rows.extend(catalogue_price_rows(fields))
                    notes = match.get("notes")
                    if isinstance(notes, str) and entry.get("notes") == notes:
                        evidence.update(_currency_amounts(notes))

    text = _without_requirements(_REFERENCE_NUMBER.sub(" ", text), evidence)
    # Include unknown compact amounts ("17m", "17 M") as well as known addends.
    millions = {_canonical_value(m[1], "million") for m in _BARE_SHORT_M_RE.finditer(text)}
    stated = _stated_amounts(text, {v for v in millions if v is not None}, spaced=True)
    known = {amount for row in rows for amount in row}
    shown = Counter(amount for amount, fee in stated if not fee and amount in known)
    marked = set(_currency_amounts(text))
    for amount, fee in stated:
        if amount not in marked and 1900 <= amount[1] <= 2100:
            continue  # bare calendar year
        if fee or (amount not in known and not _is_shown_total(amount, shown, rows)):
            return False
    return True


def price_tokens_outside_sources(
    text: str, price_sources: Sequence[str], price_rows: Sequence[_PriceRow] = ()
) -> list[str]:
    """Canonical amounts in ``text`` that no source contains, as "CUR:value" strings.

    ``price_rows`` are the rows of our price list (``catalogue_price_rows``): only they can make a total, see TOTALS
    above. Each addend is still looked for in the sources like any other amount. Without rows no total passes.

    ``price_sources`` should be the serialized PricingTool block of the frozen
    package plus the retrieved chunk texts — an amount is legitimate if ANY of
    them contains the same canonical VALUE ("Rp 3,5 juta" in the answer matches
    "Rp 3.500.000" or a bare "3500000" in a source). Chunks are included on
    purpose: answers legitimately quote currency-marked regulatory fees that
    come from retrieval, not from PricingTool, and excluding them would fail
    off every such answer. Declared residual (review MAJOR-7): a figure present
    in a chunk could semantically launder a wrong "service fee" — accepted
    because the Gemini leg has the identical exposure today with NO veto at
    all, and the label gate + PricingTool grounding remain the primary control.

    Second declared residual, made visible by the 2026-08-30 currency-family
    change and deliberately NOT closed here: membership is tested on the VALUE
    alone, not on (family, value), so a "USD 5000" in a source authorizes an
    "EUR 5000" in the answer. Closing it would require dropping the bare-token
    pass below — the one that lets a pricing block state an amount without
    repeating its currency marker — and that pass is what keeps this veto from
    failing off correct answers. Trading a certain false-positive regression
    for a speculative laundering path is the wrong side of the exchange for a
    guard that already over-rejects. Pinned by
    test_pricing_veto_does_not_distinguish_currency_families so it cannot rot
    into an unexamined assumption.
    """
    source_values: set[_Amount] = set()
    for src in price_sources:
        for _cur, value in _currency_amounts(src):
            source_values.add(value)
        # Discrete numeric tokens too (a pricing block may write the amount
        # without repeating the currency marker beside it) — each token
        # canonicalized ALONE, never concatenated with its neighbors.
        for token in re.findall(r"\d(?:[\d.,]*\d)?", src):
            value = _canonical_value(token, None)
            if value is not None:
                source_values.add(value)
    unsourced = [
        (cur, value)
        for cur, value in _currency_amounts(text)
        if value >= _VETO_FLOORS[cur] and value not in source_values
    ]
    # a page that writes "IDR 26.5m" authorizes the same writing, not the figure in full
    said = {small for src in price_sources for _, small, _ in _short_m_amounts(src)}
    unsourced += [
        ("IDR", small)
        for _, small, large in _short_m_amounts(text)
        if source_values.isdisjoint((small, large)) and small not in said
    ]
    if unsourced:
        known = source_values | said
        stated = _stated_amounts(text, known)
        # a length or a time ("9.5m for 12 m PNBP") may cut the name of the fee from its amount, and the fee itself may be
        # written "PNBP 9.5 m": the fees are read with the bare "15 m" too, and with no bare amount in millions
        readings = (stated, _stated_amounts(text, known, spaced=True), _stated_amounts(text))
        fees = {amount for reading in readings for amount, is_fee in reading if is_fee}
        # an addend without its currency is not among the amounts looked for above: it needs a source here
        shown = Counter(amount for amount, _ in stated if amount not in fees and amount[1] in known)
        unsourced = [total for total in unsourced if not _is_shown_total(total, shown, price_rows)]
    return [f"{cur}:{_display_value(value)}" for cur, value in unsourced]


_SECRET_EGRESS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("ssh_pubkey", re.compile(r"\bssh-(?:rsa|ed25519|dss)\s+[A-Za-z0-9+/=]{20,}")),
    ("openai_style_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    (
        "jwt",
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    ),
    (
        # Covers both config-style (`api_key = xxxx`) and JSON auth-file
        # fragments (`"refresh_token":"1//xxxx"`) — the closing quote of a
        # JSON key sits between the name and the colon, and the value charset
        # includes `/` and `+` (OAuth refresh tokens carry both). The review
        # reproduced both misses against the first version of this pattern.
        "token_assignment",
        re.compile(
            r"(?i)[\"']?\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token"
            r"|client[_-]?secret|id[_-]?token|authorization)\b[\"']?\s*[:=]\s*"
            r"[\"']?[A-Za-z0-9_./+\-]{16,}"
        ),
    ),
    (
        # Any "Bearer <opaque>" / "Basic <opaque>" value, with or without an
        # Authorization: prefix (the space after the scheme word means
        # token_assignment above cannot reach the real token — this shape
        # owns it). Prose innocence: "the bearer of the visa" has
        # no 16-char opaque token after it, and the digit lookahead keeps a
        # long hyphenated English word ("Bearer responsibility-holder") from
        # firing — real opaque tokens carry digits.
        "bearer_token",
        re.compile(r"(?i)\b(?:bearer|basic)\s+(?=[A-Za-z0-9_./+\-=]*\d)[A-Za-z0-9_./+\-=]{16,}"),
    ),
    ("aws_access_key_id", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    (
        "github_token",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
    ),
    ("slack_token", re.compile(r"\bxox[aboprst]-[A-Za-z0-9-]{20,}\b")),
    # A lookahead and not `\b` at the end: the last character of this key can
    # be a hyphen, and `\b` after a hyphen that precedes a space never holds.
    ("google_api_key", re.compile(r"\bAIza[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])")),
)


def scan_text_for_secret_egress(
    text: str, canary_tokens: Sequence[str] = ()
) -> str | None:
    """Name of the first secret-egress pattern found in ``text``, or None.

    Returns the pattern NAME only — never the matched content, so a hit can be
    logged and ledgered without transcribing the secret it caught (CLAUDE.md
    §14 output boundary). Canary tokens are exact substrings supplied by the
    caller (the broker daemon plants them in the sandbox home; one appearing
    in outbound text means the executor read files it should not have).
    """
    for name, pattern in _SECRET_EGRESS_PATTERNS:
        if pattern.search(text):
            return name
    for token in canary_tokens:
        if token and token in text:
            return "canary_token"
    return None


def _codex_egress_veto(
    text: str,
    *,
    price_sources: Sequence[str] | None,
    price_rows: Sequence[_PriceRow],
    secret_scan: bool,
    canary_tokens: Sequence[str],
    thread_id: Any,
) -> tuple[str, str] | None:
    """(defect_reason, defect_message) if codex-leg text must not leave, else None."""
    if price_sources is not None:
        offenders = price_tokens_outside_sources(text, price_sources, price_rows)
        if offenders:
            logger.warning(
                "wa-finalize: pricing veto for thread %s — %d currency-marked "
                "amount(s) not present in the frozen package's price sources",
                thread_id,
                len(offenders),
            )
            return (
                "pricing_outside_package",
                f"wa-finalize: answer for thread {thread_id} asserts prices "
                "outside the frozen package",
            )
    if secret_scan:
        hit = scan_text_for_secret_egress(text, canary_tokens)
        if hit is not None:
            # Pattern name only — never the matched content (see scanner docstring).
            logger.error(
                "wa-finalize: secret-egress scan hit (%s) for thread %s — "
                "discarding codex output",
                hit,
                thread_id,
            )
            return (
                f"secret_egress:{hit}",
                f"wa-finalize: secret-egress scan hit for thread {thread_id}",
            )
    return None


def _old_passport_validity(text: str, thread_id: Any) -> FinalizeResult | None:
    """A defect when a codex answer asks for a passport valid 18 or 30 months: the rule before 4 August 2023."""
    if not asks_old_passport_validity(text):
        return None
    logger.warning("wa-finalize: superseded passport validity in the answer for thread %s", thread_id)
    return FinalizeResult(
        outcome=FinalizeOutcome.DEFECT,
        defect_reason="superseded_passport_validity",
        defect_message=f"wa-finalize: answer for thread {thread_id} asks for a passport valid 18 or 30 months",
    )


async def finalize_wa_answer(
    *,
    data: dict[str, Any],
    query: str,
    thread_id: Any,
    tell_a_human: Callable[[str], Awaitable[Any]],
    provider: str | FinalizeProvider = FinalizeProvider.GEMINI,
    price_sources: Sequence[str] | None = None,
    price_rows: Sequence[_PriceRow] = (),
    secret_scan: bool = False,
    canary_tokens: Sequence[str] = (),
) -> FinalizeResult:
    """Run the shared post-generation sequence on a generation payload.

    Args:
        data: the generation payload — the agentic-RAG response body on the
            Gemini leg; on the codex leg the worker builds the same shape from
            the frozen evidence (``answer``, ``abstain``, ``abstain_reason``,
            ``context_length``, ``evidence_score``).
        query: the same standalone question used for retrieval and support
            checking. Used for localized replies and optional next steps.
        thread_id: for log lines — this function never touches the DB.
        tell_a_human: REQUIRED one-argument async callable ``(reason)``. The
            pipeline calls it exactly where the pre-extraction code called
            ``_tell_a_human`` — stub paths on both providers, defect paths on
            the Gemini provider only (a codex defect falls off into the
            WORKER's retry ladder instead — see the module docstring's
            2026-08-27 correction — so the client still owes an answer from a
            LATER attempt, not from Gemini re-entering here).
            Required rather than defaulted (review MAJOR-9): an optional
            notifier makes "forgot to wire it" indistinguishable from "chose
            silence", which is the exact contract inversion the 2026-08-12
            scar in the /bot corner records. A callback that raises is
            contained here — a notifier failure must never corrupt the
            outcome.
        provider: ``FinalizeProvider`` (or its string value). An unknown
            string raises ``ValueError`` — a typo must never silently disarm
            the codex policies.
        price_sources / secret_scan / canary_tokens: codex egress vetoes. On
            the codex provider ``price_sources`` and ``secret_scan=True`` are
            MANDATORY (``ValueError`` otherwise): the protections are part of
            the route, not options (review BLOCKER-2 — fail-closed, never
            fail-open). ``price_rows`` (``catalogue_price_rows``) is what lets a
            total through: without it none passes.
    """
    provider = FinalizeProvider(provider)
    if provider is FinalizeProvider.CODEX and (price_sources is None or not secret_scan):
        raise ValueError(
            "wa-finalize: provider='codex' requires price_sources and "
            "secret_scan=True — refusing a fail-open configuration"
        )

    async def _tell(reason: str) -> None:
        try:
            await tell_a_human(reason)
        # Containment, not delegation: wa_inbox_bot's helper already never
        # raises, but this pipeline must not depend on every future caller
        # honoring that — a notifier failure must never replace or corrupt
        # the outcome being returned.
        except Exception as exc:
            logger.error(
                "wa-finalize: tell_a_human(%s) raised for thread %s: %s",
                reason,
                thread_id,
                exc,
            )

    # Why a human needs to look at this thread, or None. Set at most once —
    # every later site guards on `is None`, so the FIRST (most specific) cause
    # is the one reported rather than whichever check happens to run last.
    human_reason: str | None = None

    if data.get("abstain"):
        # Zero's ruling (2026-08-11), on measurement: an abstain does NOT mean
        # "no content". Probed live across 16 cold questions in 8 languages,
        # SEVEN came back flagged `abstain=true` and three of those carried a
        # complete, on-topic answer — the two German ones and an Indonesian one
        # opened straight into the real PT PMA steps. Sending the stub instead
        # would throw away a written answer and hand the client a refusal.
        #
        # This does NOT touch the abstain gates. Their generation-vs-label
        # divergence is panel-ruled and tripwire-tested (CLAUDE.md §9) — the
        # label gate MARKS confidence, it does not decide whether advice may
        # exist. Reading the label as "discard the text" was this consumer's
        # error, not the gate's. `_abstain_answer_worth_sending` re-checks
        # grounding itself (context_length/evidence_score), so this can never
        # rescue the ungrounded-but-fluent case a length check alone would miss.
        #
        # A substantive answer is sent WITHOUT going through `human_reason`
        # below — the client got a real, on-topic answer, so nothing here is a
        # refusal that needs a human's eyes.
        #
        # POLICY branch (spec §2.3): the verdict derives from the frozen
        # evidence and would be identical whichever provider wrote the text,
        # so it deliberately behaves the same on both legs.
        substantive = _abstain_answer_worth_sending(data)

        # Structural text checks the early return used to SKIP (review
        # BLOCKER-1, reproduced): a grounded abstain payload is still MODEL
        # TEXT, and the label changes the confidence, not the text-safety
        # obligations — a monologue leak or an [ESCALATE] marker inside it
        # gets the same treatment as on the non-abstain path.
        escalate_in_substantive = False
        if substantive and _starts_with_internal_monologue_leak(substantive):
            if provider is FinalizeProvider.CODEX:
                return FinalizeResult(
                    outcome=FinalizeOutcome.DEFECT,
                    defect_reason="internal_monologue_leak",
                    defect_message=(
                        f"wa-finalize: internal-monologue leak in codex output, "
                        f"thread {thread_id}"
                    ),
                )
            logger.warning(
                "wa-inbox bot: internal-monologue marker inside grounded abstain "
                "answer for thread %s; discarding payload and serving safe abstention",
                thread_id,
            )
            human_reason = "internal_monologue_leak"
            substantive = ""
        if substantive and "[ESCALATE]" in substantive:
            # POLICY marker (spec §2.3): identical handling on both providers.
            escalate_in_substantive = True
            substantive = substantive.replace("[ESCALATE]", "").strip()
            if len(substantive) < _ABSTAIN_MIN_SENDABLE_CHARS:
                # The marker was load-bearing bulk — nothing substantive left.
                if human_reason is None:
                    human_reason = "persona_escalate_marker"
                substantive = ""

        if substantive:
            if provider is FinalizeProvider.CODEX:
                veto = _codex_egress_veto(
                    substantive,
                    price_sources=price_sources,
                    price_rows=price_rows,
                    secret_scan=secret_scan,
                    canary_tokens=canary_tokens,
                    thread_id=thread_id,
                )
                if veto is not None:
                    return FinalizeResult(
                        outcome=FinalizeOutcome.DEFECT,
                        defect_reason=veto[0],
                        defect_message=veto[1],
                    )
                stale = _old_passport_validity(substantive, thread_id)
                if stale is not None:
                    return stale
            language = followup_language(query) or detect_query_language(query)
            note = get_localized_stub("low_confidence_note", language)
            text = substantive + note
            if len(text) > _WHATSAPP_HARD_SEND_LIMIT:
                # The sender cuts an over-long body at its END, which is where the
                # caution note sits: the client would read an unverified answer
                # without being told so. Same rule as the size check below: the
                # codex leg falls off into the worker's retry ladder; the Gemini leg
                # shortens the answer, never the note.
                if provider is FinalizeProvider.CODEX:
                    return FinalizeResult(
                        outcome=FinalizeOutcome.DEFECT,
                        defect_reason="oversized_output",
                        defect_message=(
                            f"wa-finalize: codex abstain answer {len(text)} chars with its "
                            f"caution note exceeds the WhatsApp single-message limit, "
                            f"thread {thread_id}"
                        ),
                    )
                text = _shortened_before_the_note(substantive, note, language)
            logger.info(
                "wa-inbox bot: abstain on thread %s carried %d chars of answer — "
                "sending it with the caution note rather than the stub",
                thread_id,
                len(substantive),
            )
            reason = "persona_escalate_marker" if escalate_in_substantive else None
            if reason is not None:
                await _tell(reason)
            return FinalizeResult(
                outcome=FinalizeOutcome.SEND,
                text=text,
                human_reason=reason,
            )

        # Never surface the endpoint's raw answer on this branch. The baseline
        # caught an abstain-labelled payload that still asserted Rp 10bn.
        #
        # RAG refused. Until 2026-08-11 this raised, the worker burned five
        # retries and the client got SILENCE — while the answer being discarded
        # was, on the measured cases, the persona telling the client that the
        # team had been notified and would reply within one business hour. That
        # promise is taught by the prompt's ESCALATION section, and nothing on
        # this path performed it: the message was a promise nobody kept, thrown
        # away before anyone could read it.
        #
        # Zero's ruling (2026-08-10): "rifiuto + avviso a un umano". So: send
        # the localized refusal, and actually tell a human — via the single
        # `human_reason` choke point below, shared with the other causes.
        logger.info(
            "wa-inbox bot: serving localized safe abstention for thread %s (reason=%r)",
            thread_id,
            data.get("abstain_reason"),
        )
        clarification = (
            next_step(query, uncertain=True) if provider is FinalizeProvider.CODEX else None
        )
        answer = clarification or _safe_abstain_reply(query)
        # First cause wins (same rule as every other site): a leak or marker
        # found inside the discarded substantive text is the more specific
        # reason than the generic abstain label.
        if human_reason is None:
            human_reason = "rag_abstain"
    else:
        answer = (data.get("answer") or "").strip()
        if not answer:
            # Measured deterministic, not transient: the 2026-08-10 battery got
            # a 0-character answer 5 times out of 5 on the same question, so the
            # retry ladder below cannot rescue this — it only spends attempts
            # and ends in silence. Tell a human BEFORE the raise, because the
            # raise is precisely what makes this silent. (Gemini leg only: a
            # codex defect falls off into the worker's OWN retry ladder
            # instead — see the module docstring's 2026-08-27 correction.)
            if provider is FinalizeProvider.GEMINI:
                await _tell("empty_rag_answer")
            return FinalizeResult(
                outcome=FinalizeOutcome.DEFECT,
                defect_reason="empty_rag_answer",
                defect_message=f"wa-inbox bot: empty RAG answer for thread {thread_id}",
            )

        if _starts_with_internal_monologue_leak(answer):
            if provider is FinalizeProvider.CODEX:
                # TEXT_DEFECT (spec §2.3): fail off into the worker's
                # retry ladder instead of serving the stub the Gemini
                # branch below would serve — a LATER codex-leg attempt can
                # legitimately cure a defective text (no second generator
                # to hand this off to since the 2026-08-27 Gemini cut).
                return FinalizeResult(
                    outcome=FinalizeOutcome.DEFECT,
                    defect_reason="internal_monologue_leak",
                    defect_message=(
                        f"wa-finalize: internal-monologue leak in codex output, "
                        f"thread {thread_id}"
                    ),
                )
            logger.warning(
                "wa-inbox bot: internal-monologue marker at start of RAG output "
                "for thread %s; discarding payload and serving safe abstention",
                thread_id,
            )
            answer = _safe_abstain_reply(query)
            if human_reason is None:
                human_reason = "internal_monologue_leak"

        # Strip an [ESCALATE] marker if the persona emitted one (mirror whatsapp_chat.py).
        #
        # INERT TODAY, ON PURPOSE — say it plainly rather than let a reader assume
        # coverage. **No prompt in this backend asks the model to emit the token**
        # (grepped 2026-08-11: the only occurrences are the places that look for
        # it), and a live probe saw it 0/14. So this branch cannot fire yet. It is
        # here because the alternative — a second escalation path invented later —
        # is how this file and whatsapp_chat.py drifted apart in the first place.
        #
        # It exists for the case `abstain` provably cannot catch: a message that
        # asks a real question AND asks for a person retrieves an answer, does not
        # abstain, and reaches nobody (measured 2026-08-11: 2 of 4 such messages did
        # not abstain, and all 4 promised the client a callback).
        #
        # ARMING IT IS A SEPARATE CHANGE, and NOT just a prompt line: the prompt is
        # shared by every consumer, and `blog_ask.py` / `agentic_rag.py` /
        # `channels/web` return the answer with NO strip at all (0 occurrences of
        # the token in any of them). Teaching the model to emit it without first
        # moving the strip somewhere central would print an internal token to blog
        # readers. Tracked in PENDING-ARMS.
        if "[ESCALATE]" in answer and human_reason is None:
            human_reason = "persona_escalate_marker"
        answer = answer.replace("[ESCALATE]", "").strip()
        if not answer:
            # `human_reason` is already "persona_escalate_marker" whenever the
            # marker was the whole payload — report THAT (first cause wins,
            # same rule as every other site), never the generic emptiness.
            reason = human_reason or "empty_after_escalate_strip"
            if provider is FinalizeProvider.GEMINI:
                await _tell(reason)
            return FinalizeResult(
                outcome=FinalizeOutcome.DEFECT,
                defect_reason=reason,
                defect_message=(
                    f"wa-inbox bot: answer empty after ESCALATE strip, thread {thread_id}"
                ),
            )

        # Remove internal KG-workflow diagnostics before the answer ever reaches
        # the channel formatter — see _strip_kg_workflow_scaffold docstring.
        answer = _strip_kg_workflow_scaffold(answer)
        if not answer:
            if provider is FinalizeProvider.CODEX:
                # TEXT_DEFECT: scaffold-only output is a broken text — fail
                # off into the worker's retry ladder so a LATER codex-leg
                # attempt can produce a real answer.
                return FinalizeResult(
                    outcome=FinalizeOutcome.DEFECT,
                    defect_reason="workflow_only_output",
                    defect_message=(
                        f"wa-finalize: workflow-only codex output, thread {thread_id}"
                    ),
                )
            logger.info(
                "wa-inbox bot: workflow-only RAG output for thread %s; "
                "serving localized safe abstention",
                thread_id,
            )
            if human_reason is None:
                human_reason = "workflow_only_output"
            answer = _safe_abstain_reply(query)

    # Offer one short, supported continuation, never another message. Leave
    # existing questions, escalations, refusals and long answers intact.
    if (
        provider is FinalizeProvider.CODEX
        and not data.get("abstain")
        and human_reason is None
        and "?" not in answer
    ):
        suggestion = next_step(query, uncertain=False, answer=answer)
        if suggestion:
            body, marker, source = answer.partition("📜")
            if body.strip():
                candidate = f"{body.rstrip()}\n\n{suggestion}"
                if marker:
                    candidate += f"\n\n{marker}{source}"
                if len(candidate) <= _WHATSAPP_HARD_SEND_LIMIT:
                    answer = candidate

    # Codex-only egress vetoes on the candidate text. Skipped when the text is
    # the static localized stub (human_reason == "rag_abstain" is the only way
    # a stub reaches this point on the codex leg — every text-defect stub path
    # above already returned DEFECT for codex): a fixed stub carries no prices
    # and no secrets, and vetoing it would turn a POLICY refusal into a
    # spurious fail-off loop.
    if provider is FinalizeProvider.CODEX and human_reason != "rag_abstain":
        veto = _codex_egress_veto(
            answer,
            price_sources=price_sources,
            price_rows=price_rows,
            secret_scan=secret_scan,
            canary_tokens=canary_tokens,
            thread_id=thread_id,
        )
        if veto is not None:
            return FinalizeResult(
                outcome=FinalizeOutcome.DEFECT,
                defect_reason=veto[0],
                defect_message=veto[1],
            )
        stale = _old_passport_validity(answer, thread_id)
        if stale is not None:
            return stale

    # Channel boundary: convert the orchestrator's generic markdown into
    # WhatsApp-safe formatting (*bold*, unicode bullets, no raw ##/**/[N]
    # noise) — see backend/channels/format.py::format_rich_text. Length is
    # tracked pre- AND post-format (not enforced — see
    # _WHATSAPP_HARD_SEND_LIMIT docstring for why 150-word ChannelConfig
    # guidance is the wrong unit for this) so the eventual chunked-sending
    # lane inherits a real length distribution instead of a guess.
    pre_format_len = len(answer)
    answer = format_rich_text(answer, "whatsapp")
    if not answer:
        reason = human_reason or "empty_after_channel_format"
        if provider is FinalizeProvider.GEMINI:
            await _tell(reason)
        return FinalizeResult(
            outcome=FinalizeOutcome.DEFECT,
            defect_reason=reason,
            defect_message=(
                f"wa-inbox bot: answer empty after channel formatting, thread {thread_id}"
            ),
        )
    post_format_len = len(answer)

    if provider is FinalizeProvider.CODEX and post_format_len > _WHATSAPP_HARD_SEND_LIMIT:
        # TEXT_DEFECT (spec §2.3 "malformed/oversized output"): on the codex
        # leg an oversized answer falls off into the worker's retry ladder
        # instead of being cut mid-content by the sender's hard limit — a
        # truncated answer can lose its disclaimer or conclusion, and a
        # LATER codex-leg attempt can legitimately produce one that fits.
        return FinalizeResult(
            outcome=FinalizeOutcome.DEFECT,
            defect_reason="oversized_output",
            defect_message=(
                f"wa-finalize: codex output {post_format_len} chars post-format "
                f"exceeds the WhatsApp single-message limit, thread {thread_id}"
            ),
        )

    if post_format_len > _WHATSAPP_HARD_SEND_LIMIT:
        logger.warning(
            "wa-inbox bot: reply for thread %s is %d chars post-format (%d "
            "pre-format), exceeds WhatsApp's %d-char single-message limit — "
            "whatsapp_service.fit_to_whatsapp_limit will cut it at a boundary "
            "and mark it on send. This module deliberately does NOT cut: the "
            "send is the choke point (~14 call sites, only 2 of which chunk), "
            "so curing it here would cure one producer and leave the rest "
            "severing words mid-token.",
            thread_id,
            post_format_len,
            pre_format_len,
            _WHATSAPP_HARD_SEND_LIMIT,
        )

    logger.info(
        "wa-inbox bot generated reply for thread %s (%d chars post-format, %d chars pre-format)",
        thread_id,
        post_format_len,
        pre_format_len,
    )

    if human_reason is not None:
        # The REPLY-PRODUCING causes land here; the defect exits above notify
        # (on the Gemini leg) before returning. All causes mean the same thing
        # operationally: the client did not get an answer to what they asked
        # (or explicitly asked for a person). The copy the client reads is
        # deliberately unchanged by this branch, so nothing here can turn into
        # a promise of a reply. The notification body is withheld inside the
        # caller's helper (`message_text=None`): routing a NEW trigger through
        # the cleartext payload would widen exactly the third-party exposure
        # CLAUDE.md §14 constrains. The thread ref is what makes the omission
        # workable — the notified human can open the thread.
        await _tell(human_reason)

    return FinalizeResult(
        outcome=FinalizeOutcome.SEND,
        text=answer,
        human_reason=human_reason,
    )
