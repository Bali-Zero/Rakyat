"""Second check on a finalized WhatsApp answer, including volunteered prices.

Each monetary occurrence needs its own authority. A requirement matches a
(type, currency, value) fact. All remaining money needs a current service
row also present in the sealed offer. This does not select a service or
decide whether a document states the law correctly.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from backend.services.integrations import wa_money_text
from backend.services.integrations.wa_finalize import (
    _CURRENCY_AMOUNT_RE,
    _Amount,
    _currency_amounts,
    _is_shown_total,
    _PriceRow,
    catalogue_price_rows,
    stated_amount_spans,
)
from backend.services.misc.pricing_intent import catalogue_query
from backend.services.pricing.pricing_service import get_pricing_service

_Money = tuple[str, _Amount]
_Fact = tuple[str, _Money]


@dataclass(frozen=True)
class _Occurrence:
    start: int
    end: int
    readings: frozenset[_Money]
    role: str | None
    state_fee: bool


# A label attaches to one adjacent amount, never to a paragraph. In
# particular, neither another number nor a closing bracket is a connector.
_LABEL = (
    r"\b(?:(?P<capital>capital[e]?|modal)"
    r"|(?P<investment>investments?|investasi|investiment[oi])"
    r"|(?P<property>qualifying property|proprietà idonea|properti yang memenuhi syarat)"
    r"|(?P<equity>shareholdings?|share ownership|quota personale nella società|prova della tua quota personale)"
    r"|(?P<deposit>impegno a depositare|deposits?|deposit[oi]|setoran|simpanan)"
    r"|(?P<income>reddito o pensione ricorrente|income|allowance|penghasilan|pendapatan|reddit[oi])"
    r"|(?P<funds>estratto conto(?: degli ultimi [0-9]{1,2} mesi)? con|bank statements?|funds?|balances?|saldo|rekening koran|dana|estratt[oi] conto|fondi)"
    r"|(?P<fine>fines?|penalt(?:y|ies)|denda|mult[ae]|sanzion[ei])"
    r"|(?P<tax>turnover|tax threshold|tax base|revenue|omzet|fatturato|soglia fiscale|imponibile))\b"
)
_BEFORE = re.compile(
    _LABEL
    + r"(?:[ \t]+(?:of|is|are|value|minimum|required|disetor|for overstaying|sebesar|must be|must exceed|for [a-z]\d{1,3}[a-z]?|"
    r"adalah|minimal|di|versato|minimo|pari a|è|fino a)){0,5}"
    r"[, :]?[ \t]*(?:at least|more than|up to|above|oltre|almeno|hingga|lebih dari)?[ \t]*[(\[]?[ \t]*$",
    re.I,
)
_SHARES_AFTER = re.compile(r"^[ \t]+di quote\b(?=[ \t]*(?:$|[,)]|e\b))", re.I)
_AFTER = re.compile(r"^[)\]]?(?:/[ \t]*month)?[ \t]+(?:bank )?" + _LABEL, re.I)
_BRACKET = re.compile(r"\d+(?:[.,]\d+)?%[ \t]+(?:up to|above|fino a|hingga)\s*$", re.I)
_BREAK = re.compile(
    r"[;\n!?]|\.(?!\d)|\b(?:alternatively|oppure|alternatif|instead|separately)\b", re.I
)
# ONE_PRICE permits a nonnumeric exclusion for compliance retainers.
# Remove just that disclosure, never a government amount or its label.
_EXCLUSION = re.compile(
    r"(?:[ \t]*(?:/|per |al? )\s*(?:month|mese|bulan|legal entity|entity|company)){0,2}"
    r"[ \t]*[(,–—-]?[ \t]*(?:government fees? (?:are |is )?(?:excluded|not included|extra)"
    r"|excluding government fees?|(?:belum|tidak) termasuk biaya pemerintah"
    r"|biaya pemerintah (?:belum termasuk|tidak termasuk|terpisah)"
    r"|spese governative escluse|costi governativi esclusi)"
    r"(?=[ \t]*(?:[).;!\n]|,\s*per\b|$))",
    re.I,
)


def _role(text: str, locations: list[tuple[int, int]], i: int) -> str | None:
    """Read only the gap between this occurrence and the next actual amount."""
    start, end = locations[i]
    previous = locations[i - 1][1] if i else 0
    following = locations[i + 1][0] if i + 1 < len(locations) else None
    prior = text[previous:start]
    left = _BREAK.split(prior)[-1]
    gap = text[end:following]
    right = _BREAK.split(gap, maxsplit=1)[0]
    same_clause = following is not None and right == gap
    # "di quote" describes shares after a marked value. Consume it
    # once. It cannot be a fee or a second requirement on the next value.
    if i and left == prior and _CURRENCY_AMOUNT_RE.fullmatch(text[locations[i - 1][0] : previous]):
        left = _SHARES_AFTER.sub("", left)
    right = _SHARES_AFTER.sub(" shareholding", right)
    before, after = _BEFORE.search(left), _AFTER.match(right)
    if not (before or after or _BRACKET.search(left)):
        return None
    # A fee label can belong to the next value only when immediately
    # attached to it. A reference number or a parenthetical addend cannot
    # take ownership of the label and turn this price into a requirement.
    if same_clause:
        right = wa_money_text.QUOTED.sub("", right)
    if wa_money_text.CHARGE.search(left) or wa_money_text.CHARGE.search(right):
        return None
    if before and after and before.lastgroup != after.lastgroup:
        return "ambiguous"
    if _BRACKET.search(left):
        return "tax"
    return before.lastgroup if before else after.lastgroup if after else None


def _readings(amount: _Money, abbreviated: bool) -> frozenset[_Money]:
    # An IDR M may abbreviate million or miliar. Never guess a scale.
    if abbreviated and amount[0] == "IDR":
        return frozenset((amount, ("IDR", amount[1] * 1000)))
    return frozenset((amount,))


def _facts(source: str) -> Iterator[_Fact]:
    text, short = wa_money_text.normalize(source)
    matches = list(_CURRENCY_AMOUNT_RE.finditer(text))
    locations = [m.span() for m in matches]
    for i, m in enumerate(matches):
        role = _role(text, locations, i)
        if role and role != "ambiguous":
            for amount in _currency_amounts(m[0]):
                if len(_readings(amount, not short.isdisjoint(range(*m.span())))) == 1:
                    yield role, amount


def _occurrences(text: str, short: set[int], compliance: set[_Money]) -> Iterator[_Occurrence]:
    refs = wa_money_text.references(text)
    # A disclosure has no amount of its own. Suppress only its words
    # for the state-fee classifier and retain every position.
    visible = list(text)
    for m in _CURRENCY_AMOUNT_RE.finditer(text):
        notice = _EXCLUSION.match(text, m.end())
        if notice and _currency_amounts(m[0])[0] in compliance:
            visible[notice.start() : notice.end()] = " " * len(notice[0])
    spans = [
        (start, end, amount, fee)
        for start, end, amount, fee in stated_amount_spans("".join(visible))
        if start not in refs
        or end - 1 not in refs
        or _CURRENCY_AMOUNT_RE.fullmatch(text[start:end])
    ]
    locations = [(start, end) for start, end, _, _ in spans]
    for i, (start, end, amount, fee) in enumerate(spans):
        role = _role(text, locations, i) if _CURRENCY_AMOUNT_RE.fullmatch(text[start:end]) else None
        yield _Occurrence(
            start, end, _readings(amount, not short.isdisjoint(range(start, end))), role, fee
        )


# An equation belongs to adjacent prices within the same offer. The
# heading "Total price for A ... and B ... is ..." names the last value.
_SUM = re.compile(
    r"(?:=|\b(?:total(?:e)?|in tutto|jumlah))\s*(?:price|cost|is|of|è|di|adalah)?[\s:]*=?$", re.I
)
_HEADING = re.compile(r"\btotal(?:e)?(?: price| cost)?\s+(?:for|per|untuk)\b", re.I)


def _total_positions(text: str, prices: list[_Occurrence]) -> dict[int, tuple[int, int]]:
    """Consume each equation once. A later option cannot rebind its result."""
    totals: dict[int, tuple[int, int]] = {}
    start = 0
    while start + 2 < len(prices):
        first, second, third = prices[start : start + 3]
        before = text[prices[start - 1].end if start else 0 : first.start]
        prefix = _BREAK.split(before)[-1]
        middle = text[first.end : second.start]
        gap = text[second.end : third.start]
        if _BREAK.search(middle) or _BREAK.search(gap):
            start += 1
            continue
        # The connector must fill the gap. "C1 =" labels a new service,
        # unlike a bare "=" after the second addend.
        connector = gap.strip(" ,:()–—-\t")
        connector = re.sub(r"^(?:and|e|dan|so|quindi)\s+", "", connector, flags=re.I)
        heading = _HEADING.search(prefix) and re.fullmatch(r"(?:is|è|adalah)", connector, re.I)
        if _SUM.fullmatch(connector) or heading:
            totals[start + 2] = (start, start + 1)
        elif (
            _SUM.search(prefix)
            and not prefix.rstrip().endswith("=")
            and re.match(r"\s*(?:=|\(|includes\b|comprende\b|termasuk\b)", middle, re.I)
            and re.search(r"\+|\bplus\b", gap, re.I)
        ):
            totals[start] = (start + 1, start + 2)
        else:
            start += 1
            continue
        start += 3
    return totals


def _rows(block: Any) -> dict[tuple[str, str], dict[str, Any]]:
    groups = block.get("results") if isinstance(block, dict) else None
    if not isinstance(groups, dict):
        return {}
    return {
        (category, name): row
        for category, entries in groups.items()
        if isinstance(entries, dict)
        for name, row in entries.items()
        if name and isinstance(row, dict)
    }


def accepts_amounts(text: str, wire: dict[str, Any], current: Any) -> bool:
    """Check the formatted text without editing the answer or the evidence."""
    facts = {
        fact
        for chunk in wire.get("chunks", [])
        if chunk.get("collection") != "pricing"
        for fact in _facts(str(chunk.get("text", "")))
    }
    rows: list[_PriceRow] = []
    compliance: set[_Money] = set()
    note_sources: list[tuple[_PriceRow, str]] = []
    live = _rows(current)
    for key, frozen in _rows(wire.get("pricing_block")).items():
        row = live.get(key)
        if not row or any(
            row.get(k) != frozen.get(k) for k in ("price", "tier_range", "name", "key")
        ):
            continue
        row_prices = catalogue_price_rows({k: row.get(k) for k in ("price", "tier_range")})
        rows.extend(row_prices)
        if key[0] == "compliance_retainers":
            compliance.update(amount for prices_in_row in row_prices for amount in prices_in_row)
        notes = row.get("notes")
        if isinstance(notes, str) and notes == frozen.get("notes"):
            note_sources.extend((r, notes) for r in row_prices)

    normalized, short = wa_money_text.normalize(text)
    tokens = list(_occurrences(normalized, short, compliance))
    if any(token.state_fee for token in tokens):
        return False
    prices = [token for token in tokens if not token.role]
    known = {amount for row in rows for amount in row}
    totals = _total_positions(normalized, prices)
    chosen: dict[int, _Money] = {}
    for i, price in enumerate(prices):
        if i in totals:
            continue
        supported = price.readings & known
        if len(supported) != 1:
            return False
        chosen[i] = next(iter(supported))
    for i, (a, b) in totals.items():
        if a not in chosen or b not in chosen:
            return False
        shown = Counter([chosen[a], chosen[b]])
        if sum(_is_shown_total(value, shown, rows) for value in prices[i].readings) != 1:
            return False
    # A different service in the search results must not lend its notes
    # to the one being quoted. Without a quote all matching notes are eligible.
    for price_row, notes in note_sources:
        if not chosen or not price_row.isdisjoint(chosen.values()):
            facts.update(_facts(notes))
    for token in tokens:
        if token.role and sum((token.role, value) in facts for value in token.readings) != 1:
            return False
    return True


def check_answer(text: str, question: str, wire: dict[str, Any]) -> bool:
    """Use the builder's public lookup, including for literal 'visa' and 'kitas'."""
    if not any(c.isdecimal() for c in text):
        return True
    terms = catalogue_query(question) if wire.get("pricing_block") else None
    current = get_pricing_service().search_service(terms) if terms else None
    return accepts_amounts(text, wire, current)


@lru_cache(maxsize=1)
def quote_self_check() -> bool:
    """Fixed, process-local controls. No caller data, broker, delivery or writes."""
    question = "How much is a C1 visa?"
    live = get_pricing_service().search_service(question)
    for (category, key), row in _rows(live).items():
        price = row.get("price")
        if not key.startswith("C1 ") or not isinstance(price, str) or not _currency_amounts(price):
            continue
        currency, value = _currency_amounts(price)[0]
        if currency != "IDR" or not isinstance(value, int):
            continue
        fact = "Required deposit: USD 123,456."
        stale = "Rp 123.456.789"
        wire = {
            "pricing_block": {"results": {category: {key: row}}},
            "chunks": [{"text": fact}, {"text": "Old offer: " + stale}],
        }
        return (
            check_answer(f"{fact} C1 Rp {value}", question, wire)
            and not check_answer("Our fee is USD 123,456.", question, wire)
            and not check_answer(f"C1 (income proof required): {stale}", question, wire)
        )
    return False


@lru_cache(maxsize=1)
def requirement_self_check() -> bool:
    """No-send language controls, independent of customer data or legal guidance."""
    facts = {
        "chunks": [
            {
                "text": "Bank statement: USD 4,600. Shareholding: IDR 7 billion. "
                "Income: USD 3,700. Bank deposit: USD 51,000."
            }
        ]
    }
    sample = (
        "Estratto conto degli ultimi 3 mesi con almeno USD 4.600. "
        "Prova della tua quota personale di almeno Rp 7 miliardi. "
        "Prova di reddito o pensione ricorrente di almeno USD 3.700. "
        "Impegno a depositare almeno USD 51.000."
    )
    return (
        accepts_amounts(sample, facts, None)
        and not accepts_amounts(sample, {}, None)
        and not accepts_amounts(sample.replace("4.600", "3.700"), facts, None)
        and not accepts_amounts("Il nostro prezzo: Rp 7 miliardi di quote", facts, None)
    )
