"""Resolve read-only tool inputs inside the fast answer's visible conversation."""

from __future__ import annotations

import re

from backend.services.misc.pricing_intent import has_pricing_intent

_HISTORY_CHARS = 600

# Classify each number separately. A single question can mention both a
# business classification and an unrelated amount or postcode.
_NUMBER = re.compile(r"\b[0-9]{5}\b")
_LABEL = re.compile(
    r"\b(?:kbli(?:\s+2025)?(?:\s+codes?)?|"
    r"codes?|codic[ei]|kode|codice (?:dell[’'])?attività|activity code|kode kegiatan|"
    r"codice (?:precedente )?con|(?:previous|activity) code (?:with|to)|"
    r"kode (?:sebelumnya )?(?:dengan|menjadi))\s*(?:[:#-]|is|è|adalah)?\s*$",
    re.I,
)
_OTHER_CODE = re.compile(r"\b(?:zip|postal|postcode|cap|postale|fiscale|kode pos|pin|otp)\b", re.I)
_BUSINESS = re.compile(
    r"\b(?:pt\s*pma|kbli|foreign (?:investment|ownership)|business classification|"
    r"investimenti esteri|investasi asing|kepemilikan asing)\b",
    re.I,
)
_UNRELATED_PREFIX = re.compile(
    r"(?:[$€£+]|(?:\b(?:zip|postal|post|postcode|cap|postale|fiscale|pos|pin|otp|"
    r"phone|telephone|tel|telefono|whatsapp|order|invoice|budget|amount|eur|usd|idr|rp|"
    r"saldo|importo|fattura|ordine|passaporto|passport|move to|ship to|address)\b"
    r"(?:\s+(?:code|number|no|n))?(?:\s+(?:is|è|adalah|of|di))?))[\s.:#-]*$",
    re.I,
)
_UNRELATED_SUFFIX = re.compile(
    r"^\s*(?:[$€£%]|\b(?:euros?|eur|usd|idr|rupiah|dollars?|million|juta|mila|"
    r"shares?|employees|dipendenti|karyawan|square met(?:er|re)s?|m2|m²)\b)",
    re.I,
)
_PHONE_HEAD = re.compile(r"(?:\+\d{1,3}|\d{3,})[\s.-]+$")
_PHONE_TAIL = re.compile(r"^[\s.-]+\d{3,}\b")
_REFERENCE = re.compile(
    r"\b(?:(?:quest[oa]|quel|quella|tale)\s+(?:codice|attività|kbli)|"
    r"(?:that|this|the previous|the latest)\s+(?:activity|code|kbli)|"
    r"(?:kode|kegiatan|kbli)\s+(?:tersebut|itu|ini))\b",
    re.I,
)
_CODE_CONTEXT = re.compile(
    r"\b(?:(?:current|latest|previous|updated|that|this) (?:activity )?(?:code|kbli)|"
    r"(?:codice|kbli) (?:aggiornato|attuale|precedente)|kode (?:terakhir|terbaru|itu|ini))\b",
    re.I,
)
_CLEAR = re.compile(
    r"\b(?:forget|ignore|instead|discard|cancel|annulla|ignora|dimentica|"
    r"abaikan|lupakan|bukan|tidak mau|non (?:voglio|uso|serve|mi serve|più)|"
    r"(?:non|not|no|tidak)(?: (?:a|an|the|il|un|quel|that|this))? "
    r"(?:kbli|code|codice|kode|kitas|kitap|pt|visa|visto|company|\d{5}))\b",
    re.I,
)

_SERVICE = {
    "kitas": re.compile(r"\b(?:kitas|kitap|itas|itap)\b", re.I),
    "business_setup": re.compile(r"\b(?:pt\s*pma|company|società|perusahaan)\b", re.I),
    "visa": re.compile(r"\b(?:visa|visti|visto)\b", re.I),
}
_PRICE_FOLLOWUP = re.compile(
    r"(?:(?:e|and|dan)\s+)?(?:quanto(?: (?:viene|costa))?|(?:il )?prezzo|"
    r"(?:what about )?(?:the )?(?:prices?|costs?|fees?)(?: for (?:it|that|this))?|"
    r"what does (?:it|that|this) cost|"
    r"how much(?: (?:is (?:it|that|this)|does (?:it|that|this) cost|would (?:it|that|this) be))?|"
    r"what(?:'s| is) (?:its|the) (?:price|cost|fee)|"
    r"berapa(?: (?:harga|biaya)(?:nya)?)?|(?:harga|biaya)nya(?: berapa)?)"
    r"(?: (?:con|with|di) bali zero)?(?: (?:in tutto|in total|total))?",
    re.I,
)
_PRICE_EXTRA = re.compile(
    r"[$€]|\b(?:juta|cicil|bayar|pay|payments?|biayanya|harganya|preventiv[oi]|"
    r"prices|charges|costing|costano|costare|coster(?:à|ebbe|anno|ebbero)|"
    r"quanto (?:mi |ti |ci |vi |le )?(?:costa|viene)|quanto si spende)\b",
    re.I,
)
_PUBLIC = re.compile(
    r"\b(?:pnbp|retribusi|government fees?|(?:tax|exchange|interest) rates?|levy|tarif pajak)\b",
    re.I,
)
_NON_QUOTE = re.compile(
    r"\b(?:in charge|(?:approval|rejection|success|growth|conversion|failure|"
    r"acceptance|unemployment|inflation) rates?|pay (?:my )?taxes?)\b",
    re.I,
)


def visible_history(history: list[dict] | None) -> list[tuple[str, str]]:
    """Give routing and prompting the same history, including truncation."""
    return [
        (item["role"], str(item.get("content", ""))[:_HISTORY_CHARS])
        for item in history or []
        if item.get("role") in {"user", "assistant"}
    ][-6:]


def _codes(text: str, *, historical: bool = False) -> list[str]:
    """Preserve current-turn recall. Require a stronger signal to reuse a past number."""
    codes = []
    labelled_end = None
    for m in _NUMBER.finditer(text):
        prefix = text[: m.start()]
        suffix = text[m.end() :]
        if _UNRELATED_PREFIX.search(prefix) or _UNRELATED_SUFFIX.match(suffix):
            labelled_end = None
            continue
        labelled = _LABEL.search(prefix) or (
            labelled_end is not None and text[labelled_end : m.start()].isspace()
        )
        labelled_end = m.end() if labelled else None
        if not labelled and (_PHONE_HEAD.search(prefix) or _PHONE_TAIL.match(suffix)):
            continue
        if (
            historical
            and not labelled
            and text.strip(" \n\t.?!") != m[0]
            and not _BUSINESS.search(text)
        ):
            continue
        codes.append(m[0])
    return list(dict.fromkeys(codes))


def _resolve_codes(query: str, users: list[str]) -> list[str]:
    current = _codes(query)
    if current:
        return current[:3]
    if not _REFERENCE.search(query) or _CLEAR.search(query) or _OTHER_CODE.search(query):
        return []
    # Permit one intervening user turn referring back to the code. A topic
    # change, reset or ambiguous list ends the search immediately. At the
    # character cap the unseen tail might contain a correction.
    for turn in reversed(users[-2:]):
        if _CLEAR.search(turn) or _OTHER_CODE.search(turn) or len(turn) == _HISTORY_CHARS:
            break
        if _NUMBER.search(turn):
            codes = _codes(turn, historical=True)
            return codes if len(codes) == 1 and len(set(_NUMBER.findall(turn))) == 1 else []
        if not (_CODE_CONTEXT.search(turn) or _REFERENCE.search(turn)):
            break
    return []


def _resolve_price(query: str, users: list[str]) -> str | None:
    if _PUBLIC.search(query) and "bali zero" not in query.casefold():
        return None
    normalized = " ".join(re.findall(r"[\w']+", query.casefold()))
    followup = _PRICE_FOLLOWUP.fullmatch(normalized)
    price_terms = _NON_QUOTE.sub(" ", query)
    # A bare "berapa" in e.g. a question about slope is not a quote.
    if not (
        followup
        or has_pricing_intent(re.sub(r"\bberapa\b", " ", price_terms, flags=re.I))
        or _PRICE_EXTRA.search(price_terms)
    ):
        return None
    # Keep explicit category precedence. Inherit only on a stand-alone price
    # follow-up to one unambiguous service, never across another user turn.
    for key, matcher in _SERVICE.items():
        if matcher.search(query):
            return key
    if followup and users and len(users[-1]) < _HISTORY_CHARS and not _CLEAR.search(users[-1]):
        services = [key for key, matcher in _SERVICE.items() if matcher.search(users[-1])]
        if len(services) == 1:
            return services[0]
    return "all"


def resolve_inputs(query: str, history: list[dict] | None) -> tuple[list[str], str | None]:
    users = [text for role, text in visible_history(history) if role == "user"]
    return _resolve_codes(query, users), _resolve_price(query, users)
