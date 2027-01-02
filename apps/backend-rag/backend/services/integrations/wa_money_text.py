"""Lexical boundaries for WhatsApp financial text.

The caller keeps the original text for delivery and secret scanning.
All coordinates are in the normalized comparison copy.
"""

from __future__ import annotations

import re

CHARGE = re.compile(
    r"\b(?:prices?|fees?|charges?|costs?|pay us|our rate|our total|service rate|quote|tariff[ae]?|"
    r"preventiv[oi]|onorari[oi]|corrispettiv[oi]|(?<!listino )prezz[oi]|cost[aoie]|compenso|"
    r"biaya|(?<!daftar )harga|jasa|tarif jasa|pnbp)\b",
    re.I,
)
_REFERENCE = re.compile(
    r"\bKBLI(?:\s+20\d{2})?(?:\s+codes?)?\s*[:#-]?\s*\d{5}\b"
    r"(?:\s*(?:,\s*(?:and|dan|e)?|and|dan|e|/)\s*\d{5}\b)*|\b\d{5}\s*\(KBLI\)"
    r"|\bTier\s+\d+-\d+\b"
    r"|\b(?:postal code|postcode|zip(?: code)?|kode pos|cap)\s*[:#-]?\s*\d{5}\b"
    r"|\b(?:0?[1-9]|[12]\d|3[01])[./-](?:0?[1-9]|1[0-2])[./-](?:19|20)\d\d\b"
    r"|\b(?:19|20)\d{2}-\d{2}-\d{2}\b|\b\d{1,3}/(?:19|20)\d{2}\b"
    r"|\b(?:wa\.me/|tel:)[+]?\d{8,15}\b|\b08\d{1,3}(?:[- ]\d{3,4}){2,3}\b"
    r"|\b\d(?:[\d.,]*\d)?(?=[ \t]*(?:m²|m2|sqm|sq m|hectares?|hektar|ettari)\b)"
    r"|(?<!\w)\+(?:\d{10,15}|\d{1,3}(?:[ -]\d{2,4}){2,4})\b"
    r"|(?<![\w.,])(?P<year>(?:19|20)\d{2})\b(?![.,]\d)",
    re.I,
)
QUOTED = re.compile(
    rf"(?:{CHARGE.pattern}|\b(?:total[ei]?|pay|pagare|bayar))"
    r"(?:\s+(?:a|is|of|are|only|around|about|approximately|è|di|circa|adalah|sekitar|sebesar)){0,3}[ :\t]*$",
    re.I,
)
_CURRENCY = r"(?:USD|EURO?|IDR|GBP|SGD|AUD|RP\.?|[$€£])"
_SHORT = re.compile(rf"(?<![\d.,])(\d+(?:[.,]\d{{1,2}})?)([ \t]*)([mM])(?=\b|{_CURRENCY}\b)", re.I)


# The general currency grammar accepts both "n IDR" and "IDR n".
# On a WhatsApp quote, an ID ending in digits must never take the
# prefix belonging to the amount on its right. Inserting a separator
# only in the scan copy also handles the reference at the end of a list.
_PREFIX = re.compile(rf"(?<=\d)[ \t]*(?={_CURRENCY}[ \t]*\d)", re.I)


def bind_prefixes(text: str) -> str:
    """Bind a currency marker to its right-hand digits before either veto."""
    if not _PREFIX.search(text):
        return text
    ref_ends = {
        ref.end()
        for ref in _REFERENCE.finditer(text)
        if not ref["year"]
        or re.search(
            r"\b(?:year|tahun|anno|KBLI|price list|listino(?: prezzi)?|daftar harga)\s+$",
            text[: ref.start()],
            re.I,
        )
    }

    def separate(m: re.Match[str]) -> str:
        # Leave "750,000 IDR 30 days" alone. The price on the left is
        # neither a product code nor a non-monetary reference.
        if m.start() in ref_ends or re.search(r"\b[a-z]+\d+$", text[: m.start()], re.I):
            return ": "
        return m[0]

    return _PREFIX.sub(separate, text)


def normalize(text: str) -> tuple[str, set[int]]:
    """Return matching text and offsets of short magnitudes in that text."""
    text = text.translate(str.maketrans("", "", "*_~`"))
    symbols = {"US": "USD", "S": "SGD", "SG": "SGD", "A": "AUD", "AU": "AUD"}
    text = re.sub(
        r"(?<![a-z])(US|SG?|AU?)\$", lambda m: " " + symbols[m[1].upper()] + " ", text, flags=re.I
    )
    text = re.sub(
        r"\b(?:di )?(?:US )?(?:dollars?|dollari|dolar(?: AS)?)\b", "USD", text, flags=re.I
    )
    text = re.sub(r"\b(?:di )?euros?\b", "EUR", text, flags=re.I)
    text = re.sub(r"\b(?:di )?rupiah\b", "IDR", text, flags=re.I)
    text = re.sub(rf"(?<=\d)(?={_CURRENCY}\b)", " ", text, flags=re.I)
    text = bind_prefixes(text)
    short: set[int] = set()
    shift = 0

    def expand(m: re.Match[str]) -> str:
        nonlocal shift
        left, right = text[max(0, m.start() - 60) : m.start()], text[m.end() : m.end() + 48]
        money = (
            QUOTED.search(left)
            or re.search(rf"{_CURRENCY}\s*$", left, re.I)
            or re.match(rf"\s*{_CURRENCY}", right, re.I)
        )
        if not money and (
            (m[2] and m[3] == "m")
            or re.search(r"\b(?:valid for|validity|duration|selama|valido per)\s*$", left, re.I)
            or re.match(r"\s*(?:from|away|long|wide|high|tall|dari|da)\b", right, re.I)
        ):
            return m[0]
        short.add(m.start() + shift)
        expanded = m[1] + " million" + (" " if right[:1].isalpha() else "")
        shift += len(expanded) - len(m[0])
        return expanded

    return _SHORT.sub(expand, text), short


def references(text: str) -> set[int]:
    """Only unmarked spans can be references. A bare quoted year is money."""
    refs: set[int] = set()
    for m in _REFERENCE.finditer(text):
        left, right = text[max(0, m.start() - 60) : m.start()], text[m.end() : m.end() + 40]
        if m["year"] and (
            QUOTED.search(left)
            or CHARGE.match(right.lstrip())
            or re.search(r"(?:[+=×]|\b(?:plus|x|più|tambah))\s*$", left, re.I)
            or re.match(r"\s*(?:[+=×]|(?:plus|x|più|tambah)\b)", right, re.I)
            or text.strip(" .") == m[0]
        ):
            if not re.match(r"\s*(?:official )?price list\b", right, re.I):
                continue
        refs.update(range(*m.span()))
    return refs
