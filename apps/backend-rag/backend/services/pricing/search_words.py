"""The words clients use for a service of the price list, when the list calls it something else.

The list names its rows in English ("Dissolving Company") and clients ask in Indonesian and in plain English ("tutup
perusahaan", "close my company"). These words only find a row: they change no name and no price, and they are not in
the official list. A phrase counts when it is in the question word for word; a single word counts for a word of the
question that it equals or begins ("perpanjang" for "perpanjangan").

A service that is not in the list gets no words here: a question about it must find nothing.
"""

from __future__ import annotations

_SPOUSE = tuple(
    f"Spouse {y} ({w})"
    for y in ("1 Year", "2 Years")
    for w in ("Altus/Onshore", "Offshore", "Extend")
)
_DEPENDENT = tuple(name.replace("Spouse", "Dependent") for name in _SPOUSE)
_MONTHLY_TAX = tuple(f"Tier {tier}" for tier in ("0-50", "50-100", "100-200", "200+"))
_PASSPORT = tuple(
    f"{kind} {y} Years" for kind in ("Passport", "Electronic Passport") for y in (5, 10)
)

# (the words, the keys of the rows they find)
SEARCH_WORDS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("buat pt", "bikin pt", "dirikan pt", "mendirikan pt", "pendirian pt", "buat perusahaan", "bikin perusahaan",
         "dirikan perusahaan", "mendirikan perusahaan", "pendirian perusahaan", "open a company", "start a company",
         "set up a company", "register a company", "company registration", "company formation", "company setup"),
        ("New Company (PT PMA)",),
    ),
    (
        ("tutup pt", "tutup perusahaan", "menutup pt", "menutup perusahaan", "penutupan pt", "penutupan perusahaan",
         "pembubaran", "membubarkan", "likuidasi", "liquidation", "liquidate", "dissolution", "close my company",
         "close our company", "close a company", "close the company", "closing a company", "company closure"),
        ("Dissolving Company", "Close PMA Company"),
    ),
    (
        ("ganti direktur", "ganti direksi", "perubahan direksi", "ganti alamat perusahaan", "pindah alamat perusahaan",
         "change director", "change directors", "change the director", "change of director", "change of directors",
         "change company address", "change of company address"),
        ("Akta Perubahan (Revision Company)",),
    ),
    (
        ("pindah alamat", "change of address", "change my address"),
        ("Mutation Address", "Mutation Address 2 Kanim"),
    ),
    (("paspor",), ("Mutation Passport", *_PASSPORT)),
    (("ganti paspor", "mutasi paspor"), ("Mutation Passport",)),
    (("paspor baru", "bikin paspor", "buat paspor", "perpanjang paspor"), _PASSPORT),
    (
        ("izin kerja", "visa kerja", "kitas kerja", "work permit", "work visa"),
        ("Working KITAS (Altus/Onshore)", "Working KITAS (Offshore)", "Working KITAS (Extend)"),
    ),
    (("pajak bulanan", "lapor pajak", "laporan pajak", "monthly tax", "tax report"), _MONTHLY_TAX),
    (("istri", "suami", "pasangan", "wife", "husband"), _SPOUSE),
    (("kitas anak", "visa anak", "anak saya", "my child", "my children", "my son", "my daughter"), _DEPENDENT),
    (
        ("kitas pensiun", "visa pensiun", "retirement kitas", "retirement visa"),
        ("E33F Second Home Senior (1 Year, Offshore)", "E33F Second Home Senior (1 Year, Altus/Onshore)",
         "E33F Second Home Senior (Extend)"),
    ),
    (
        ("turis", "wisata", "visa turis", "visa wisata", "tourist", "tourist visa"),
        ("A1 Visa-Free Tourism", "B1 Visa on Arrival (VOA)", "B1 Visa on Arrival Extension", "C1 Tourism",
         "C1 Tourism Extension", "D1 Tourism (1 Year)", "D1 Tourism (2 Years)", "D1 Tourism (5 Years)"),
    ),
    (
        ("visa bisnis", "business visa"),
        ("C2 Business", "D2 Business (1 Year)", "D2 Business (2 Years)", "D2 Business (5 Years)"),
    ),
    (
        ("pelajar", "mahasiswa", "visa pelajar", "kitas pelajar", "student", "student visa"),
        ("E30A Education Visa (1 Year)", "E30A Education Visa (2 Years)", "E30B Higher Education (1 Year)",
         "E30B Higher Education (2 Years)", "E30B Higher Education (4 Years)"),
    ),
    (
        ("perpanjang", "perpanjangan", "memperpanjang"),
        ("B1 Visa on Arrival Extension", "C1 Tourism Extension", "D12 Extension", "Working KITAS (Extend)",
         "Investor KITAS 2 Years (Extend)", "E33G Remote Worker (Extend)", "E33E Second Home Senior (Extend)",
         "E33F Second Home Senior (Extend)", "Spouse 1 Year (Extend)", "Spouse 2 Years (Extend)",
         "Dependent 1 Year (Extend)", "Dependent 2 Years (Extend)"),
    ),
    (
        ("pajak tahunan", "spt tahunan", "annual tax return"),
        ("Annual Tax Company", "Annual Tax Personal", "Annual Tax Personal (additional)"),
    ),
    (("surat kelakuan baik", "kelakuan baik", "police clearance", "police certificate"), ("SKCK",)),
    (("domisili", "surat domisili", "domicile", "domicile letter"), ("Domicilie Letter",)),
    (("driving licence", "bikin sim", "buat sim", "urus sim", "sim a", "sim c"), ("Driving License",)),
    (("sertifikat halal", "sertifikasi halal"), ("Halal Certificate",)),
)  # fmt: skip

_BY_KEY: dict[str, tuple[str, ...]] = {}
for _words, _keys in SEARCH_WORDS:
    for _key in _keys:
        _BY_KEY[_key] = _BY_KEY.get(_key, ()) + _words


def words_for(key: str) -> tuple[str, ...]:
    """The extra search words of one row of the list, by its key."""
    return _BY_KEY.get(key, ())
