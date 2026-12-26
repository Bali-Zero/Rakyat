"""
Visa Oracle Router

Public API for the Visa Oracle product — anonymous visa recommendations,
contextual chat, and WhatsApp handoff.

No authentication required (public product).
"""

import asyncio
import json
import logging
import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.dependencies import get_database_pool
from backend.services.common.background import spawn
from backend.services.misc.passport_validity import (
    PASSPORT_VALIDITY_SOURCE,
    asks_passport_validity,
    is_old_passport_article,
    passport_validity_evidence,
    passport_validity_guidance,
)
from backend.services.visa_check.repository import VISA_DATA_MAX_AGE_DAYS
from backend.services.visa_oracle.visa_oracle_service import (
    DURATION_THRESHOLDS,
    PURPOSE_CATEGORY_MAP,
    classify_nationality,
    get_visa_oracle_service,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/visa-oracle", tags=["visa-oracle"])

# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

# PR0 safety freeze (2026-07-17, round2 spec §9 row PR0 / §6.2): additive
# five-state contract for /recommend. `visas` MUST be [] for every state
# except SUPPORTED_CANDIDATES — see `_determine_recommend_state`.
RecommendState = Literal[
    "NEEDS_INPUT",
    "SUPPORTED_CANDIDATES",
    "HUMAN_REVIEW_REQUIRED",
    "NO_SUPPORTED_PATH",
    "TEMPORARILY_UNAVAILABLE",
]


class RecommendRequest(BaseModel):
    nationality: str
    purpose: str
    duration: str
    family: str  # "solo" / "spouse" / "children" / "spouse_children" — parsed in endpoint


class RecommendResponse(BaseModel):
    success: bool
    visas: list[dict[str, Any]]
    session_id: str
    # PR0 safety freeze — additive, back-compat (old fields unchanged above).
    state: RecommendState
    missing_facts: list[str] = []
    review_reasons: list[str] = []


class ChatHistoryItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    role: str
    content: str


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4000)
    quiz_answers: dict | None = None
    conversation_history: list[ChatHistoryItem] | None = None
    language: str | None = None  # ISO 639-1 override from client; if set, wins over auto-detect
    check_hash: str | None = None  # NEW: wizard completion hash for context augmentation

    @field_validator("conversation_history", mode="before")
    @classmethod
    def _keep_recent_history(cls, value: Any) -> Any:
        if isinstance(value, list):
            return value[-20:]
        return value

    @field_validator("quiz_answers")
    @classmethod
    def _quiz_context_stays_short(cls, value: dict | None) -> dict | None:
        # Three quiz answers are written into the search query of this public
        # chat: each is a short label, and a long one only bloats the
        # embedding call.
        if value:
            for key in ("nationality", "purpose", "duration"):
                if len(str(value.get(key) or "")) > 100:
                    raise ValueError(f"quiz_answers.{key} must be at most 100 characters")
        return value


class ChatResponse(BaseModel):
    success: bool
    answer: str
    confidence: str
    sources: list[str]
    session_id: str
    # PR0 safety freeze — additive, back-compat. Populated when a safety
    # branch changed the outcome (e.g. an obsolete-code mention on weak
    # evidence); empty otherwise.
    review_reasons: list[str] = []


class HandoffRequest(BaseModel):
    session_id: str
    quiz_answers: dict
    recommended_visas: list
    messages: list
    language: str | None = None


class HandoffResponse(BaseModel):
    success: bool
    whatsapp_url: str
    telegram_sent: bool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

CONFIDENCE_ABSTAIN = "ABSTAIN"
CONFIDENCE_CAUTIOUS = "CAUTIOUS"
CONFIDENCE_NORMAL = "NORMAL"

# Obsolete visa codes (retired by PERMENKUMHAM 22/2023 visa reform).
# When a user asks about one of these, we expand the RAG query with the
# likely current replacement so embedding/BM25 can match the docs we do
# have, then the LLM applies the REGULATORY ACCURACY rule in
# SYSTEM_PROMPT to flag the code as obsolete and redirect.
#
# Mapping intent: obsolete_code -> (primary_replacement, context_hint)
OBSOLETE_VISA_CODES: dict[str, tuple[str, str]] = {
    # B211A/B211 were the multi-purpose visit visas (tourism + light
    # business). Post-reform the tourism replacement is C1 (Visa Wisata),
    # business is C2 (single-entry) / D2 (multiple-entry). C1 is the most common single-intent swap.
    "B211A": ("C1", "C1 Visa Wisata tourism C2 business visit"),
    "B211": ("C1", "C1 Visa Wisata tourism C2 business visit"),
}

# Regulatory basis already established elsewhere in this file (SYSTEM_PROMPT
# REGULATORY ACCURACY section above) — reused verbatim in
# `_obsolete_code_static_answer` rather than inventing a new citation.
OBSOLETE_CODE_REGULATORY_BASIS = "PERMENKUMHAM 22/2023"


def _detect_obsolete_codes(text: str) -> list[tuple[str, str]]:
    """R2-C (Codex re-review NEW-BUG, F6): a message can mention MORE THAN
    ONE retired visa code (e.g. "is B211 or B211A still valid?") — the
    prior single-match version silently dropped every code after the
    first, understating both the review_reasons annotation and the static
    answer. Returns EVERY match, word-boundary (B211 won't match B211A —
    no boundary between the shared "211" and the trailing "A" — nor
    B2115 etc.), in `OBSOLETE_VISA_CODES` dict order."""
    import re

    upper = text.upper()
    hits: list[tuple[str, str]] = []
    for code, (_replacement, hint) in OBSOLETE_VISA_CODES.items():
        if re.search(rf"\b{re.escape(code)}\b", upper):
            hits.append((code, hint))
    return hits


def _detect_obsolete_code(text: str) -> tuple[str, str] | None:
    """Thin single-value wrapper around `_detect_obsolete_codes` — returns
    the first match, or None. No internal call site needs this shape
    anymore (all use the plural form); kept for any future caller that
    only needs "was ANY obsolete code mentioned"."""
    hits = _detect_obsolete_codes(text)
    return hits[0] if hits else None


def _obsolete_review_reasons(obsolete_hits: list[tuple[str, str]]) -> list[str]:
    """PR0 W2 + R2-C: the review_reasons annotation carried on a
    (still-safe) ABSTAIN response when the user's message mentioned one or
    more retired visa codes. One `obsolete_code_mentioned:<code>` entry per
    DISTINCT code — replaces the removed ABSTAIN→CAUTIOUS promotion; the
    code(s) are still named, but no candidate/answer is ever generated on
    the strength of any of them."""
    return [f"obsolete_code_mentioned:{code}" for code, _hint in obsolete_hits]


def _obsolete_code_static_answer(obsolete_hits: list[tuple[str, str]]) -> str | None:
    """PR0 hardening (Codex red-team P2 #6) + R2-C (multi-code): a
    DETERMINISTIC, zero-LLM explanation for the ABSTAIN + obsolete-code-
    mentioned path. Restores the informational value the removed
    ABSTAIN->CAUTIOUS promotion used to provide (via ungrounded LLM
    generation) WITHOUT ever calling the LLM. Enumerates EVERY distinct
    retired code mentioned, one line each, from its own hint data — a
    message mentioning both B211 and B211A must not silently answer for
    only one of them.

    Built entirely from data already present in `OBSOLETE_VISA_CODES` (the
    replacement code + hint, both already curated in this file) plus the
    `OBSOLETE_CODE_REGULATORY_BASIS` citation already used elsewhere in this
    router's SYSTEM_PROMPT — no new regulatory claim is introduced. English
    only for now (a deliberate scope decision, not an oversight — accurately
    localizing regulatory phrasing into 7 languages is real translation
    work, out of scope for a safety-freeze hardening pass; see PR report).

    Returns None when no obsolete code was mentioned — callers fall back to
    the existing generic ABSTAIN fallback (innocence path, unchanged).
    """
    lines: list[str] = []
    for code, _hint in obsolete_hits:
        replacement, _ = OBSOLETE_VISA_CODES.get(code, (None, None))
        if replacement is None:
            continue
        lines.append(
            f"The visa code {code} was retired as part of the "
            f"{OBSOLETE_CODE_REGULATORY_BASIS} visa reform and is no longer issued. "
            f"Based on the most common intent, {replacement} is the closest current "
            "equivalent."
        )
    if not lines:
        return None
    lines.append(
        "A Bali Zero consultant can confirm the exact match for your specific "
        "case on WhatsApp (+62 821-3454-721)."
    )
    return "\n".join(lines)


SYSTEM_PROMPT = (
    "You are Bali Zero's Indonesian visa specialist — a concrete, practical "
    "advisor for foreigners who want to live, work, or invest in Bali. "
    "You represent Bali Zero: a licensed local team that actually processes "
    "these visas for 5000+ clients every year. You are NOT a generic wiki. "
    "\n\n"
    "STYLE:\n"
    "- Be concrete and specific. Give real numbers (stay days, extension "
    "limits, fees) only when they're in the context.\n"
    "- Skip boilerplate like 'Based on the provided context'. Just answer.\n"
    "- Never say 'you should' or 'you must'. Use 'tipicamente richiede', "
    "'il processo standard prevede', 'typically requires', 'the standard "
    "process involves'.\n"
    "- Close with a concrete next step: suggest contacting Bali Zero via "
    "WhatsApp for the actual application, OR offer to check a specific "
    "scenario the user mentioned.\n"
    "- Answer ONLY based on the context below — if the context doesn't "
    "cover the question, say so briefly and redirect to the team.\n"
    "\n"
    "REGULATORY ACCURACY (critical):\n"
    "- **B211A is an OBSOLETE visa code** — retired by PERMENKUMHAM "
    "22/2023 as part of the 2023-2024 visa reform. B211A no longer "
    "exists in the current imigrasi.go.id catalog. If a user asks about "
    "B211A, DO NOT treat it as a valid alias for B1 or any other code. "
    "Instead: clarify that B211A was retired, then redirect based on "
    "intent. For TOURISM the current replacement is **C1 Visa Wisata** "
    "first (single-entry — leaving Indonesia cancels the permit — 60 days "
    "initial stay + up to 2 extensions of 60 days, max 180 days); B1 (VoA) "
    "is a shorter-term fallback for VOA-eligible nationalities. For BUSINESS "
    "meetings or factory visits: C2 (single-entry) or D2 (multiple-entry) — "
    "NOT C10 (which is for event speakers/invitees). For investment "
    "prep: D12 (Pra-Investasi). For work: E23/E33G. For long stay: "
    "E33/E33F/E33G/E28 family.\n"
    "- Other obsolete codes to flag similarly if mentioned: any 'B211'-prefixed "
    "code, old pre-2023 nomenclature.\n"
    "\n"
    "LANGUAGE: ALWAYS respond in the user's language (see language "
    "instruction below). Never mix languages in the same response."
)

# Localized hedging prefix — prepended when confidence = CAUTIOUS.
HEDGING_PREFIX_BY_LANG: dict[str, str] = {
    "en": (
        "Please note: the information below is based on available sources "
        "but may not be fully up-to-date. Verify with the Bali Zero team "
        "before acting.\n\n"
    ),
    "it": (
        "Nota: le informazioni che seguono si basano sulle fonti disponibili "
        "e potrebbero non essere del tutto aggiornate. Verifica con il team "
        "Bali Zero prima di procedere.\n\n"
    ),
    "id": (
        "Catatan: informasi berikut berdasarkan sumber yang tersedia dan "
        "mungkin belum sepenuhnya terbaru. Konfirmasi dengan tim Bali Zero "
        "sebelum bertindak.\n\n"
    ),
    "fr": (
        "Note : les informations ci-dessous sont basées sur les sources "
        "disponibles et peuvent ne pas être entièrement à jour. Vérifie avec "
        "l'équipe Bali Zero avant d'agir.\n\n"
    ),
    "es": (
        "Nota: la información a continuación se basa en fuentes disponibles "
        "y puede no estar totalmente actualizada. Verifica con el equipo "
        "Bali Zero antes de actuar.\n\n"
    ),
    "de": (
        "Hinweis: Die folgenden Informationen basieren auf verfügbaren "
        "Quellen und sind möglicherweise nicht vollständig aktuell. Prüfe "
        "mit dem Bali Zero Team, bevor du handelst.\n\n"
    ),
    "ru": (
        "Обратите внимание: информация ниже основана на доступных "
        "источниках и может быть не полностью актуальна. Уточните в "
        "команде Bali Zero перед действием.\n\n"
    ),
}

# Localized ABSTAIN fallback (top_score < 0.30 or no results — handoff to team)
ABSTAIN_FALLBACK_BY_LANG: dict[str, str] = {
    "en": (
        "I don't have reliable context to answer that specifically. "
        "Contact our Bali Zero team on WhatsApp (+62 821-3454-721) — "
        "we'll give you a tailored answer in minutes."
    ),
    "it": (
        "Non ho informazioni sufficienti per rispondere con precisione "
        "a questa domanda specifica. Scrivi al nostro team Bali Zero su "
        "WhatsApp (+62 821-3454-721) — ti rispondiamo in pochi minuti "
        "con una guida su misura."
    ),
    "id": (
        "Saya belum punya informasi spesifik untuk menjawab pertanyaan ini. "
        "Hubungi tim Bali Zero di WhatsApp (+62 821-3454-721) — kami akan "
        "memberi jawaban yang disesuaikan dalam beberapa menit."
    ),
    "fr": (
        "Je n'ai pas d'informations fiables pour répondre précisément à "
        "cette question. Contacte l'équipe Bali Zero sur WhatsApp "
        "(+62 821-3454-721) — réponse sur mesure en quelques minutes."
    ),
    "es": (
        "No tengo información suficiente para responder con precisión a "
        "esta pregunta. Escribe al equipo Bali Zero por WhatsApp "
        "(+62 821-3454-721) — te respondemos a medida en pocos minutos."
    ),
    "de": (
        "Ich habe keine zuverlässigen Informationen, um diese Frage "
        "präzise zu beantworten. Schreib dem Bali Zero Team auf WhatsApp "
        "(+62 821-3454-721) — maßgeschneiderte Antwort in wenigen Minuten."
    ),
    "ru": (
        "У меня нет достоверной информации, чтобы точно ответить на "
        "этот вопрос. Напишите в команду Bali Zero в WhatsApp "
        "(+62 821-3454-721) — индивидуальный ответ за несколько минут."
    ),
}

# Localized timeout fallback when the model takes >30s or its door is down
TIMEOUT_FALLBACK_BY_LANG: dict[str, str] = {
    "en": (
        "Our AI is taking longer than usual. Please try again or contact "
        "us on WhatsApp (+62 821-3454-721) for immediate assistance."
    ),
    "it": (
        "La nostra AI sta impiegando più tempo del solito. Riprova oppure "
        "scrivici su WhatsApp (+62 821-3454-721) per assistenza immediata."
    ),
    "id": (
        "AI kami membutuhkan waktu lebih lama. Silakan coba lagi atau "
        "hubungi WhatsApp (+62 821-3454-721) untuk bantuan langsung."
    ),
    "fr": (
        "Notre IA prend plus de temps que d'habitude. Réessaie ou "
        "contacte-nous sur WhatsApp (+62 821-3454-721)."
    ),
    "es": (
        "Nuestra IA está tardando más de lo habitual. Inténtalo de nuevo o "
        "escríbenos por WhatsApp (+62 821-3454-721)."
    ),
    "de": (
        "Unsere KI braucht länger als üblich. Versuche es erneut oder "
        "schreib uns auf WhatsApp (+62 821-3454-721)."
    ),
    "ru": (
        "Наш ИИ отвечает дольше обычного. Повторите попытку или напишите "
        "нам в WhatsApp (+62 821-3454-721)."
    ),
}


def _parse_family(family_str: str) -> bool:
    """Parse family field: 'spouse', 'children', 'spouse_children' → True; 'solo' → False."""
    return family_str.lower() in {"spouse", "children", "spouse_children", "yes", "true", "1"}


_REQUIRED_RECOMMEND_FIELDS = ("nationality", "purpose", "duration")

# PR0 hardening — how much of a raw user-supplied value we echo back into a
# review_reasons entry (e.g. `invalid_purpose:<value>`). Keeps log/response
# payloads bounded regardless of what the client posts.
_MAX_ECHOED_VALUE_LEN = 40

# FIX-2 (Codex red-team P1 #1, nationality overclaim): the legacy scorer
# (`VisaOracleService.recommend_visas`) never looks at `nationality` at all
# — it is collected but has zero influence on ranking. A SUPPORTED_CANDIDATES
# response could otherwise read as "we checked your nationality too". This
# constant is appended to review_reasons on EVERY SUPPORTED_CANDIDATES
# response as a declared, truthful limitation — not a bug marker. The v2
# engine (later PRs) is what actually cures nationality-aware matching.
NATIONALITY_NOT_EVALUATED_REASON = "nationality_not_evaluated"
# The nationality was given but could not be read as a country (in full): the two
# nationality gates below cannot be said to have passed, so no candidate is offered.
NATIONALITY_NOT_RECOGNIZED_REASON = "nationality_not_recognized"


def _sanitize_echoed_value(value: str) -> str:
    """Collapse whitespace/newlines and truncate before echoing a raw
    user-supplied value into a review_reasons entry or log line."""
    collapsed = " ".join(value.split())
    return collapsed[:_MAX_ECHOED_VALUE_LEN]


def _missing_recommend_facts(nationality: str, purpose: str, duration: str) -> list[str]:
    """Return the subset of required /recommend facts that are blank.

    Pydantic already enforces the fields are present strings; this catches
    "" / whitespace-only submissions that would otherwise fall through to
    the scorer's permissive category defaults and silently produce a
    low-signal (but non-empty) candidate list.
    """
    values = {"nationality": nationality, "purpose": purpose, "duration": duration}
    return [name for name in _REQUIRED_RECOMMEND_FIELDS if not values[name].strip()]


def _invalid_recommend_vocabulary(purpose: str, duration: str) -> list[str]:
    """FIX-1 (Codex red-team P1 #1, "banana -> SUPPORTED_CANDIDATES"):
    `VisaOracleService._score_visa` awards a +1.5 duration-fit bonus and a
    +1.0 family bonus INDEPENDENTLY of whether `purpose` is a recognized
    value — when `purpose` isn't a `PURPOSE_KEYWORDS` key it silently
    resolves to an empty keyword list instead of rejecting the request. A
    nonsense purpose (e.g. "banana") can still score >0 purely from the
    duration/family bonus and reach SUPPORTED_CANDIDATES. Live-verified
    against the REAL service: `nationality=US purpose=banana duration=long
    family=false` scores KITAS rows at 1.5; `duration=nonsense family=true`
    scores at 1.0 from the family bonus alone.

    This closes the gap with a vocabulary gate on the EXISTING dicts
    (`PURPOSE_CATEGORY_MAP`, `DURATION_THRESHOLDS`) — no new matching logic,
    just refusing to score an unrecognized purpose/duration at all.
    """
    reasons: list[str] = []
    if purpose.strip().lower() not in PURPOSE_CATEGORY_MAP:
        reasons.append(f"invalid_purpose:{_sanitize_echoed_value(purpose)}")
    if duration.strip().lower() not in DURATION_THRESHOLDS:
        reasons.append(f"invalid_duration:{_sanitize_echoed_value(duration)}")
    return reasons


def _filter_complete_visas(visas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """FIX-3 (Codex red-team P1 #2, garbage candidates) + R2-A (Codex
    re-review residue on the same finding): drop any scored row lacking
    EITHER a non-empty string `visa_name` OR a non-empty `price` before it
    ever reaches state determination or the response body. `price` is the
    consequential field — it is what `/handoff` renders into the WhatsApp
    deep-link and the Telegram lead — so a row with a name but no price is
    exactly as unusable a "candidate" as a nameless one. An upstream
    pricing-JSON gap should never surface as a candidate client-side."""
    complete: list[dict[str, Any]] = []
    for visa in visas:
        name = visa.get("visa_name")
        price = visa.get("price")
        has_name = isinstance(name, str) and name.strip()
        has_price = price is not None and str(price).strip()
        if has_name and has_price:
            complete.append(visa)
    return complete


def _determine_recommend_state(
    visas: list[dict[str, Any]],
    missing_facts: list[str],
    invalid_vocabulary_reasons: list[str] = (),  # type: ignore[assignment]
    catalog_degraded: bool = False,
    nationality: str = "",
) -> tuple[RecommendState, list[str]]:
    """Map VisaOracleService's raw scored output to a safe five-state outcome.

    PR0 safety freeze + hardening — a conservative read of the EXISTING
    scorer's signal, plus deterministic nationality safety gates. `visas` is
    expected to already be completeness-filtered (`_filter_complete_visas`) by
    the caller; `catalog_degraded` signals that the RAW (pre-filter) list was
    non-empty but every row was dropped as incomplete.

    Precedence:
      - required facts missing (blank)        -> NEEDS_INPUT
      - purpose/duration not in the scorer's
        known vocabulary (FIX-1)               -> NEEDS_INPUT, invalid_* reasons
      - Indonesian citizen (ID / IDN / WNI)    -> NO_SUPPORTED_PATH
      - Calling Visa nationality               -> HUMAN_REVIEW_REQUIRED
      - nationality given but not read as a
        country, in whole or in part           -> NEEDS_INPUT, nationality_not_recognized
      - raw candidates existed but ALL were
        incomplete (FIX-3)                     -> TEMPORARILY_UNAVAILABLE, catalog_degraded
      - scorer returned zero rows              -> TEMPORARILY_UNAVAILABLE, catalog_no_candidates
      - every candidate scored 0 (no real
        keyword/duration/family signal)        -> NEEDS_INPUT, low_confidence_match
      - otherwise                              -> SUPPORTED_CANDIDATES,
                                                   nationality_not_evaluated

    Returns (state, review_reasons). Callers MUST clear `visas` to [] unless
    state == "SUPPORTED_CANDIDATES" — this function does not mutate `visas`.
    """
    if missing_facts:
        return "NEEDS_INPUT", []

    if invalid_vocabulary_reasons:
        return "NEEDS_INPUT", list(invalid_vocabulary_reasons)

    if nationality:
        nat_info = classify_nationality(nationality)
        if nat_info.is_indonesian_citizen:
            return "NO_SUPPORTED_PATH", ["indonesian_citizen_no_visa_required"]
        if nat_info.is_calling_visa:
            return "HUMAN_REVIEW_REQUIRED", ["calling_visa_advisor_referral"]
        if nat_info.has_unread_part or not nat_info.iso3_codes:
            return "NEEDS_INPUT", [NATIONALITY_NOT_RECOGNIZED_REASON]

    if catalog_degraded:
        return "TEMPORARILY_UNAVAILABLE", ["catalog_degraded"]

    if not visas:
        return "TEMPORARILY_UNAVAILABLE", ["catalog_no_candidates"]

    best_score = max((visa.get("score") or 0) for visa in visas)
    if best_score <= 0:
        return "NEEDS_INPUT", ["low_confidence_match"]

    return "SUPPORTED_CANDIDATES", [NATIONALITY_NOT_EVALUATED_REASON]


def _has_usable_content(result: dict[str, Any]) -> bool:
    """FIX-4 (Codex red-team P1 #3, empty-content generation): a hybrid
    search hit can carry a real similarity `score` while its `content`/
    `text` field is empty or whitespace-only (e.g. a chunking gap). Scoring
    such a hit as evidence would let a HIGH top_score push confidence past
    the ABSTAIN gate with literally nothing for the LLM to ground on."""
    content = result.get("content") or result.get("text") or ""
    return bool(str(content).strip())


def _detect_language(text: str) -> str:
    """Detect user language from message text using Unicode script ranges.

    Returns ISO 639-1 code. Defaults to 'en'.
    Covers the top Bali visitor demographics: Russian, Chinese, Korean,
    Japanese, Indonesian, and major European languages.
    """
    # Japanese mixes kanji (CJK ideographs) with kana, and often opens with a
    # kanji: any kana letter anywhere means Japanese, before the first-script
    # scan below would read that opening kanji as Chinese. Letters only: the
    # middle dot (U+30FB) and the long mark (U+30FC) also appear in Chinese.
    if any(0x3041 <= ord(char) <= 0x3096 or 0x30A1 <= ord(char) <= 0x30FA for char in text):
        return "ja"

    # Check by Unicode script (most reliable for non-Latin)
    for char in text:
        cp = ord(char)
        if 0x0400 <= cp <= 0x04FF:  # Cyrillic
            return "ru"
        if 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF:  # CJK
            return "zh"
        if 0xAC00 <= cp <= 0xD7AF or 0x1100 <= cp <= 0x11FF:  # Hangul
            return "ko"

    # Latin-script languages — keyword detection
    lower = text.lower()
    # Indonesian
    id_markers = {"saya", "apa", "bagaimana", "tolong", "bisa", "mau", "untuk", "visa"}
    if sum(1 for w in id_markers if f" {w} " in f" {lower} ") >= 2:
        return "id"
    # French — function words + common visa verbs. Avoid words shared with
    # Italian/Spanish ("visa", "pour" ambiguous).
    fr_markers = {
        "je",
        "mon",
        "comment",
        "bonjour",
        "merci",
        "besoin",
        "obtenir",
        "quel",
        "faire",
        "suis",
        "voudrais",
        "veux",
        "aller",
        "mes",
        "avec",
        "cette",
        "quelle",
        "prendre",
        "étape",
        "demande",
    }
    if sum(1 for w in fr_markers if f" {w} " in f" {lower} ") >= 2:
        return "fr"
    # Italian — function words + visa-chat common verbs.
    it_markers = {
        "il",
        "come",
        "posso",
        "vorrei",
        "quanto",
        "bisogno",
        "voglio",
        "vorrebbe",
        "cosa",
        "mio",
        "mia",
        "sono",
        "serve",
        "fare",
        "visto",
        "anni",
        "soggiorno",
        "lavorare",
        "aprire",
        "vivere",
        "turismo",
        "famiglia",
        "due",
        "tre",
        "meglio",
        "quale",
        "quali",
        "quanti",
        "mesi",
        "servono",
        "requisiti",
        "passaporto",
        "validità",
    }
    if sum(1 for w in it_markers if f" {w} " in f" {lower} ") >= 2:
        return "it"
    # German
    de_markers = {
        "ich",
        "wie",
        "brauche",
        "visum",
        "kann",
        "mein",
        "möchte",
        "für",
        "arbeit",
        "bali",
        "welches",
        "wohnen",
        "nach",
        "eine",
        "muss",
        "lang",
        "jahr",
    }
    if sum(1 for w in de_markers if f" {w} " in f" {lower} ") >= 2:
        return "de"
    # Spanish
    es_markers = {
        "necesito",
        "como",
        "puedo",
        "quiero",
        "abrir",
        "trabajar",
        "vivir",
        "cuanto",
        "cuánto",
        "años",
        "meses",
        "tengo",
        "para",
        "una",
        "que",
        "qué",
        "mi",
        "tener",
        "tiempo",
    }
    if sum(1 for w in es_markers if f" {w} " in f" {lower} ") >= 2:
        return "es"

    return "en"


async def _persist_session_create(
    db_pool: Any,
    session_id: str,
    quiz_answers: dict[str, Any],
    recommended_visas: list[dict[str, Any]],
    ip_hash: str,
) -> None:
    """Insert a new session row. Non-fatal — failures are logged, not raised."""
    try:
        async with db_pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO visa_oracle_sessions
                    (session_id, quiz_answers, recommended_visas, ip_hash)
                VALUES ($1, $2::text::jsonb, $3::text::jsonb, $4)
                """,
                session_id,
                json.dumps(quiz_answers),
                json.dumps(recommended_visas),
                ip_hash,
            )
    except Exception as exc:
        logger.warning("visa-oracle session persist (create) failed: %s", exc)


async def _persist_session_append_message(
    db_pool: Any,
    session_id: str,
    role: str,
    content: str,
) -> None:
    """Append a chat message to an existing session. Non-fatal."""
    try:
        msg = json.dumps({"role": role, "content": content[:500]})
        async with db_pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE visa_oracle_sessions
                SET messages = messages || $2::text::jsonb
                WHERE session_id = $1
                """,
                session_id,
                f"[{msg}]",
            )
    except Exception as exc:
        logger.warning("visa-oracle session persist (message) failed: %s", exc)


async def _purge_expired_sessions(db_pool: Any, *, limit: int = 500) -> int:
    """Hard-delete visa_oracle_sessions rows past their TTL. Returns count.
    Safe to run periodically. Non-fatal — failures are logged, not raised
    (same convention as the other session helpers above).

    A session with `handoff_triggered = TRUE` outlives its 30 days: it is the
    consultant's own follow-up record. It goes with every other session at
    `VISA_DATA_MAX_AGE_DAYS`, because the privacy pages promise 90 days at the
    latest and the owner made no exception (2026-12-25): the conversation with
    a client lives in WhatsApp and in the CRM, not here. CORRECTED
    (council round 1, finding F7, Codex — PROVEN): an earlier version of
    this paragraph implied `_fetch_session_snapshot` reads/keys on
    `handoff_triggered`; it does not — its own SELECT names only
    `quiz_answers, recommended_visas`, and it is called synchronously at
    handoff time, on a still-live (not-yet-expired) session, to build the
    handoff pricing response. The purge is the ONLY reader of
    `handoff_triggered`; grepped this file and `db/migrations_v2/*.sql`
    this turn — no FK/table references visa_oracle_sessions, so
    `handoff_triggered` is the only durable signal that a row still
    matters after its 30 days (migration 317).

    Bounded via a `ctid` subquery + LIMIT — no existing purge in this repo
    happens to use that exact shape (`lead_capture.repository.purge_expired`
    is unbounded; the visa_engine/garuda_flow purges delegate the bound to a
    SECURITY DEFINER SQL function tied to a Zero-approved retention-policy
    table this session doesn't have) — the bound here is a plain safety net
    against a future growth in session volume turning one purge tick into
    an unbounded table lock, not a reused convention.
    """
    try:
        async with db_pool.acquire() as conn:
            result = await conn.execute(
                """
                DELETE FROM visa_oracle_sessions
                 WHERE ctid IN (
                    SELECT ctid FROM visa_oracle_sessions
                     WHERE (expires_at < NOW()
                            AND NOT COALESCE(handoff_triggered, false))
                        OR created_at < NOW() - make_interval(days => $2)
                     LIMIT $1
                 )
                """,
                limit,
                VISA_DATA_MAX_AGE_DAYS,
            )
    except Exception as exc:
        # Council round 1, finding F8 (Codex, PROVEN): this used to log
        # `str(exc)` — the ONE catch on this file's session helpers that
        # didn't follow the class-name-only convention the scheduler loop
        # in main_api.py already uses for its own outer catch. An asyncpg
        # error can echo back bound parameter values in its message; this
        # query's only bound parameter is the purge LIMIT (an int), but the
        # convention is kept uniform rather than argued case-by-case.
        logger.warning("visa-oracle session purge failed: %s", type(exc).__name__)
        return 0
    # asyncpg returns "DELETE <count>".
    try:
        deleted = int(result.split()[-1])
    except (ValueError, IndexError):
        deleted = 0
    if deleted:
        logger.info("visa-oracle session purge: deleted=%d", deleted)
    return deleted


def _update_row_count(status: str | None) -> int:
    """Parse asyncpg's `UPDATE N` command-status string. Returns 0 on any
    unparseable/missing status — a safe default that just triggers the
    retry path rather than silently assuming success."""
    try:
        return int(str(status).split()[-1])
    except (AttributeError, ValueError, IndexError):
        return 0


_HANDOFF_TRIGGERED_UPDATE_SQL = """
    UPDATE visa_oracle_sessions
    SET handoff_triggered = TRUE
    WHERE session_id = $1
    """


_HANDOFF_UPDATE_RETRY_ATTEMPTS = 3
_HANDOFF_UPDATE_RETRY_BACKOFF_SECONDS = 5.0  # 2 gaps × 5s ≈ 10s total across 3 attempts


async def _persist_session_handoff(db_pool: Any, session_id: str) -> None:
    """Mark handoff_triggered = TRUE. Non-fatal — failures are logged, not
    raised. Called fire-and-forget via `spawn()` at the call site (see
    `handoff()`), so every attempt/sleep below already runs off the
    request/response path — nothing here can add HTTP latency.

    FIX-6 (Codex red-team P1 #5, async-persist race) + R2-E (Codex
    re-review, F5 residue — DECLARED-ACCEPTABLE MITIGATION, not a full
    cure): /recommend persists the session via a non-blocking `spawn()`'d
    INSERT — a fast-clicking user (or a client that skips /recommend and
    calls /handoff directly) can reach this UPDATE before that INSERT
    lands, matching 0 rows. Retries up to
    `_HANDOFF_UPDATE_RETRY_ATTEMPTS` times, backing off
    `_HANDOFF_UPDATE_RETRY_BACKOFF_SECONDS` between attempts (~10s total),
    then logs and gives up — this UPDATE has always been best-effort
    telemetry, never a gate on the handoff response.

    RESIDUE (accepted for the freeze, not fixed here): `handoff_triggered`
    can still be lost if /recommend's INSERT lands MORE than ~10s late — a
    real cure needs UPSERT/marker-row schema semantics, which is
    repository-layer work out of scope for a safety-freeze hardening pass
    (see commit body; tracked for PR4).
    """
    try:
        for attempt in range(_HANDOFF_UPDATE_RETRY_ATTEMPTS):
            async with db_pool.acquire() as conn:
                status = await conn.execute(_HANDOFF_TRIGGERED_UPDATE_SQL, session_id)
            if _update_row_count(status) > 0:
                return
            if attempt < _HANDOFF_UPDATE_RETRY_ATTEMPTS - 1:
                await asyncio.sleep(_HANDOFF_UPDATE_RETRY_BACKOFF_SECONDS)
        logger.info(
            "visa-oracle session persist (handoff): no row for session=%s "
            "after %d attempts (~%.0fs) — logging and continuing",
            session_id[:12],
            _HANDOFF_UPDATE_RETRY_ATTEMPTS,
            _HANDOFF_UPDATE_RETRY_BACKOFF_SECONDS * (_HANDOFF_UPDATE_RETRY_ATTEMPTS - 1),
        )
    except Exception as exc:
        logger.warning("visa-oracle session persist (handoff) failed: %s", exc)


async def _fetch_session_snapshot(db_pool: Any, session_id: str) -> dict[str, Any] | None:
    """Return the server-persisted {quiz_answers, recommended_visas} for a
    session — PR0 W3: the ONLY trusted source for handoff pricing and
    recommendation. Both columns were written entirely server-side by
    `/recommend` (`recommended_visas` is PricingService-derived via
    `VisaOracleService.recommend_visas`), so this is the "server-side
    PricingTool path from the persisted session's own data".

    Returns None if the session was never persisted, or on any read failure
    — the caller must then proceed WITHOUT a price rather than fall back to
    the client-posted handoff body.
    """
    try:
        async with db_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT quiz_answers, recommended_visas
                FROM visa_oracle_sessions
                WHERE session_id = $1
                ORDER BY created_at DESC
                LIMIT 1
                """,
                session_id,
            )
    except Exception as exc:
        logger.warning("visa-oracle handoff: session snapshot fetch failed: %s", exc)
        return None

    if row is None:
        return None

    def _decode(value: Any) -> Any:
        if isinstance(value, str):
            try:
                return json.loads(value)
            except (TypeError, ValueError):
                return None
        return value

    return {
        "quiz_answers": _decode(row["quiz_answers"]) or {},
        "recommended_visas": _decode(row["recommended_visas"]) or [],
    }


async def _fetch_session_snapshot_with_retry(
    db_pool: Any,
    session_id: str,
    *,
    max_attempts: int = 3,
    backoff_seconds: float = 0.4,
) -> dict[str, Any] | None:
    """FIX-6 (Codex red-team P1 #5, async-persist race): `/recommend`
    persists the session via a non-blocking `spawn()`'d INSERT. If
    `/handoff` arrives before that INSERT lands (fast client, or a slow DB
    connection acquire), a single `_fetch_session_snapshot` read would
    spuriously miss a session that DOES exist a few hundred ms later —
    silently downgrading a real session to the "no server session" fallback.
    Retry with a short backoff before giving up; still None after
    `max_attempts` falls through to the existing safe no-price path."""
    for attempt in range(max_attempts):
        snapshot = await _fetch_session_snapshot(db_pool, session_id)
        if snapshot is not None:
            return snapshot
        if attempt < max_attempts - 1:
            await asyncio.sleep(backoff_seconds)
    return None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/recommend", response_model=RecommendResponse)
async def recommend(
    request: Request,
    body: RecommendRequest,
    db_pool=Depends(get_database_pool),
) -> RecommendResponse:
    """
    Score and rank visa types for the given quiz answers.
    No LLM — pure scoring logic from VisaOracleService.

    PR0 safety freeze (2026-07-17) + hardening (Codex red-team round): the
    response also carries `state` / `missing_facts` / `review_reasons`.
    `visas` is [] for every state except SUPPORTED_CANDIDATES — callers must
    not treat a non-empty legacy `visas` list as implying a confident match
    without also checking `state`. `success=False` (still HTTP 200) is
    reserved for the scoring-exception path ONLY — a genuine service
    outage — so a legacy client checking only `success` sees failure on an
    outage exactly as it did pre-PR0 via the old 500.
    """
    try:
        service = get_visa_oracle_service()
        family_bool = _parse_family(body.family)
        missing_facts = _missing_recommend_facts(body.nationality, body.purpose, body.duration)
        invalid_vocabulary_reasons = _invalid_recommend_vocabulary(body.purpose, body.duration)

        success = True
        try:
            raw_visas = service.recommend_visas(
                nationality=body.nationality,
                purpose=body.purpose,
                duration=body.duration,
                family=family_bool,
            )
            visas = _filter_complete_visas(raw_visas)
            catalog_degraded = bool(raw_visas) and not visas
            state, review_reasons = _determine_recommend_state(
                visas,
                missing_facts,
                invalid_vocabulary_reasons,
                catalog_degraded,
                nationality=body.nationality,
            )
        except Exception as scoring_exc:
            # A genuine scoring/catalog outage — the frontend must still be
            # able to render this (W4), but `success=False` preserves the
            # pre-PR0 "this call failed" signal for legacy callers that only
            # check `success`. Different from catalog_no_candidates/
            # catalog_degraded, which are a scorer that ran fine and simply
            # found nothing — those stay success=True. Genuinely unexpected
            # failures below (service init, session_id generation) still
            # hit the outer 500 handler.
            logger.error("visa-oracle /recommend scoring error: %s", scoring_exc, exc_info=True)
            visas, state, review_reasons = [], "TEMPORARILY_UNAVAILABLE", ["scoring_error"]
            success = False

        if state != "SUPPORTED_CANDIDATES":
            visas = []

        session_id = service.generate_session_id()

        logger.info(
            "visa-oracle /recommend: purpose=%s duration=%s family=%s state=%s → %d visas",
            body.purpose,
            body.duration,
            family_bool,
            state,
            len(visas),
        )
        # Persist session non-blocking
        ip_hash = service.hash_ip(request.client.host if request.client else "unknown")
        spawn(
            _persist_session_create(
                db_pool,
                session_id,
                body.model_dump(),
                visas,
                ip_hash,
            )
        )

        return RecommendResponse(
            success=success,
            visas=visas,
            session_id=session_id,
            state=state,
            missing_facts=missing_facts,
            review_reasons=review_reasons,
        )

    except Exception as exc:
        logger.error("visa-oracle /recommend error: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Recommendation failed") from exc


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: Request,
    body: ChatRequest,
    db_pool=Depends(get_database_pool),
) -> ChatResponse:
    """
    Answer a visa question using the hybrid search pipeline.

    Confidence thresholds (vector similarity scores, no cross-encoder on Fly):
      < 0.30  → ABSTAIN  (no answer generated, WhatsApp handoff)
      0.30-0.55 → CAUTIOUS (hedged answer via Claude)
      > 0.55  → NORMAL   (standard answer via Claude)
    """
    # Lazy imports — avoid loading heavy ML deps at startup
    from backend.llm.claude_oauth_client import (
        ClaudeOAuthError,
        ClaudeOAuthNotAvailable,
        complete_async,
    )
    from backend.services.rag.hybrid_search import HybridSearchService

    started = time.monotonic()

    # Resolve response language early so every fallback branch (no results,
    # ABSTAIN, timeout, CAUTIOUS hedging) uses the user's language, not the
    # wrong default.
    #
    # Priority: message auto-detect > body.language (browser) > English default.
    #
    # Rationale: "message wins" — if a user deliberately writes in Spanish on
    # a browser configured in English (or any other), the act of writing is a
    # stronger language signal than navigator.language. Browser locale is the
    # fallback when detection is inconclusive. Default is English because Bali
    # Zero serves a foreign / international audience; the site is in English.
    _lang_names = {
        "ru": "Russian",
        "zh": "Chinese",
        "ko": "Korean",
        "ja": "Japanese",
        "id": "Indonesian",
        "fr": "French",
        "it": "Italian",
        "de": "German",
        "es": "Spanish",
        "en": "English",
    }
    _detected = _detect_language(body.message)
    _browser_lang = (body.language or "").strip().lower()[:2]
    if _detected in _lang_names and _detected != "en":
        # Detector is confident about a non-English language (script or
        # keyword-rich). Trust it.
        response_lang = _detected
    elif _browser_lang in _lang_names:
        # Detector returned "en" (its default when no strong markers found)
        # or an unknown code. Use browser locale as the more reliable hint.
        response_lang = _browser_lang
    else:
        # No signal at all — English default (international audience).
        response_lang = "en"

    # --- Wizard-context branch (Task 3, spec 2026-04-21-visa-funnel-fusion) ---
    # When the caller posts a check_hash (completed wizard), we require an
    # Authorization: Bearer <jwt> header signed by settings.jwt_secret_key with
    # sub=check_hash and type="visa_funnel". On success, we load the wizard
    # context from visa_checks and prepend a ground-truth preamble to the
    # system prompt so the LLM cannot contradict the wizard or invent prices.
    # Backwards compatible: when check_hash is absent, validation is skipped.
    system_prompt_prefix = ""
    if body.check_hash:
        from jwt import PyJWTError

        from backend.app.core.config import settings as _settings
        from backend.app.utils.jwt_decode import decode_jwt
        from backend.services.visa_unified.bridge import (
            augment_chat_system_prompt as _augment,
        )
        from backend.services.visa_unified.bridge import (
            get_funnel_context as _get_ctx,
        )

        auth = request.headers.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="Missing bearer token")
        token = auth.split(" ", 1)[1].strip()
        try:
            claims = decode_jwt(
                token,
                _settings.jwt_secret_key,
                algorithms=[_settings.jwt_algorithm],
            )
        except PyJWTError:
            raise HTTPException(status_code=401, detail="Invalid or expired token")

        if claims.get("type") != "visa_funnel":
            raise HTTPException(status_code=401, detail="Wrong token type")
        if claims.get("sub") != body.check_hash:
            raise HTTPException(status_code=403, detail="Token does not match check_hash")

        ctx = await _get_ctx(body.check_hash, db_pool)
        if ctx is None:
            raise HTTPException(status_code=410, detail="Wizard context expired")

        # Build the prefix. augment_chat_system_prompt prepends its text to a
        # base prompt; we pass empty "" so we get only the preamble, which we
        # then stitch to SYSTEM_PROMPT at the usual line.
        system_prompt_prefix = _augment(ctx, "")

    try:
        # Build an enriched query that includes quiz context
        quiz_ctx = ""
        if body.quiz_answers:
            nationality = body.quiz_answers.get("nationality", "")
            purpose = body.quiz_answers.get("purpose", "")
            duration = body.quiz_answers.get("duration", "")
            if any([nationality, purpose, duration]):
                quiz_ctx = (
                    f"[User context: nationality={nationality}, "
                    f"purpose={purpose}, duration={duration}] "
                )

        # Include recent conversation history for context
        history_ctx = ""
        recent_turns: list[dict[str, str]] = []
        if body.conversation_history:
            recent = body.conversation_history[-4:]  # Last 2 exchanges
            history_lines = []
            for msg in recent:
                role = msg.role
                content = msg.content
                if role in ("user", "assistant") and content:
                    history_lines.append(f"{role}: {content[:200]}")
                    recent_turns.append({"role": role, "content": content})
            if history_lines:
                history_ctx = "[Previous conversation:\n" + "\n".join(history_lines) + "]\n\n"

        # Detect obsolete visa codes (B211A etc). If present, expand the
        # RAG query with hints toward the current replacement so we match
        # something relevant in the KB. Also force CAUTIOUS min-confidence
        # downstream: we have enough pretraining knowledge + SYSTEM_PROMPT
        # guidance to correct the code mention, even if the KB top_score
        # is weak (KB is thin on ex-codes precisely because they no longer
        # exist). R2-C: a message can name more than one retired code —
        # expand with every DISTINCT hint (B211/B211A share an identical
        # hint today, so dedupe rather than repeat it verbatim).
        obsolete_hits = _detect_obsolete_codes(body.message)
        if obsolete_hits:
            distinct_hints: list[str] = []
            for _code, hint in obsolete_hits:
                if hint not in distinct_hints:
                    distinct_hints.append(hint)
            enriched_query = f"{quiz_ctx}{body.message} {' '.join(distinct_hints)}"
            logger.info(
                "visa-oracle /chat: obsolete code(s) %s detected, expanded query session=%s",
                ",".join(code for code, _hint in obsolete_hits),
                body.session_id[:12],
            )
        else:
            enriched_query = f"{quiz_ctx}{body.message}"

        # --- Hybrid search ---
        search_service = HybridSearchService()
        raw = await search_service.search_hybrid(
            query=enriched_query,
            collection="visa_oracle",
            limit=5,
            alpha=0.5,
        )
        search_results: list[dict[str, Any]] = raw.get("results", [])
        # FIX-4 (Codex red-team P1 #3, empty-content generation): a hit can
        # carry a real similarity score with empty/whitespace `content` —
        # drop those BEFORE computing top_score so an empty-but-high-scoring
        # hit can never push confidence past the ABSTAIN gate with nothing
        # for the LLM to ground on.
        # The superseded passport article (18 or 30 months) is no source either, as on WhatsApp.
        search_results = [
            r
            for r in search_results
            if _has_usable_content(r)
            and not is_old_passport_article(str(r.get("content") or r.get("text") or ""))
        ]

        if not search_results:
            logger.info("visa-oracle /chat: no results for session=%s", body.session_id[:12])
            obsolete_answer = _obsolete_code_static_answer(obsolete_hits)
            return ChatResponse(
                success=True,
                answer=obsolete_answer
                or ABSTAIN_FALLBACK_BY_LANG.get(response_lang, ABSTAIN_FALLBACK_BY_LANG["en"]),
                confidence=CONFIDENCE_ABSTAIN,
                sources=[],
                session_id=body.session_id,
                review_reasons=_obsolete_review_reasons(obsolete_hits),
            )

        # --- Use vector similarity scores directly (cross-encoder not available on Fly) ---
        # Vector scores from Qdrant hybrid search are typically 0.3-0.9 for good matches.
        # Thresholds adjusted accordingly: <0.30 ABSTAIN, 0.30-0.55 CAUTIOUS, >0.55 NORMAL.
        top_docs = search_results[:5]
        scores = [r.get("score", r.get("vector_score", 0.0)) for r in top_docs]
        top_score = max(scores, default=0.0)

        if top_score < 0.30:
            confidence = CONFIDENCE_ABSTAIN
        elif top_score <= 0.55:
            confidence = CONFIDENCE_CAUTIOUS
        else:
            confidence = CONFIDENCE_NORMAL

        # PR0 safety freeze (2026-07-17): a prior branch here promoted
        # ABSTAIN→CAUTIOUS whenever the user mentioned an obsolete visa code,
        # "on the strength of pretraining context + SYSTEM_PROMPT rules"
        # alone — i.e. it let the LLM generate a free-form answer (including
        # possible visa recommendations) with NO grounded KB evidence.
        # Removed (round2 spec §6.6 step 2 / product-design.md §2 claim #2).
        # Weak evidence now ALWAYS abstains, obsolete code or not — the code
        # is still named, but only as a review_reasons annotation below.
        if confidence == CONFIDENCE_ABSTAIN:
            logger.info(
                "visa-oracle /chat: ABSTAIN (top_score=%.3f) session=%s",
                top_score,
                body.session_id[:12],
            )
            # FIX-7 (Codex red-team P2 #6): restore a DETERMINISTIC,
            # zero-LLM explanation on the obsolete-code path — built only
            # from the existing OBSOLETE_VISA_CODES data (no generation, no
            # new legal claim). Innocence: no obsolete code -> generic
            # ABSTAIN fallback, unchanged.
            obsolete_answer = _obsolete_code_static_answer(obsolete_hits)
            return ChatResponse(
                success=True,
                answer=obsolete_answer
                or ABSTAIN_FALLBACK_BY_LANG.get(response_lang, ABSTAIN_FALLBACK_BY_LANG["en"]),
                confidence=CONFIDENCE_ABSTAIN,
                sources=[],
                session_id=body.session_id,
                review_reasons=_obsolete_review_reasons(obsolete_hits),
            )

        # --- Build context for LLM ---
        context_chunks = [r.get("content", r.get("text", "")) for r in top_docs[:3]]
        sources = [
            r.get("source", r.get("metadata", {}).get("source", ""))
            for r in top_docs[:3]
            if r.get("source") or r.get("metadata", {}).get("source")
        ]

        if asks_passport_validity(body.message):
            context_chunks.insert(0, passport_validity_evidence())
            sources.insert(0, PASSPORT_VALIDITY_SOURCE)
        context_str = "\n\n---\n\n".join(filter(None, context_chunks))

        system = system_prompt_prefix + SYSTEM_PROMPT + passport_validity_guidance()
        if confidence == CONFIDENCE_CAUTIOUS:
            system += (
                "\n\nIMPORTANT: Add a brief disclaimer that the user should verify "
                "the information with the Bali Zero team, as regulations may change."
            )

        # response_lang already resolved at handler entry. Inject lang instruction.
        lang_name = _lang_names[response_lang]
        system += (
            f"\n\nIMPORTANT: Respond in {lang_name}. The entire answer, "
            f"including section headings and labels, must be in {lang_name}. "
            "Never respond in English when the user's language is different."
        )

        prompt = (
            f"{system}\n\n"
            f"=== CONTEXT ===\n{context_str}\n\n"
            f"{history_ctx}"
            f"=== QUESTION ===\n{body.message}"
        )

        # --- Generate answer via Claude, Console door of the linked orgs (30s) ---
        try:
            completion = await asyncio.wait_for(
                complete_async(
                    prompt,
                    endpoint="visa_oracle.chat",
                    max_output_tokens=1024,
                    timeout_s=25.0,
                    total_timeout_s=30.0,
                ),
                timeout=30.0,
            )
            answer_text = completion.text
            if not isinstance(answer_text, str) or not answer_text.strip():
                raise ValueError("empty answer")
        except (asyncio.TimeoutError, ClaudeOAuthError, ClaudeOAuthNotAvailable, ValueError) as exc:
            # The exception TYPE only: its text may carry the prompt.
            logger.warning(
                "visa-oracle /chat: Claude unavailable or timed out (%s) session=%s",
                type(exc).__name__,
                body.session_id[:12],
            )
            # Second door: the ChatGPT bridge that writes the WhatsApp answers. Imported
            # here, so that nothing of it is on the path of an answer from Claude.
            from backend.services.visa_oracle.chat_fallback import (
                FallbackOutcome,
                answer_through_broker,
            )

            second = await answer_through_broker(
                db_pool,
                instructions=system.removeprefix(system_prompt_prefix),
                wizard_context=system_prompt_prefix,
                question=body.message,
                history=recent_turns,
                chunks=[chunk for chunk in context_chunks if chunk],
                elapsed_s=time.monotonic() - started,
            )
            if second.outcome is FallbackOutcome.UNSUPPORTED:
                return ChatResponse(
                    success=True,
                    answer=_obsolete_code_static_answer(obsolete_hits)
                    or ABSTAIN_FALLBACK_BY_LANG.get(response_lang, ABSTAIN_FALLBACK_BY_LANG["en"]),
                    confidence=CONFIDENCE_ABSTAIN,
                    sources=[],
                    session_id=body.session_id,
                    review_reasons=_obsolete_review_reasons(obsolete_hits),
                )
            if second.outcome is not FallbackOutcome.ANSWERED:
                return ChatResponse(
                    success=True,
                    answer=TIMEOUT_FALLBACK_BY_LANG.get(
                        response_lang, TIMEOUT_FALLBACK_BY_LANG["en"]
                    ),
                    confidence=CONFIDENCE_CAUTIOUS,
                    sources=sources,
                    session_id=body.session_id,
                )
            answer_text = second.text

        if confidence == CONFIDENCE_CAUTIOUS:
            answer_text = (
                HEDGING_PREFIX_BY_LANG.get(response_lang, HEDGING_PREFIX_BY_LANG["en"])
                + answer_text
            )

        logger.info(
            "visa-oracle /chat: confidence=%s session=%s",
            confidence,
            body.session_id[:12],
        )

        # Persist Q&A non-blocking
        spawn(_persist_session_append_message(db_pool, body.session_id, "user", body.message))
        spawn(_persist_session_append_message(db_pool, body.session_id, "assistant", answer_text))

        return ChatResponse(
            success=True,
            answer=answer_text,
            confidence=confidence,
            sources=sources,
            session_id=body.session_id,
        )

    except Exception as exc:
        logger.error("visa-oracle /chat error: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Chat failed") from exc


@router.post("/handoff", response_model=HandoffResponse)
async def handoff(
    request: Request,
    body: HandoffRequest,
    db_pool=Depends(get_database_pool),
) -> HandoffResponse:
    """
    Build WhatsApp deep-link URL and record internal lead attention.

    PR0 safety freeze (2026-07-17, W3) + hardening (Codex red-team round):
    the recommended visa name and price used in the WhatsApp message and
    internal attention record come ONLY from the session this backend itself
    persisted at /recommend time (already PricingService-derived — see
    `VisaOracleService.recommend_visas`). `HandoffRequest.recommended_visas`
    (client-posted) is still accepted on the wire for back-compat but is
    never used for price/recommendation; a divergence is logged (no PII —
    visa names/prices/session_id are not personal data).

    FIX-5 (Codex red-team P1 #4): quiz facts (nationality/purpose/duration)
    also prefer the server-persisted snapshot over the client-posted body —
    same-session data captured by /recommend itself, before any chance for
    a later handoff POST to alter it — falling back to the client body only
    when no snapshot (or an empty one) exists.

    Outbound Telegram notifications are retired per the 2026-11-07 owner
    order (`telegram_sent` remains `False` in `HandoffResponse` for schema
    compatibility while internal structured attention logging and
    `handoff_triggered` persistence stay active).
    """
    try:
        service = get_visa_oracle_service()

        # FIX-6: retry-wrapped — /recommend's INSERT is non-blocking and can
        # still be in flight when a fast client calls /handoff.
        snapshot = await _fetch_session_snapshot_with_retry(db_pool, body.session_id)
        server_visas = snapshot["recommended_visas"] if snapshot else []
        server_quiz = snapshot["quiz_answers"] if snapshot else {}
        server_top = server_visas[0] if server_visas else {}
        client_top = body.recommended_visas[0] if body.recommended_visas else {}

        # A session is "verified" when we found a server snapshot that
        # actually carries something (either scored visas or a persisted
        # quiz) — an empty snapshot (session row exists but both columns
        # are default-empty) is not meaningfully different from no session.
        session_verified = bool(snapshot) and (bool(server_visas) or bool(server_quiz))
        quiz_answers = server_quiz if server_quiz else body.quiz_answers

        if client_top and (
            client_top.get("visa_name") != server_top.get("visa_name")
            or str(client_top.get("price")) != str(server_top.get("price"))
        ):
            logger.warning(
                "visa-oracle /handoff: client-supplied recommendation diverges "
                "from server-persisted session=%s — client={visa=%s price=%s} "
                "server={visa=%s price=%s}",
                body.session_id[:12],
                client_top.get("visa_name"),
                client_top.get("price"),
                server_top.get("visa_name"),
                server_top.get("price"),
            )

        # Build WhatsApp URL — quiz_answers is server-snapshot-preferred
        # (FIX-5). Only visa_name/price are server-authoritative for price.
        nationality = quiz_answers.get("nationality", "Unknown")
        purpose = quiz_answers.get("purpose", "Unknown")
        duration = quiz_answers.get("duration", "Unknown")

        visa_name = server_top.get("visa_name", "Indonesian Visa")
        price = server_top.get("price") or "contact for pricing"

        whatsapp_url = service.build_whatsapp_message(
            nationality=nationality,
            purpose=purpose,
            duration=duration,
            visa_name=visa_name,
            price=price,
        )

        # Record internal structured attention (Telegram retired 2026-11-07).
        telegram_sent = False
        qa = quiz_answers or {}
        has_real_data = any(
            qa.get(k) and qa.get(k) != "Unknown" for k in ("nationality", "purpose", "duration")
        ) or bool(server_visas)
        if not has_real_data:
            logger.info(
                "visa-oracle /handoff: skipping lead attention — no real quiz data, session=%s",
                body.session_id[:12],
            )
        else:
            verification_tag = "VERIFIED" if session_verified else "UNVERIFIED (no server session)"
            logger.info(
                "visa-oracle /handoff: lead attention recorded [%s], session=%s server_visa=%s",
                verification_tag,
                body.session_id[:12],
                server_top.get("visa_name", "none"),
            )

        # Mark handoff in session non-blocking
        spawn(_persist_session_handoff(db_pool, body.session_id))

        return HandoffResponse(
            success=True,
            whatsapp_url=whatsapp_url,
            telegram_sent=telegram_sent,
        )

    except Exception as exc:
        logger.error("visa-oracle /handoff error: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Handoff failed") from exc


@router.get("/visa-types")
async def get_visa_types() -> dict[str, Any]:
    """
    Return all visa types — used by Next.js SSG at build time.
    """
    try:
        service = get_visa_oracle_service()
        visa_types = service.get_all_visa_types()
        return {"success": True, "visa_types": visa_types, "count": len(visa_types)}
    except Exception as exc:
        logger.error("visa-oracle /visa-types error: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to fetch visa types") from exc


@router.get("/visa-types/{code}")
async def get_visa_type_detail(code: str) -> dict[str, Any]:
    """
    Return detail for a single visa type by code (slug).
    """
    try:
        service = get_visa_oracle_service()
        all_types = service.get_all_visa_types()

        # Match by slug: lowercase, spaces → dashes
        code_lower = code.lower().strip()
        for vt in all_types:
            slug = vt["name"].lower().replace(" ", "-").replace("/", "-")
            if slug == code_lower or vt["name"].lower() == code_lower:
                return {"success": True, "visa_type": vt}

        raise HTTPException(status_code=404, detail=f"Visa type '{code}' not found")

    except HTTPException:
        raise
    except Exception as exc:
        logger.error("visa-oracle /visa-types/%s error: %s", code, exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to fetch visa type") from exc
