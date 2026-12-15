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
        "to": ("atau", "sampai", "sampai dengan", "hingga", "s/d"),
        "pre": ("antara",),
        "and": ("dan",),
        "units": ("tahun",),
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
        "to": ("или", "до"),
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
    rf"{_FIVE}(?:\s{{0,3}}[{_RANGE_SIGNS}]\s{{0,3}}|[\s‑-]{{1,3}}{_ALT['to']}[\s‑-]{{1,3}}){_TEN}"
    rf"|{_ALT['pre']}\s{{1,3}}{_FIVE}\s{{1,3}}{_ALT['and']}\s{{1,3}}{_TEN}",  # "between 5 and 10 years"
    re.IGNORECASE,
)

#: Names for which "5 or 10 years" is TRUE: the Golden Visa and its translations, the
#: E33A/B/C routes and the E28B/C/D/F/G routes (official sheets: "5 atau 10 tahun" /
#: "5 tahun dan 10 tahun"). The base E33 and the E33E get up to 5 years, extendable.
_CLEARED_NAMES = (
    r"Golden[\s‐‑-]+Visa|Visa\s+Emas|visto\s+d.oro|visa\s+dor[ée]|золот\w*\s+виз\w*|\bE28[B-DFG]\b"
)
#: Names the range is wrong for. "Casa Seconda", "второго дома" and the like included.
_GUILTY_NAMES = (
    r"\bE33[D-Z]?\b|Second[\s‐‑-]+Home|Rumah\s+Kedua|Silver\s+Hair|Cas[ae]\s+Second[ae]"
    r"|Second[ae]\s+Cas[ae]|втор(?:ой\s+дом|ого\s+дома)"
)
#: Not a grant: a ban, a deportation, a passport. Closed list, one word per language family.
_NOT_A_GRANT_WORDS = (
    r"\b(?:ban(?:s|ned)?|deport\w*|(?:di)?cekal\w*|divieto|passport\w*|paspor\w*|passaporto"
    r"|interdiction|passeport\w*|запрет\w*|паспорт\w*)\b"
)
_NAME_RE = re.compile(
    # a guilty name right after E33A|B|C belongs to that code: "E33A Visa Rumah Kedua Tenaga Ahli"
    rf"(?P<cleared>{_CLEARED_NAMES}|\bE33[A-C]\b(?:[\s:,‐‑–-]{{0,4}}(?:Visa\s+)?(?:{_GUILTY_NAMES}))?)"
    rf"|(?P<guilty>{_GUILTY_NAMES})|(?P<stop>{_NOT_A_GRANT_WORDS})",
    re.IGNORECASE,
)
_PROXIMITY_WINDOW = 300
_BOUNDARY_RE = re.compile(r"(?<!\d)\.(?!\d)|[!?;\n]")
#: "5 to 10 years in total" is the cumulative cap, not a grant.
_TOTAL_AFTER_RE = re.compile(
    r"[\s)\]*_]*(?:in\s+total|complessiv\w*|secara\s+total|au\s+total|в\s+общей)", re.IGNORECASE
)


@lru_cache(maxsize=1)
def _scan(text: str) -> tuple[list[int], tuple[re.Match[str], ...], list[int]]:
    """Names and not-a-grant words (with their starts) and the sentence ends of ``text``,
    found once per text in one pass each, so every later lookup is a bisect."""
    found = tuple(_NAME_RE.finditer(text))
    return [m.start() for m in found], found, [m.end() for m in _BOUNDARY_RE.finditer(text)]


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
    before = None  # the nearest name before the range
    j = bisect_left(starts, start) - 1
    while j >= 0 and found[j].end() > lo:
        word = found[j]
        if word.end() <= start:
            if word.start() >= sentence and word.lastgroup == "stop":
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
        for i in range(bisect_left(starts, sentence), len(found)):
            word = found[i]
            if word.start() >= last_char:
                break
            if word.lastgroup == "stop" or not (word.end() <= start or word.start() >= end):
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

    Limits (a miss, never a false block): a name farther than 300 characters; the
    article guard does not read negation ("not a 5-10 year visa" is flagged); a
    sentence where both names share one range ("both last 5 to 10 years") is judged
    by the nearest name; "plan to stay 5 to 10 years" has no name and is silent; only
    en, it, id, fr and ru words are known; the not-a-grant words (ban, deport*, cekal,
    divieto, passport, ...) count only in the sentence of the range, so a passport in a
    comma aside before it is not told apart; a heading
    ("E33 Second Home: cheaper than the Golden Visa. Duration: 5-10 years.") is not
    read: its range has no name of its own and the nearest one is the Golden Visa."""
    return [
        (m.start(), m.group(0))
        for m in _SECOND_HOME_DURATION_RE.finditer(text)
        if deciding_name(text, m.start(), m.end(), keep_old="nearest") == "guilty"
    ]
