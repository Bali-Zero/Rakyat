"""E33 Second Home "5-10 years" nearest-predicate rule, shared by CI and publish.

The rule below moved VERBATIM from ``tests/services/visa_check/test_e33_forbidden_claims.py``;
that test re-imports these same objects, so the corpus scan in CI and the publish-time
content guard (``backend.services.content_guards``) can never disagree. Stdlib only.
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from functools import lru_cache

# --- Second-Home-predicated "5-10 years" over apps/mouth/src/content ---
#
# S13-510: base E33 is a 5-year first grant with a cumulative cap under
# Permenkumham 22/2023 Pasal 113 (first grant >=5y -> 10y cumulative) — two
# facts, never one bare "5-10 years" range. But the Golden Visa genuinely IS
# a 5-10 year product, and "5-10 Days" appears for unrelated document-prep
# timelines. A bare substring/whole-sentence scan over-matches the Golden
# Visa content (guard family #3, cicatrix-superscar.md) — instead this
# classifies each match by its NEAREST visa-name predicate (within a ±300
# char window, either direction, mirroring the sentence-scoped census that
# found this defect), never by "does the term appear anywhere in the
# sentence/file".

_SECOND_HOME_DURATION_VOCABULARY: dict[str, dict[str, tuple[str, ...]]] = {
    # language: five, ten, "to" words, "between ... and" prefix and conjunction, year units.
    # The languages are merged into ONE alternation (a mixed sentence is read too).
    "en": {
        "five": ("five",),
        "ten": ("ten",),
        "to": ("or", "to", "through"),
        "pre": ("between",),
        "and": ("and",),
        "units": ("year", "years", "yr", "yrs"),
    },
    "it": {
        "five": ("cinque",),
        "ten": ("dieci",),
        "to": ("o", "a", "ai", "oppure"),
        "pre": ("tra", "fra"),
        "and": ("e",),
        "units": ("anno", "anni"),
    },
    "id": {
        "five": ("lima",),
        "ten": ("sepuluh",),
        "to": ("atau", "sampai", "sampai dengan", "hingga", "s/d", "s.d."),
        "pre": ("antara",),
        "and": ("dan",),
        "units": ("tahun", "thn"),
    },
    "fr": {
        "five": ("cinq",),
        "ten": ("dix",),
        "to": ("ou", "à"),
        "pre": ("entre",),
        "and": ("et",),
        "units": ("an", "ans", "année", "années"),
    },
    "ru": {
        "five": ("пять", "пяти"),
        "ten": ("десять", "десяти"),
        "to": ("или", "либо", "до"),
        "pre": ("между",),
        "and": ("и",),
        "units": ("год", "года", "лет"),
    },
}
#: Hyphen, non-breaking hyphen, figure/en/em dash, minus sign, slash.
_RANGE_SIGNS = "-‐‑‒–—−/"


#: Each vocabulary key, every language, as one alternation (longest word first).
_ALT = {
    key: "(?:"
    + "|".join(
        re.escape(word).replace(r"\ ", r"\s+")
        for word in sorted(
            {w for lang in _SECOND_HOME_DURATION_VOCABULARY.values() for w in lang[key]},
            key=len,
            reverse=True,
        )
    )
    + ")"
    for key in ("five", "ten", "to", "pre", "and", "units")
}


# Every quantifier is bounded, so a 200 kB run of digits, spaces or marks costs a
# constant per position. "Not a longer number": 15-10 and 2.5-10 are not 5-10.
_MARK = r"[*_]{0,4}"
_PAREN = r"(?:\s{0,2}\(\s{0,2}[^\W\d_]{2,12}\s{0,2}\))?"  # "5 (lima)"
_UNIT = rf"(?:\s?[-‑]\s?|\s{{0,3}}){_ALT['units']}\b"  # "10 years", "10-year", "10yrs"
_FIVE = (
    rf"{_MARK}(?<![^\W_])(?<!\d[.,])(?:5(?!\d)|{_ALT['five']}){_MARK}{_PAREN}(?:{_UNIT})?{_MARK}"
)
_TEN = rf"{_MARK}(?<![^\W_])(?:10(?!\d)|{_ALT['ten']}){_MARK}{_PAREN}{_UNIT}"
_SECOND_HOME_DURATION_RE = re.compile(
    rf"{_FIVE}(?:\s{{0,8}}[{_RANGE_SIGNS}]\s{{0,8}}|[\s‑-]{{1,3}}{_ALT['to']}[\s‑-]{{1,3}}){_TEN}"
    rf"|{_ALT['pre']}\s{{1,3}}(?:i\s+)?{_FIVE}\s{{1,3}}{_ALT['and']}\s{{1,3}}(?:i\s+)?{_TEN}",  # "between 5 and 10 years", "tra i 5 e i 10 anni"
    re.IGNORECASE,
)

#: Names for which "5 or 10 years" is TRUE: the Golden Visa and its translations, the
#: E33A/B/C routes and the E28B/C/D/F/G routes (official sheets: "5 atau 10 tahun" /
#: "5 tahun dan 10 tahun"). The base E33 and the E33E get up to 5 years, extendable.
_CLEARED_NAMES = r"Golden[\s‐‑-]+Visa|Visa\s+Emas|visto\s+d.oro|visa\s+dor[ée]|visa\s+d.or\b|\bзолот\w*\s+виз\w*|\bE28[B-DFG]\b"
#: Names the range is wrong for. "Casa Seconda", "второго дома" and the like included.
_GUILTY_NAMES = (
    r"\bE33[D-Z]?\b|Second[\s‐‑-]+Home|Rumah\s+Kedua|Silver\s+Hair|Cas[ae]\s+Second[ae]"
    r"|Second[ae]\s+Cas[ae]|втор(?:ой\s+дом|ого\s+дома)"
)
#: Not a grant. Closed list. The group says WHOM the range belongs to: a ban (or a deportation),
#: an age, a time horizon, or something else (passport, lease, loan).
_NOT_A_GRANT_WORDS = (
    r"\b(?:(?P<ban>ban(?:s|ned)?|(?:di)?deport\w*|(?:di|pen)?cekal\w*|divieto|interdiction|запрет\w*)"
    # "Lanjut Usia" is the name of the E33E, not an age
    r"|(?P<age>(?<!lanjut )(?:aged?|(?:ber)?usia|età|âg(?:e|é|ée)s?|возраст\w*))"
    r"|(?P<hz>next|horizon|prossimi|orizzonte|ближайш\w*|горизонт\w*)"
    r"|passport\w*|paspor\w*|passaporto|passeport\w*|паспорт\w*"
    r"|leases?|loans?|affitto|prestito|sewa|pinjaman|bail|prêt|аренд\w*|кредит\w*)\b"
)
_NAME_RE = re.compile(
    # a guilty name right after E33A|B|C belongs to that code: "E33A Visa Rumah Kedua Tenaga Ahli"
    rf"(?P<cleared>{_CLEARED_NAMES}|\bE33[A-C]\b(?:[\s:,(|–—-]{{0,4}}(?:(?:the|adalah)\s+)?(?:Visa\s+)?(?:{_GUILTY_NAMES}))?)"
    rf"|(?P<guilty>{_GUILTY_NAMES})|(?P<stop>{_NOT_A_GRANT_WORDS})",
    re.IGNORECASE,
)
_PROXIMITY_WINDOW = 300
#: A not-a-grant word governs the range only when nothing but these connectors (five at most) stands
#: between them: "a ban of 5 to 10 years", "a passport valid for 5 to 10 years". A digit, a comma or
#: any other word ("aged 55 gives", "a passport valid but lasts") is another clause, and the old
#: verdict (flagged) stands.
_CONNECTORS = (
    r"of|for|with|an?|the|terms?|period|validity|valid|duration|at\s+least|from|up\s+to"
    r"|di|per|della\s+durata|valid[ao]|almeno|da"
    r"|selama|dengan|masa|jangka\s+waktu|yang(?:\s+masih)?\s+berlaku|minimal"
    r"|de|pour|d['’]une\s+durée|valable|au\s+moins"
    r"|на|сроком|срок|действительный|от"
)
_GOVERNS_RE = re.compile(rf"(?:\s*(?:{_CONNECTORS})\b){{0,5}}\s*", re.IGNORECASE)
#: A ban lasts: the same connectors plus a lasting verb, its modal and a relative pronoun ("a ban that
#: can last 5 to 10 years", "il divieto dura", "pencekalan berlaku"). Not for a passport, a lease, a loan.
_LASTING = (
    r"that|which|che|yang|qui|lasts?|runs?|is|are|can|may|be|dura(?:re)?|può"
    r"|berlaku|berlangsung|dapat|bisa|dure|durer|peut|длится|действует|может|действовать"
    # what the ban is a ban of: "a re-entry ban", "divieto di reingresso", "запрет на въезд"
    r"|d['’]|re-?entry|entry|reingresso|ingresso|rientro|retour|territoire|entrée|въезд|повторный|masuk"
)
_BAN_GOVERNS_RE = re.compile(rf"(?:\s*(?:{_CONNECTORS}|{_LASTING})\b){{0,5}}\s*", re.IGNORECASE)
#: An age governs the range only as the age itself ("aged 5 to 10 years", "di età 5-10 anni",
#: "âgés de 5 à 10 ans"), never through "with a validity of".
_AGE_GOVERNS_RE = re.compile(r"\s*(?:(?:of|de|di|d['’]|от)\s*)?", re.IGNORECASE)
#: A name after the range, past one of these (";" is a sentence end already), is another clause: "The Golden Visa lasts 5 to 10
#: years, the Second Home up to 5".
_SPLIT_RE = re.compile(
    r"[,|/]|\b(?:while|whereas|mentre|sedangkan|tandis\s+que|тогда\s+как)\b", re.IGNORECASE
)
# a full stop of "No. 37" or "s.d." (or a decimal) does not end a sentence
_BOUNDARY_RE = re.compile(r"(?<!\d)(?<!\bno)(?<!\bs\.d)(?<!\bs)\.(?!\d)|[!?;\n]", re.IGNORECASE)
#: "5 to 10 years in total" is the cumulative cap, not a grant.
_TOTAL_AFTER_RE = re.compile(
    r"[\s)\]*_]{0,8}(?:in\s+totale?(?!\s*\w)|complessiv\w*|secara\s+total|au\s+total|в\s+общей)",
    re.IGNORECASE,  # "in total freedom" is not the cap
)
#: "5 to 10 years ahead": a horizon, unless an E33 name stands before it in its sentence.
_HORIZON_AFTER_RE = re.compile(
    r"[\s)\]*_]{0,8}(?:horizon\w*|orizzonte|горизонт\w*|ke\s+depan|mendatang)\b", re.IGNORECASE
)


@lru_cache(maxsize=1)
def _scan(text: str) -> tuple[list[int], tuple[re.Match[str], ...], list[int]]:
    """Names and not-a-grant words (with their starts) and the sentence ends of ``text``,
    found once per text in one pass each, so every later lookup is a bisect."""
    found = tuple(_NAME_RE.finditer(text))
    return [m.start() for m in found], found, [m.end() for m in _BOUNDARY_RE.finditer(text)]


def _guilty_before(found: tuple[re.Match[str], ...], index: int, sentence: int) -> bool:
    """Is an E33 name among ``found[:index]``, in the sentence that begins at ``sentence``?"""
    for i in range(index - 1, -1, -1):
        if found[i].start() < sentence:
            return False
        if found[i].lastgroup == "guilty":
            return True
    return False


def _governs(text: str, word: re.Match[str], start: int) -> bool:
    """Does the not-a-grant ``word`` own the range that begins at ``start``?"""
    if word.group("age"):
        return bool(_AGE_GOVERNS_RE.fullmatch(text, word.end(), start))
    pattern = _BAN_GOVERNS_RE if word.group("ban") else _GOVERNS_RE
    return bool(pattern.fullmatch(text, word.end(), start))


def deciding_name(text: str, start: int, end: int, keep_old: str | None = None) -> str | None:
    """Which name decides the range at ``text[start:end]``: ``"guilty"`` (an E33 name),
    ``"cleared"`` (a name the range is true for, or the range is not a grant) or None
    (no name within the window). The nearest name BEFORE the range in its sentence
    decides; with none there, the nearest within ``_PROXIMITY_WINDOW`` either side. Every walk is bounded
    by the window.

    ``keep_old`` is for a reader that flagged the range before this rule existed, so a
    cleared NAME is believed only when no guilty name in the sentence of the range
    overrules it: ``"any"`` (the old runtime pattern, which had no exceptions) flags the
    range if any guilty name is in the sentence ("Compared with the Golden Visa, you get
    5-10 years with the Second Home" keeps its verdict); ``"nearest"`` (the article rule
    of main) flags it if the nearest name of the sentence, either side, is guilty. A ban, a
    passport or "in total" clears the range whatever the names."""
    lo = max(0, start - _PROXIMITY_WINDOW)
    starts, found, sentence_ends = _scan(text)
    last = bisect_right(sentence_ends, start) - 1
    sentence = max(lo, sentence_ends[last]) if last >= 0 else lo
    if _TOTAL_AFTER_RE.match(text, end):
        return "cleared"
    if _HORIZON_AFTER_RE.match(text, end) and not _guilty_before(
        found, bisect_left(starts, start), sentence
    ):
        return "cleared"
    before = None  # the nearest name before the range
    j = bisect_left(starts, start) - 1
    while j >= 0 and found[j].end() > lo:
        word = found[j]
        if word.end() <= start:
            if (
                word.lastgroup == "stop"
                and before is None
                and word.start() >= sentence
                and _governs(text, word, start)
                and not (word.group("hz") and _guilty_before(found, j, sentence))
            ):
                return "cleared"
            if before is None and word.lastgroup != "stop":
                before = word
        j -= 1
    verdict = None
    if before and before.start() >= sentence:
        verdict = before.lastgroup
    else:
        k = bisect_left(starts, end)
        while (  # a passport right after the range must not hide the name that follows it
            k < len(found) and found[k].lastgroup == "stop" and starts[k] - end <= _PROXIMITY_WINDOW
        ):
            k += 1
        after = found[k] if k < len(found) and found[k].lastgroup != "stop" else None
        # a name in a LATER sentence does not outweigh a name before the range: a stored answer
        # "(E28G) ... invest for stays of 5 or 10 years. ### Next: E33G" is the E28G's range
        if after and before:
            gap = bisect_right(sentence_ends, end)
            if gap < len(sentence_ends) and sentence_ends[gap] <= after.start():
                after = None
        near = [
            (distance, name.lastgroup != "guilty", name)
            for name, distance in (
                (before, start - before.end() if before else 0),
                (after, after.start() - end if after else 0),
            )
            if name and distance <= _PROXIMITY_WINDOW
        ]
        verdict = min(near, key=lambda c: c[:2])[2].lastgroup if near else None
    if keep_old and verdict == "cleared":
        gap = bisect_right(sentence_ends, end)
        last_char = min(
            sentence_ends[gap] if gap < len(sentence_ends) else len(text), end + _PROXIMITY_WINDOW
        )
        best, named = None, False
        cleared_before = bool(
            before and before.start() >= sentence and before.lastgroup == "cleared"
        )
        for i in range(bisect_left(starts, sentence), len(found)):
            word = found[i]
            if word.start() >= last_char:
                break
            if word.lastgroup == "stop" or not (word.end() <= start or word.start() >= end):
                continue
            if cleared_before and word.start() >= end and _SPLIT_RE.search(text, end, word.start()):
                continue
            named = named or word.lastgroup == "cleared"
            distance = start - word.end() if word.end() <= start else word.start() - end
            if keep_old == "any" and word.lastgroup == "guilty":
                return "guilty"
            best = min(
                best or (distance, True, ""), (distance, word.lastgroup != "guilty", word.lastgroup)
            )
        if (best and best[2] == "guilty") or (keep_old == "any" and not named):
            return "guilty"  # "any": a cleared name of ANOTHER sentence is not a reason
    return verdict


def _find_second_home_predicated_5_10_offenders(text: str) -> list[tuple[int, str]]:
    """Flag a 5-to-10-year range when ``deciding_name`` says "guilty". A range with
    no name within the window (blacklist bans, KITAP renewal, "5-10 days") is never
    flagged.

    Limits, both ways. It MISSES: a name farther than 300 characters; a flat "valid for
    10 years" or "up to 10 years" (only a range of 5 and 10 is read); a range cleared by a
    ban, deportation, passport, lease, loan or age word, or by "in total"; a heading whose
    range sits in its own sentence beside no name ("Second Home visa: cheaper than the E28C.
    Duration: 5-10 years" is read for the E28C); a cleared name before the range with the
    Second Home only after a comma ("The Golden Visa lasts 5 to 10 years, the Second Home
    gets 5-10 too"); "plan to stay 5 to 10 years" (no name); words of other languages than
    en, it, id, fr, ru. It BLOCKS a true text: any denial or question ("it is not a 5-10
    year visa", "is it 5 to 10 years?"), because negation is not read at publish time; a
    sentence where both names share one range, judged by the nearest name ("The Second
    Home visa is great and lasts 5 to 10 years, like the Golden Visa"); a list of visa
    categories read beside an E33 name; a time horizon of the owner, not of the visa ("Owners
    of a Second Home visa often rent a villa for 5 to 10 years"). A ban, passport, lease, loan, age or
    horizon word clears only when it GOVERNS the range, and who it governs it for depends on the word.
    Passport, lease and loan: five connectors at most ("of", "valid for", "della durata di", "yang
    berlaku selama", "valable pour", "сроком"...) between them. A ban or deportation: the same
    connectors plus a lasting verb, its modal, a relative pronoun and what the ban is of ("a
    re-entry ban that can last 5 to 10 years", "il divieto dura", "запрет на въезд длится"); but
    "ban-free and lasts 5-10 years" or an E33 name between them stays flagged. An age: only the
    age itself ("aged 5 to 10 years", "berusia 5-10 tahun", "di età 5-10 anni", "âgés de 5 à 10
    ans"), never through "with a validity of", and "Lanjut Usia" (the E33E) is a name, not an age.
    A time horizon ("next", "prossimi", "ke depan", "mendatang", "horizon"): only when NO E33 name
    stands before it in its sentence ("Over the next 5 to 10 years the Second Home visa will grow"
    is silent, "The Second Home visa lets you stay for the next 5-10 years" is flagged). Anything
    else stays flagged, as on main. Limits: a true horizon after a name ("Demand for the Second
    Home visa will grow over the next 5 to 10 years") and the owner's own ("Owners of a Second
    Home visa often rent a villa for 5 to 10 years") are blocked; a lasting verb after a passport,
    lease or loan ("a loan can last 5-10 years") is blocked; a ban sentence with a word outside
    the closed lists ("a ban of any kind lasts 5-10 years") is blocked."""

    return [
        (m.start(), m.group(0))
        for m in _SECOND_HOME_DURATION_RE.finditer(text)
        if deciding_name(text, m.start(), m.end(), keep_old="nearest") == "guilty"
    ]
