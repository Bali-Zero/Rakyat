"""What a practice type answers to in a free-text note (V8a): one pure place, no I/O.

Kita matches the note against these terms in the browser; the note never reaches the backend.
"""

from __future__ import annotations

import re
import unicodedata

# The closed table: words that appear in notes and are not in the service name as a whole word.
# Words that fit many types (kitas, visa, passport, extension) are deliberately not here.
SUGGEST_ALIASES: dict[str, tuple[str, ...]] = {
    "other_epo": ("epo",),
    "tax_lkpm_yearly": ("lkpm",),
    "other_reset_molina": ("molina",),
}

# A note cannot propose the type it is in; a D12 stay is not extended, so ext_d12 is never proposed.
SUGGEST_EXCLUDED: frozenset[str] = frozenset({"other_custom", "open_inquiry", "ext_d12"})


def normalise(text: str | None) -> str:
    """Lowercase, fold accents, every run of non letters/digits becomes one space, trim."""
    folded = unicodedata.normalize("NFKD", (text or "").lower())
    kept = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return re.sub(r"[\W_]+", " ", kept).strip()


def match_terms(code: str, name: str | None, law_code: str | None) -> list[str]:
    """Terms of one service: its name, the law code of its active card of stage new, its aliases."""
    if code in SUGGEST_EXCLUDED:
        return []
    candidates = [normalise(name), normalise(law_code), *SUGGEST_ALIASES.get(code, ())]
    terms: list[str] = []
    for term in candidates:
        if term and term not in terms:
            terms.append(term)
    return terms
