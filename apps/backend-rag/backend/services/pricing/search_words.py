"""What clients say when the official list says something else, one service at a time.

"berapa harga tutup perusahaan?" found no row, because the list says "Dissolving Company" and "Close PMA Company".

Rules of this table, learned from a wider one that three reviews refused:
- a phrase names the service AND its object, side by side ("tutup PT", never "tutup");
- a word that says the question is about something else switches the phrases off, and the search answers as without them;
- the two rows are brothers with different prices, so a word that names the kind of company keeps the right one only;
- a question that holds no phrase of ours gets exactly the result it got before, order included.
"""

from __future__ import annotations

from collections.abc import Sequence

_CLOSE_A_COMPANY = (
    "tutup pt", "tutup perusahaan", "nutup pt", "nutup perusahaan", "menutup pt", "menutup perusahaan",
    "penutupan pt", "penutupan perusahaan", "pembubaran pt", "pembubaran perusahaan", "membubarkan pt",
    "membubarkan perusahaan", "bubarkan pt", "bubarkan perusahaan", "likuidasi pt", "likuidasi perusahaan",
    "close pt", "close my pt", "closing pt", "close company", "close a company", "close my company", "close our company",
    "close the company", "close down my company", "closing a company", "closing my company", "company closure",
    "dissolve a company", "dissolve my company", "dissolve pt", "dissolve my pt", "company dissolution",
    "liquidate a company", "liquidate my company", "liquidate pt", "liquidate my pt", "company liquidation",
)  # fmt: skip
# The question is about a thing of the company, or about another kind of entity, for which the list has no row.
_SOMETHING_ELSE = frozenset({
    "bank", "account", "accounts", "rekening", "trademark", "merek", "brand", "website", "cabang", "branch", "kantor",
    "office", "perorangan", "perseorangan", "cv", "yayasan", "koperasi", "firma",
})  # fmt: skip

# key of the row: (the phrases, the words that switch them off)
SEARCH_WORDS: dict[str, tuple[tuple[str, ...], frozenset[str]]] = {
    "Dissolving Company": (_CLOSE_A_COMPANY, _SOMETHING_ELSE | {"pma", "asing", "foreign"}),
    "Close PMA Company": (_CLOSE_A_COMPANY, _SOMETHING_ELSE | {"pmdn", "lokal", "local"}),
}


def asked_for(question: Sequence[str]) -> dict[str, str]:
    """The rows that the words of a question ask for by a phrase of ours: {key of the row: the phrase}."""
    text = f" {' '.join(question)} "
    found = {}
    for key, (phrases, others) in SEARCH_WORDS.items():
        phrase = next((phrase for phrase in phrases if f" {phrase} " in text), None)
        if phrase and others.isdisjoint(question):
            found[key] = phrase
    return found
