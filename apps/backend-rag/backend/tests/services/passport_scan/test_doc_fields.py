"""Label reading of visa and stay permit pages. Every value here is synthetic."""

import pytest

from backend.services.passport_scan import doc_fields
from backend.services.passport_scan.doc_fields import parse_visa
from backend.tests.cpu_time import least_cpu_seconds

ITAS = """REPUBLIC OF INDONESIA
DIRECTORATE GENERAL OF IMMIGRATION
LIMITED STAY PERMIT
JANE TESTER
PERMIT NUMBER : D12ZZ500ZZ260500001 STAY PERMIT EXPIRY : 08/06/2027
STAY PERMIT INDEX D12ZZ5
Passport Number Nomor Paspor : X1234567
Passport Expiry Tanggal Habis Berlaku Paspor : 23-02-2036
Place / Date of Birth Tempat / Tanggal Lahir : CITY / 12-11-1998
Guarantor Penjamin : PT SYNTHETIC SAMPLE
DISCLAIMER:
1. Every change of occupation, Guarantor, or address must be reported.
Kab. Badung, 11 December 2026
"""


def test_itas_layout_is_read():
    assert parse_visa(ITAS) == {
        "visa_type": "ITAS",
        "visa_index": "D12ZZ5",
        "birth_date": "1998-11-12",
        "visa_number": "D12ZZ500ZZ260500001",
        "expiry_date": "2027-06-08",
        "issue_date": "2026-12-11",
        "passport_number": "X1234567",
    }


def test_expiry_label_and_value_on_two_rows():
    text = ITAS.replace(
        "PERMIT NUMBER : D12ZZ500ZZ260500001 STAY PERMIT EXPIRY : 08/06/2027",
        "PERMIT NUMBER : D12ZZ500ZZ260500001\nSTAY PERMIT EXPIRY\n: 08/06/2027",
    )
    out = parse_visa(text)
    assert out["visa_number"] == "D12ZZ500ZZ260500001"
    assert out["expiry_date"] == "2027-06-08"


def test_indonesian_month_and_jakarta_issue_row():
    out = parse_visa(ITAS.replace("Kab. Badung, 11 December 2026", "Jakarta, 12 Desember 2026"))
    assert out["issue_date"] == "2026-12-12"


@pytest.mark.parametrize("index_row", ["STAY PERMIT INDEX D12ZZ5", "STAY PERMIT INDEX : C1"])
def test_visa_type_falls_back_to_the_index_without_a_title(index_row):
    text = ITAS.replace("LIMITED STAY PERMIT\n", "").replace("STAY PERMIT INDEX D12ZZ5", index_row)
    assert parse_visa(text)["visa_type"] == index_row.split()[-1]


def test_index_on_the_next_row_after_its_label():
    text = ITAS.replace("LIMITED STAY PERMIT\n", "").replace(
        "STAY PERMIT INDEX D12ZZ5", "STAY PERMIT INDEX\n: D12ZZ5"
    )
    assert parse_visa(text)["visa_type"] == "D12ZZ5"


def test_evisa_has_no_stay_expiry():
    text = """E-VISA
Visa No. : EV2026120100001
Date of issue : 01/12/2026
Name : JOHN SAMPLE
Passport No. : P7654321
Passport Expiry : 01/01/2030
"""
    out = parse_visa(text)
    assert out["visa_number"] == "EV2026120100001"
    assert out["issue_date"] == "2026-12-01"
    assert out["expiry_date"] is None
    assert out["passport_number"] == "P7654321"


def test_passport_expiry_is_never_the_stay_expiry_even_when_the_stay_expiry_is_unreadable():
    text = ITAS.replace(
        "PERMIT NUMBER : D12ZZ500ZZ260500001 STAY PERMIT EXPIRY : 08/06/2027",
        "PERMIT NUMBER : D12ZZ500ZZ260500001 STAY PERMIT EXPIRY : ??/??/????",
    )
    assert parse_visa(text) is None
    out = parse_visa(text.replace(*CAPTIONED_ISSUE))
    assert out["expiry_date"] is None
    assert out["issue_date"] == "2026-12-11"


def test_passport_expiry_and_birth_date_alone_are_not_a_visa():
    text = """PERMIT NUMBER : D12ZZ500ZZ260500001
Passport Expiry Tanggal Habis Berlaku Paspor : 23-02-2036
Place / Date of Birth Tempat / Tanggal Lahir : CITY / 12-11-1998
"""
    assert parse_visa(text) is None


def test_birth_date_is_never_the_issue_date():
    text = ITAS.replace("Kab. Badung, 11 December 2026\n", "Kab. Badung, 12 November 1998\n")
    assert parse_visa(text) is None  # issue 1998 + expiry 2027 is not a plausible pair


def test_reentry_expiry_is_not_the_stay_expiry():
    text = ITAS.replace("STAY PERMIT EXPIRY : 08/06/2027", "RE-ENTRY PERMIT EXPIRY : 08/06/2027")
    assert parse_visa(text) is None
    assert parse_visa(text.replace(*CAPTIONED_ISSUE))["expiry_date"] is None


def test_combined_stay_and_multiple_reentry_expiry_is_the_stay_expiry():
    text = ITAS.replace(
        "STAY PERMIT EXPIRY : 08/06/2027", "STAY / MULTIPLE ENTRIES PERMIT EXPIRY : 08/06/2027"
    )
    assert parse_visa(text)["expiry_date"] == "2027-06-08"


def test_two_permit_numbers_leave_no_visa():
    second = "PERMIT NUMBER : D12ZZ500ZZ260500002\n"
    assert parse_visa(ITAS.replace("DISCLAIMER:", second + "DISCLAIMER:")) is None


@pytest.mark.parametrize("word", ["RE-ENTRY", "RE ENTRY", "REENTRY", "RE-ENTRV", "RE-ENTRY\n"])
def test_the_reentry_number_and_expiry_are_never_the_stay_ones(word):
    reentry = f"{word} PERMIT NUMBER : E99ZZ1111111\n{word} PERMIT EXPIRY : 07/05/2028\n"
    both = parse_visa(ITAS.replace("STAY PERMIT INDEX", reentry + "STAY PERMIT INDEX"))
    assert both is None or (both["visa_number"], both["expiry_date"]) == (
        "D12ZZ500ZZ260500001",
        "2027-06-08",
    )
    assert parse_visa(ITAS.replace(_PERMIT_ROW, reentry).replace(*CAPTIONED_ISSUE)) is None
    unread = ITAS.replace("08/06/2027", "").replace("STAY PERMIT INDEX", reentry + "INDEX")
    out = parse_visa(unread.replace(*CAPTIONED_ISSUE))
    assert out is None or out["expiry_date"] is None


def test_two_issue_dates_leave_the_issue_date_empty():
    out = parse_visa(ITAS + "Jakarta, 10 December 2026\n")
    assert out["issue_date"] is None
    assert out["expiry_date"] == "2027-06-08"


def test_future_issue_date_is_dropped():
    out = parse_visa(ITAS.replace("11 December 2026", "11 December 2999"))
    assert out["issue_date"] is None
    assert out["expiry_date"] == "2027-06-08"


@pytest.mark.parametrize("expiry", ["08/06/2040", "08/06/2026"])
def test_implausible_pair_is_dropped(expiry):
    text = ITAS.replace("08/06/2027", expiry)
    assert parse_visa(text) is None


def test_permit_number_without_a_date_is_not_a_visa():
    text = "PERMIT NUMBER : D12ZZ500ZZ260500001\nJANE TESTER\n"
    assert parse_visa(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "KEPUTUSAN RPTKA\nRENCANA PENGGUNAAN TENAGA KERJA ASING\nPERMIT NUMBER : D12ZZ500ZZ260500001\n"
        "Jakarta, 11 December 2026\n",
        "SPT TAHUNAN\nTAHUN PAJAK 2025\nPERMIT NUMBER : D12ZZ500ZZ260500001\nJakarta, 11 December 2026\n",
        "Dear Sir,\nthe meeting is on 11 December 2026\n",
        "",
    ],
)
def test_other_letters_are_not_visas(text):
    assert parse_visa(text) is None


# --- round 2: every reproduction of the review, and the generated caption-pair check ---


CITY_DATE, CAPTIONED = "Kab. Badung, 11 December 2026", "Date of issue : 11/12/2026"
CAPTIONED_ISSUE = ("DISCLAIMER:", CAPTIONED + "\nDISCLAIMER:")
BASE = "PERMIT NUMBER : D12ZZ500ZZ260500001\nKab. Badung, 11 December 2026\n"


@pytest.mark.parametrize(
    "row",
    [
        "STAY PERMIT EXPIRY Passport Expiry : 23-02-2036",
        "STAY PERMIT EXPIRY Place / Date of Birth : 12-11-1998",
        "STAY PERMIT EXPIRY Date of Birth : 12-11-1998",
        "STAY PERMIT EXPIRY Nationality : 12-11-1998",
    ],
)
def test_a_missing_expiry_value_never_takes_another_fields_date(row):
    assert parse_visa(BASE + row + "\n") is None
    out = parse_visa(BASE.replace(CITY_DATE, CAPTIONED) + row + "\n")
    assert out["expiry_date"] is None
    assert out["issue_date"] == "2026-12-11"


def test_a_missing_issue_value_never_takes_the_birth_date():
    text = "Visa No. : EV2026120100001\nDate of issue Place / Date of Birth : 12-11-1998\n"
    assert parse_visa(text) is None


def test_prefix_of_a_longer_value_is_not_salvaged():
    assert parse_visa(BASE.replace("11 December 2026", "11 December 2026 extra") + "x") is None
    damaged = ITAS.replace("08/06/2027", "08/06/2027 PASSPORT")
    assert parse_visa(damaged) is None
    out = parse_visa(damaged.replace(*CAPTIONED_ISSUE))
    assert out["expiry_date"] is None


def test_two_different_values_for_any_field_leave_it_empty():
    others = "Passport Number : P0000001\nGuarantor : PT OTHER\n"
    out = parse_visa(ITAS.replace("DISCLAIMER:", others + "DISCLAIMER:"))
    assert out["passport_number"] is None


def _sample(field: str) -> str:
    if field in {"stay_expiry", "issue_date", "passport_expiry", "other_expiry", "reentry_expiry"}:
        return "17/03/2026"
    if field in {"permit_number", "passport_number", "index"}:
        return "QQ99887766"
    return "SENTINEL TEXT"


def _all_captions():
    for field, captions in doc_fields._VISA_CAPTIONS.items():
        for caption in captions:
            yield field, caption


def test_every_pair_of_visa_captions_merged_on_one_row_fails_closed():
    pairs = 0
    known = {c.lower() for _, c in _all_captions()}
    for field_a, a in _all_captions():
        for field_b, b in _all_captions():
            if field_a == field_b:
                continue
            for joiner in (" ", " / ", " : "):
                if f"{a}{joiner}{b}".lower() in known:
                    continue  # the pair spells one real caption
                value = _sample(field_b)
                out = parse_visa(BASE + f"{a}{joiner}{b} : {value}\n")
                pairs += 1
                if out is None:
                    continue
                seen = " | ".join(str(v) for v in out.values())
                assert value not in seen and "2026-03-17" not in seen, (a, b, joiner, out)
    assert pairs > 2000


_PERMIT_ROW = "PERMIT NUMBER : D12ZZ500ZZ260500001 STAY PERMIT EXPIRY : 08/06/2027"


def test_the_legal_notes_never_become_a_field():
    fields = parse_visa(
        f"LIMITED STAY PERMIT\nJOHN SAMPLE\n{_PERMIT_ROW}\nSTAY PERMIT INDEX D12ZZ5\n"
        "Guarantor Penjamin : -\nDISCLAIMER:\n1. Every changes of civil status, occupation,\n"
        "Guarantor, or change of address must be reported\nSponsor must report : within 90 days\n"
        "Jakarta, 12 December 2026"
    )
    assert fields is not None
    assert fields["issue_date"] == "2026-12-12"
    assert set(fields) == set(_TRUE)


def test_an_uncaptioned_place_and_date_is_not_an_issue_date_on_its_own():
    assert (
        parse_visa("Visa No. : EV2026120100001\nPlace / Date of Birth\nCITY, 12 November 1998")
        is None
    )
    fields = parse_visa(
        f"JOHN SAMPLE\n{_PERMIT_ROW}\nPlace / Date of Birth\nCITY, 12 November 2018"
    )
    assert fields is not None
    assert fields["issue_date"] is None


@pytest.mark.parametrize(
    "caption",
    ["Place / Date of\nBirth", "Place / Date\nof Birth", "Tempat / Tanggal\nLahir", "Place of", ""],
)
def test_a_damaged_birth_caption_never_gives_the_issue_date(caption):
    birth = f"{caption}\nCITY, 12 November 2018\n"
    page = ITAS.replace("Passport Number", birth + "Passport Number")
    assert parse_visa(page)["issue_date"] == "2026-12-11"
    assert parse_visa(page.replace(CITY_DATE, ""))["issue_date"] is None


def test_the_issue_row_may_carry_the_immigration_office():
    page = ITAS.replace(CITY_DATE, CITY_DATE + " KANTOR IMIGRASI KELAS I CONTOH")
    assert parse_visa(page)["issue_date"] == "2026-12-11"


@pytest.mark.parametrize("word", ["Passport", "Passport\n"])
def test_the_passport_issue_date_is_never_the_permit_issue_date(word):
    page = ITAS.replace(CITY_DATE, "").replace(
        "Passport Expiry", f"{word} Date of Issue : 03-03-2026\nPassport Expiry"
    )
    assert parse_visa(page)["issue_date"] is None


_TRUE = {
    "visa_index": {"D12ZZ5"},
    "visa_type": {"ITAS", "D12ZZ5"},
    "visa_number": {"D12ZZ500ZZ260500001"},
    "expiry_date": {"2027-06-08"},
    "issue_date": {"2026-12-11"},
    "passport_number": {"X1234567"},
}


def _damaged(rows):
    """The page with one thing gone wrong in the reading: a row or up to four words lost, a
    caption wrapped, two rows read as one or in the other order."""
    for i, row in enumerate(rows):
        before, after, words = rows[:i], rows[i + 1 :], row.split(" ")
        yield before + after
        if after:
            yield before + [f"{row} {after[0]}"] + after[1:]
            yield before + [after[0], row] + after[1:]
        for j in range(len(words)):
            for k in range(j + 1, min(len(words), j + 4) + 1):
                yield before + [" ".join(words[:j] + words[k:])] + after
            if j:
                yield before + [" ".join(words[:j]), " ".join(words[j:])] + after
                yield before + [" ".join(words[:j]), " ".join(words[j + 1 :])] + after


_REENTRY = "RE-ENTRY PERMIT NUMBER : E99ZZ1111111 RE-ENTRY PERMIT EXPIRY : 07/05/2028\n"
_ONE_ROW = ITAS.replace("STAY PERMIT INDEX", _REENTRY + "STAY PERMIT INDEX").replace(
    "CITY / 12-11-1998", "CITY, 12 November 2018"
)
_TWO_ROWS = (
    _ONE_ROW.replace(" STAY PERMIT EXPIRY", "\nSTAY PERMIT EXPIRY")
    .replace(" RE-ENTRY PERMIT EXPIRY", "\nRE-ENTRY PERMIT EXPIRY")
    .replace("Number Nomor Paspor : X1234567", "Number : X1234567\nNomor Paspor")
    .replace(
        "Expiry Tanggal Habis Berlaku Paspor : 23-02-2036",
        "Expiry : 23-02-2036\nTanggal Habis Berlaku Paspor",
    )
    .replace(
        "Birth Tempat / Tanggal Lahir : CITY, 12 November 2018",
        "Birth : CITY, 12 November 2018\nTempat / Tanggal Lahir",
    )
    .replace(
        "Guarantor Penjamin : PT SYNTHETIC SAMPLE", "Guarantor : PT SYNTHETIC SAMPLE\nPenjamin"
    )
)


_GUARANTOR = "Guarantor Penjamin : "
_EVISA = """DIRECTORATE GENERAL OF IMMIGRATION
ELECTRONIC VISA
Name : JANE TESTER
Visa No. : D12ZZ500ZZ260500001
Reference No. : QX55667788
Date of issue : 11/12/2026
INDEX D12ZZ5
Gender : FEMALE
Place / Date of Birth : CITY, 12 November 2018
Passport No. : X1234567
Passport Expiry : 23/02/2036
Guarantor : PT SYNTHETIC SAMPLE
DISCLAIMER:
"""


@pytest.mark.parametrize(
    "page",
    [
        _ONE_ROW,
        _TWO_ROWS,
        _ONE_ROW.replace(_GUARANTOR, "Guarantor Name : "),
        _ONE_ROW.replace(_GUARANTOR, "Nama Penjamin : "),
        _ONE_ROW.replace(_GUARANTOR, "Guarantor\nName : "),
        _EVISA,
    ],
    ids=["one-row", "two-rows", "guarantor-name", "nama-penjamin", "guarantor-header", "e-visa"],
)
def test_one_misreading_anywhere_never_gives_a_wrong_value(page):
    clean = parse_visa(page)
    assert all(clean[k] in v for k, v in _TRUE.items() if k != "expiry_date" or page != _EVISA)
    seen = 0
    for rows in _damaged(page.splitlines()):
        out = parse_visa("\n".join(rows))
        seen += out is not None
        for field, allowed in _TRUE.items() if out else ():
            assert not out[field] or out[field] in allowed, (field, out[field], rows)
    assert seen > 100


def test_oversized_text_is_refused_and_long_rows_ignored():
    assert parse_visa("x" * 20_001) is None
    assert parse_visa(ITAS + "a" * 500 + "\n") == parse_visa(ITAS)


@pytest.mark.parametrize(
    "unit", ["PERMIT NUMBER : A ", "STAY PERMIT EXPIRY : 1 ", "Guarantor : A "]
)
def test_parsing_cost_stays_linear(unit):
    def read() -> None:
        parse_visa(BASE + unit * 4000)
        parse_visa(BASE + (unit.strip() + "\n") * 4000)
        parse_visa((BASE + (unit.strip() + "\n") * 900)[:20_000])

    assert least_cpu_seconds(read) < 0.5


def test_a_cyrillic_twin_letter_reads_as_latin_and_never_as_a_digit():
    assert parse_visa(ITAS.replace("X1234567", "\u04251234567"))["passport_number"] == "X1234567"
    assert parse_visa(f"{_PERMIT_ROW[:-4]}2\u041e27") is None


@pytest.mark.parametrize("digit", ["\uff11", "\u0661", "\u0967"])
def test_only_ascii_digits_are_digits(digit):
    late = f"PERMIT NUMBER : D12ZZ500ZZ260500001\nSTAY PERMIT EXPIRY : 08/06/202{digit}"
    assert parse_visa(late) is None


def test_a_caption_without_its_colon_still_ends_the_value_before_it():
    out = parse_visa(f"{_PERMIT_ROW}\nGuarantor : PT SAMPLE Passport Number X1234567")
    assert out["passport_number"] == "X1234567"


@pytest.mark.parametrize(
    ("printed", "misread", "field"),
    [
        ("08/06/2027", "03/06/2027", "expiry_date"),
        ("11 December 2026", "10 December 2026", "issue_date"),
        ("X1234567", "X1284567", "passport_number"),
    ],
)
def test_a_character_misread_in_one_reading_leaves_the_field_empty(printed, misread, field):
    right, wrong = parse_visa(ITAS), parse_visa(ITAS.replace(printed, misread))
    assert wrong[field] not in (None, right[field])  # a valid value, only not the printed one
    for a, b in ((right, wrong), (wrong, right)):
        assert doc_fields.agree_visa(a, b) == {**right, field: None}


def test_two_titles_on_one_reading_are_told_from_none():
    assert parse_visa(ITAS + "PERMANENT STAY PERMIT\n")["visa_type"] == ""
    untitled = ITAS.replace("LIMITED STAY PERMIT\n", "").replace("STAY PERMIT INDEX D12ZZ5", "")
    assert parse_visa(untitled)["visa_type"] is None


def test_two_readings_must_agree_on_the_minimum():
    right = parse_visa(ITAS)
    assert doc_fields.agree_visa(right, dict(right)) == right
    assert doc_fields.agree_visa(right, None) is None
    other_number = parse_visa(ITAS.replace("D12ZZ500ZZ260500001", "D12ZZ500ZZ260500007"))
    assert doc_fields.agree_visa(right, other_number) is None
    no_dates = {**right, "expiry_date": "2027-06-03", "issue_date": None}
    assert doc_fields.agree_visa(right, no_dates) is None


def test_accented_letters_glued_to_a_number_are_dropped_but_never_digits():
    assert parse_visa(ITAS.replace("08/06/2027", "08/06/2027\u015a\u017a")) == parse_visa(ITAS)
    for tail in ("\uff11", "\u0661", "\u00b2", "\u00b2\u015a", "7", "A", "\u0410"):
        assert parse_visa(ITAS.replace("08/06/2027", "08/06/2027" + tail)) is None


def test_the_type_is_a_title_one_reading_saw_and_the_other_did_not_contradict():
    page = {**parse_visa(ITAS), "visa_type": None}
    for one, other, expected in (
        ("ITAS", None, "ITAS"),
        ("ITAS", "E28A", "ITAS"),  # the index printed on the page, when no title was read
        ("ITAS", "ITAS", "ITAS"),
        ("ITAS", "ITAP", None),
        ("E28A", "E28A", "E28A"),
        ("E28A", "E23A", None),
        ("E28A", None, None),
        ("ITAS", "", None),  # one reading saw two titles
        ("E28A", "", None),
        ("", "", None),
    ):
        for a, b in ((one, other), (other, one)):
            both = doc_fields.agree_visa({**page, "visa_type": a}, {**page, "visa_type": b})
            conflict = "" in (a, b) or {a, b} == {"ITAS", "ITAP"}
            assert both == {
                **page,
                "visa_type": expected,
                "visa_index": None if conflict else page["visa_index"],
            }


# ---- Tax card (NPWP) and NIB: the layouts in use, with invented values

CARD_16 = """npwp KANTOR PELAYANAN PAJAK PRATAMA CONTOH UTARA www.pajak.go.id
1000 0000 0000 1234 npwp.
SYNTHETIC HOLDER
JALAN CONTOH NO. 1 RT. 000 RW. 000, CONTOH,
TANGGAL TERDAFTAR 07/12/2026"""
CARD_15 = """KPP PRATAMA CONTOH UTARA
00.000.000.1-234.000
PT. SYNTHETIC LONG
NAME
NPWP16 : 0000 0000 0123 4000
JALAN CONTOH NO. 1
Tanggal Terdaftar 18/08/2023"""
CARD_OLD = """KEMENTERIAN KEUANGAN REPUBLIK INDONESIA
DIREKTORAT JENDERAL PAJAK
NPWP : 00.000.000.1-234.000
SYNTHETIC HOLDER
NIK : X1234567
KPP PRATAMA CONTOH"""
NIB = """PEMERINTAH REPUBLIK INDONESIA
PERIZINAN BERUSAHA BERBASIS RISIKO
NOMOR INDUK BERUSAHA: 0000000001234
menerbitkan Nomor Induk Berusaha (NIB) kepada:
1. Nama Pelaku Usaha : PT SYNTHETIC NAME
2. Alamat Kantor : JALAN CONTOH NO. 1"""


@pytest.mark.parametrize(
    ("text", "number", "name"),
    [
        (CARD_16, "1000 0000 0000 1234", "Synthetic Holder"),
        (CARD_15, "00.000.000.1-234.000", "PT Synthetic Long Name"),
        (CARD_OLD, "00.000.000.1-234.000", "Synthetic Holder"),
    ],
)
def test_the_tax_cards_in_use(text, number, name):
    reading = doc_fields.parse_npwp(text)
    assert reading["npwp_number"] == number
    assert (reading["printed_name"] or "").upper().replace(".", "") == name.upper()


@pytest.mark.parametrize(
    ("under", "name"),
    [
        (
            ["PT SYNTHETIC MAJU ABADI", "SEJAHTERA", "JALAN CONTOH NO. 1"],
            "PT SYNTHETIC MAJU ABADI SEJAHTERA",
        ),
        (["SYNTHETIC MAJU", "NIK : X1234567"], "SYNTHETIC MAJU"),
        # The last row of a long name joined to the row under it, or an address without a street
        # word: the name may go on, so there is none.
        (["PT SYNTHETIC MAJU", "ABADI JALAN CONTOH NO. 1", "CONTOH"], None),
        (["PT SYNTHETIC MAJU", "ABADI NPWP16 : 0000 0000 0123 4000"], None),
        (["PT SYNTHETIC MAJU", "NPWP16 : 0000 0000 0123 4000 ABADI"], None),
        (["PT SYNTHETIC MAJU", "DESA KITA 88", "CONTOH"], None),
        (["PT SYNTHETIC MAJU", "RAYA CONTOH GG III NO.2"], None),
        (
            ["SYNTHETIC MAJU", "JALAN TOL", "NPWP16 : 0000 0000 0123 4000"],
            "SYNTHETIC MAJU JALAN TOL",
        ),
        (["SYNTHETIC MAJU", "RAYA CONTOH", "MENGWI"], None),  # an address, or more of the name?
        (["SYNTHETIC MAJU"], None),
        (["A", "B", "C", "D", "JALAN CONTOH NO. 1"], None),  # too long to be a name
        ([], None),
    ],
)
def test_the_name_on_a_card_is_whole_or_none(under, name):
    head = "KANTOR PELAYANAN PAJAK PRATAMA CONTOH\n1000 0000 0000 1234"
    reading = doc_fields.parse_npwp("\n".join([head, *under]))
    assert reading == {"npwp_number": "1000 0000 0000 1234", "printed_name": name}


@pytest.mark.parametrize(
    "text",
    [
        # a receipt, a letter that cancels the number, a tax return, a power of attorney
        "Direktorat Jenderal Pajak\nNomor BPE : BPE-1/CT/KPP.1/2026\nNPWP : 1000000000001234\n"
        "Nama Wajib Pajak : SYNTHETIC HOLDER",
        "KANTOR PELAYANAN PAJAK PRATAMA CONTOH\nJALAN CONTOH\nNPWP/NIK : 1000000000001234\n"
        "Nama : SYNTHETIC HOLDER\nJenis Permohonan/Surat : PENGHAPUSAN NPWP",
        "SPT TAHUNAN\nA. IDENTITAS WAJIB PAJAK\n1. NPWP 1000000000001234\n2. NAMA SYNTHETIC HOLDER",
        "1000 0000 0000 1234\nSYNTHETIC HOLDER",
        CARD_16 + "\n" + CARD_15,  # two cards on one page
        CARD_16.replace("1234", "123"),
        CARD_16.replace("1234", "12\uff133"),
        CARD_15.replace("-234", "234"),
        "x" * 20_001,
        "",
    ],
)
def test_what_only_quotes_a_tax_number_is_not_a_card(text):
    assert doc_fields.parse_npwp(text) is None


def test_a_nib_gives_its_number_and_the_name_of_field_one():
    for under in ("2. Alamat Kantor :", "2. Nomor Pokok Wajib Pajak :"):
        reading = doc_fields.parse_nib(NIB.replace("2. Alamat Kantor :", under))
        assert reading == {"nib_number": "0000000001234", "printed_name": "PT SYNTHETIC NAME"}
    wrapped = doc_fields.parse_nib(NIB.replace("SYNTHETIC NAME", "SYNTHETIC\nNAME"))
    assert wrapped == {"nib_number": "0000000001234", "printed_name": None}
    accented = doc_fields.parse_nib(NIB.replace("SYNTHETIC NAME", "SYNTHETIC 88\u00c9"))
    assert accented["printed_name"].endswith("88\u00c9")  # a letter of the name, not noise
    for joined in ("2. Alamat Kantor NAME :", "2. NAME Alamat Kantor :", "2. Alamat Kantor"):
        page = NIB.replace("SYNTHETIC NAME", "SYNTHETIC").replace("2. Alamat Kantor :", joined)
        assert doc_fields.parse_nib(page)["printed_name"] is None
    for other in (
        NIB.replace("NOMOR INDUK BERUSAHA:", "SERTIFIKAT STANDAR :"),
        NIB.replace("0000000001234", "000000001234"),
        NIB + "\nNOMOR INDUK BERUSAHA: 0000000009999",
    ):
        assert doc_fields.parse_nib(other) is None


def test_a_tax_number_needs_two_readings_and_the_name_too():
    for text, parse, digit in (
        (CARD_16, doc_fields.parse_npwp, "1234"),
        (NIB, doc_fields.parse_nib, "1234"),
    ):
        right = parse(text)
        assert doc_fields.agree_named(right, parse(text)) == right
        assert doc_fields.agree_named(right, None) is None
        misread = parse(text.replace(digit, "1284"))
        assert misread and doc_fields.agree_named(right, misread) is None
        assert doc_fields.agree_named(misread, right) is None
        other_name = parse(text.replace("SYNTHETIC", "SYNTHETlC X"))
        assert doc_fields.agree_named(right, other_name)["printed_name"] is None


def test_a_company_is_matched_by_its_whole_name_and_legal_form():
    same = doc_fields.names_company
    for printed in (
        "PT. Synthétic Maju",
        "SYNTHETIC MAJU, PT",
        "P.T. SYNTHETIC MAJU",
        "PT.SYNTHETIC MAJU",
    ):
        assert same(printed, "PT Synthetic Maju")
    for printed, company in (
        ("SYNTHETIC MAJU", "PT Synthetic Maju"),  # the current tax card may leave the form out
        ("SYNTHETIC MAJU", "Synthetic Maju"),  # and a person may have the same name
        ("PT SYNTHETIC MAJU", "CV Synthetic Maju"),
        ("PT SYNTHETIC MAJU", "PT Maju Synthetic"),
        ("PT SYNTHETIC MAJU", "PT Synthetic Maju Abadi"),
        ("PT SYNTHETIC MAJU", "Synthetic Maju"),
        ("PT SYNTHETIC MAJU \u0411\u0430\u043b\u0438", "PT Synthetic Maju"),
        ("PT", "PT"),
        (None, None),
    ):
        assert not same(printed, company), (printed, company)
