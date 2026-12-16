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
- the opening of a PT PMA has one row only ("New Company (PT PMA)") and the list has no row for another new company. A list
  of words that switch the phrases off never ends (bookkeeping, "dalam negeri", "after"), so here it is the other way
  round: a phrase counts only in a question with a word for the price, when every other word is in a short list of harmless
  ones (price, person, greeting, place, the PMA kind). One unknown word, and the question gets the answer it got before;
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
    "open a foreign company", "open a foreign owned company", "start a company",
    "start a pt", "register a pt", "register a company", "incorporate a pt", "incorporate a company",
    "company formation", "company incorporation", "company setup", "form a company", "pt formation", "pt incorporation",
    "pt setup",
)  # fmt: skip
# The words that may stand beside an opening phrase. Any other word switches it off. "modal" (capital) and "need" are not
# here: "berapa modal pendirian perusahaan?" and "how much do I need" ask for the money to put in, not for our price.
_BESIDE_AN_OPENING = frozenset(
    # the price
    "harga harganya biaya biayanya berapa brp ongkos tarif total jasa fee estimasi kisaran proses cara price prices pricing "
    "cost costs much how what s is are the a an for of to in it does do as "
    # the person and the wish
    "saya aku kami kita i we you your my me mau ingin pengen pengin pingin mo minta tolong bantu bisa apakah boleh tanya "
    "info tahu tau kalau kalo jika untuk akan rencana langsung mereka want would like can could will charge please help know if "
    "halo hai hi hello selamat pagi siang sore malam kak min admin pak bapak bu ibu mas mbak dong ya sih nih terima kasih "
    "thanks thank good morning afternoon evening "
    # the kind of company of the row, and the place
    "pt pma perusahaan company asing foreign foreigner foreigners owned baru new "
    "di bali indonesia jakarta lombok denpasar canggu ubud sanur kuta seminyak here".split()
)  # fmt: skip
# The question asks for a price: "can I open a company in Bali?" and "cara buka PT" do not.
_PRICE = frozenset(
    "harga harganya biaya biayanya berapa brp ongkos tarif fee price prices pricing cost costs much".split()
)
# "buat" is "make" and, when people chat, also "for": "berapa harganya ya buat perusahaan?" and "kalau buat perusahaan?" ask
# the price of something named before. It is "make" only right after one of these words, or in "biaya buat PT"; and never
# when the company is already the client's ("buat PT saya").
_BEFORE_MAKE = frozenset(
    "mau ingin pengen pengin pingin mo bantu tolong akan rencana cara proses untuk saya aku kami kita mereka".split()
)
_MINE = frozenset("saya aku kami kita".split())


def _is_make(phrase: str, before: list[str], after: list[str]) -> bool:
    last = before[-1] if before else ""
    sure = last in _BEFORE_MAKE or (last in ("biaya", "ongkos") and phrase == "buat pt")
    return sure and not (after and after[0] in _MINE)


def _opening(question: Sequence[str]) -> dict[str, str]:
    words = list(question)
    if _PRICE.isdisjoint(words):
        return {}
    for phrase in _OPEN_A_PT:
        size = len(parts := phrase.split())
        for i in range(len(words) - size + 1):
            if words[i : i + size] != parts:
                continue
            before, after = words[:i], words[i + size :]
            if parts[0] == "buat" and not _is_make(phrase, before, after):
                continue
            if _BESIDE_AN_OPENING.issuperset(before + after):
                return {_NEW_PMA: phrase}
    return {}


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
