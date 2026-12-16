"""The words clients use for a service of the price list, when the list calls it something else.

The list names its rows in English ("Dissolving Company") and clients ask in Indonesian and in plain English ("tutup
perusahaan", "close my company"). These words only find a row: they change no name and no price, and they are not in
the official list.

Each entry is a phrase that names the service by itself, with its object: "kitas istri", never "istri" (a ticket for a
wife is not our business), "perpanjang visa", never "perpanjang" (a house contract is extended too). It counts when the
question holds its words side by side, the noise words of the search left out ("kitas untuk istri saya"). "buat" is
also "for" ("software buat PT"), so it needs more than its object. A service that is not in the list gets no entry.
"""

from __future__ import annotations

_SPOUSE = tuple(
    f"Spouse {y} ({w})"
    for y in ("1 Year", "2 Years")
    for w in ("Altus/Onshore", "Offshore", "Extend")
)
_DEPENDENT = tuple(name.replace("Spouse", "Dependent") for name in _SPOUSE)
_MONTHLY_TAX = ("Tier 0-50", "Tier 50-100", "Tier 100-200", "Tier 200+")
_ANNUAL_TAX = ("Annual Tax Company", "Annual Tax Personal", "Annual Tax Personal (additional)")
_PASSPORT = tuple(
    f"{kind} {y} Years" for kind in ("Passport", "Electronic Passport") for y in (5, 10)
)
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
        ("bikin pt", "buat pt baru", "buat pt pma", "dirikan pt", "mendirikan pt", "pendirian pt", "bikin perusahaan",
         "buat perusahaan baru", "dirikan perusahaan", "mendirikan perusahaan", "pendirian perusahaan", "open a company",
         "start a company", "set up a company", "register a company", "company registration", "company formation",
         "company setup"),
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
        ("mutasi alamat", "pindah alamat kitas", "ganti alamat kitas", "pindah alamat kitap", "ganti alamat kitap",
         "change address kitas", "kitas change of address"),
        ("Mutation Address", "Mutation Address 2 Kanim"),
    ),
    (("mutasi paspor", "ganti paspor kitas", "ganti paspor kitap"), ("Mutation Passport",)),
    (
        ("bikin paspor", "buat paspor baru", "pembuatan paspor", "paspor baru", "paspor elektronik",
         "perpanjang paspor", "perpanjangan paspor", "ganti paspor"),
        _PASSPORT,
    ),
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
    (("pajak bulanan", "monthly tax"), _MONTHLY_TAX),
    (("pajak tahunan", "spt tahunan", "annual tax return"), _ANNUAL_TAX),
    (("lapor pajak", "laporan pajak", "tax report"), (*_MONTHLY_TAX, *_ANNUAL_TAX)),
    (("surat kelakuan baik", "police clearance", "police certificate"), ("SKCK",)),
    (("surat domisili", "surat keterangan domisili", "domicile letter"), ("Domicilie Letter",)),
    (("driving licence", "bikin sim", "pembuatan sim"), ("Driving License",)),
    (("sertifikat halal", "sertifikasi halal"), ("Halal Certificate",)),
)  # fmt: skip

_BY_KEY: dict[str, tuple[str, ...]] = {}
for _words, _keys in SEARCH_WORDS:
    for _key in _keys:
        _BY_KEY[_key] = _BY_KEY.get(_key, ()) + _words


def words_for(key: str) -> tuple[str, ...]:
    """The extra search phrases of one row of the list, by its key."""
    return _BY_KEY.get(key, ())
