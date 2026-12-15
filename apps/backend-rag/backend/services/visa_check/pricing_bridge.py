"""Read-only bridge between Visa Check and `PricingService`.

Rule (CLAUDE.md Golden Rule #12): never hardcode prices. This module
asks `PricingService` for the quote matching a VisaType and returns
it to the router as a plain int (IDR), plus the source string for
the UI disclaimer.

If PricingService cannot find a quote we return `None` — the UI then
says "Let's confirm the exact fee on WhatsApp" instead of inventing.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from backend.services.pricing.pricing_service import PricingService
from backend.services.visa_check.catalogue import VisaType

logger = logging.getLogger(__name__)

# Known-None set: VisaTypes for which the pricing JSON has no entry.
# Bridge returns (None, None) for these and the UI shows
# "confirm on WhatsApp". Empty since the 2026 catalogue priced C6
# ("C6 Social Activity") and E30A ("E30A Education Visa (1 Year)"); a new
# member must name a catalogue gap, never a guess.
KNOWN_NONE_VISAS: frozenset[VisaType] = frozenset()


# Map our VisaType codes to substrings likely to appear in the
# price JSON keys. Names reflect the JSON shape exactly (see
# backend/data/bali_zero_official_prices_2026.json). Offshore
# variants are preferred (standard fresh-applicant path).
_SEARCH_HINTS: dict[VisaType, tuple[str, ...]] = {
    VisaType.B1: ("B1 Visa on Arrival (VOA)", "Visa on Arrival"),
    VisaType.C1: ("C1 Tourism",),
    VisaType.C2: ("C2 Business",),
    VisaType.C6: ("C6 Social Activity", "C6"),
    VisaType.C7: ("C7A,B,C Music/Art", "C7A&B Music/Art", "C7"),  # best-effort
    VisaType.C7A: ("C7A,B,C Music/Art", "C7A&B Music/Art", "C7A"),
    VisaType.C7B: ("C7A,B,C Music/Art", "C7A&B Music/Art", "C7B"),
    VisaType.C18: ("C18 Work Trial",),
    VisaType.C22A: ("C22A&B Internship (180 Days)", "C22A&B Internship"),
    # D2 has its own catalogue row; quoting the D12 row first priced D2 at
    # 7.500.000 instead of 6.500.000 (audit 2026-10-12).
    VisaType.D2: ("D2 Business (1 Year)", "D2"),
    VisaType.D12: (
        "D12 Business Investigation (1 Year)",
        "D12 Business Investigation (2 Years)",
    ),
    VisaType.E23: ("Working KITAS (Offshore)", "Working KITAS"),
    VisaType.E23_FREELANCE: ("Freelance E23 (Offshore)", "Freelance E23"),
    VisaType.E28A: ("Investor KITAS 2 Years (Offshore)", "Investor KITAS"),
    VisaType.E30A: ("E30A Education Visa (1 Year)", "E30A"),
    VisaType.E31: (
        "Dependent 1 Year (Offshore)",
        "Spouse 1 Year (Offshore)",
        "Family",
    ),
    VisaType.E33: ("E33 Second Home (5 Years)", "E33 Second Home"),
    VisaType.E33E: ("E33E Second Home Senior (5 Years)", "E33E Second Home Senior"),
    VisaType.E33F: ("E33F Second Home Senior (1 Year, Offshore)", "E33F Second Home Senior"),
    VisaType.E33G: ("E33G Remote Worker (Offshore)", "E33G Remote Worker"),
}


#: Thousands in groups of three with one and the same sign, or plain digits; then an optional
#: decimal part of one or two digits.
_IDR_AMOUNT = re.compile(r"(\d{1,3}(?:([.,])\d{3}(?:\2\d{3})*)?|\d+)(?:([.,])(\d{1,2}))?")


def _idr_string_to_int(raw: str) -> int | None:
    """Parse '5.800.000 IDR' → 5_800_000. Returns None if unparseable.

    A zero decimal part is dropped ('1,500.00 IDR' → 1500). An amount with real decimals, or
    whose signs can be read in two ways, gives None: no price is better than one a hundred
    times too high.
    """
    if not raw:
        return None
    match = re.search(r"([\d.,]+)\s*IDR", raw)
    if not match:
        return None
    amount = _IDR_AMOUNT.fullmatch(match.group(1).strip(".,"))
    if amount is None:
        return None
    whole, thousands_sign, decimal_sign, decimals = amount.groups()
    if decimals and (decimal_sign == thousands_sign or int(decimals) != 0):
        return None
    return int(re.sub(r"[.,]", "", whole))


def estimate_match_cost(
    *,
    visa_type: VisaType,
    pricing: PricingService,
) -> tuple[int | None, str | None]:
    """Return (cost_idr, human_source).

    `human_source` is the price-JSON key that matched (e.g.
    "C2 Business"), used for the UI disclaimer "priced as C2 Business".
    """
    hints = _SEARCH_HINTS.get(visa_type, (visa_type.value,))
    for hint in hints:
        results = pricing.search_service(hint)
        if not isinstance(results, dict):
            continue
        services = results.get("results") or results.get("services") or results
        candidate = _best_pricing_candidate(services, hint)
        if candidate is None:
            continue
        cost, source = candidate
        if cost is None:
            # The visa's own row exists but cannot be read: a weaker hint would only
            # find another visa's row, so there is no estimate.
            logger.warning(
                "pricing_bridge: own row %r for %s has no readable price (hint=%r)",
                source,
                visa_type.value,
                hint,
            )
            return None, None
        return cost, source

    logger.warning(
        "pricing_bridge: no quote found for %s (hints=%s)",
        visa_type.value,
        hints,
    )
    return None, None


def _normalise_match_text(raw: str) -> str:
    """Normalize labels so punctuation changes do not hide exact matches."""
    return re.sub(r"[^a-z0-9]+", " ", raw.lower()).strip()


def _match_terms(raw: str) -> set[str]:
    return set(_normalise_match_text(raw).split())


def _best_pricing_candidate(
    services: Any,
    hint: str,
) -> tuple[int | None, str] | None:
    """Pick the strongest candidate from a broad PricingService result.

    `PricingService.search_service` intentionally returns broad keyword
    matches. For example, "E33G Remote Worker" can also match the C7 artist row
    because its description mentions "cultural workers". The bridge has a
    stricter hint from `VisaType`, so only a row of the visa's own counts (the
    hint is in its key, name or code, `_OWN_ROW_SCORE`). A description-level
    match is another visa's row: return None, and the next hint is tried.

    Rows whose price cannot be read are ranked too: when the best row has no
    readable price, return `(None, source)`. A tie between a readable and an
    unreadable row counts as unreadable.
    """
    if not isinstance(services, dict):
        return None

    candidates: list[tuple[int, int | None, str]] = []
    for category, items in services.items():
        if category == "contact_info":
            continue
        for key, item in _iter_candidate_items(items):
            cost = _extract_cost(item)
            name = str(item.get("name") or item.get("code") or key or hint)
            source = str(key or name)
            score = _candidate_score(hint, source, item)
            candidates.append((score, cost, source))

    if not candidates:
        return None
    score, cost, source = max(candidates, key=lambda candidate: candidate[0])
    if score < _OWN_ROW_SCORE:
        return None
    # A readable row tied with an unreadable one is not taken: it may be another
    # product ("C1 Tourism Extension" next to "C1 Tourism"), and no price beats a wrong one.
    unreadable = [c for c in candidates if c[0] == score and c[1] is None]
    if unreadable:
        return None, unreadable[0][2]
    return cost, source


def _iter_candidate_items(items: Any) -> list[tuple[str, dict[str, Any]]]:
    if isinstance(items, list):
        return [
            (str(item.get("name") or item.get("code") or ""), item)
            for item in items
            if isinstance(item, dict)
        ]
    if not isinstance(items, dict):
        return []

    candidates: list[tuple[str, dict[str, Any]]] = []
    for key, item in items.items():
        if not isinstance(item, dict):
            continue
        if "price" in item or "price_idr" in item:
            candidates.append((str(key), item))
            continue
        for nested_key, nested_item in item.items():
            if isinstance(nested_item, dict):
                candidates.append((str(nested_key), nested_item))
    return candidates


# The whole hint is in the row's key, name or code: the row is the visa's own, not a
# description match. Term overlap adds at most a few hundred, so it never reaches this.
_OWN_ROW_SCORE = 1000


def _candidate_score(hint: str, source: str, item: dict[str, Any]) -> int:
    label_text = _normalise_match_text(
        " ".join(
            str(value)
            for value in (
                source,
                item.get("name", ""),
                item.get("code", ""),
            )
        ),
    )
    full_text = _normalise_match_text(
        " ".join(
            str(value)
            for value in (
                label_text,
                item.get("notes", ""),
                item.get("description_en", ""),
                " ".join(item.get("legacy_names", []))
                if isinstance(item.get("legacy_names"), list)
                else "",
            )
        ),
    )
    hint_text = _normalise_match_text(hint)
    hint_terms = _match_terms(hint)
    label_terms = set(label_text.split())
    full_terms = set(full_text.split())

    score = 0
    if hint_text and hint_text in label_text:
        score += _OWN_ROW_SCORE
    score += 20 * len(hint_terms & label_terms)
    score += len(hint_terms & full_terms)
    return score


def _extract_cost(item: dict[str, Any]) -> int | None:
    """Try several shape possibilities in the price JSON."""
    raw = item.get("price") or item.get("price_idr")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str):
        return _idr_string_to_int(raw)
    return None


__all__ = [
    "KNOWN_NONE_VISAS",
    "_idr_string_to_int",
    "estimate_match_cost",
]
