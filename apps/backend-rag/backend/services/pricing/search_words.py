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
# Service AND object, side by side: "bikin PT", never "bikin". "buat" is not here: it is "make" and, when people chat, also
# "for" ("berapa harganya buat perusahaan kami?"), and three reviews walked round every guard on it.
_OPEN_A_PT = (
    "pendirian pt", "pendirian perusahaan", "mendirikan pt", "mendirikan perusahaan", "dirikan pt", "dirikan perusahaan",
    "membuat pt", "membuat perusahaan", "bikin pt", "bikin perusahaan", "pembuatan pt",
    "pembuatan perusahaan", "buka pt", "membuka pt", "buka perusahaan", "membuka perusahaan",
    "set up a pt", "set up my pt", "set up a company", "set up my company", "set up a foreign company",
    "setting up a company", "setting up a pt", "setting up a foreign company", "open a pt", "open a company",
    "open a foreign company", "open a foreign owned company", "start a company",
    "start a pt", "register a pt", "register a company", "incorporate a pt", "incorporate a company",
    "company formation", "company incorporation", "company setup", "form a company", "pt formation", "pt incorporation",
    "pt setup",
)  # fmt: skip
# The words that may stand beside an opening phrase. Any other word switches it off. "modal" (capital) and "need" are not
# here: "berapa modal pendirian perusahaan?" and "how much do I need" ask for the money to put in, not for our price; nor
# "baru" ("saya baru buka PT", I have just opened one), "mereka" (their price) or "good" ("is it a good price"); nor "min",
# which is "admin" and also "minimum" ("min berapa"). "as" is not here: in Indonesian "AS" is the United States ("perusahaan
# di AS"); it counts only as the English "as a" or "as an" ("as a foreigner"), see _beside.
_BESIDE_AN_OPENING = frozenset(
    # the price
    "harga harganya biaya biayanya berapa brp ongkos tarif total jasa fee estimasi kisaran price prices pricing "
    "cost costs much how what s is are the a an for of to in it does do "
    # the person and the wish
    "saya aku kami kita i we you your my me mau ingin pengen pengin pingin mo minta tolong bantu bisa apakah boleh tanya "
    "info tahu tau kalau kalo jika untuk akan rencana langsung want would like can could will charge please help know if "
    "halo hai hi hello selamat pagi siang sore malam kak admin pak bapak bu ibu mas mbak dong ya sih nih terima kasih "
    "thanks thank morning afternoon evening "
    # the kind of company of the row, and the place
    "pt pma perusahaan company asing foreign foreigner foreigners owned new "
    "di bali indonesia jakarta lombok denpasar canggu ubud sanur kuta seminyak here".split()
)  # fmt: skip
# The question asks for a price: "can I open a company in Bali?" and "cara buka PT" do not.
_PRICE = frozenset(
    "harga harganya biaya biayanya berapa brp ongkos tarif fee price prices pricing cost costs much".split()
)


def _beside(words: list[str], start: int, end: int) -> bool:
    """Every word outside words[start:end] may stand beside an opening: a harmless word, or "as" right before "a"/"an"."""
    for j, word in enumerate(words):
        if start <= j < end or word in _BESIDE_AN_OPENING:
            continue
        if word == "as" and words[j + 1 : j + 2] in (["a"], ["an"]):
            continue
        return False
    return True


def _opening(question: Sequence[str]) -> dict[str, str]:
    words = list(question)
    if _PRICE.isdisjoint(words):
        return {}
    for phrase in _OPEN_A_PT:
        size = len(parts := phrase.split())
        for i in range(len(words) - size + 1):
            if words[i : i + size] != parts:
                continue
            if _beside(words, i, i + size):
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
