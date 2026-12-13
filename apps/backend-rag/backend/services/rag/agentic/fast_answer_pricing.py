"""Select a price-list category without expanding the query sent to retrieval."""

from __future__ import annotations

import re

from backend.services.misc.pricing_intent import has_pricing_intent

_SERVICE = {
    "kitas": re.compile(r"\b(?:kitas|kitap|itas|itap)\b", re.I),
    "business_setup": re.compile(r"\b(?:pt\s*pma|company|società|perusahaan)\b", re.I),
    "visa": re.compile(r"\b(?:visas?|visti|visto)\b", re.I),
}
_FOLLOWUP = re.compile(
    r"(?:(?:e|and|dan) )?(?:quanto(?: (?:viene|costa))?|(?:il )?prezzo|"
    r"(?:what about )?(?:the )?(?:prices?|costs?|fees?)(?: for (?:it|that|this))?|"
    r"what does (?:it|that|this) cost|"
    r"how much(?: (?:is (?:it|that|this)|does (?:it|that|this) cost|would (?:it|that|this) be))?|"
    r"what(?:'s| is) (?:its|the) (?:price|cost|fee)|"
    r"berapa(?: (?:harga|biaya)(?:nya)?)?|(?:harga|biaya)nya(?: berapa)?)"
    r"(?: (?:con|with|di) bali zero)?(?: (?:in tutto|in total|total))?"
)
_EXTRA_PRICE_TERMS = re.compile(
    r"[$€]|\b(?:juta|cicil|bayar|pay|payments?|biayanya|harganya|preventiv[oi]|"
    r"prices|charges|costing|costano|costare|coster(?:à|ebbe|anno|ebbero)|"
    r"quanto (?:mi |ti |ci |vi |le )?(?:costa|viene)|quanto si spende)\b",
    re.I,
)
# Strip only the public tariff phrase. An independent service price request in
# the same question must still get the official all-inclusive catalogue.
_PUBLIC_FEE = re.compile(
    r"\b(?:(?:how much (?:is|are)|quanto costa|cost of|biaya|tarif) )?"
    r"(?:(?:the|il|la) )?(?:government (?:pnbp )?(?:fees?|charges?|levy|tariffs?)|"
    r"(?:pnbp|retribusi|levy)(?: fees?| rates?| tariffs?)?|"
    r"(?:tax|exchange|interest) rates?|tarif pajak)\b",
    re.I,
)
_NON_QUOTE = re.compile(
    r"\b(?:berapa|in charge|(?:approval|rejection|success|growth|conversion|failure|"
    r"acceptance|unemployment|inflation) rates?|pay (?:my )?taxes?)\b",
    re.I,
)
_NEGATED = re.compile(
    r"\b(?:forget|ignore|instead|discard|cancel|annulla|ignora|dimentica|"
    r"abaikan|lupakan|bukan|tidak mau|non (?:voglio|uso|serve|mi serve|più)|"
    r"(?:non|not|no|tidak)(?: (?:a|an|the|il|un|quel|that|this))? "
    r"(?:kitas|kitap|pt|visa|visto|company))\b",
    re.I,
)


def price_category(query: str, history: list[dict] | None) -> str | None:
    """Use explicit categories first and inherit only on a short price continuation."""
    normalized = " ".join(re.findall(r"[\w']+", query.casefold().replace("’", "'")))
    followup = _FOLLOWUP.fullmatch(normalized)
    terms = _NON_QUOTE.sub(" ", _PUBLIC_FEE.sub(" ", " ".join(query.split())))
    if not (followup or has_pricing_intent(terms) or _EXTRA_PRICE_TERMS.search(terms)):
        return None
    for key, matcher in _SERVICE.items():
        if matcher.search(query):
            return key
    if followup:
        # Stay within the same context limits as the model. A cut-off turn
        # may have omitted a correction. An assistant suggestion is not a choice.
        visible = [m for m in history or [] if m.get("role") in ("user", "assistant")][-6:]
        last = next(
            (str(m.get("content", "")) for m in reversed(visible) if m["role"] == "user"), ""
        )
        if len(last) < 600 and not _NEGATED.search(last):
            services = [key for key, matcher in _SERVICE.items() if matcher.search(last)]
            if len(services) == 1:
                return services[0]
    return "all"
