"""Resolve read-only tool inputs inside the fast answer's visible conversation."""

from __future__ import annotations

import re
from itertools import pairwise

from backend.services.misc.pricing_intent import has_pricing_intent

_HISTORY_CHARS = 600

# An unlabelled list is supported in a comparison or a code-only turn. A postal
# code, budget, phone fragment or order number in prose has no such meaning.
_NUMBER = re.compile(r"\b[0-9]{5}\b")
_LIST_START = re.compile(r"\s*(?:(?:compare|confronta|bandingkan)\s+)?", re.I)
_JOIN = re.compile(r"\s*(?:[,;/&]|(?:,\s*)?(?:and|or|vs\.?|e|o|dan|atau))\s*", re.I)
_LABEL = re.compile(
    r"\b(?:kbli(?:\s+2025)?(?:\s+codes?)?|"
    r"codice (?:dell[’'])?attività|activity code|kode kegiatan|"
    r"codice (?:precedente )?con|(?:previous|activity) code (?:with|to)|"
    r"kode (?:sebelumnya )?(?:dengan|menjadi))\s*(?:[:#-]|is|è|adalah)?\s*$",
    re.I,
)
_OTHER_CODE = re.compile(r"\b(?:zip|postal|postcode|cap|postale|fiscale|kode pos|pin|otp)\b", re.I)
_CURRENCY = re.compile(r"^\s*(?:[$€£]|\b(?:euro|eur|usd|idr|rupiah|dollars?)\b)", re.I)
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
    r"\b(?:non|not|no|forget|ignore|instead|discard|cancel|annulla|ignora|dimentica|"
    r"bukan|tidak|abaikan|lupakan)\b",
    re.I,
)

_SERVICE = {
    "kitas": re.compile(r"\b(?:kitas|kitap|itas|itap)\b", re.I),
    "business_setup": re.compile(r"\b(?:pt\s*pma|company|società|perusahaan)\b", re.I),
    "visa": re.compile(r"\b(?:visa|visti|visto)\b", re.I),
}
_PRICE_FOLLOWUP = re.compile(
    r"(?:(?:e|and|dan)\s+)?(?:quanto (?:viene|costa)|(?:il )?prezzo|"
    r"how much(?: (?:is (?:it|that)|does (?:it|that) cost))?|"
    r"what(?:'s| is) (?:its|the) (?:price|cost|fee)|"
    r"berapa(?: (?:harga|biaya)(?:nya)?)?|(?:harga|biaya)nya berapa)"
    r"(?: (?:con|with|di) bali zero)?(?: (?:in tutto|in total|total))?",
    re.I,
)
_PRICE_EXTRA = re.compile(r"[$€]|\b(?:juta|cicil|bayar|pay|biayanya|harganya|preventivo)\b", re.I)
_PUBLIC = re.compile(
    r"\b(?:pnbp|retribusi|government fees?|(?:tax|exchange|interest) rates?|levy|tarif pajak)\b",
    re.I,
)


def visible_history(history: list[dict] | None) -> list[tuple[str, str]]:
    """Give routing and prompting the same history, including truncation."""
    return [
        (item["role"], str(item.get("content", ""))[:_HISTORY_CHARS])
        for item in history or []
        if item.get("role") in {"user", "assistant"}
    ][-6:]


def _codes(text: str) -> list[str]:
    """All distinct candidates, so an ambiguous prior turn cannot supply just one."""
    matches = list(_NUMBER.finditer(text))
    if not matches:
        return []
    # Require the whole turn to be a list before accepting unlabelled numbers.
    bare = (
        _LIST_START.fullmatch(text[: matches[0].start()])
        and not text[matches[-1].end() :].strip(" \t\n.,?!")
        and all(_JOIN.fullmatch(text[a.end() : b.start()]) for a, b in pairwise(matches))
    )
    codes = []
    last = None
    for m in matches:
        prefix = text[: m.start()]
        if not _CURRENCY.match(text[m.end() :]) and (
            bare
            or _LABEL.search(prefix)
            or (last is not None and _JOIN.fullmatch(text[last : m.start()]))
        ):
            codes.append(m[0])
            last = m.end()
        else:
            last = None
    return list(dict.fromkeys(codes))


def _resolve_codes(query: str, users: list[str]) -> list[str]:
    if _NUMBER.search(query):
        return _codes(query)[:3]
    if not _REFERENCE.search(query) or _CLEAR.search(query) or _OTHER_CODE.search(query):
        return []
    # Permit one intervening user turn referring back to the code. A topic
    # change, reset or ambiguous list ends the search immediately. At the
    # character cap the unseen tail might contain a correction.
    for turn in reversed(users[-2:]):
        if _CLEAR.search(turn) or _OTHER_CODE.search(turn) or len(turn) == _HISTORY_CHARS:
            break
        if _NUMBER.search(turn):
            codes = _codes(turn)
            return codes if len(codes) == 1 and len(set(_NUMBER.findall(turn))) == 1 else []
        if not _CODE_CONTEXT.search(turn):
            break
    return []


def _resolve_price(query: str, users: list[str]) -> str | None:
    if _PUBLIC.search(query) and "bali zero" not in query.casefold():
        return None
    normalized = " ".join(re.findall(r"[\w']+", query.casefold()))
    followup = _PRICE_FOLLOWUP.fullmatch(normalized)
    # A bare "berapa" in e.g. a question about slope is not a quote.
    if not (
        followup
        or has_pricing_intent(re.sub(r"\bberapa\b", " ", query, flags=re.I))
        or _PRICE_EXTRA.search(query)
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
