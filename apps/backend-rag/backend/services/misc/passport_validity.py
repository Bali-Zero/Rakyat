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
    r"paling\s+singkat\s+(?:12\s*\(dua\s+belas\)|18\s*\(delapan\s+belas\)|30\s*\(tiga\s+puluh\))\s+bulan\s+bagi\s+yang\s+akan\s+"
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


PASSPORT_VALIDITY_SOURCE = "Official Immigration rules on passport validity"

# What the official texts ask, by what the person is doing. Applying, and which stay can be converted: the page of every
# visa code (mirror of 2026-12-24). Extending a KITAS and converting: "Saat berada di Indonesia" on imigrasi.go.id.
# Extending a visa on arrival: the Ngurah Rai office. The last two were read on 2026-12-26.
_REQUIREMENT = (
    "Passport validity, the official requirement. "
    "To apply for a visa (the B1 visa on arrival, a C or D visit visa such as the C1 tourist visa, an E visa for a "
    "KITAS), a national passport must be valid for at least 6 months (Government Regulation 40/2023, articles 90 and "
    "103, and the official page of each visa). An emergency or temporary passport must be valid for 12 months for B1, "
    "B4, the C visas, D7, D12, D14, E31C and E31D. "
    "To extend a visa on arrival (B1, B4), the passport must be valid for more than 6 months (Ngurah Rai immigration "
    "office). For the extension of any other visit stay the official pages state no figure. "
    "To extend a KITAS, or to convert the stay of a C visa into a KITAS inside Indonesia, no new visa is applied for "
    "and the 6 months do not apply: the passport must still be valid, with no minimum number of months. With less "
    "than 6 months left it is accepted, once expired it is not. "
    "But the stay of a D visa, of a C7, C7A, C7B or C7C visa or of a visa-free entry cannot be converted: its holder "
    "applies for a new E visa, which asks for the 6 months. The stay of a visa on arrival is converted only through a "
    "bridging stay permit, for which they state no figure. On the stay of crew (C13) the official pages do not agree."
)

# "Passport" and a word of validity, in the languages the public visa chat answers. A month alone is not one: "how many
# months can I stay with an Indian passport" is another question.
_NAMES_PASSPORT = re.compile(
    r"\bpas+a?port|\bpaspor|\bpasaporte|\bpasseport|\breisepass|\b(?:mein|der|den|dem|ein)(?:em|en)? pass\b|"
    r"паспорт|护照|護照|パスポート|旅券|여권",
    re.IGNORECASE,
)
_NAMES_VALIDITY = re.compile(
    r"\b(?:in)?v[aá]lid|\bexpir|\bruns? out\b|\b(?:6|six)[ -]months? (?:on\b|passport)|\bremaining\b|\b(?:months?|time|days?|years?|be) left\b|"
    r"\bberlaku|\bmasa aktif|\bhabis\b|\bk[ae]d[ae]lu?warsa|\bscad|\bvaler|\bvenc|\bcaduc|\bvigen|\bvalable|\bpérim|"
    r"\bgültig|\babläuft|\bablaufen|\bläuft\b.{0,40}\bab\b|действ|срок|истек|годен|просроч|"
    r"有效|到期|过期|過期|效期|半年|有効|残存|期限|유효|만료",
    re.IGNORECASE,
)


def asks_passport_validity(question: str) -> bool:
    """True when the question names the passport and its validity."""
    return bool(_NAMES_PASSPORT.search(question) and _NAMES_VALIDITY.search(question))


def passport_validity_evidence() -> str:
    """The requirement as a source, only for a question that ``asks_passport_validity``.

    The public visa chat refused these questions: the passages it found did not state the figure (2026-12-25).
    The support judge still decides, and on any other question this text is not in front of it.
    """
    return _REQUIREMENT


def passport_validity_guidance() -> str:
    """The official requirement for the instructions, on every answer.

    It is not evidence there: the support judge and the evidence score read the chunks alone, and a line added to
    them on every question could make one answerable that the sources do not answer. In the instructions it can only
    correct an answer that was going out anyway.
    """
    return (
        f"\n\n{_REQUIREMENT} This prevails over every other text. A text that asks for a national passport valid 12, "
        "18 or 30 months is the rule before 4 August 2023: do not use it. For any other service, give a minimum "
        "passport validity only if a source in this package states it for that service. This paragraph is not "
        "evidence for any other point."
    )


# --- The last check: does an answer ASK FOR a passport valid 18 or 30 months? ----------------------------------------
# A closed grammar in Indonesian, English and Italian, not a list of the things that are not a passport: that list has
# no end. The figure belongs to the passport only when every word between the two is a word of validity from the small
# vocabulary below. One other word (a certificate, the company, "received"), a negation, a question or the 6 months, and
# the answer goes out. The old article is already out of the sources and the right figure is in the instructions: this
# is the last net, and a net that stops a right answer costs the client more than one that lets an old figure through.

_UNIT = r" ?(?:\([a-z ]{3,20}\) ?)?(?P<plus>\+)? ?-?(?:bulan|bln|months?|mesi)\b"
_OLD = re.compile(
    r"(?<![\w.,])(?:18|30|eighteen|thirty|delapan belas|tiga puluh|diciotto|trenta)" + _UNIT
)
# The figure of today, wherever it stands in the answer; without "months" only beside the old one: "the law asks for 6".
_SIX = re.compile(r"(?<![\w.,])(?:6|six|enam|sei)" + _UNIT)
_BARE_SIX = re.compile(r"(?<![\w.,])6\b(?![.,]?\d)(?!" + _UNIT.replace("?P<plus>", "") + ")")
# The 6 months of something else: "the last 6 months", "a 6-month visa", "bank statement 6 months".
_OTHER_SIX = re.compile(
    r"\b(?:last|past|ultimi|scorsi|(?:kitas|itas|visas?|visto|izin tinggal|permit|permesso|stay|soggiorno|contract|kontrak|"
    r"contratto|statements?|rekening koran|estratto conto)(?: (?:of|for|di|da|per|selama|untuk))?) ?$"
)
_OTHER_SIX_AFTER = re.compile(r"^ ?(?:terakhir|visa|kitas|stay|permit|contract|bank)\b")
_PASSPORT = re.compile(r"\b(?:paspor(?:nya|mu)?|passports?|passaport[oi])\b")

_VALIDITY = "valid validity validità valido valida validi berlaku berlakunya masa aktif active remaining left residua residuo sisa"
_LEAST = (
    "minimum minimal minimo minima min least almeno setidaknya sekurang-kurangnya singkat sedikit"
)
_ASKED = "must need needs required requires harus wajib perlu pastikan deve devono serve servono occorre valere"
_SMALL = (
    "should dovrebbe seharusnya "  # what one asks, and what one reads in a scan
    "a an the your our its all at for of with that which to be is are has have having still good and more than lebih dari oltre "
    "yang dan ya kak kakak anda kamu ibu bapak ini masih memiliki punya dengan untuk selama paling adalah semua "
    "il lo la le un una di del con che per da e è avere essere abbia sia tutte ancora "
    "page pages halaman pagine scan copy asli original colour color warna national kebangsaan nazionale"
)
_ALLOWED = frozenset(" ".join((_VALIDITY, _LEAST, _ASKED, _SMALL)).split()) | set('()[]:-–>≥"')
# Before the passport, in an entry of a list or a request.
_LIST = _ALLOWED | set(
    "you we documents document dokumen dokumennya syarat syaratnya documenti prepare siapkan kirim send please tolong mandaci "
    "inviaci kitas itas visa visto visit work investor".split()
)
_AFTER_COMMA = frozenset((*_VALIDITY.split(), *_ASKED.split()))
_VALID = re.compile(rf"\b(?:{'|'.join(_VALIDITY.split())})\b")
_TOKEN = re.compile(r"[\w'’-]*\w|[^\w\s]")

_MUST = re.compile(
    rf"\b(?:{'|'.join(_ASKED.split())}|has to|have to|make sure|ensure|assicurati|minimum (?:passport )?validity|validità minima|"
    r"minimal masa berlaku)\b"
)
_MINIMUM = re.compile(rf"\b(?:{'|'.join(_LEAST.split())})\b|[>≥]")
_LABEL = re.compile(
    r"(?:\b(?:validity|masa berlaku|validità)\b.*|^ (?:validity|masa berlaku) ?): ?$"
)
# What the client already has: "your passport is ...", "paspornya masih ...", "se ha ...", "... ok".
_HAS = re.compile(
    r"\b(?:has|have|is|are|will|if|once|still|already|ha|hanno|è|sono|sarà|avrà|se|quando|ancora|masih|nanti|kalau|kalo|jika|"
    r"bila|apabila|sudah)\b"
)
_FINE = re.compile(
    r"\b(?:ok|oke|okay|fine|good|perfect|received|thanks|already|aman|bagus|diterima|lengkap|sudah|makasih|posto|perfetto|"
    r"ottimo|bene|ricevut\w+|grazie|già)\b|[✅👍👌🙏🎉]"
)
_NOT = re.compile(
    r"\b(?:no|not|non|never|cannot|without|instead|tidak|bukan\w*|tak|nggak|enggak|gak|ga|tanpa|belum|senza|invece|anziché|"
    r"né|mai)\b|n['’]t\b"
)
_DENIED = re.compile(
    r"\b(?:no longer|outdated|abolish\w*|used to|wrong|incorrect|mistake|a myth|not true|old (?:rule|info\w*|text)|websites?|"
    r"online|previous\w*|earlier|formerly|in the past|replaced|disregard|ignore|correction|"
    r"(?:some|many|other) agen\w+|(?:before|until|since) (?:\w+ )?20\d\d|"
    r"aturan lama|info\w* lama|dihapus|diganti|diubah|sebelumnya|tadi|koreksi|abaikan|beberapa agen|agen lain|"
    r"tidak berlaku lagi|tidak benar|sudah tidak|salah|keliru|sebelum 20\d\d|"
    r"vecchi[ao]|abolit\w+|superat\w+|sostituit\w+|cambiat\w+|precedent\w+|in precedenza|in passato|correggo|correzione|"
    r"ignor\w+|sbagli\w+|falso|non è vero|non più|fino al 20\d\d|una volta|(?:alcune|molte|altre) agenzie|siti)\b|"
    r"^\W*(?:no\b|dulu)"
)
# "This is not correct", "Itu tidak benar", "Non è così": a sentence that denies the one beside it.
_DENIES = re.compile(
    r"^\W*(?:\w+ ){0,2}(?:this|that|it|itu|ini|quest[oa]|quell[oa]|ciò|non|tidak|bukan)\b"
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
            r"\b(?:not?|tidak boleh|tidak|non) (?:less than|kurang dari|meno di|inferiore a)\b"
        ),
        "minimum",
    ),
    (re.compile(r"\byang (?:sah dan )?masih berlaku\b"), "yang berlaku"),
    (re.compile(r"\bnon deve scadere (?:prima di|entro)\b"), "deve valere"),
    # The purpose is not the thing: "the passport for a one-year KITAS must ...", "la validità ... per il KITAS è ...".
    (
        re.compile(
            r"(?<=[\w)]) (?:for|untuk|bagi|per) (?:[\w'’-]+ ){0,3}?(?:kitas|itas|visa|visto)"
            r"(?= (?:must|should|needs?|has to|is|harus|wajib|adalah|min|deve|è)\b)"
        ),
        "",
    ),
]
_SEGMENT = re.compile(r"([\n;!?]|\.(?=\s|$))")
# "a visa in the passport", "la copia del passaporto", "grazie del passaporto": the passport is not what is measured.
_INSIDE = re.compile(
    r"\b(?:in|on|of|to|with|di|pada|dalam|dengan|del|dei|sul|nel|al|col|con) (?:(?:your|the|il|tuo|suo) ){0,2}$"
)
_VALIDITY_OF = re.compile(
    r"\b(?:validity|validità|masa berlaku)(?: \w+)? \w+ (?:(?:your|the|il|tuo|suo) ){0,2}$"
)
_THEN_PASSPORT = re.compile(
    r"^ ?(?:of |di )?(?:(?:passport|remaining|left|residui)? ?(?:validity|validità|masa berlaku|remaining|left|residui)) "
    r"(?:(?:on|in|of|for|sul|del|nel|per|pada|untuk|di) (?:(?:your|the|il|tuo|suo|un) ){0,2}"
    r"(?:paspor(?:nya)?|passports?|passaporto)|is|are)\b"
)
_ON_PASSPORT = re.compile(
    r"^ (?:on|pada|sul) (?:(?:your|the|tuo|suo) )?(?:paspor(?:nya)?|passports?|passaporto)\b"
)
_HEADING = re.compile(
    r"\W*(?:your |the |il |scan )?(?:paspor(?:nya)?|passports?|passaporto)(?: validity)?\W*"
)


def _segments(text: str) -> list[str]:
    """The sentences and lines of an answer. A question asks the client and requires nothing: it is left empty."""
    plain = text.lower()
    for pattern, same in _SAME:
        plain = pattern.sub(same, plain)
    parts = _SEGMENT.split(plain)
    ends = [*parts[1::2], ""]
    return [
        "" if end == "?" else part
        for part, end in zip(parts[::2], ends, strict=True)
        if part.strip()
    ]


def _only(words: frozenset[str] | set[str], text: str) -> bool:
    tokens = _TOKEN.findall(text)
    return all(
        token in words
        or (token == "," and tokens[at + 1 : at + 2] and tokens[at + 1] in _AFTER_COMMA)
        for at, token in enumerate(tokens)
    )


def _asks(lead: str, gap: str, figure: re.Match[str], tail: str) -> bool:
    """``lead`` passport ``gap`` figure ``tail``: does the sentence ask for it, and not describe what the client has?"""
    said = f"{lead} {gap}"
    if _NOT.search(said) or _NOT.search(tail):
        return False
    if not _VALID.search(said) and not _VALID.search(tail[:20]):
        # No word of validity: only an entry that says nothing else, "Passport: min 18 months", "your passport needs ...".
        if not (_only(_LIST, lead) and _only(_LIST, re.split(r"[,:]", tail)[0])):
            return False
    if _MUST.search(said):
        return True
    asked = figure["plus"] or _MINIMUM.search(said) or _LABEL.search(f"{lead} passport{gap}")
    return bool(asked) and not _HAS.search(said) and not _FINE.search(tail) and _only(_LIST, lead)


def _of_the_passport(segments: list[str], index: int, figure: re.Match[str]) -> bool:
    segment = segments[index]
    before, tail = segment[: figure.start()], segment[figure.end() :]
    named = list(_PASSPORT.finditer(before))
    if named:
        lead = re.split(r"[,:(]", before[: named[-1].start()])[-1]
        gap = before[named[-1].end() :]
        if _INSIDE.search(lead) and not _VALIDITY_OF.search(lead):
            return False
        return _only(_ALLOWED, gap) and _asks(lead, gap, figure, tail)
    lead = re.split(r"[,:(]", before)[-1]
    if _THEN_PASSPORT.search(tail) or (_VALID.search(lead) and _ON_PASSPORT.search(tail)):
        return _asks(lead, "", figure, tail)
    # A heading "Passport" and its entries.
    above = next(
        (s for s in reversed(segments[max(index - 3, 0) : index]) if _PASSPORT.search(s)), ""
    )
    return (
        bool(_HEADING.fullmatch(above))
        and _only(_ALLOWED, before)
        and _asks("", before, figure, tail)
    )


def _is_withdrawn(segments: list[str], index: int) -> bool:
    """The answer gives the 6 months of today, or a sentence beside the old figure denies it or calls it past."""
    for near, segment in enumerate(segments):
        beside = abs(near - index) <= 1
        if beside and (_DENIED.search(segment) or _BARE_SIX.search(segment)):
            return True
        if beside and near != index and _DENIES.search(segment) and _NOT.search(segment):
            return True
        for six in _SIX.finditer(segment):
            before, after = segment[: six.start()], segment[six.end() :]
            if not _OTHER_SIX.search(before) and not _OTHER_SIX_AFTER.search(after):
                return True
    return False


def asks_old_passport_validity(text: str) -> bool:
    """True when the answer asks for a passport valid 18 or 30 months and does not withdraw it."""
    segments = _segments(text)
    return any(
        _of_the_passport(segments, index, figure) and not _is_withdrawn(segments, index)
        for index, segment in enumerate(segments)
        for figure in _OLD.finditer(segment)
    )
