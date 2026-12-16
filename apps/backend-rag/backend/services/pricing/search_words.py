"""The words clients use for a service of the price list, when the list calls it something else.

The list names its rows in English ("Dissolving Company") and clients ask in Indonesian and in plain English ("tutup
perusahaan", "close my company"). These words only find a row: they change no name and no price, and they are not in
the official list.

Each entry is a phrase that names the service by itself, with its object: "kitas istri", never "istri" (a ticket for a
wife is not our business), "perpanjang visa", never "perpanjang" (a house contract is extended too). It counts when the
question holds its words side by side, the noise words of the search left out ("kitas untuk istri saya"). "buat" is
also "for" ("software buat PT"), so it needs more than its object. A phrase that common questions use for something
else has no entry: "pajak tahunan" (of a car), "mutasi alamat" (of its papers), "surat domisili" (of a company),
"bikin SIM" (the international one). A service that is not in the list gets none either.

To add a phrase, read it against the name, the description and the price of every row that it finds, and against the
other things that clients ask with the same words. The test of this table pins it, so that a change is read again.
"""

from __future__ import annotations

from collections.abc import Iterable

_SPOUSE = tuple(
    f"Spouse {y} ({w})"
    for y in ("1 Year", "2 Years")
    for w in ("Altus/Onshore", "Offshore", "Extend")
)
_DEPENDENT = tuple(name.replace("Spouse", "Dependent") for name in _SPOUSE)
_MONTHLY_TAX = ("Tier 0-50", "Tier 50-100", "Tier 100-200", "Tier 200+")
_PERSONAL_TAX = ("Annual Tax Personal", "Annual Tax Personal (additional)")
_E_PASSPORT = ("Electronic Passport 5 Years", "Electronic Passport 10 Years")
_PASSPORT = ("Passport 5 Years", "Passport 10 Years", *_E_PASSPORT)
_E30A = tuple(f"E30A Education Visa ({y})" for y in ("1 Year", "2 Years"))
_E30B = tuple(f"E30B Higher Education ({y})" for y in ("1 Year", "2 Years", "4 Years"))
_VISA_EXTENSION = ("B1 Visa on Arrival Extension", "C1 Tourism Extension", "D12 Extension")
_KITAS_EXTENSION = (
    "Working KITAS (Extend)", "Investor KITAS 2 Years (Extend)", "E33G Remote Worker (Extend)",
    "E33E Second Home Senior (Extend)", "E33F Second Home Senior (Extend)",
    *(name for name in (*_SPOUSE, *_DEPENDENT) if "Extend" in name),
)  # fmt: skip

# (the phrases, the keys of the rows they find)
SEARCH_WORDS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("buka pt", "bikin pt", "buat pt baru", "buat pt pma", "dirikan pt", "mendirikan pt", "pendirian pt",
         "buka perusahaan", "bikin perusahaan", "buat perusahaan baru", "dirikan perusahaan", "mendirikan perusahaan",
         "pendirian perusahaan", "open a pt", "set up a pt", "open a company", "start a company", "set up a company",
         "register a company", "company registration", "company formation", "company setup"),
        ("New Company (PT PMA)",),
    ),
    (
        ("tutup pt", "tutup perusahaan", "menutup pt", "menutup perusahaan", "penutupan pt", "penutupan perusahaan",
         "pembubaran pt", "pembubaran perusahaan", "membubarkan pt", "membubarkan perusahaan", "likuidasi pt",
         "likuidasi perusahaan", "liquidate company", "liquidate a company", "liquidate my company",
         "company liquidation", "company dissolution", "close my company", "close our company", "close a company",
         "close the company", "closing a company", "company closure"),
        ("Dissolving Company", "Close PMA Company"),
    ),
    (
        ("ganti direktur", "ganti direksi", "perubahan direksi", "ganti alamat perusahaan", "pindah alamat perusahaan",
         "pindah alamat pt", "change director", "change directors", "change the director", "change of director",
         "change of directors", "change company address", "change of company address"),
        ("Akta Perubahan (Revision Company)",),
    ),
    (
        ("pindah alamat kitas", "ganti alamat kitas", "mutasi alamat kitas", "pindah alamat kitap", "ganti alamat kitap",
         "mutasi alamat kitap"),
        ("Mutation Address", "Mutation Address 2 Kanim"),
    ),
    (("ganti paspor kitas", "mutasi paspor kitas", "ganti paspor kitap", "mutasi paspor kitap"), ("Mutation Passport",)),
    (
        ("bikin paspor", "buat paspor baru", "pembuatan paspor", "paspor baru", "perpanjang paspor", "perpanjangan paspor",
         "ganti paspor"),
        _PASSPORT,
    ),
    (("paspor elektronik",), _E_PASSPORT),
    (
        ("izin kerja", "visa kerja", "kitas kerja", "work permit", "work visa"),
        ("Working KITAS (Altus/Onshore)", "Working KITAS (Offshore)", "Working KITAS (Extend)"),
    ),
    (
        ("kitas istri", "kitas suami", "kitas pasangan", "visa istri", "visa suami", "visa pasangan", "kitas wife",
         "kitas husband", "visa wife", "visa husband", "kitas for my wife", "kitas for my husband", "visa for my wife",
         "visa for my husband", "wife visa", "husband visa", "spouse visa"),
        _SPOUSE,
    ),
    (
        ("kitas anak", "visa anak", "kitas child", "kitas children", "visa child", "visa children", "kitas for my child",
         "kitas for my children", "visa for my child", "visa for my children", "child visa",
         "dependent visa"),
        _DEPENDENT,
    ),
    (
        ("kitas pensiun", "visa pensiun", "retirement kitas", "retirement visa"),
        ("E33F Second Home Senior (1 Year, Offshore)", "E33F Second Home Senior (1 Year, Altus/Onshore)",
         "E33F Second Home Senior (Extend)"),
    ),
    (
        ("visa turis", "visa wisata", "tourist visa"),
        ("A1 Visa-Free Tourism", "B1 Visa on Arrival (VOA)", "B1 Visa on Arrival Extension", "C1 Tourism",
         "C1 Tourism Extension", "D1 Tourism (1 Year)", "D1 Tourism (2 Years)", "D1 Tourism (5 Years)"),
    ),
    (
        ("visa bisnis", "business visa"),
        ("C2 Business", "D2 Business (1 Year)", "D2 Business (2 Years)", "D2 Business (5 Years)"),
    ),
    (("visa pelajar", "kitas pelajar", "student visa", "student kitas"), (*_E30A, *_E30B)),
    (("visa sekolah", "kitas sekolah", "school visa"), _E30A),
    (("visa mahasiswa", "kitas mahasiswa", "visa kuliah", "kitas kuliah", "university visa"), _E30B),
    (
        ("perpanjang visa", "perpanjangan visa", "memperpanjang visa", "visa extension", "extend visa",
         "extend my visa"),
        (*_VISA_EXTENSION, *_KITAS_EXTENSION),
    ),
    (
        ("perpanjang kitas", "perpanjangan kitas", "memperpanjang kitas", "kitas extension", "extend kitas",
         "extend my kitas", "kitas renewal", "renew kitas", "renew my kitas"),
        _KITAS_EXTENSION,
    ),
    (
        ("lapor pajak bulanan", "laporan pajak bulanan", "pajak bulanan perusahaan", "pajak bulanan pt"),
        _MONTHLY_TAX,
    ),
    (
        ("spt tahunan badan", "spt tahunan perusahaan", "spt tahunan pt", "pajak tahunan perusahaan", "pajak tahunan pt"),
        ("Annual Tax Company",),
    ),
    (("spt tahunan pribadi", "pajak tahunan pribadi"), _PERSONAL_TAX),
    (("spt tahunan", "annual tax return"), ("Annual Tax Company", *_PERSONAL_TAX)),
    (("surat kelakuan baik", "police clearance", "police certificate"), ("SKCK",)),
    (("sertifikat halal", "sertifikasi halal"), ("Halal Certificate",)),
)  # fmt: skip

# With one of these words the question is about something else, and the phrases of the row do not count: another kind of
# entity, the bank account or the trademark of a company, the police certificate of another country.
_OF_A_COMPANY = frozenset(
    {"bank", "account", "rekening", "trademark", "merek", "brand", "website", "logo"}
)
_OTHER_ENTITY = frozenset({"perorangan", "perseorangan", "cv", "yayasan", "koperasi"})
_UNLESS = {
    "New Company (PT PMA)": _OF_A_COMPANY | _OTHER_ENTITY | {"pmdn", "lokal", "local"},
    "Dissolving Company": _OF_A_COMPANY | _OTHER_ENTITY,
    "Close PMA Company": _OF_A_COMPANY | _OTHER_ENTITY,
    "SKCK": frozenset({"from", "dari", "home", "country", "abroad", "overseas", "fbi", "asal"}),
}

_BY_KEY: dict[str, tuple[str, ...]] = {}
for _words, _keys in SEARCH_WORDS:
    for _key in _keys:
        _BY_KEY[_key] = _BY_KEY.get(_key, ()) + _words


def words_for(key: str, question: Iterable[str] = ()) -> tuple[str, ...]:
    """The extra search phrases of one row of the list, by its key, for a question given as its words."""
    if not _UNLESS.get(key, frozenset()).isdisjoint(question):
        return ()
    return _BY_KEY.get(key, ())
