"""What clients say when the official list says something else, one service at a time: the closing of a company and the
opening of a PT PMA.

"berapa harga tutup perusahaan?" found no row, because the list says "Dissolving Company" and "Close PMA Company".

Rules of this table, learned from a wider one that three reviews refused:
- a phrase names the service AND its object, side by side in the question as the client wrote it ("tutup PT", never
  "tutup");
- a word that says the question is about something else switches the phrases off, also with an ending ("perorangannya");
- the two rows have different prices. The kind of company keeps one of them only where it stands right after the phrase
  ("tutup PT PMA") and the question names no other kind. "PT non PMA", "a PT with foreign staff", "close this PT and open
  a PMA" get both rows, and each row carries what the list says about it;
- a phrase only adds its rows, where the list has them. Nothing moves, and a question without a phrase gets the answer
  it got before;
- the opening of a PT PMA has one row only ("New Company (PT PMA)"), and the list has no row for a PT PMDN, a CV or a
  one-person company: a word for another kind of company, a negation ("non PMA", "bukan", "without"), a word for the
  closing or for a sibling service (a change of the deed, a bank account, a virtual office, a licence) switches the opening
  phrases off, as a whole word (with an ending): "merek" does, "mereka" does not;
- a question that holds a phrase for the closing keeps the answer that the closing gives, whatever else it asks.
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
# The question is about a thing of the company, or about another kind of entity, for which the list has no row, or it asks
# the price of something else that comes with the closing.
_SOMETHING_ELSE = (
    "bank", "account", "rekening", "trademark", "merek", "brand", "website", "cabang", "branch", "office",
    "perorangan", "perseorangan", "cv", "yayasan", "koperasi", "firma",
    "spt", "pesangon", "severance", "denda", "penalt",
)  # fmt: skip
# key of the row: the words for its kind of company
_KINDS = {
    "Dissolving Company": ("pmdn", "lokal", "local"),
    "Close PMA Company": ("pma", "asing", "foreign"),
}
_NEW_PMA = "New Company (PT PMA)"
# service AND object, side by side: "buat PT", never "buat"
_OPEN_A_PT = (
    "pendirian pt", "pendirian perusahaan", "mendirikan pt", "mendirikan perusahaan", "dirikan pt", "dirikan perusahaan",
    "membuat pt", "membuat perusahaan", "buat pt", "buat perusahaan", "bikin pt", "bikin perusahaan", "pembuatan pt",
    "pembuatan perusahaan", "buka pt", "membuka pt", "buka perusahaan", "membuka perusahaan",
    "set up a pt", "set up my pt", "set up a company", "set up my company", "set up a foreign company",
    "setting up a company", "setting up a pt", "setting up a foreign company", "open a pt", "open a company",
    "open a foreign company", "open a foreign owned company", "open a foreign-owned company", "start a company",
    "start a pt", "register a pt", "register a company", "incorporate a pt", "incorporate a company",
    "company formation", "company incorporation", "company setup", "form a company", "pt formation", "pt incorporation",
    "pt setup",
)  # fmt: skip
# Whole words, with or without an ending. They switch the opening phrases off: the closing, another kind of company
# (the list has no row for it), a negation ("non PMA"), a thing of the company or a sibling service of the list.
_NOT_AN_OPENING = (
    "tutup", "nutup", "menutup", "penutupan", "bubar", "bubarkan", "membubarkan", "pembubaran", "likuidasi", "close",
    "closing", "closure", "dissolve", "dissolution", "liquidate", "liquidation",
    "pmdn", "lokal", "local", "domestic", "cv", "perorangan", "perseorangan", "firma", "yayasan", "koperasi",
    "non", "bukan", "tanpa", "tidak", "not", "without", "no",
    "bank", "account", "rekening", "trademark", "merek", "brand", "website", "cabang", "branch", "office", "kantor",
    "virtual", "spt", "lkpm", "pajak", "tax", "pesangon", "severance", "denda", "penalt", "penalty",
    "ubah", "mengubah", "perubahan", "ganti", "mengganti", "change", "amend", "amendment", "direktur", "director",
    "alamat", "address", "izin", "license", "licence", "lisensi", "alkohol", "alcohol", "halal", "slhs",
)  # fmt: skip
_ENDINGS = ("", "nya", "s", "es", "d", "ed")
# "buat" is "make" and, when people chat, also "for": "jasa pembukuan buat perusahaan" asks for bookkeeping. It counts as
# "make" at the start of the question or right after one of these words.
_BEFORE_MAKE = frozenset(
    "akan bantu berapa biaya biayanya cara harga harganya ingin kalau kalo mau minta mo ongkos pengen pengin pingin proses "
    "rencana tarif tolong total".split()
)  # fmt: skip


def _is_not_an_opening(word: str) -> bool:
    return any(word == base + end for base in _NOT_AN_OPENING for end in _ENDINGS)


def _opening(question: Sequence[str]) -> dict[str, str]:
    if any(_is_not_an_opening(word) for word in question):
        return {}
    kept = [
        "for" if word == "buat" and i and question[i - 1] not in _BEFORE_MAKE else word
        for i, word in enumerate(question)
    ]
    text = f" {' '.join(kept)} "
    found = [p for p in _OPEN_A_PT if f" {p} " in text]
    return {_NEW_PMA: found[0]} if found else {}


def asked_for(question: Sequence[str]) -> dict[str, str]:
    """The rows that the words of a question ask for by a phrase of ours: {key of the row: the phrase}."""
    if not any(f" {p} " in f" {' '.join(question)} " for p in _CLOSE_A_COMPANY):
        return _opening(question)
    return _closing(question)


def _closing(question: Sequence[str]) -> dict[str, str]:
    if any(word.startswith(_SOMETHING_ELSE) for word in question):
        return {}
    text = f" {' '.join(question)} "
    # (the phrase, what follows it) for each place where the question holds one
    places = [(p, after) for p in _CLOSE_A_COMPANY for after in text.split(f" {p} ")[1:]]
    if not places:
        return {}
    keys = list(_KINDS)
    for key, kind in _KINDS.items():
        others = tuple(word for other, words in _KINDS.items() if other != key for word in words)
        if all(after.startswith(kind) for _p, after in places) and not any(
            w.startswith(others) for w in question
        ):
            keys = [key]
    return dict.fromkeys(keys, places[0][0])
