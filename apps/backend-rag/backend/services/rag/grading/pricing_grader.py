"""Pricing grader — extra-strict check for pricing accuracy.

Pricing is the most dangerous area for hallucinations. This grader
has the highest pass threshold (0.9) and checks specifically for
price-related claims against source documents.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from decimal import Decimal

from backend.services.price_amounts import IDR_SCALE_WORD, SCALE_WORD, price_amount
from backend.services.rag.grading.base import BaseGrader
from backend.services.rag.grading.context import GradingContext

# Read the entire number before comparing it. A single match owns both
# the currency and its scale, so "Rp 5 juta" is one claim, not two.
_NUMBER = r"\d+(?:[.,]\d+)*"
_SPACE = r"[^\S\r\n]*"
_SCALE = rf"(?:{_SPACE}({SCALE_WORD})\b)?"
# In "2026 IDR 100", IDR belongs to the next figure. A following duration
# instead belongs to the service, as in "750.000 IDR 1 tahun".
_DURATION = rf"{_SPACE}\d+{_SPACE}(?:hari|bulan|tahun|minggu|days?|weeks?|months?|years?)\b"
_SUFFIX_CODE = rf"(?:USD|IDR)\b(?:(?!{_SPACE}[.,]?\d)|(?={_DURATION}))"
_PRICE = re.compile(
    # Rupiah catalogue entries wrap before the unit. For a dollar prefix,
    # keep a new English heading ("Million dollar business") separate.
    rf"(?:(?P<usd>\$|\bUSD)|\bIDR|\bRp\.?)\s*[.,]?({_NUMBER})"
    rf"(?:(?(usd){_SPACE}|\s*)({SCALE_WORD})\b)?"
    rf"|(?<![\w.,])({_NUMBER}){_SCALE}\s*(dollar(?:s|nya)?|rupiah(?:nya)?|{_SUFFIX_CODE})\b"
    rf"|(?<![\w.,])({_NUMBER})\s*({IDR_SCALE_WORD})\b",
    re.IGNORECASE,
)


def contains_pricing(text: str) -> bool:
    """Check if text contains any pricing patterns."""
    return _PRICE.search(text) is not None


def _prices(text: str, *, evidence: bool = False) -> set[tuple[str, Decimal]]:
    prices: set[tuple[str, Decimal]] = set()
    for match in _PRICE.finditer(text):
        usd, number, scale, suffix_number, suffix_scale, suffix, local, local_scale = match.groups()
        marker = (usd or suffix or "IDR").upper()
        currency = "USD" if marker in {"$", "USD"} or marker.startswith("DOLLAR") else "IDR"
        try:
            amount = price_amount(
                number or suffix_number or local, scale or suffix_scale or local_scale
            )
        except ValueError:
            # An unreadable source figure supports nothing. An unreadable
            # claim must fail grading even if the other amounts are correct.
            if evidence:
                continue
            raise
        prices.add((currency, amount))
    return prices


def _entity_strings(entity: object) -> Iterator[str]:
    """Keep literal whitespace and field boundaries when reading KG evidence."""
    pending = [entity]
    seen: set[int] = set()
    while pending:
        value = pending.pop()
        if isinstance(value, str):
            yield value
        elif isinstance(value, (dict, list, tuple)) and id(value) not in seen:
            seen.add(id(value))
            pending.extend(value.values() if isinstance(value, dict) else value)


class PricingGrader(BaseGrader):
    grader_name = "pricing"
    pass_threshold = 0.9  # very strict for pricing
    fail_fast_threshold = 0.2

    @staticmethod
    def source_excerpt(text: str, limit: int) -> str:
        """Complete a price cut by the window without admitting later prices."""
        if len(text) > limit:
            for match in _PRICE.finditer(text):
                if match.start() >= limit:
                    break
                if match.end() > limit:
                    return text[: match.end()]
        return text[:limit]

    def _evaluate(self, ctx: GradingContext) -> tuple[float, str, str]:
        answer = ctx.answer

        if not answer:
            return 1.0, "No answer to check for pricing", ""

        try:
            answer_prices = _prices(answer)
        except ValueError:
            return 0.0, "Unreadable price in answer", ""
        if not answer_prices:
            return 1.0, "No pricing content in answer, grader N/A", ""

        # Parse each source separately. A currency at the end of one
        # document cannot qualify a number at the start of the next.
        documents = {
            price
            for doc in ctx.retrieved_documents
            for price in _prices(doc.content, evidence=True)
        }
        entities = {
            price
            for entity in ctx.kg_entities
            for text in _entity_strings(entity)
            for price in _prices(text, evidence=True)
        }
        grounded = max(len(answer_prices & documents), len(answer_prices & entities))
        combined = grounded / len(answer_prices)

        if combined < self.fail_fast_threshold:
            return (
                combined,
                f"Pricing appears fabricated ({len(answer_prices)} prices, {grounded} grounded)",
                "",
            )

        if combined < self.pass_threshold:
            hint = "Verify all prices against official pricing data before including them"
            return combined, f"Some prices unverified (ratio={combined:.2f})", hint

        return combined, f"All prices verified (ratio={combined:.2f})", ""
