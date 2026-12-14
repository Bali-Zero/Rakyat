"""
Dynamic Scenario Pricer - Phase 3 (Core Agent #2)

Calculates comprehensive pricing for business scenarios by aggregating
costs from multiple Oracle collections.

Example: "PT PMA Restaurant in Seminyak, 3 foreign directors"
→ Aggregates costs from:
  - KBLI setup (kbli_2025_final)
  - Legal incorporation (legal_architect)
  - Tax registration (tax_genius)
  - Visa costs (visa_oracle) x3
  - Location requirements (property_knowledge)
  - Service fees (bali_zero_pricing_hybrid)

→ Output: Detailed breakdown + total investment + timeline
"""

import hashlib
import logging
import re
import unicodedata
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# Rough USD -> IDR estimate used when a USD figure is read out of text. Its value
# is an owner question, not a parser one.
IDR_PER_USD_ROUGH = 15_000

# The figure keeps the old capture ([0-9.,]+, marks glued on either side as written, e.g.
# "Rp.7.000.000,-", "USD.1.000"); its outer marks are dropped before it is read by locale.
_FIGURE = r"([0-9.,]+)"


def _inside_a_word(text: str, start: int) -> bool:
    """A currency token never starts inside a word ("Corp", "caféRp"): the character before it
    is not a letter or a combining mark of any script. What follows a currency or multiplier
    word is not checked, as before, so "Rp 5 jutanya" and "5.000 rupiahnya" still read."""
    return start > 0 and unicodedata.category(text[start - 1])[0] in "LM"


def _read_figure(raw: str) -> float:
    """The captured figure without its outer marks, read by locale (ValueError if no digit)."""
    figure = raw.strip(".,")
    if not figure:
        raise ValueError("no digit")
    return parse_localized_number(figure)


def parse_localized_number(raw: str) -> float:
    """Read a figure by locale. A mark followed by exactly 3 digits at the end groups thousands
    ("Rp 1,500.000" is 1,500,000; "Rp 1.500" is 1,500). Otherwise the last of "." and "," is
    the decimal mark when both occur, several of one kind are thousands marks, and a single
    one is a decimal mark. A shape this rule cannot read ("1.234,567.89") raises ValueError,
    and the caller skips that figure."""
    dots, commas = raw.count("."), raw.count(",")
    if dots and commas:
        decimal = "." if raw.rfind(".") > raw.rfind(",") else ","
        if len(raw.rsplit(decimal, 1)[1]) == 3:
            decimal = None
    elif dots + commas == 1:
        mark = "." if dots else ","
        decimal = mark if len(raw.split(mark)[1]) != 3 else None
    else:
        decimal = None
    for mark in ".,":
        if mark != decimal:
            raw = raw.replace(mark, "")
    if decimal:
        raw = raw.replace(decimal, ".")
    return float(raw)


NO_PRICE_DATA_ASSUMPTION = "No price data found for this scenario: this is not a quote"


class PricingDataUnavailable(RuntimeError):
    """The price data of a scenario could not be read (search failed or was rejected).

    Raised instead of answering a quote of zero: the caller must treat it as
    a temporary outage, never as a price.
    """


class ScenarioNotPriceable(RuntimeError):
    """Figures were found in the scenario's sources but none is an official price-list entry.

    Only the pricing collection is the price list; a figure read from another Oracle
    collection (a visa investment threshold, a capital requirement) is not a fee and is never
    summed. Raised instead of answering a total: the route answers a 422.
    """


@dataclass
class CostItem:
    """Single cost item"""

    category: str  # e.g., "Legal", "Visa", "Tax"
    description: str
    amount: float  # In IDR
    currency: str = "IDR"
    source_oracle: str = ""
    is_recurring: bool = False
    frequency: str | None = None  # "monthly", "annually", etc.


@dataclass
class PricingResult:
    """Result of dynamic pricing calculation"""

    scenario: str
    total_setup_cost: float  # One-time costs
    total_recurring_cost: float  # Recurring costs (annual)
    currency: str
    cost_items: list[CostItem]
    timeline_estimate: str
    breakdown_by_category: dict[str, float]
    key_assumptions: list[str]
    confidence: float  # 0.0-1.0


class DynamicPricingService:
    """
    Calculates scenario-based pricing by aggregating Oracle knowledge.

    Works with CrossOracleSynthesisService to extract cost information.
    """

    # Cost extraction patterns (regex)
    # (regex, is_usd), most specific first: a figure matched by an earlier pattern is
    # not counted again by a later one.
    COST_PATTERNS = [
        # (regex, is_usd, starts_a_word): the old patterns, so every match keeps its old span and
        # context; most specific first, a figure matched by an earlier pattern is not counted again.
        (r"Rp\s*" + _FIGURE + r"\s*(juta|million|ribu|thousand)?", False, True),
        (r"\$\s*" + _FIGURE, True, False),
        (r"USD\s*" + _FIGURE, True, True),
        (_FIGURE + r"\s*IDR", False, False),
        (_FIGURE + r"\s*(rupiah)", False, False),
        (_FIGURE + r"\s*(dollar)", True, False),
    ]

    # Known cost categories
    COST_CATEGORIES = {
        "legal": ["notary", "deed", "akta", "incorporation", "pt pma", "bkpm"],
        "licensing": ["nib", "oss", "business license", "izin", "kbli"],
        "tax": ["npwp", "pkp", "tax registration", "pajak"],
        "visa": ["kitas", "kitap", "imta", "visa", "work permit", "rptka"],
        "property": ["rent", "lease", "sewa", "property", "location"],
        "service_fees": ["bali zero", "consultation", "service", "professional fee"],
    }

    def __init__(self, cross_oracle_synthesis_service, search_service) -> None:
        """
        Initialize Dynamic Pricing Service.

        Args:
            cross_oracle_synthesis_service: For Oracle orchestration
            search_service: For direct pricing queries
        """
        self.synthesis = cross_oracle_synthesis_service
        self.search = search_service

        self.pricing_stats = {
            "total_calculations": 0,
            "avg_total_cost": 0.0,
            "scenarios_priced": {},
        }

        logger.info("✅ DynamicPricingService initialized")

    def extract_costs_from_text(self, text: str, source_oracle: str = "") -> list[CostItem]:
        """
        Extract cost information from Oracle result text.

        Args:
            text: Text from Oracle result
            source_oracle: Which Oracle provided this text

        Returns:
            List of extracted CostItems
        """
        costs = []

        # Gather every pattern's readable matches; keep one only if its span is free.
        accepted: list[tuple[int, int, re.Match[str], bool, float]] = []
        for pattern, is_usd, starts_a_word in self.COST_PATTERNS:
            for match in re.finditer(pattern, text, re.IGNORECASE):
                if starts_a_word and _inside_a_word(text, match.start()):
                    continue
                if any(match.start() < e and s < match.end() for s, e, *_ in accepted):
                    continue
                try:
                    figure = _read_figure(match.group(1))
                except ValueError as e:
                    logger.debug(f"Could not parse cost: {match.group(0)} - {e}")
                    continue
                accepted.append((match.start(), match.end(), match, is_usd, figure))
        accepted.sort(key=lambda a: a[0])

        for _, _, match, is_usd, figure in accepted:
            try:
                amount = figure

                # Handle multipliers (juta, ribu, etc.)
                if match.lastindex and match.lastindex > 1 and match.group(2):
                    multiplier_text = match.group(2).lower()
                    if "juta" in multiplier_text or "million" in multiplier_text:
                        amount *= 1_000_000
                    elif "ribu" in multiplier_text or "thousand" in multiplier_text:
                        amount *= 1_000

                # Currency is decided by the pattern that matched
                if is_usd:
                    amount *= IDR_PER_USD_ROUGH

                # Extract context (description)
                # Get ~50 chars before and after match
                start = max(0, match.start() - 50)
                end = min(len(text), match.end() + 50)
                context = text[start:end].strip()

                # Categorize
                category = self._categorize_cost(context)

                # Check if recurring
                is_recurring = any(
                    keyword in text.lower()
                    for keyword in [
                        "annual",
                        "yearly",
                        "monthly",
                        "recurring",
                        "per year",
                        "per month",
                    ]
                )

                costs.append(
                    CostItem(
                        category=category,
                        description=context,
                        amount=amount,
                        currency="IDR",
                        source_oracle=source_oracle,
                        is_recurring=is_recurring,
                    ),
                )

            except (ValueError, IndexError) as e:
                logger.debug(f"Could not parse cost: {match.group(0)} - {e}")
                continue

        return costs

    PRICING_COLLECTION = "bali_zero_pricing_hybrid"

    @staticmethod
    def _is_verified_read(answer: dict | None) -> bool:
        """True when ``answer`` is a real read of the collection it was asked for.

        A verified read is not substituted (``collection_substituted`` falsy),
        carries no truthy ``error`` and holds at least one result.
        """
        if not answer:
            return False
        if answer.get("collection_substituted") or answer.get("error"):
            return False
        return bool(answer.get("results"))

    @staticmethod
    def _chunk_key(result: dict) -> str:
        """Identity of a retrieved chunk: its id, else a hash of its text."""
        for field in ("id", "chunk_id", "doc_id"):
            value = result.get(field)
            if value:
                return f"{field}:{value}"
        metadata = result.get("metadata") or {}
        for field in ("id", "chunk_id", "doc_id"):
            value = metadata.get(field)
            if value:
                return f"{field}:{value}"
        normalized = " ".join(str(result.get("text", "")).lower().split())
        return "text:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    @staticmethod
    def _dedupe_cost_items(tagged: list[tuple[str, int, CostItem]]) -> list[CostItem]:
        """Drop a cost item already counted from the same chunk.

        Two items are the same price when they come from the same chunk, at
        the same position of that chunk's extraction, with the same
        description and amount. Different chunks, or two prices of one chunk
        whose context windows read the same, stay.
        """
        seen: set[tuple[str, int, str, float]] = set()
        kept: list[CostItem] = []
        for chunk_key, position, item in tagged:
            line = " ".join(item.description.lower().split())
            key = (chunk_key, position, line, item.amount)
            if key in seen:
                continue
            seen.add(key)
            kept.append(item)
        return kept

    def _categorize_cost(self, text: str) -> str:
        """Categorize a cost based on keywords in description"""
        text_lower = text.lower()

        for category, keywords in self.COST_CATEGORIES.items():
            if any(kw in text_lower for kw in keywords):
                return category.title()

        return "Other"

    async def calculate_pricing(self, scenario: str, user_level: int = 3) -> PricingResult:
        """
        Calculate comprehensive pricing for a scenario.

        Args:
            scenario: Business scenario (e.g., "PT PMA Restaurant in Seminyak")
            user_level: User access level

        Returns:
            PricingResult with detailed cost breakdown. Only figures read from the
            pricing collection (``PRICING_COLLECTION``) enter the items and totals. When no cost item at
            all was extracted but every search worked, the result is a
            confidence 0.0 answer whose first key assumption says it is not a
            quote. When items were extracted, the result is the same as
            before, even if one source failed.

        Raises:
            ScenarioNotPriceable: the pricing collection was read but holds no figure for
                the scenario while other collections did: nothing official to total.
            PricingDataUnavailable: no cost item was extracted AND the pricing
                collection was not read. A read counts only when it is
                verified: not substituted by another collection, no truthy
                ``error`` and at least one result (see ``_is_verified_read``),
                either from the synthesis source or from the direct search.
                A synthesis pricing source with results and an ``error`` keeps
                its figures and skips the direct search, as before; with no
                figure it is not verified, so it raises rather than quote 0.
                An error, an empty answer or a substituted one is an outage.
                A verified read without any price figure is not: it answers a
                marked confidence 0.0 result. Exceptions raised by the search
                service propagate unchanged.
        """
        self.pricing_stats["total_calculations"] += 1

        logger.info("💰 Calculating pricing for scenario: '%s'", scenario)

        # Step 1: Use Cross-Oracle Synthesis to get all relevant info
        synthesis_result = await self.synthesis.synthesize(
            query=scenario,
            user_level=user_level,
            use_cache=False,  # Don't use cache for pricing (need fresh data)
        )

        # Step 2: Extract costs from all Oracle results
        tagged_costs: list[tuple[str, int, CostItem]] = []
        # Figures read from a collection that is not the price list: counted, never summed.
        excluded_unofficial = 0
        excluded_sources: set[str] = set()

        pricing_source = synthesis_result.sources.get(self.PRICING_COLLECTION) or {}
        pricing_verified = self._is_verified_read(pricing_source)

        for oracle_name, oracle_data in synthesis_result.sources.items():
            if not oracle_data.get("success"):
                continue
            if oracle_name == self.PRICING_COLLECTION and oracle_data.get("collection_substituted"):
                continue

            for result in oracle_data.get("results", []):
                text = result.get("text", "")
                chunk_key = self._chunk_key(result)
                found = self.extract_costs_from_text(text, oracle_name)
                if oracle_name != self.PRICING_COLLECTION:
                    # Official = the pricing collection (PRICING_COLLECTION), the one the
                    # direct search below also reads. Every other Oracle holds rules and
                    # thresholds, not the price list.
                    excluded_unofficial += len(found)
                    if found:
                        excluded_sources.add(oracle_name)
                    continue
                for position, cost in enumerate(found):
                    tagged_costs.append((chunk_key, position, cost))

        # Step 3: Also query bali_zero_pricing_hybrid directly, unless the
        # synthesis already carried that collection successfully (main's rule:
        # ``success`` truthy skips the search, an ``error`` on that source does
        # not trigger it). A substituted source is not the pricing collection,
        # so the direct search runs. Skipping and "verified" are separate:
        # verified only decides the raise below.
        skip_direct = bool(pricing_source.get("success")) and not pricing_source.get(
            "collection_substituted"
        )
        if not skip_direct:
            pricing_results = await self.search.search(
                query=scenario,
                user_level=user_level,
                limit=5,
                collection_override=self.PRICING_COLLECTION,
            )

            pricing_verified = pricing_verified or self._is_verified_read(pricing_results)
            if not pricing_results.get("collection_substituted"):
                for result in pricing_results.get("results", []):
                    text = result.get("text", "")
                    chunk_key = self._chunk_key(result)
                    costs = self.extract_costs_from_text(text, self.PRICING_COLLECTION)
                    for position, cost in enumerate(costs):
                        tagged_costs.append((chunk_key, position, cost))

        # Step 4: Deduplicate (same chunk, same amount) and aggregate
        all_costs = self._dedupe_cost_items(tagged_costs)

        logger.info(f"   Extracted {len(all_costs)} cost items from Oracles")

        if not all_costs and not pricing_verified:
            logger.warning(
                "Pricing data unavailable for scenario: the pricing collection was not read"
            )
            raise PricingDataUnavailable("Pricing data could not be read")

        if not all_costs and excluded_unofficial:
            logger.warning(
                "Scenario not priceable: %d figures came only from non-official collections",
                excluded_unofficial,
            )
            raise ScenarioNotPriceable("No official price-list entry covers this scenario.")

        if excluded_unofficial:
            logger.info(
                "Quote excludes %d figures read from non-official collections: %s",
                excluded_unofficial,
                ", ".join(sorted(excluded_sources)),
            )

        setup_costs = [c for c in all_costs if not c.is_recurring]
        recurring_costs = [c for c in all_costs if c.is_recurring]

        total_setup = sum(c.amount for c in setup_costs)
        total_recurring = sum(c.amount for c in recurring_costs)

        # Step 5: Calculate breakdown by category
        breakdown = {}
        for cost in all_costs:
            breakdown[cost.category] = breakdown.get(cost.category, 0.0) + cost.amount

        # Step 6: Extract timeline from synthesis
        timeline = synthesis_result.timeline or "4-6 months (estimated)"

        # Step 7: Generate key assumptions
        assumptions = [
            f"Consulted {len(synthesis_result.oracles_consulted)} Oracle collections",
            f"Based on {len(all_costs)} cost data points",
            "Costs are estimates and subject to change",
            f"Exchange rate: 1 USD = {IDR_PER_USD_ROUGH:,} IDR (if applicable)",
        ]

        if synthesis_result.risks:
            assumptions.append(f"Identified {len(synthesis_result.risks)} potential risks")

        if not all_costs:
            # Every search worked and no price figure was found: say so first.
            assumptions.insert(0, NO_PRICE_DATA_ASSUMPTION)

        # Step 8: Calculate confidence
        # Base on: number of cost items, Oracle coverage, synthesis confidence
        confidence = min(
            synthesis_result.confidence * 0.4  # Scenario classification
            + (len(all_costs) / 10) * 0.3  # Cost item coverage
            + (len(synthesis_result.oracles_consulted) / 6) * 0.3,  # Oracle coverage
            1.0,
        )
        if not all_costs:
            confidence = 0.0

        result = PricingResult(
            scenario=scenario,
            total_setup_cost=total_setup,
            total_recurring_cost=total_recurring,
            currency="IDR",
            cost_items=all_costs,
            timeline_estimate=timeline,
            breakdown_by_category=breakdown,
            key_assumptions=assumptions,
            confidence=confidence,
        )

        # Update stats
        self.pricing_stats["avg_total_cost"] = (
            self.pricing_stats["avg_total_cost"] * (self.pricing_stats["total_calculations"] - 1)
            + total_setup
        ) / self.pricing_stats["total_calculations"]

        scenario_type = synthesis_result.scenario_type
        self.pricing_stats["scenarios_priced"][scenario_type] = (
            self.pricing_stats["scenarios_priced"].get(scenario_type, 0) + 1
        )

        logger.info(
            f"✅ Pricing calculated: Setup=Rp {total_setup:,.0f}, "
            f"Recurring=Rp {total_recurring:,.0f}/year, "
            f"Confidence={confidence:.2f}",
        )

        return result

    def format_pricing_report(self, pricing_result: PricingResult, format: str = "text") -> str:
        """
        Generate formatted pricing report.

        Args:
            pricing_result: PricingResult to format
            format: "text" or "markdown"

        Returns:
            Formatted report string
        """
        if format == "markdown":
            return self._format_markdown_report(pricing_result)
        return self._format_text_report(pricing_result)

    def _format_text_report(self, pr: PricingResult) -> str:
        """Generate plain text pricing report"""
        lines = []
        lines.append("=" * 80)
        lines.append("DYNAMIC PRICING REPORT")
        lines.append("=" * 80)
        lines.append(f"Scenario: {pr.scenario}")
        lines.append(f"Timeline: {pr.timeline_estimate}")
        lines.append(f"Confidence: {pr.confidence * 100:.0f}%")
        lines.append("")

        lines.append("TOTAL INVESTMENT")
        lines.append("-" * 80)
        lines.append(f"Setup Costs (One-time): Rp {pr.total_setup_cost:,.0f}")
        if pr.total_recurring_cost > 0:
            lines.append(f"Recurring Costs (Annual): Rp {pr.total_recurring_cost:,.0f}")
        lines.append("")

        lines.append("BREAKDOWN BY CATEGORY")
        lines.append("-" * 80)
        for category in sorted(pr.breakdown_by_category.keys()):
            amount = pr.breakdown_by_category[category]
            percentage = (amount / pr.total_setup_cost * 100) if pr.total_setup_cost > 0 else 0
            lines.append(f"  {category:20} Rp {amount:>15,.0f}  ({percentage:>5.1f}%)")
        lines.append("")

        lines.append("DETAILED COST ITEMS")
        lines.append("-" * 80)
        for category in sorted({c.category for c in pr.cost_items}):
            cat_costs = [c for c in pr.cost_items if c.category == category]
            lines.append(f"\n{category}:")
            for cost in cat_costs:
                recur_tag = " [RECURRING]" if cost.is_recurring else ""
                lines.append(f"  • Rp {cost.amount:>12,.0f}{recur_tag} - {cost.description[:80]}")
        lines.append("")

        lines.append("KEY ASSUMPTIONS")
        lines.append("-" * 80)
        for assumption in pr.key_assumptions:
            lines.append(f"  • {assumption}")
        lines.append("")

        lines.append("=" * 80)

        return "\n".join(lines)

    def _format_markdown_report(self, pr: PricingResult) -> str:
        """Generate markdown pricing report"""
        # Similar to text but with markdown formatting
        return self._format_text_report(pr)  # Simplified for now

    def get_pricing_stats(self) -> dict:
        """Get pricing calculation statistics"""
        return {
            **self.pricing_stats,
            "avg_total_cost_formatted": f"Rp {self.pricing_stats['avg_total_cost']:,.0f}",
        }
