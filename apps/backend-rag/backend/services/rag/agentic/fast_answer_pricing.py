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
# A reference to the previous service needs a separate price cue. Never give the
# prior topic to retrieval or carry it across a reset, public fee or new ask.
_SERVICE_REFERENCE = re.compile(
    r"\b(?:"
    r"(?:costs?|charge|fees?|price|how much) (?:\w+ ){0,6}(?:this|that) (?:same |bali zero )?service|"
    r"(?:what|how much) (?:would|does) (?:that|this)(?: service)? cost|"
    r"(?:charge|fee) (?:\w+ ){0,3}(?:for|to handle) (?:handling |just )?(?:that|this)"
    r"(?=$| (?:for|at|with|through|please)\b)|"
    r"quanto (?:\w+ ){1,6}(?:quel|questo|il|questa|la|della) (?:(?:tuo|vostro) )?(?:servizio|pratica)|"
    r"quanto (?:mi|ci) (?:verrebbe a costare|costa|costerebbe)"
    r"(?: in tutto| indicativamente| quindi| se .{1,60})?$|"
    r"(?:(?:how much|what) (?:that would cost|would it cost to (?:go through you|"
    r"(?:get|have) (?:you )?(?:handle )?(?:that|the application)(?: sorted| set up)?)|"
    r"would it cost if you handled that for me)|"
    r"(?:charge|cost) to (?:set that up|help with that|sort that out|handle (?:that|the) application)|"
    r"your help with that would cost)$|"
    r"(?:preventivo|quanto prendete|che cifra) (?:\w+ ){0,6}(?:questa|la) pratica|"
    r"quanto (?:mi chiederesti per occupartene|spenderei)$|"
    r"(?:urus|ngurus|pengurusan|jasa|pengurusannya) (?:\w+ ){0,5}(?:kena|habis) berapa|"
    r"(?:kena|habis) berapa (?:\w+ ){0,4}(?:ngurus|pengurusannya|urus)\b|"
    r"(?:layanan|jasa|pengurusan|urus)(?:nya| (?:itu|ini|tadi|yang tadi|pengurusannya))|"
    r"(?:berapa|total) (?:biayanya|harganya)|(?:biaya|harga|ongkos)(?: jasa)? pengurusannya|"
    r"biayanya (?:\w+ ){0,6}berapa|berapa biaya jasa untuk (?:\w+ ){0,6}tadi"
    r")\b"
)
_SERVICE_PRICE = re.compile(
    r"\b(?:quanto (?:(?:mi|ci) )?(?:chiede(?:te|reste|resti)?|verrebbe a costare|costerebbe|pagherei|spenderei|prendete)|"
    r"berapa (?:ongkos|biayanya)|(?:biaya|harga|ongkos)nya berapa|(?:kena|habis) berapa|che cifra)\b",
    re.I,
)
# An accounting question can contain a currency symbol or a reference to
# payments without requesting a quote. Preserve independent price words.
_BOOKKEEPING = re.compile(
    r"\b(?:record|book|ledger|budget|split|deposit|euro amount|accounting|"
    r"registrare|contabilizzare|mencatat|pembukuan)\b",
    re.I,
)
_AMOUNT = re.compile(r"(?:(?:[$€]|\b(?:eur|usd))\s*\d|\d\s*(?:euros?|eur|usd|dollars?)\b)", re.I)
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
    r"new topic|cambio argomento|ganti topik|(?:not|don't|never) (?:want|need)|"
    r"abaikan|lupakan|bukan|tidak mau|non (?:voglio|uso|serve|mi serve|più)|"
    r"(?:non|not|no|tidak)(?: (?:a|an|the|il|un|quel|that|this))? "
    r"(?:kitas|kitap|pt|visa|visto|company))\b",
    re.I,
)


# The employer can be part of an explicit request for a single permit.
# Only disambiguate when the speaker expressly rules out other services.
_ONLY_PERMIT = re.compile(
    r"\b(?:only (?:need|want)|(?:cuma|hanya) (?:mau|perlu)) (?:an? |mengurus )?"
    r"(?:investor )?kitas(?: investor)? (?:while|for|untuk)\b",
    re.I,
)
_MULTIPLE = re.compile(r"\b(?:pt\s*pma|and|or|dan|atau|also|plus|another|new topic)\b|[;/&+]", re.I)


def _prior_category(history: list[dict] | None) -> str | None:
    """Only the last visible user turn may select a previous service."""
    visible = [m for m in history or [] if m.get("role") in ("user", "assistant")][-6:]
    last = next((str(m.get("content", "")) for m in reversed(visible) if m["role"] == "user"), "")
    if len(last) >= 600 or _NEGATED.search(last.casefold().replace("’", "'")):
        return None
    services = [key for key, matcher in _SERVICE.items() if matcher.search(last)]
    if len(services) == 1:
        return services[0]
    if (
        set(services) == {"kitas", "business_setup"}
        and _ONLY_PERMIT.search(last)
        and not _MULTIPLE.search(last)
    ):
        return "kitas"
    return None


def price_category(query: str, history: list[dict] | None) -> str | None:
    """Use explicit categories first and inherit only on a short price continuation."""
    normalized = " ".join(re.findall(r"[\w']+", query.casefold().replace("’", "'")))
    followup = _FOLLOWUP.fullmatch(normalized)
    # Price cues introduced here must not turn a duration or count into
    # a quote. Preserve any independent price question in the same turn.
    reference_terms = re.sub(
        r"\bberapa (?:lama|hari|minggu|bulan|tahun|orang|kali)\b", " ", normalized
    )
    referring = (
        len(normalized) <= 140
        and not re.search(r"[?!;.]\s*\w", re.sub(r"^thanks[.!]\s*", "", query, flags=re.I))
        and _SERVICE_REFERENCE.search(normalized)
        and not _NEGATED.search(normalized)
        and not _PUBLIC_FEE.search(normalized)
        and not re.search(r"\b(?:durare|durata|tempo|how long|berapa lama)\b", normalized)
        and not re.search(
            r"\b(?:instead|rather than|not that|not this|non quel|bukan yang)\b", normalized
        )
    )
    terms = _NON_QUOTE.sub(" ", _PUBLIC_FEE.sub(" ", " ".join(query.split())))
    if (
        _BOOKKEEPING.search(query)
        and (
            not _SERVICE["business_setup"].search(query)
            or re.search(r"\b(?:record|ledger|bookkeeping|registrare|mencatat)\b", query, re.I)
        )
        and _AMOUNT.search(query)
        and not re.search(
            r"\b(?:visa|kitas|kitap|pt\s*pma|instalments?|installments?)\b", query, re.I
        )
    ):
        terms = re.sub(r"[$€]|\bpayments?\b", " ", terms, flags=re.I)
    if not (
        followup
        or has_pricing_intent(terms)
        or _EXTRA_PRICE_TERMS.search(terms)
        or (referring and _SERVICE_PRICE.search(reference_terms))
        or re.search(r"\b(?:commercial quote|penawaran (?:komersial|resmi))\b", terms, re.I)
        or (
            re.search(
                r"\bquanto (?:mi |ci )?chied(?:i|e|ete|esti|eresti|erete|erebbe|ereste) per\b",
                reference_terms,
            )
            and any(matcher.search(query) for matcher in _SERVICE.values())
        )
    ):
        return None
    for key, matcher in _SERVICE.items():
        if matcher.search(query):
            return key
    if followup or referring:
        return _prior_category(history) or "all"
    return "all"
