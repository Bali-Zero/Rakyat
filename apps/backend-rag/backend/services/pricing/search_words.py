"""What clients say when the official list says something else, one service at a time.

"berapa harga tutup perusahaan?" found no row, because the list says "Dissolving Company" and "Close PMA Company".

Rules of this table, learned from a wider one that three reviews refused:
- a phrase names the service AND its object, side by side in the question as the client wrote it ("tutup PT", never
  "tutup");
- a word that says the question is about something else switches the phrases off, also with an ending ("perorangannya");
- the two rows have different prices. The kind of company keeps one of them only where it stands right after the phrase
  ("tutup PT PMA") and the question names no other kind. "PT non PMA", "a PT with foreign staff", "close this PT and open
  a PMA" get both rows, and each row carries what the list says about it. A word names a kind only when it begins like
  one of six (pmdn, lokal, local, pma, asing, foreign): "domestic" names none, and both rows stay;
- a phrase only adds its rows, where the list has them. Nothing moves, and a question without a phrase gets the answer
  it got before.

The opening of a PT PMA counts only when the WHOLE question, word for word, is one that we wrote. Each list of harmless
words beside a phrase was beaten: "di AS" is the United States, "fee" is a commission, "asing bisa berapa %" is the
foreign share. "berapa" alone is not a frame: a "%" sign after it never reaches us. Nor are "start a company" (it may ask
for the capital) and "a foreign company" (it may be one that exists abroad).

The Indonesian electronic passport is read the same way, and without a number of years it gets both rows. English counts
only with "indonesian", because a foreigner who writes "passport" may mean their own. "perpanjang" (a renewal) and
"paspor" alone (which passport?) are not in the set.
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
# Whole words that only begin like one of those: "mereka" is they or their, not a "merek"; "bankrupt" is not a "bank".
_ONLY_LOOK_ALIKE = ("mereka", "bankrupt")
# key of the row: the words for its kind of company
_KINDS = {
    "Dissolving Company": ("pmdn", "lokal", "local"),
    "Close PMA Company": ("pma", "asing", "foreign"),
}
# The opening of a PT PMA: frame x phrase x kind of company x place, words joined by one space
_PLACES = "bali indonesia jakarta lombok denpasar canggu ubud sanur kuta seminyak".split()
# (the frames, the phrases, the kinds, the word before a place)
_OPENINGS = (
    (
        ("harga {}", "biaya {}", "berapa harga {}", "berapa biaya {}", "harga jasa {}", "biaya jasa {}",
         "{} berapa harganya", "{} berapa biayanya"),
        [f"{verb} {what}"
         for verb in "pendirian mendirikan dirikan membuat bikin pembuatan buka membuka".split()
         for what in ("pt", "perusahaan")],
        ("", " pma", " asing"),
        "di",
    ),
    (
        ("how much to {}", "how much is it to {}", "how much does it cost to {}", "cost to {}", "price to {}"),
        [f"{verb} {what}"
         for verb in ("set up", "open", "register", "incorporate") for what in ("a pt", "a company")],
        ("", " pma"),
        "in",
    ),
    (
        ("{} price", "{} cost", "price of {}", "cost of {}", "how much is {}"),
        [f"{what} {noun}" for what in ("company", "pt") for noun in ("formation", "incorporation", "setup")],
        ("", " pma"),
        "in",
    ),
)  # fmt: skip
# The electronic passport: (the frames, the phrases, the word after a number of years). A question comes without hyphens;
# our phrase keeps its own, because the judge of the sources looks for "e-paspor" as the client writes it.
_PASSPORTS = (
    (
        ("harga {}", "biaya {}", "berapa harga {}", "berapa biaya {}", "harga bikin {}", "biaya bikin {}",
         "berapa biaya bikin {}", "biaya pembuatan {}", "berapa biaya pembuatan {}", "{} berapa harganya",
         "{} berapa biayanya"),
        ("paspor elektronik", "e-paspor", "epaspor"),
        "tahun",
    ),
    (
        ("{} price", "{} cost", "price of {}", "cost of {}", "how much is {}", "price of an {}", "cost of an {}",
         "how much is an {}"),
        ("indonesian electronic passport", "indonesian e-passport"),
        "years",
    ),
)  # fmt: skip
# {the whole question: {key of the row: what it was asked as}}: our phrase, but for "set up a pt" without "pma" our
# whole question without the place, because the judge of the sources counts words of four letters or more (and a few
# short names), and that phrase has none.
_WHOLE_QUESTIONS = {
    frame.format(f"{phrase}{kind}{place}"): {
        "New Company (PT PMA)": frame.format(phrase)
        if (phrase, kind) == ("set up a pt", "")
        else phrase
    }
    for frames, phrases, kinds, at in _OPENINGS
    for frame in frames
    for phrase in phrases
    for kind in kinds
    for place in ("", *(f" {at} {name}" for name in _PLACES))
} | {
    frame.format(f"{phrase}{duration}").replace("-", " "): {
        f"Electronic Passport {n} Years": phrase for n in rows
    }
    for frames, phrases, unit in _PASSPORTS
    for frame in frames
    for phrase in phrases
    for duration, rows in (("", (5, 10)), (f" 5 {unit}", (5,)), (f" 10 {unit}", (10,)))
}


def asked_for(question: Sequence[str]) -> dict[str, str]:
    """The rows that the words of a question ask for: {key of the row: what it was asked as, in words of ours}."""
    whole = _WHOLE_QUESTIONS.get(" ".join(question))
    if whole:
        return dict(whole)
    if any(word.startswith(_SOMETHING_ELSE) and word not in _ONLY_LOOK_ALIKE for word in question):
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
