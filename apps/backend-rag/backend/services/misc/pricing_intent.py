"""
Pricing-intent classifier for the RAG search boost gate.

Pure, dependency-free helper: no class instantiation, no I/O. Decides whether
a raw user query is actually ASKING about price, so the unconditional
`PRICING_SCORE_BOOST` in result_formatter.py doesn't fire on every
visa/company/tax question that merely happens to touch a domain the
`bali_zero_pricing_hybrid` collection also covers.

Scar family #3 (guard-over-match, .claude/rules/cicatrix-superscar.md)
discipline: matching must be on ENTITY/INTENT, never bare substring.
"fee" is a substring of "coffee", "rate" is a substring of "corporate",
"cost" is a substring of "Costa Rica" — single-word keywords are matched
on \\b word boundaries. Multi-word phrases ("how much", "quanto costa")
are naturally self-delimiting and may match as substrings.
"""

from __future__ import annotations

import re

# EN + IT + ID price-intent terms. Alternation order does not affect
# re.search() correctness (boolean any-match) — longest-phrase-first
# only for readability.
_PRICE_INTENT_TERMS = (
    "how much",
    "quanto costa",
    "quanto viene",
    "pricing",
    "price",
    "costs",
    "cost",
    "fees",
    "fee",
    "charge",
    "rates",
    "rate",
    "prezzi",
    "prezzo",
    "costi",
    "costo",
    "tariffa",
    "berapa",
    "harga",
    "biaya",
    "tarif",
)

_PRICE_INTENT_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(term) for term in _PRICE_INTENT_TERMS) + r")\b",
    re.IGNORECASE,
)

# An Italian client may ask what the firm charges without using a price noun.
# Require a direct question or a request for that information, a provider and
# a service. Bare "chiede" asks for many things, including documents.
_PROVIDER = re.compile(r"\bbali\s*zero\b", re.IGNORECASE)
_ITALIAN_SERVICE_QUOTE_RE = re.compile(
    r"(?:^|[.,;:!?]|\b(?:e|sapere|dirmi|dirci))\s*"
    r"quanto\s+(?:(?:mi|ci)\s+)?(?:chiede\s+bali\s*zero|chiedete)\s+per\s+"
    # Match the service phrase immediately after "per". Scanning ahead
    # would mistake "visto che" (given that) or "è permesso" for a visa.
    r"(?:"
    r"(?:(?:aprire|costituire|rinnovare|richiedere|ottenere)\s+)?"
    r"(?:(?:il|un|i|dei)\s+(?:vist[oi]|permess[oi])|(?:la|una)\s+consulenza|"
    r"(?:il\s+)?servizio\s+annuale)"
    r"|"
    r"(?:occuparsi\s+della\s+)?(?:(?:il\s+|la\s+)?(?:servizio|pratica)\s+)?"
    r"(?:(?:di\s+)?(?:richiesta|costituzione|apertura|rinnovo)\s+)?"
    r"(?:(?:aprire|costituire|rinnovare|richiedere|ottenere|di)\s+)?"
    r"(?:(?:il|la|un|una|del|della)\s+|(?:dell|l)['’])?"
    r"(?P<product>pt\s*pma|(?:investor\s+)?kit(?:as|ap)|visa)"
    r")\b(?!\s+(?:come|di|in)\s+capitale\b)",
    re.IGNORECASE,
)

# `berapa` alone is the weak link in the list above, and the only term there
# that is not about money in its own language: in Indonesian it is the bare
# interrogative "how many / how much", so "berapa lama" is "how LONG" and
# "berapa orang" is "how MANY PEOPLE". Scar family #3 again, from the OVER-match
# side — the guard was judging a generic word instead of an entity.
#
# MEASURED, not theorised (2026-09-17, prod code + prod price list):
# "Berapa lama proses pendirian PT PMA?" — a question about TIME — classified as
# price intent, so the turn got the price list attached. That was nearly free
# while the price list was payload only; since B2.5-3 (#6674) made the list count
# as EVIDENCE, the same false positive now hands a timing question a 0.3 evidence
# score and a chunk carrying "20.000.000 IDR". The cure belongs here, at the
# classifier, not at the consumer.
#
# Deliberately NARROW: only the units that cannot denominate money. Anything the
# list does not name keeps its old answer, and a query that asks BOTH
# ("berapa lama dan berapa biayanya?") still matches on its own price word — the
# neutralisation removes the phrase, never the rest of the sentence.
_NON_PRICE_BERAPA_UNITS = (
    "lama",  # how long (duration)
    "hari",  # days
    "minggu",  # weeks
    "bulan",  # months
    "tahun",  # years
    "orang",  # people
    "kali",  # times (occurrences)
)

_NON_PRICE_BERAPA_RE = re.compile(
    r"\bberapa\s+(?:" + "|".join(_NON_PRICE_BERAPA_UNITS) + r")\b",
    re.IGNORECASE,
)


def has_pricing_intent(query: str) -> bool:
    """Return True if `query` is actually asking about a price/cost/fee.

    Pure function — no side effects, no service dependency. Word-boundary
    matched (scar #3): "coffee"/"corporate"/"Costa Rica" do NOT trigger a
    false positive just because they contain "fee"/"rate"/"cost". The same
    scar from the other side: bare `berapa` is Indonesian for "how many",
    so "berapa lama" (how long) is a question about TIME and must not match.
    """
    if not query:
        return False
    # Strip the non-monetary `berapa <unit>` phrases BEFORE the search, so what
    # remains is judged normally: this removes a phrase, never a sentence.
    return bool(
        _PRICE_INTENT_RE.search(_NON_PRICE_BERAPA_RE.sub(" ", query))
        or _ITALIAN_SERVICE_QUOTE_RE.search(query)
    )


def catalogue_query(query: str) -> str | None:
    """Select catalogue terms for a price question, never for general retrieval.

    The catalogue matches on any term. A provider name can match "ZERO" in
    unrelated rows. For the new Italian idiom use only named product terms
    and their modifiers. Without a catalogue target there is no price evidence.
    Preserve the existing query for other price requests.
    """
    match = _ITALIAN_SERVICE_QUOTE_RE.search(query)
    if not match:
        return query if has_pricing_intent(query) else None
    # Keep a separate request in a mixed turn, even if the new phrase
    # by itself has no catalogue alias. "Annual Company ZERO" is a real
    # service, so suppress the provider phrase only, never the word ZERO.
    if _PRICE_INTENT_RE.search(_NON_PRICE_BERAPA_RE.sub(" ", query)):
        return _PROVIDER.sub(" ", query)
    if not match["product"]:
        return None
    product = " ".join(match["product"].split())
    if product.casefold() == "ptpma":
        product = "PT PMA"
    return _PROVIDER.sub(" ", product + query[match.end() :])
