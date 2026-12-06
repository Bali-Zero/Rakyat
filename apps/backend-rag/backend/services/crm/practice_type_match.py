"""What a practice type answers to in a free-text note (V8a): one pure place, no I/O.

Kita matches the note against these terms in the browser: matching sends no note text (Create still
sends the note as `notes`).
"""

from __future__ import annotations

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
    """NFKD, lowercase, drop every mark (category M), every run of characters that are not letters or
    numbers becomes one space, trim: Kita's `normalise` applies the same rule."""
    folded = unicodedata.normalize("NFKD", text or "").lower()
    kept = "".join(
        ch if unicodedata.category(ch)[0] in "LN" else " "
        for ch in folded
        if unicodedata.category(ch)[0] != "M"
    )
    return " ".join(kept.split())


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
