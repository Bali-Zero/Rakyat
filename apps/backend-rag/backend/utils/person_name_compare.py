"""Is a name read from a passport far from the name on a client record?

Pure and side-effect free: no I/O, no logging. The two names never leave this function.

The rule, in words. Accents are folded (NFKD, combining marks dropped), case is folded and every
character that is not a letter or a digit is a separator, so commas, hyphens, apostrophes and dots
vanish. Order is free. The pair is NOT far when every token of the SHORTER name is found, one to
one, in the longer one: an extra middle name or a single-name person never makes it far. A token
matches when it is equal, when one side is an initial of the other, within one edit when the longer
token has at least 6 letters, within two edits when it has at least 11 (small OCR spelling slips).

Known limit, by design: a record holding only the shared part of a name ("Ivanova") is "not far"
from a longer name that contains it ("Maria Ivanova").
"""

from __future__ import annotations

import re
import unicodedata


def _fold(name: str) -> list[str]:
    """Lower-case, accent-free tokens of a name; every non letter/digit is a separator."""
    stripped = "".join(
        c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)
    )
    return re.sub(r"[^a-z0-9]+", " ", stripped.casefold()).split()


def _edits(a: str, b: str, limit: int) -> int:
    """Levenshtein distance; returns ``limit + 1`` early when the lengths differ by more than limit."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _same_token(a: str, b: str) -> bool:
    if a == b:
        return True
    if len(a) == 1 or len(b) == 1:  # an initial matches a token that starts with it
        return a[0] == b[0]
    longest = max(len(a), len(b))
    allowed = 2 if longest >= 11 else 1 if longest >= 6 else 0
    return allowed > 0 and _edits(a, b, allowed) <= allowed


def names_far_apart(a: str | None, b: str | None) -> bool | None:
    """True when the two names are really different people, False when not, None when unknown.

    None means one name has no token after folding (empty, None, only punctuation): no comparison
    is possible.
    """
    ta, tb = _fold(a or ""), _fold(b or "")
    if not ta or not tb:
        return None
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    free = list(long_)
    # Containment, one to one: every token of the shorter name is in the longer. Equal words are
    # paired first and initials last, so an initial or a near spelling never takes the place of an
    # equal word and the order of the words does not matter.
    rest = []
    for token in short:
        if token in free:
            free.remove(token)
        else:
            rest.append(token)
    free.sort(key=len, reverse=True)
    for token in sorted(rest, key=len, reverse=True):
        for i, candidate in enumerate(free):
            if _same_token(token, candidate):
                del free[i]
                break
        else:
            return True
    return False
