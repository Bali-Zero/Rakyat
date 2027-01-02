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
from functools import lru_cache
from typing import Any

from backend.services.integrations.wa_finalize import (
    _BARE_SHORT_M_RE,
    _CURRENCY_AMOUNT_RE,
    _Amount,
    _canonical_value,
    _currency_amounts,
    _is_shown_total,
    _PriceRow,
    _stated_amounts,
    catalogue_price_rows,
)
from backend.services.misc.pricing_intent import catalogue_query
from backend.services.pricing.pricing_service import get_pricing_service

_Fact = tuple[str, str, _Amount]

# A label attaches to one adjacent amount, never to a paragraph. In
# particular, neither another number nor a closing bracket is a connector.
_LABEL = (
    r"\b(?:(?P<capital>capital[e]?|modal)"
    r"|(?P<investment>investments?|investasi|investiment[oi])"
    r"|(?P<property>qualifying property|proprietà idonea|properti yang memenuhi syarat)"
    r"|(?P<deposit>deposits?|deposit[oi]|setoran|simpanan)"
    r"|(?P<income>income|allowance|penghasilan|pendapatan|reddit[oi])"
    r"|(?P<funds>bank statements?|funds?|balances?|saldo|rekening koran|dana|estratt[oi] conto|fondi)"
    r"|(?P<fine>fines?|penalt(?:y|ies)|denda|mult[ae]|sanzion[ei])"
    r"|(?P<tax>turnover|tax threshold|tax base|revenue|omzet|fatturato|soglia fiscale|imponibile))\b"
)
_BEFORE = re.compile(
    _LABEL + r"(?:[ \t]+(?:of|is|are|value|minimum|required|disetor|for overstaying|sebesar|"
    r"adalah|minimal|di|versato|minimo|pari a|è|fino a)){0,5}"
    r"[, :]?[ \t]*(?:at least|more than|up to|above|oltre|almeno|hingga|lebih dari)?[ \t]*[(\[]?[ \t]*$",
    re.I,
)
_AFTER = re.compile(r"^[)\]]?(?:/[ \t]*month)?[ \t]+(?:bank )?" + _LABEL, re.I)
_BRACKET = re.compile(r"\d+(?:[.,]\d+)?%[ \t]+(?:up to|above|fino a|hingga)\s*$", re.I)
_CHARGE = re.compile(
    r"\b(?:prices?|fees?|charges?|costs?|pay us|our rate|our total|service rate|quote|tariff[ae]?|"
    r"prezz[oi]|cost[aoie]|compenso|biaya|harga|jasa|tarif jasa|pnbp)\b",
    re.I,
)
_BOUNDARY = re.compile(r"[.;,!?\n+]|\b(?:and|dan|e|plus|but)\b", re.I)
# Non-monetary references have a local format. Do not discard every
# four-digit number on the strength of a year somewhere else in the reply.
_REFERENCE = re.compile(
    r"\b(?:in|by|since|until|tahun|nel|entro|year)\s+(?:19|20)\d{2}\b(?!\s*(?:IDR|USD|EUR|SGD|GBP|AUD|Rp)\b)"
    r"|\bKBLI(?:\s+20\d{2})?(?:\s+codes?)?\s*[:#-]?\s*\d{5}\b"
    r"(?:\s*(?:,|and|dan|e|/)\s*\d{5}\b)*|\b\d{5}\s*\(KBLI\)"
    r"|\b(?:postal code|postcode|zip(?: code)?|kode pos|cap)\s*[:#-]?\s*\d{5}\b"
    r"|\b(?:0?[1-9]|[12]\d|3[01])[./-](?:0?[1-9]|1[0-2])[./-](?:19|20)\d\d\b"
    r"|\b(?:19|20)\d{2}-\d{2}-\d{2}\b|\b\d{1,3}/(?:19|20)\d{2}\b"
    r"|\bKBLI\s+20\d{2}\b|\b20\d{2}(?=\s+(?:price list|listino|daftar harga)\b)"
    r"|\b(?:jan(?:uary|uari)?|gennaio|feb(?:ruary|ruari|braio)?|mar(?:ch|zo|et)?|apr(?:ile?)?"
    r"|may|mei|maggio|jun[ei]?|giugno|jul[yi]?|luglio|aug(?:ust)?|agosto|agustus"
    r"|sep(?:tember)?|settembre|oct(?:ober)?|oktober|ottobre|nov(?:ember|embre)?"
    r"|dec(?:ember)?|desember|dicembre)"
    r"\s+(?:\d{1,2},?\s+)?(?:19|20)\d{2}\b"
    r"|(?<!\w)\+(?:\d{10,15}|\d{1,3}(?:[ -]\d{2,4}){2,4})\b",
    re.I,
)


# ONE_PRICE permits the nonnumeric exclusion notice on compliance
# retainers. An actual state charge must remain visible to the shared parser.
_EXCLUSION = re.compile(
    r"[ \t]*[(,–—-]?[ \t]*(?:government fees? (?:are |is )?(?:excluded|not included|extra)"
    r"|biaya pemerintah (?:tidak termasuk|terpisah)|spese governative escluse)"
    r"(?=[ \t]*(?:[).;!\n]|$))",
    re.I,
)


def _plain(text: str) -> str:
    """Compare the same words in document markdown and WhatsApp markup."""
    text = text.translate(str.maketrans("", "", "*_~`"))
    text = re.sub(r"(?<=\d)\s+dollars?\b", " USD", text, flags=re.I)
    return re.sub(r"(?<=\d)\s+rupiah\b", " IDR", text, flags=re.I)


def _facts(text: str) -> Iterator[tuple[re.Match[str], _Fact]]:
    previous_end = 0
    for match in _CURRENCY_AMOUNT_RE.finditer(text):
        left = text[max(previous_end, match.start() - 96) : match.start()]
        previous_end = match.end()
        right = text[match.end() : match.end() + 64]
        before, after = _BEFORE.search(left), _AFTER.match(right)
        role = before.lastgroup if before else after.lastgroup if after else None
        if _BRACKET.search(left):
            role = "tax"
        if not role:
            continue
        if before and after and before.lastgroup != after.lastgroup:
            role = "ambiguous"
        # "Our fee includes a USD ... deposit" is not proof of a requirement.
        prefix = _BOUNDARY.split(left.rstrip(" :"))[-1]
        suffix = _BOUNDARY.split(right.partition(":")[0], maxsplit=1)[0]
        if _CHARGE.search(prefix) or _CHARGE.search(suffix):
            continue
        for currency, value in _currency_amounts(match[0]):
            yield match, (role, currency, value)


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
        for _, fact in _facts(_plain(str(chunk.get("text", ""))))
    }
    rows: list[_PriceRow] = []
    compliance: set[tuple[str, _Amount]] = set()
    live = _rows(current)
    for key, frozen in _rows(wire.get("pricing_block")).items():
        row = live.get(key)
        if not row or any(
            row.get(k) != frozen.get(k) for k in ("price", "tier_range", "name", "key")
        ):
            continue
        prices = catalogue_price_rows({k: row.get(k) for k in ("price", "tier_range")})
        rows.extend(prices)
        if key[0] == "compliance_retainers":
            compliance.update(amount for prices_in_row in prices for amount in prices_in_row)
        notes = row.get("notes")
        if prices and isinstance(notes, str) and notes == frozen.get("notes"):
            facts.update(fact for _, fact in _facts(_plain(notes)))

    text = _plain(text)
    # Preserve the offsets and separators between prices. Never exempt
    # another occurrence of the same digits just because one was a fact.
    # An explicit amount must not disappear just because it resembles a code.
    text = _REFERENCE.sub(
        lambda m: (
            m[0]
            if re.search(r"(?:rp\.?|idr|usd|eur|sgd|aud|gbp|[$€£])\s*$", text[: m.start()], re.I)
            else " "
        ),
        text,
    )
    prices_only = list(text)
    for occurrence, fact in _facts(text):
        if fact[0] == "ambiguous" or fact not in facts:
            return False
        prices_only[occurrence.start() : occurrence.end()] = " " * len(occurrence[0])

    remainder = "".join(prices_only)
    if compliance:
        for m in _CURRENCY_AMOUNT_RE.finditer(remainder):
            notice = _EXCLUSION.match(remainder, m.end())
            if notice and _currency_amounts(m[0])[0] in compliance:
                prices_only[notice.start() : notice.end()] = " " * len(notice[0])
        remainder = "".join(prices_only)
    millions = {
        _canonical_value(m[1], "million")
        for m in _BARE_SHORT_M_RE.finditer(remainder)
        if not m[2] or m[0].endswith("M") or _CHARGE.search(remainder)
    }
    stated = _stated_amounts(remainder, {v for v in millions if v is not None}, spaced=True)
    known = {amount for row in rows for amount in row}
    shown = Counter(amount for amount, fee in stated if not fee and amount in known)
    for amount, fee in stated:
        if fee or (amount not in known and not _is_shown_total(amount, shown, rows)):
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
    question = "quanto chiedete per il kitas"
    live = get_pricing_service().search_service("kitas")
    for (category, key), row in _rows(live).items():
        price = row.get("price")
        if not isinstance(price, str) or not _currency_amounts(price):
            continue
        fact = "Required deposit: USD 123,456."
        stale = "Rp 123.456.789"
        wire = {
            "pricing_block": {"results": {category: {key: row}}},
            "chunks": [{"text": fact}, {"text": "Old offer: " + stale}],
        }
        return (
            check_answer(f"{fact} Price: {price}", question, wire)
            and not check_answer("Our fee is USD 123,456.", question, wire)
            and not check_answer(f"KITAS (income proof required): {stale}", question, wire)
        )
    return False
