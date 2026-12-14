"""Visa Oracle Service

Pure-logic visa recommendation engine. No LLM calls.
Scores visa types from PricingService data based on purpose, duration
and family situation. Returns top-3 results with full details.
"""

import hashlib
import logging
import re
import secrets
from typing import Any
from urllib.parse import quote

from backend.services.pricing.pricing_service import (
    _is_internal_service,
    get_pricing_service,
)
from backend.services.visa_check.match_tree import (
    NationalityClassification,
    classify_nationality,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Map user-declared purpose to the pricing categories that are relevant.
# Order within the list represents preference priority.
PURPOSE_CATEGORY_MAP: dict[str, list[str]] = {
    # 2026-05-27: VOA moved into `single_entry_visas` in the pricing JSON (no
    # longer a standalone category). PURPOSE_KEYWORDS still scores "voa" for
    # purpose=visit so the B1 row ranks above C1 Tourism when relevant.
    "visit": ["single_entry_visas", "multiple_entry_visas"],
    "work": ["kitas_permits", "single_entry_visas"],
    "invest": ["kitas_permits", "multiple_entry_visas"],
    "retire": ["kitas_permits"],
    "digital_nomad": ["single_entry_visas", "multiple_entry_visas", "kitas_permits"],
    "family": ["kitas_permits"],
    "study": ["single_entry_visas", "kitas_permits"],
}

# Keywords matched against visa names (case-insensitive) per purpose.
PURPOSE_KEYWORDS: dict[str, list[str]] = {
    "visit": ["tourism", "tourist", "c1", "visit", "voa"],
    "work": ["working", "work", "employment", "kitas", "imta"],
    "invest": ["investor", "invest", "investigation", "kitas"],
    "retire": ["e33f", "e33e", "retirement", "retire", "pensioner", "pension"],
    "digital_nomad": ["remote", "freelance", "e33g", "digital", "nomad"],
    "family": ["spouse", "dependent", "family", "child"],
    "study": ["student", "study", "education", "higher", "e30b", "e30a", "internship", "c22"],
}

# Short / medium / long / permanent duration thresholds (days).
DURATION_THRESHOLDS: dict[str, tuple[int, int]] = {
    "short": (0, 60),
    "medium": (61, 365),
    "long": (366, 1825),
    "permanent": (1825, 99999),
}

# Static visa metadata (duration/validity not stored in PricingService data).
# Keys match exact visa names from the pricing JSON.
VISA_METADATA: dict[str, dict[str, str]] = {
    # Visa-free & Visa on Arrival
    "A1 Visa-Free Tourism": {"duration": "30 days", "validity": "Single entry (non-extendable)"},
    "B1 Visa on Arrival (VOA)": {"duration": "30 days", "validity": "Extendable once (+30 days)"},
    "B1 Visa on Arrival Extension": {"duration": "30 days", "validity": "Extension only"},
    # Single-entry visas
    "C1 Tourism": {"duration": "60 days", "validity": "Single entry"},
    "C2 Business": {"duration": "60 days", "validity": "Single entry"},
    "C7A&B Music/Art": {"duration": "30 days", "validity": "Single entry (non-extendable)"},
    "C7A,B,C Music/Art": {"duration": "30 days", "validity": "Single entry (non-extendable)"},
    "C18 Work Trial": {"duration": "90 days", "validity": "Single entry (non-extendable)"},
    "C22A&B Internship (60 Days)": {"duration": "60 days", "validity": "Single entry"},
    "C22A&B Internship (180 Days)": {"duration": "180 days", "validity": "Single entry"},
    # Multiple-entry visas
    "D12 Business Investigation (1 Year)": {
        "duration": "Up to 180 days/stay (non-extendable)",
        "validity": "1 year, multiple entry",
    },
    "D12 Business Investigation (2 Years)": {
        "duration": "Up to 180 days/stay (non-extendable)",
        "validity": "2 years, multiple entry",
    },
    # KITAS permits
    "E30A Education Visa (1 Year)": {
        "duration": "1 year",
        "validity": "KITAS — primary & secondary education",
    },
    "E30A Education Visa (2 Years)": {
        "duration": "2 years",
        "validity": "KITAS — primary & secondary education",
    },
    "E30B Higher Education (1 Year)": {
        "duration": "1 year",
        "validity": "KITAS — higher education",
    },
    "E30B Higher Education (2 Years)": {
        "duration": "2 years",
        "validity": "KITAS — higher education",
    },
    "E30B Higher Education (4 Years)": {
        "duration": "4 years",
        "validity": "KITAS — higher education",
    },
    "E33 Second Home (5 Years)": {"duration": "5 years", "validity": "KITAS — 5-year stay"},
    "E33E Second Home Senior (5 Years)": {"duration": "5 years", "validity": "KITAS — 5-year stay"},
    "E33E Second Home Senior (Extend)": {"duration": "5 years", "validity": "KITAS — renewal"},
    "E33G Remote Worker (Altus/Onshore)": {"duration": "1 year", "validity": "KITAS — renewable"},
    "E33G Remote Worker (Extend)": {"duration": "1 year", "validity": "KITAS — renewal"},
    "E33G Remote Worker (Offshore)": {"duration": "1 year", "validity": "KITAS — offshore process"},
    "Freelance E23 (Altus/Onshore)": {"duration": "180 days (6 months)", "validity": "Impresariat KITAS — 180-day stay tied to a temporary RPTKA (max 6 months, not extendable); a further stay needs a new application"},
    "Freelance E23 (Offshore)": {"duration": "180 days (6 months)", "validity": "Impresariat KITAS — offshore process; 180-day stay tied to a temporary RPTKA (max 6 months, not extendable); a further stay needs a new application"},
    "Working KITAS (Altus/Onshore)": {"duration": "1 year", "validity": "KITAS — renewable"},
    "Working KITAS (Offshore)": {"duration": "1 year", "validity": "KITAS — offshore process"},
    "Working KITAS (Extend)": {"duration": "1 year", "validity": "KITAS — renewal"},
    "Investor KITAS 2 Years (Altus/Onshore)": {
        "duration": "2 years",
        "validity": "KITAS — renewable",
    },
    "Investor KITAS 2 Years (Offshore)": {
        "duration": "2 years",
        "validity": "KITAS — offshore process",
    },
    "Investor KITAS 2 Years (Extend)": {"duration": "2 years", "validity": "KITAS — renewal"},
    "E33F Second Home Senior (1 Year, Altus/Onshore)": {
        "duration": "1 year",
        "validity": "KITAS — renewable",
    },
    "E33F Second Home Senior (1 Year, Offshore)": {
        "duration": "1 year",
        "validity": "KITAS — offshore process",
    },
    "E33F Second Home Senior (Extend)": {
        "duration": "1 year",
        "validity": "KITAS — renewal",
    },
    "Retirement (Altus/Onshore)": {"duration": "1 year", "validity": "KITAS — renewable"},
    "Retirement (Offshore)": {"duration": "1 year", "validity": "KITAS — offshore process"},
    "Retirement (Extend)": {"duration": "1 year", "validity": "KITAS — renewal"},
    "Spouse 1 Year (Altus/Onshore)": {"duration": "1 year", "validity": "KITAS dependent"},
    "Spouse 1 Year (Offshore)": {"duration": "1 year", "validity": "KITAS dependent — offshore"},
    "Spouse 1 Year (Extend)": {"duration": "1 year", "validity": "KITAS dependent — renewal"},
    "Spouse 2 Years (Altus/Onshore)": {"duration": "2 years", "validity": "KITAS dependent"},
    "Spouse 2 Years (Offshore)": {"duration": "2 years", "validity": "KITAS dependent — offshore"},
    "Spouse 2 Years (Extend)": {"duration": "2 years", "validity": "KITAS dependent — renewal"},
    "Dependent 1 Year (Altus/Onshore)": {"duration": "1 year", "validity": "KITAS dependent"},
    "Dependent 1 Year (Offshore)": {"duration": "1 year", "validity": "KITAS dependent — offshore"},
    "Dependent 1 Year (Extend)": {"duration": "1 year", "validity": "KITAS dependent — renewal"},
    "Dependent 2 Years (Altus/Onshore)": {"duration": "2 years", "validity": "KITAS dependent"},
    "Dependent 2 Years (Offshore)": {
        "duration": "2 years",
        "validity": "KITAS dependent — offshore",
    },
    "Dependent 2 Years (Extend)": {"duration": "2 years", "validity": "KITAS dependent — renewal"},
    # KITAP
    "Investor KITAP + MERP": {"duration": "5 years", "validity": "KITAP — permanent residence"},
    "Retirement KITAP + MERP": {"duration": "5 years", "validity": "KITAP — permanent residence"},
    "Dependent KITAP MERP": {"duration": "5 years", "validity": "KITAP dependent"},
    # Visa extensions
    "C1 Tourism Extension": {"duration": "60 days", "validity": "Extension only"},
}

# Score weights
SCORE_KEYWORD_MATCH = 2.0
SCORE_DURATION_FIT = 1.5
SCORE_FAMILY_MATCH = 1.0

# The client-facing handoff line (human support, `settings.CLIENT_CONTACT_WHATSAPP`),
# used by build_whatsapp_message() below. A second constant `WHATSAPP_NUMBER`
# sat here carrying the bot's INBOUND number instead; it was referenced
# nowhere in the repo, which is the only reason it never reached a client —
# a dead wrong number one line above the live right one is a trap, not
# harmless. Removed 2026-09-01 with the owner's client-facing ruling.
WHATSAPP_BASE_URL = "https://wa.me/628213454721"

# PR0 hardening (Codex red-team P1 #4, Markdown injection): the 4 chars
# Telegram's LEGACY Markdown parse_mode (`send_message(..., parse_mode=
# "Markdown")`, as used by the visa-oracle handoff notification) actually
# treats as formatting syntax. Deliberately NOT the full MarkdownV2 set
# (`_*[]()~>#+-=|{}.!`) — this message is sent as legacy v1, which does not
# recognize backslash as an escape prefix outside these 4 characters;
# escaping e.g. `.`/`-`/`!` under v1 would insert a literal stray backslash
# into the rendered message instead of hiding one.
_TELEGRAM_MARKDOWN_V1_SPECIAL_CHARS: tuple[str, ...] = ("_", "*", "`", "[")


def _escape_telegram_markdown_v1(value: Any) -> str:
    """Escape legacy-Telegram-Markdown special chars in a value about to be
    interpolated into a `parse_mode="Markdown"` message. Applied at the
    string-composition boundary in `build_telegram_summary` for every
    quiz-answer / visa field that ultimately traces back to user input.

    ONLY valid for values interpolated in NORMAL (non-entity) text — see
    `_sanitize_code_entity_*` below for values interpolated inside a code
    span (backticks), where escaping is a different, WRONG mitigation."""
    text = str(value)
    for ch in _TELEGRAM_MARKDOWN_V1_SPECIAL_CHARS:
        text = text.replace(ch, f"\\{ch}")
    return text


# R2-B (Codex re-review NEW-BUG, F4): `session_id` and `language` are
# interpolated INSIDE a Telegram legacy-Markdown CODE SPAN (backticks) in
# `build_telegram_summary` — e.g. `` `{session_id}` ``. Escaping is INVALID
# inside a code entity: legacy Markdown does not parse backslash-escapes
# there, it renders the span's content literally up to the NEXT backtick.
# An attacker-controlled value containing a backtick would close the span
# early and inject raw (unescaped) formatting into the surrounding text —
# `_escape_telegram_markdown_v1` above cannot fix this, no matter which
# chars it escapes. The only safe mitigation for a code-span value is to
# WHITELIST the charset, not escape it.
_SESSION_ID_DISALLOWED_RE = re.compile(r"[^A-Za-z0-9_-]")
_LANGUAGE_DISALLOWED_RE = re.compile(r"[^a-z-]")
_SESSION_ID_SANITIZED_MAX_LEN = 40
_LANGUAGE_SANITIZED_MAX_LEN = 8


def _sanitize_code_entity_session_id(value: Any) -> str:
    """Whitelist `session_id` to `[A-Za-z0-9_-]`, max 40 chars, for safe
    interpolation inside a Telegram code span. Falls back to "unknown" if
    sanitization empties the value (e.g. an all-symbol input)."""
    cleaned = _SESSION_ID_DISALLOWED_RE.sub("", str(value))[:_SESSION_ID_SANITIZED_MAX_LEN]
    return cleaned or "unknown"


def _sanitize_code_entity_language(value: Any) -> str:
    """Whitelist `language` to `[a-z-]`, max 8 chars, for safe
    interpolation inside a Telegram code span. Falls back to "unknown" if
    sanitization empties the value."""
    cleaned = _LANGUAGE_DISALLOWED_RE.sub("", str(value).lower())[:_LANGUAGE_SANITIZED_MAX_LEN]
    return cleaned or "unknown"


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class VisaOracleService:
    """Anonymous visa recommendation engine backed by PricingService data."""

    def __init__(self) -> None:
        self._pricing = get_pricing_service()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    # B1 VOA + Extension now live in the pricing JSON (single_entry_visas).
    # Empty dict kept for backward compat with merge calls below.
    _VOA_DATA: dict[str, dict[str, Any]] = {}

    def recommend_visas(
        self,
        nationality: str,
        purpose: str,
        duration: str,
        family: bool,
    ) -> list[dict[str, Any]]:
        """Score and rank visa types. Returns top-3 results.

        Args:
            nationality: ISO country code or country name.
            purpose: One of visit/work/invest/retire/digital_nomad/family/study.
            duration: One of short/medium/long/permanent.
            family: True if applicant is bringing a spouse or dependents.

        Returns:
            List of up to 3 dicts with keys:
            visa_name, category, price, duration, validity, notes, score.
        """
        nat_info: NationalityClassification = classify_nationality(nationality)
        if nat_info.is_indonesian_citizen or nat_info.is_calling_visa:
            logger.info(
                "recommend_visas: nationality blocked/referred (wni=%s calling=%s)",
                nat_info.is_indonesian_citizen,
                nat_info.is_calling_visa,
            )
            return []

        purpose_lower = purpose.lower().strip()
        duration_lower = duration.lower().strip()

        relevant_categories = PURPOSE_CATEGORY_MAP.get(
            purpose_lower,
            ["single_entry_visas", "multiple_entry_visas", "kitas_permits"],
        )
        keywords = PURPOSE_KEYWORDS.get(purpose_lower, [])

        scored: list[dict[str, Any]] = []

        # Merge pricing data with injected VOA data
        services = {**self._pricing.prices.get("services", {}), **self._VOA_DATA}

        for category in relevant_categories:
            category_data = services.get(category, {})
            if not isinstance(category_data, dict):
                continue
            for visa_name, details in category_data.items():
                if not isinstance(details, dict) or _is_internal_service(
                    self._pricing, visa_name, details
                ):
                    continue
                name_lower = visa_name.lower().strip()
                if name_lower.endswith("(extend)"):
                    continue
                # be-visa-45: extension products renew a visa the applicant
                # does not hold yet, and Born KITAS is issued to foreign
                # children born in Indonesia — neither is an entry visa a
                # first-time applicant can choose. Excluded via the
                # catalogue's own markers: "extension" in the name, the
                # "Extension only" validity marker (some extension rows carry
                # an empty validity and are caught by name), or the Born
                # KITAS row itself.
                if (
                    "extension" in name_lower
                    or str(details.get("validity", "")).strip().lower() == "extension only"
                    or name_lower == "born kitas"
                ):
                    continue
                if (name_lower.startswith("a1 ") or "visa-free" in name_lower) and not nat_info.is_bvk_eligible:
                    continue
                if (
                    name_lower.startswith("b1 ")
                    or "visa on arrival" in name_lower
                    or "(voa)" in name_lower
                ) and not nat_info.is_voa_eligible:
                    continue
                score = self._score_visa(
                    visa_name=visa_name,
                    details=details,
                    keywords=keywords,
                    duration=duration_lower,
                    family=family,
                )
                meta = VISA_METADATA.get(visa_name, {})
                scored.append(
                    {
                        "visa_name": visa_name,
                        "category": category,
                        "price": details.get("price", ""),
                        "duration": meta.get("duration", details.get("duration", "")),
                        "validity": meta.get("validity", details.get("validity", "")),
                        "notes": details.get("notes", ""),
                        "score": score,
                    }
                )

        # Sort descending by score, then alphabetically for stability
        scored.sort(key=lambda x: (-x["score"], x["visa_name"]))

        # Deduplicate variants (Onshore/Offshore/Extend) — keep highest-scoring variant per base type
        seen_bases: set[str] = set()
        deduplicated: list[dict[str, Any]] = []
        for entry in scored:
            base = self._get_visa_base_name(entry["visa_name"])
            if base not in seen_bases:
                seen_bases.add(base)
                deduplicated.append(entry)
        top3 = deduplicated[:3]

        logger.debug(
            "recommend_visas: purpose=%s duration=%s family=%s → %d candidates → top3=%s",
            purpose,
            duration,
            family,
            len(scored),
            [r["visa_name"] for r in top3],
        )
        return top3

    def get_all_visa_types(self) -> list[dict[str, Any]]:
        """Return every visa type with name, category and price.

        Returns:
            List of dicts with keys: name, category, price.
        """
        result: list[dict[str, Any]] = []
        services = {**self._pricing.prices.get("services", {}), **self._VOA_DATA}

        for category, entries in services.items():
            if not isinstance(entries, dict):
                continue
            for visa_name, details in entries.items():
                if not isinstance(details, dict) or _is_internal_service(
                    self._pricing, visa_name, details
                ):
                    continue
                result.append(
                    {
                        "name": visa_name,
                        "category": category,
                        "price": details.get("price", ""),
                    }
                )

        return result

    def build_whatsapp_message(
        self,
        nationality: str,
        purpose: str,
        duration: str,
        visa_name: str,
        price: str,
    ) -> str:
        """Build a pre-filled WhatsApp deep-link message.

        Args:
            nationality: User's nationality (country name or code).
            purpose: Stated purpose (visit/work/etc.).
            duration: Stated duration (short/medium/long).
            visa_name: Recommended visa name.
            price: Official price string (e.g. "5.800.000 IDR").

        Returns:
            Full wa.me URL with pre-filled message.
        """
        text = (
            f"Halo Bali Zero! I'm interested in the {visa_name} "
            f"(approx. {price}). "
            f"My nationality: {nationality}, purpose: {purpose}, "
            f"duration: {duration}. "
            f"Can you help me get started?"
        )
        encoded = quote(text, safe="")
        return f"{WHATSAPP_BASE_URL}?text={encoded}"

    def build_telegram_summary(
        self,
        session_id: str,
        quiz_answers: dict[str, Any],
        recommended_visas: list[dict[str, Any]],
        messages: list[dict[str, Any]],
        language: str,
    ) -> str:
        """Build a Telegram notification summary for Damar.

        Args:
            session_id: Anonymous session identifier.
            quiz_answers: Dict with nationality, purpose, duration, family, etc.
            recommended_visas: Top-3 recommendation list.
            messages: Chat turn history.
            language: Detected language code (en, id, ru …).

        Returns:
            Formatted Markdown string for Telegram.
        """
        # PR0 hardening (Codex red-team P1 #4): escape every user-influenced
        # string right at this composition boundary — nationality/purpose/
        # duration originate from client-declared quiz input (even the
        # server-snapshot-preferred path traces back to the original
        # /recommend POST); visa_name is defense-in-depth even though the
        # router now resolves it server-side. Escaping is correct HERE
        # because these values land in NORMAL text, not a code span.
        nationality = _escape_telegram_markdown_v1(quiz_answers.get("nationality", "Unknown"))
        purpose = _escape_telegram_markdown_v1(quiz_answers.get("purpose", "Unknown"))
        duration = _escape_telegram_markdown_v1(quiz_answers.get("duration", "Unknown"))
        family = quiz_answers.get("family", False)

        # R2-B: session_id/language are interpolated INSIDE backticks below
        # — a code span, where escaping does not apply (see the
        # `_sanitize_code_entity_*` docstring). Whitelist instead.
        session_id_safe = _sanitize_code_entity_session_id(session_id)
        language_safe = _sanitize_code_entity_language(language)

        visa_lines = "\n".join(
            f"  {i + 1}. {_escape_telegram_markdown_v1(v.get('visa_name', '?'))} — "
            f"{_escape_telegram_markdown_v1(v.get('price', '?'))} "
            f"(score: {v.get('score', 0):.1f})"
            for i, v in enumerate(recommended_visas[:3])
        )

        chat_count = len(messages)
        handoff = any("whatsapp" in str(m.get("content", "")).lower() for m in messages)

        summary = (
            f"*Visa Oracle Lead* 🧭\n"
            f"Session: `{session_id_safe[:12]}…`\n"
            f"Language: `{language_safe}`\n\n"
            f"*Quiz Answers*\n"
            f"• Nationality: {nationality}\n"
            f"• Purpose: {purpose}\n"
            f"• Duration: {duration}\n"
            f"• Family: {'Yes' if family else 'No'}\n\n"
            f"*Recommended Visas*\n{visa_lines}\n\n"
            f"*Chat:* {chat_count} messages | "
            f"WhatsApp CTA: {'triggered' if handoff else 'not yet'}"
        )
        return summary

    @staticmethod
    def hash_ip(ip: str) -> str:
        """Return SHA-256 hex digest of an IP address.

        Args:
            ip: IPv4 or IPv6 address string.

        Returns:
            64-character hex string.
        """
        return hashlib.sha256(ip.encode()).hexdigest()

    @staticmethod
    def generate_session_id() -> str:
        """Generate a cryptographically random 32-byte hex session ID.

        Returns:
            64-character hex string.
        """
        return secrets.token_hex(32)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _score_visa(
        self,
        visa_name: str,
        details: dict[str, Any],
        keywords: list[str],
        duration: str,
        family: bool,
    ) -> float:
        """Compute relevance score for a single visa type.

        Scoring:
        - +2.0 per keyword that appears in visa_name or details["keywords"] (case-insensitive)
        - +1.5 if stated duration fits the visa's duration field
        - +1.0 if family=True and visa_name contains spouse/dependent/family

        Returns:
            float score (>= 0.0)
        """
        score = 0.0
        name_lower = visa_name.lower()
        entry_keywords = details.get("keywords", [])
        extra_text = (
            " ".join(str(k).lower() for k in entry_keywords)
            if isinstance(entry_keywords, list)
            else ""
        )
        searchable_text = f"{name_lower} {extra_text}".strip()

        # Keyword matching on word boundaries (be-visa-48): a plain substring
        # test let "c1" match "c18", ranking C18 Work Trial as a tourist
        # candidate. Multi-word keywords keep working — \b also matches at
        # whitespace.
        for kw in keywords:
            if re.search(rf"\b{re.escape(kw.lower())}\b", searchable_text):
                score += SCORE_KEYWORD_MATCH

        # Duration fit — check pricing data first, fall back to VISA_METADATA
        visa_duration_raw = details.get("duration", "")
        if not visa_duration_raw:
            meta = VISA_METADATA.get(visa_name, {})
            visa_duration_raw = meta.get("duration", "")
        visa_days = self._parse_duration_days(visa_duration_raw)
        if visa_days is not None and duration in DURATION_THRESHOLDS:
            lo, hi = DURATION_THRESHOLDS[duration]
            if lo <= visa_days <= hi:
                score += SCORE_DURATION_FIT

        # Family match
        if family:
            family_keywords = {"spouse", "dependent", "family", "child"}
            if any(fk in name_lower for fk in family_keywords):
                score += SCORE_FAMILY_MATCH

        return score

    _VARIANT_SUFFIX_RE = re.compile(r"\s*\((?:[^()]*,\s*)?(?:Altus/Onshore|Offshore|Extend)\)$")

    @staticmethod
    def _get_visa_base_name(visa_name: str) -> str:
        """Strip process variant suffixes to group similar visa types.

        E.g. "E33G Remote Worker (Altus/Onshore)" → "E33G Remote Worker"
             "E33F Second Home Senior (1 Year, Offshore)" → "E33F Second Home Senior"
             "E33F Second Home Senior (1 Year, Altus/Onshore)" → "E33F Second Home Senior"
             "E33F Second Home Senior (Extend)" → "E33F Second Home Senior"
             "Spouse 2 Years (Offshore)" → "Spouse 2 Years"
             "B1 Visa on Arrival (VOA)" → "B1 Visa on Arrival (VOA)" (unchanged)
        """
        name = visa_name.strip()
        return VisaOracleService._VARIANT_SUFFIX_RE.sub("", name).strip()

    @staticmethod
    def _parse_duration_days(duration_str: str) -> int | None:
        """Parse a duration string like '60 days', '1 year', 'Up to 60 days/stay'.

        Returns:
            Integer number of days, or None if unparseable.
        """
        if not duration_str:
            return None

        lower = duration_str.lower().strip()

        # Strip leading "up to " prefix (e.g. "Up to 60 days/stay")
        if lower.startswith("up to "):
            lower = lower[6:]

        # Strip trailing "/stay" suffix
        if "/stay" in lower:
            lower = lower.split("/stay")[0].strip()

        parts = lower.split()
        if not parts:
            return None

        try:
            value = int(parts[0])
        except (ValueError, IndexError):
            return None

        unit = parts[1] if len(parts) > 1 else "days"
        if "year" in unit:
            return value * 365
        if "month" in unit:
            return value * 30
        # default: days
        return value


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_visa_oracle_service: VisaOracleService | None = None


def get_visa_oracle_service() -> VisaOracleService:
    """Return the process-level VisaOracleService singleton."""
    global _visa_oracle_service
    if _visa_oracle_service is None:
        _visa_oracle_service = VisaOracleService()
        logger.info("VisaOracleService singleton initialised")
    return _visa_oracle_service
