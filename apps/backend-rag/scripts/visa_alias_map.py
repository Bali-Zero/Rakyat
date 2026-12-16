"""The "Alternative names" footer of the ``visa_oracle`` points: the map, and the proof of every name.

Pure data, no import with a side effect: ``add_visa_aliases.py`` writes the footer from it.
The live points still carry the line of the older map: the tool that corrects them is a change of its own.

The footer exists so that a client's own words find the right card. The defect it had was a FALSE name
(VOA on the tourism card, B211A on the visa on arrival), not a colloquial one. Rule:
  A. a name stays when it is TRUE for the code: its official name, its purpose or conditions in a source, or the
     words our own routes already send to that code (triggers in kg_enhanced_retrieval.py);
  B. a name true for more than one code of the map is on each of them. The deliberate doubles are DOUBLES below:
     the tourist names (B1, C1), and on E33E and E33F "visa lansia" (both official pages are titled Visa Rumah Kedua
     Lansia) and the retirement names (both are retirement stays in the catalogue). EXCEPTION, the generic name of a
     family stays on its base card alone, because the siblings have other conditions and it would pull a general
     question to them: "second home visa" and "visa rumah kedua" on E33 (not E33E, E33F, E33G), "investor visa",
     "investor KITAS" and "KITAS investor" on E28A, where our own route sends them (not E28B, setting up a company);
     "working KITAS" and "KITAS kerja" on E23, the KITAS of an employee (not E25B, whose holder works as a director);
  C. a name goes when it is FALSE for the code (VOA on C1), when the code it names is RETIRED (the signed rule pack
     records B211A as a former code of C1, C2 and C6, B211B of C2 and B211 of E28A; visa_oracle.py forbids B211A as
     another name of a living code), when it names a condition our sources leave in conflict ("retirement visa 55+": the minimum
     age 55 or 60), or when it would pull a general question to one narrow product ("multiple entry visa" on D12).
     C wins over A: our route sends "work permit" to E23, but the permit to employ is the RPTKA of the employer, and
     the card of the KITAS would answer a question about another document;
  D. a code whose footer holds no such name keeps it word for word (C18, E28A, E28B, E33, E33G);
  E. at most 8 names per code.

Each name carries its proof as ``(file, words)``: the words must be in the part of that file that belongs to that
code (its table row, its catalogue entry, its migration insert, its route), no line number (the files are living
code: catalogue.py, pricing_bridge.py, the routes). ``test_visa_alias_map_proofs`` opens every file, cuts it into its
entries and looks for the words in the entry of the code.
"""

from __future__ import annotations

FOOTER_LABEL = "Alternative names: "
ALIAS_SUFFIX_PREFIX = "\n\n" + FOOTER_LABEL  # what add_visa_aliases.py appends to a card

_B = "apps/backend-rag/backend/"
_CAT = _B + "services/visa_check/catalogue.py"
_PB = _B + "services/visa_check/pricing_bridge.py"  # hints named after the price sheet keys
_KG = (
    _B + "services/rag/kg_enhanced_retrieval.py"
)  # trigger words of the golden routes, and their codes
_SEED = _B + "migrations/scripts/seed_visa_types_complete_2026.py"
_M = _B + "db/migrations_v2/"  # applied migrations: official names of visa_types
_M_B = _M + "340_visa_types_law_family_b.sql"
_M_C = _M + "331_visa_types_law_family_c.sql"
_M_C7 = _M + "343_visa_types_law_family_c_secondary.sql"
_M_D = _M + "341_visa_types_law_family_d.sql"
_M_E23 = _M + "338_visa_types_law_family_e23.sql"
_M_E28 = _M + "335_visa_types_law_family_e28.sql"
_M_E33 = _M + "336_visa_types_law_family_e33.sql"
_RAW = "research/legal/2026-05-26-kepmen-visa-taxonomy/01-raw-extraction.md"  # the law's activity per code
_B1_EXCERPT = (
    _B + "tests/services/visa_engine/fixtures/documentation_catalog/B1.official-excerpt.txt"
)

# The names that are on more than one code, on purpose (rule B); a test pins this set against the map.
DOUBLES: dict[str, tuple[str, ...]] = {
    "tourist visa": ("B1", "C1"),
    "tourism visa": ("B1", "C1"),
    "visa wisata": ("B1", "C1"),
    "retirement visa": ("E33E", "E33F"),
    "visa pensiun": ("E33E", "E33F"),
    "retirement KITAS": ("E33E", "E33F"),
    "visa lansia": ("E33E", "E33F"),
}

# code -> {name: (file that proves it, words of that file that prove it)}
ALIAS_SOURCES: dict[str, dict[str, tuple[str, str]]] = {
    "B1": {
        "Visa on Arrival": (_M_B, "B1 Visa on Arrival (VOA)"),
        "VOA": (_CAT, 'category="VOA"'),
        # e-VOA is the electronic form of the same product (practice code visa_b1_voa, "B1 - VOA").
        "e-VOA": (_M + "302_practice_types_voa_price_790.sql", "e-VOA"),
        "Visa Kunjungan Saat Kedatangan": (_B1_EXCERPT, "Visa Kunjungan Saat Kedatangan"),
        "B1 Visa Kunjungan Wisata": (_M_B, "B1 Visa Kunjungan Wisata"),
        # B: the official name of B1 is a tourist visit visa, as C1's is.
        "tourist visa": (
            _M_B,
            "B1 Visa Kunjungan Wisata",
        ),  # tourist = wisata: the official title is a tourist visit visa
        "tourism visa": (_CAT, "Visit Visa Tourism"),  # the catalogue's English name of B1
        "visa wisata": (
            _M_B,
            "Visa Kunjungan Wisata",
        ),  # the Indonesian title of B1 is Visa Kunjungan Wisata
    },
    "C1": {
        "tourism visa": (_CAT, "Visit Visa Tourism"),  # the catalogue's English name of C1
        "tourist visa": (_KG, '"tourist visa"'),
        "visa wisata": (_KG, '"visa wisata"'),
        "C1 Visa Kunjungan Wisata": (_M_C, "C1 Visa Kunjungan Wisata"),
    },
    "C2": {
        "business visa": (_KG, '"business visa"'),
        "visa bisnis": (_KG, '"visa bisnis"'),
        "C2 Visa Kunjungan Bisnis": (_M_C, "C2 Visa Kunjungan Bisnis"),
    },
    "C6": {
        "social visa": (
            _CAT,
            "Visit Visa Social Activity",
        ),  # the catalogue's English name is Visit Visa Social Activity: a social visit visa
        "visa sosial": (
            _M_C,
            "C6 Visa Kunjungan Kegiatan Sosial",
        ),  # the Indonesian title is Visa Kunjungan Kegiatan Sosial
        "C6 Visa Kunjungan Kegiatan Sosial": (_M_C, "C6 Visa Kunjungan Kegiatan Sosial"),
        "Visit Visa Social Activity": (_SEED, "Visit Visa Social Activity"),
    },
    "C7": {
        "cultural visa": (
            _CAT,
            "Visit Visa Penampilan Seni dan Budaya",
        ),  # the catalogue's English name is Visit Visa Penampilan Seni dan Budaya: budaya = cultural
        "visa budaya": (
            _M_C7,
            "Visa Kunjungan Penampilan Seni dan Budaya",
        ),  # the Indonesian title ends in Seni dan Budaya
        "seni budaya": (_M_C7, "Seni dan Budaya"),  # the same words, as the title writes them
        "C7 Visa Kunjungan Penampilan Seni dan Budaya": (
            _M_C7,
            "C7 Visa Kunjungan Penampilan Seni dan Budaya",
        ),
    },
    "C18": {
        "work trial visa": (_PB, "C18 Work Trial"),  # the price sheet's name is C18 Work Trial
        "visa uji coba kerja": (
            _M_C,
            "uji coba kemampuan dalam bekerja",
        ),  # the activity is a trial of the ability to work: uji coba = trial
    },
    "D12": {
        "pre-investment visa": (_KG, '"pre-investment visa"'),
        "D12 Visa Kunjungan Pra-Investasi": (_M_D, "D12 Visa Kunjungan Pra-Investasi"),
        "D12 Business Investigation": (_PB, "D12 Business Investigation"),
    },
    "E23": {
        "working KITAS": (_KG, '"working kitas"'),
        "KITAS kerja": (_KG, '"kitas kerja"'),
        "employee KITAS": (
            _CAT,
            "Employer-sponsored",
        ),  # E23 is the KITAS of an employee, sponsored by the employer
        "E23 Visa Kerja": (_M_E23, "E23 Visa Kerja"),
    },
    "E25B": {
        # The law text gives E25B the work of a director (the English label of that table row says "Educator /
        # Lecturer", an annotation that disagrees with the law column; no source calls the director names misleading).
        "director KITAS": (
            _SEED,
            "Working Visa Company Director",
        ),  # the official title is Working Visa Company Director
        "KITAS direktur": (
            _RAW,
            "Melakukan pekerjaan sebagai direktur",
        ),  # the law gives E25B the work as a director: direktur
        "direksi KITAS": (
            _RAW,
            "Melakukan pekerjaan sebagai direktur",
        ),  # the board that the director sits on
        "Working Visa Company Director": (_SEED, "Working Visa Company Director"),
    },
    "E28A": {
        "investor KITAS": (_KG, '"investor kitas"'),
        "KITAS investor": (_KG, '"kitas investor"'),
        "investor visa": (_KG, '"investor visa"'),
    },
    "E28B": {
        "investor company setup": (
            _SEED,
            "(Company Establishment)",
        ),  # E28B is the investor KITAS for setting up a company
        "KITAS investor pendirian": (
            _M_E28,
            "E28B Visa Investor Pendirian Perusahaan",
        ),  # the Indonesian title is Visa Investor Pendirian Perusahaan
    },
    "E33": {
        "second home visa": (_CAT, 'name_en="Second Home Visa"'),
        "visa rumah kedua": (_CAT, 'name_id="Visa Rumah Kedua"'),
        "E33 second home": (_PB, "E33 Second Home"),
    },
    "E33E": {
        "retirement visa": (_KG, '"retirement visa"'),
        "visa pensiun": (_KG, '"visa pensiun"'),
        "retirement KITAS": (_KG, '"retirement kitas"'),
        # B: the official page is titled "Visa Rumah Kedua Lansia untuk 5 Tahun" (imigrasi.go.id, detail-visa/
        # e33e-visa-rumah-kedua-lansia-untuk-5-tahun, read 2026-12-16), as E33F's is for 1 year: lansia is on both.
        "visa lansia": (_M_E33, "Lansia Untuk 5 Tahun"),
    },
    "E33F": {
        # "retirement visa 55+" is out: our own law card of E33F records a "55-vs-60 conflict inside the law" for the
        # minimum age (336_visa_types_law_family_e33.sql, the E33F row), so no age belongs in a name.
        # B: a retirement stay in the catalogue, as E33E is (pensiun = retirement). The quote holds an age, the name none.
        "retirement visa": (_CAT, "Standard 55+ retirement"),
        "visa pensiun": (_CAT, "Standard 55+ retirement"),
        "retirement KITAS": (_CAT, "Standard 55+ retirement"),
        "visa lansia": (_M_E33, "Lansia Untuk 1 Tahun"),
    },
    "E33G": {
        "digital nomad KITAS": (_CAT, "Digital Nomad"),  # E33G is a KITAS for digital nomads
        "remote worker visa": (_KG, "Digital Nomad / Remote Worker Visa (E33G)"),
        "E33G digital nomad": (
            _KG,
            "Digital Nomad / Remote Worker Visa (E33G)",
        ),  # the code in front of the name of the route
    },
}

VISA_ALIAS_MAP: dict[str, list[str]] = {code: list(names) for code, names in ALIAS_SOURCES.items()}


def footer_line(aliases: list[str]) -> str:
    """The one line the footer is: label and names, no line break."""
    return FOOTER_LABEL + ", ".join(aliases)
