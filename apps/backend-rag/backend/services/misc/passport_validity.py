"""How long a passport must be valid for a visa or a KITAS: 6 months, not 18 or 30.

Government Regulation 31/2013, article 103, asked 12, 18 or 30 months by length of stay, and 48/2021 repeated it.
Government Regulation 40/2023 rewrote articles 90 and 103 on 4 August 2023: 6 months for everyone. The official page of
every KITAS code on the price list says the same (read on 2026-12-25). On 2026-12-13 the assistant told a client
"18 months for a permit up to one year, or 30 months for two": the old article, still in the search archive.
"""

from __future__ import annotations

import re

# The old article 103, by its own words, in whatever collection and under whatever document id it is stored.
_OLD_ARTICLE = re.compile(
    r"paling\s+singkat\s+(?:18\s*\(delapan\s+belas\)|30\s*\(tiga\s+puluh\))\s+bulan\s+bagi\s+yang\s+akan\s+"
    r"(?:melakukan\s+pekerjaan|tinggal)",
    re.IGNORECASE,
)

_ASKS = re.compile(
    r"\b(?:paspor|passport|passaport|kitas|kitap|itas|visa|visto|dokumen|document|berkas|syarat|persyaratan|requirement|requisit)",
    re.IGNORECASE,
)


def is_old_passport_article(text: str) -> bool:
    """True when the text carries the superseded article 103."""
    return _OLD_ARTICLE.search(text) is not None


def asks_about_documents(query: str) -> bool:
    return _ASKS.search(query) is not None


def passport_validity_guidance() -> str:
    """The official requirement, for the instructions and never for the evidence.

    The support judge and the evidence score read the chunks alone. A line placed there could make a question
    answerable that the sources do not answer; here it can only correct an answer that was going out anyway.
    """
    return (
        "\n\nPassport validity, the official requirement: to apply for a KITAS or a visit visa, a national passport "
        "must be valid for at least 6 months (Government Regulation 40/2023, articles 90 and 103; official "
        "Immigration pages read on 2026-12-25). This prevails over every other text. A text that asks for a national "
        "passport valid 12, 18 or 30 months is the rule before 4 August 2023: do not use it. The pages of D12, E31C "
        "and E31D ask 12 months of a travel document that is not a national passport. No minimum is set for an "
        "extension. For any other service, give a minimum passport validity only if a source in this package states "
        "it for that service. This paragraph is not evidence for any other point."
    )


# --- The last check: does an answer ASK FOR a passport valid 18 or 30 months? ----------------------------------------
# In Indonesian, English and Italian. Three things must be true together: the sentence asks for something (it does not
# describe the passport the client has), what it asks for is the validity of the passport (not of a permit, a stay or a
# contract), and the answer neither denies the figure nor gives the 6 months. In doubt the answer goes out: the old
# article is already out of the sources and the right figure is in the instructions; this is the last net, not the cure.

_UNIT = r" ?(?:\([a-z ]{3,20}\) ?)?(?P<plus>\+)? ?-?(?:bulan|bln|months?|mesi)\b"
_OLD = re.compile(
    r"(?<![\w.,])(?:18|30|eighteen|thirty|delapan belas|tiga puluh|diciotto|trenta)" + _UNIT
)
_SIX = re.compile(
    r"(?<![\w.,])(?:6|six|enam|sei)"
    + _UNIT
    + r"|\b(?:only|just|enough|now|cukup|hanya|cuma|sekarang|basta(?:no)?|solo|ora) 6\b"
)

_PASSPORT = r"(?:paspor(?:nya|mu)?|passports?|passaport[oi])"
_OTHER = (
    r"(?:permits?|kitas|itas|kitap|itap|vitas|visas?|stays?|residen\w+|contracts?|agreements?|leases?|insurance|policy|"
    r"statements?|letters?|licen[cs]es?|experience|employment|rptka|izin|ijin|tinggal|kontrak|perjanjian|sewa|asuransi|"
    r"rekening|surat|pengalaman|permess[oi]|vist[oi]|soggiorn[oi]|contratt[oi]|affitto|assicurazione|polizza|estratt[oi]|"
    r"letter[ae]|licenz[ae]|esperienza)"
)
_NOUN = re.compile(rf"\b(?:(?P<passport>{_PASSPORT})|(?P<other>{_OTHER}))\b")
_VALIDITY = r"(?:validity|masa berlaku|validità)"
_VALID = re.compile(
    r"\b(?:valid\w*|valere|valga|berlaku\w*|aktif|active|good for|remaining|left|residu\w+|restant\w+|restare almeno|sisa)\b"
)

# One spelling for what has many: "no less than" is a minimum, "do not forget" denies nothing.
_SAME = [
    (re.compile(r"[*_`]"), ""),
    (re.compile(r"[ \t]+"), " "),
    (re.compile(r"(?m)^[^\w\n(>≥]+"), ""),
    (re.compile(r"(?m)^\d{1,2}[.)] "), ""),
    (re.compile(r"\bmin\."), "min"),
    (re.compile(r"\b(?:don['’]t|do not|non|jangan) (?:forget|dimenticar\w+|lupa)\b"), ""),
    (
        re.compile(
            r"\b(?:not?|tidak boleh|tidak|jangan sampai|non) (?:less than|kurang dari|meno di|inferiore a)\b"
        ),
        "minimum",
    ),
    (
        re.compile(
            r"\b(?:doesn['’]t|does not|must not|should not) expire (?:within|in|before)(?: the next)?\b"
        ),
        "must be valid",
    ),
    (re.compile(r"\bnon deve scadere (?:prima di|entro)\b"), "deve valere"),
    (re.compile(r"\byang (?:sah dan )?masih berlaku\b"), "berlaku"),
    (re.compile(rf"(?m)^([^\w\n]*(?:for|untuk|per) (?:\w+ )?{_PASSPORT}),"), r"\1:"),
]
_SEGMENT = re.compile(r"[\n;!?]+|\.(?=\s|$)")

_MIN_WORDS = (
    "at least|minimum|minimal|minimo|minima|min|almeno|setidaknya|sekurang-kurangnya|paling singkat|paling sedikit|"
    "more than|lebih dari|oltre"
)
_MIN = rf"(?:{_MIN_WORDS}|[>≥])"
_MINIMUM = re.compile(rf"(?:^|[^\w]){_MIN}(?:[^\w,;][^,;]{{0,30}})?$")
_OR_MORE = re.compile(
    r"^\)? ?(?:or more|minimum|at least|o più|minimo|come minimo|atau lebih|minimal|ke depan)\b"
)
_LABEL = re.compile(rf"(?:{_VALIDITY} (?:\w+ )?{_PASSPORT}|{_PASSPORT} {_VALIDITY}) ?: ?$")
_MUST = re.compile(
    r"\b(?:must|should|needs?|has to|have to|required?|requires|make sure|ensure|harus|wajib|perlu|pastikan|deve|devono|"
    r"dovrebbe|serve|servono|occorre|assicurati|minimum (?:passport )?validity|validità minima|minimal masa berlaku)\b[^,;:]*$"
)
_REQUIRED = re.compile(r"^[^,;:]*\b(?:required|requirement|wajib|syarat\w*|obbligatori\w+)\b")
# The passport that the client has, or a condition on it: "your passport has ...", "paspornya masih ...", "se ha ...".
_HAS = re.compile(
    r"\b(?:has|have|had|is|are|will|if|once|still|already|ha|hanno|è|sono|sarà|avrà|se|quando|ancora|masih|nanti|kalau|kalo|"
    r"jika|bila|apabila|sudah)\b"
)
_NOT = re.compile(
    r"\b(?:no|not|non|never|cannot|tidak|bukan|bukannya|tak|nggak|gak|tanpa|without|senza|instead of|invece di|anziché)\b|n['’]t\b"
)
_DENIED = re.compile(
    r"\b(?:no longer|outdated|abolish\w*|used to|old (?:rule|info\w*|text)|(?:before|until|since) (?:\w+ )?20\d\d|websites?|"
    r"aturan lama|info\w* lama|dihapus|tidak berlaku lagi|sudah tidak|sebelum 20\d\d|vecchi[ao]|abolit\w+|"
    r"superat\w+|non più|fino al 20\d\d|prima serviva\w*|una volta|siti)\b|^\W*dulu(?:nya)?\b"
)
_NOT_VALIDITY = re.compile(r"^ ?(?:before|prior|ago|earlier|sebelum|yang lalu|prima|fa)\b")

_FOR = re.compile(r"\b(?:for|untuk|bagi|per) (?:\w+['’]? ?){0,3}$")
_BARRIER = re.compile(r",|\b(?:and|dan|serta|e|ed|plus)\b|\+")
_BARE = re.compile(
    rf"(?:[ (:)–-]|\b(?:scan|copy|photo|foto|halaman|page|asli|original|kak|kakak|anda|kamu|ibu|bapak|must|be|harus|is|è|di|"
    rf"adalah|should|needs?|to|have|deve|avere|punya|perlu|masih|{_MIN_WORDS})\b|[>≥])*"
)
_COPULA = re.compile(rf"[ (:–-]*(?:is |è (?:di )?|adalah )?(?:{_MIN})?[ :]*")
_THEN_PASSPORT = re.compile(
    rf"^ ?\)?(?:(?:of |di )?{_VALIDITY} )?(?:on|for|untuk|pada|sul|per il|del|of|di) (?:\w+ )?{_PASSPORT}\b"
)
# "a visa in the passport", "il permesso legato al passaporto": the passport is where the other thing sits.
_HOLDS = re.compile(
    rf"\b{_OTHER}\b(?P<link>[^,;:]*)\b(?:in|on|to|into|with|di|pada|dalam|dengan|sul|nel|al|col|con il) (?:\w+ )?$"
)
_HEADING = re.compile(
    rf"\W*(?:(?:{_VALIDITY}|your|the|il|del|of|scan) )*{_PASSPORT}(?: (?:{_VALIDITY}|asli))?\W*"
)


def _segments(text: str) -> list[str]:
    plain = text.lower()
    for pattern, same in _SAME:
        plain = pattern.sub(same, plain)
    return [segment for segment in _SEGMENT.split(plain) if segment.strip()]


def _is_required(before: str, after: str, plus: bool) -> bool:
    """Does the sentence ask for the figure, and not describe what the client has?"""
    if _MUST.search(before) or _REQUIRED.search(after):
        return True
    asked = plus or _MINIMUM.search(before) or _OR_MORE.search(after) or _LABEL.search(before)
    return bool(asked) and not _HAS.search(before)


def _is_the_passport(before: str, after: str) -> bool:
    """Is the passport what the figure between ``before`` and ``after`` measures?"""
    nouns = list(_NOUN.finditer(before))
    while nouns and nouns[-1]["other"]:
        # "the passport for a KITAS must be valid ...": the KITAS is the purpose, the validity comes after it.
        rest = before[nouns[-1].end() :]
        purpose = _FOR.search(before[: nouns[-1].start()])
        if not (purpose and (_VALID.search(rest) or _COPULA.fullmatch(rest))):
            return False
        before = before[: purpose.start()] + rest
        nouns = list(_NOUN.finditer(before))
    if not nouns:
        return _THEN_PASSPORT.search(after) is not None
    holds = _HOLDS.search(before[: nouns[-1].start()])
    if holds and not _VALID.search(holds["link"]):
        return False
    gap = before[nouns[-1].end() :]
    if "(" not in gap or ")" in gap:
        for barrier in _BARRIER.finditer(gap):
            if not _VALID.search(gap, barrier.end()):
                return False
    return bool(_BARE.fullmatch(gap) or _VALID.search(gap) or _VALID.search(after[:25]))


def _named_above(segments: list[str], index: int) -> str:
    """The words that stand for the passport in a sentence without a name: a heading, or the sentence just before."""
    for back in range(index - 1, max(index - 4, -1), -1):
        nouns = list(_NOUN.finditer(segments[back]))
        if nouns:
            if _HEADING.fullmatch(segments[back]):
                return "passport "
            if nouns[-1]["passport"] and back == index - 1 and _VALID.search(segments[index]):
                return "passport "
            return ""
    return ""


def _is_withdrawn(segments: list[str], index: int) -> bool:
    """The sentence, or one beside it, denies the figure or gives the 6 months of the passport."""
    for near, segment in enumerate(segments):
        if abs(near - index) <= 1 and _DENIED.search(segment):
            return True
        for six in _SIX.finditer(segment):
            nouns = [bool(m["passport"]) for m in _NOUN.finditer(segment, 0, six.start())]
            if nouns[-1:] == [True]:
                return True
            # "... today 6 months are enough" names nothing and stands beside the sentence that it corrects.
            if not _NOUN.search(segment) and abs(near - index) <= 1:
                return True
    return False


def asks_old_passport_validity(text: str) -> bool:
    """True when the answer asks for a passport valid 18 or 30 months and does not withdraw it."""
    segments = _segments(text)
    for index, segment in enumerate(segments):
        for figure in _OLD.finditer(segment):
            before, after = segment[: figure.start()], segment[figure.end() :]
            if not _NOUN.search(segment):
                before = _named_above(segments, index) + before
            if _NOT.search(before.rpartition(",")[2]) or _NOT_VALIDITY.search(after):
                continue
            if _is_required(before, after, bool(figure["plus"])) and _is_the_passport(
                before, after
            ):
                if not _is_withdrawn(segments, index):
                    return True
    return False
