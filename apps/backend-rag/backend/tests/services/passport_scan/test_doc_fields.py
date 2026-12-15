"""Label reading of visa and stay permit pages. Every value here is synthetic."""

import time

import pytest

from backend.services.passport_scan import doc_fields
from backend.services.passport_scan.doc_fields import parse_visa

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
        "visa_number": "D12ZZ500ZZ260500001",
        "expiry_date": "2027-06-08",
        "issue_date": "2026-12-11",
        "full_name": "JANE TESTER",
        "sponsor": "PT SYNTHETIC SAMPLE",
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
    assert out["full_name"] == "JOHN SAMPLE"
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


def test_no_guarantor_is_no_sponsor():
    out = parse_visa(ITAS.replace("PT SYNTHETIC SAMPLE", "-"))
    assert out["sponsor"] is None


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


def test_guarantor_name_is_never_the_holder():
    text = (
        "LIMITED STAY PERMIT\nJOHN SAMPLE\n"
        "PERMIT NUMBER : D12ZZ500ZZ260500001 STAY PERMIT EXPIRY : 08/06/2027\n"
        "Guarantor / Name : JANE TESTER\nPassport Number : P7654321\n"
    )
    out = parse_visa(text)
    assert out["full_name"] == "JOHN SAMPLE"
    assert out["passport_number"] == "P7654321"


@pytest.mark.parametrize(
    ("guarantor", "sponsor"),
    [
        ("Guarantor Name : ALEX PARTNER", "ALEX PARTNER"),
        ("Nama Penjamin : ALEX PARTNER", "ALEX PARTNER"),
        ("Sponsor / Name : ALEX PARTNER", None),  # touching captions of two fields: ambiguous
    ],
)
def test_guarantor_captions_never_give_the_holder(guarantor, sponsor):
    out = parse_visa(ITAS.replace("Guarantor Penjamin : PT SYNTHETIC SAMPLE", guarantor))
    assert out["full_name"] == "JANE TESTER" and out["sponsor"] == sponsor
    no_holder = ITAS.replace("JANE TESTER\n", "").replace(
        "Guarantor Penjamin : PT SYNTHETIC SAMPLE", guarantor
    )
    assert parse_visa(no_holder)["full_name"] is None


def test_guarantor_header_row_then_name_row_is_not_the_holder():
    text = BASE.replace(
        "D12ZZ500ZZ260500001", "D12ZZ500ZZ260500001 STAY PERMIT EXPIRY : 08/06/2027"
    )
    out = parse_visa("JOHN SAMPLE\n" + text + "Guarantor\nName : JANE TESTER\n")
    assert out["full_name"] == "JOHN SAMPLE"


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
    assert out["passport_number"] is None and out["sponsor"] is None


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


@pytest.mark.parametrize(
    "guarantor", ["Guarantor : SYNTHETIC SPONSOR", "Guarantor Penjamin : ACME NAME INDEX LTD"]
)
def test_a_caption_word_inside_a_value_does_not_cut_it(guarantor):
    out = parse_visa(ITAS.replace("Guarantor Penjamin : PT SYNTHETIC SAMPLE", guarantor))
    assert out["sponsor"] == guarantor.split(": ")[1]
    assert out["visa_type"] == "ITAS"


_PERMIT_ROW = "PERMIT NUMBER : D12ZZ500ZZ260500001 STAY PERMIT EXPIRY : 08/06/2027"


@pytest.mark.parametrize(
    "tail",
    [
        "Guarantor : PT SAMPLE Name : JANE TESTER",
        "Guarantor\nPT SAMPLE\nName : JANE TESTER",
        "Guarantor / Name : JANE TESTER",
        "Penjamin : PT SAMPLE\nNama : JANE TESTER",
    ],
)
def test_a_name_after_the_guarantor_caption_is_never_the_holder(tail):
    fields = parse_visa(f"LIMITED STAY PERMIT\nJOHN SAMPLE\n{_PERMIT_ROW}\n{tail}")
    assert fields is not None
    assert fields["full_name"] == "JOHN SAMPLE"


def test_a_guarantor_block_above_the_permit_number_gives_no_holder():
    fields = parse_visa(f"LIMITED STAY PERMIT\nGuarantor : PT SAMPLE\nJANE TESTER\n{_PERMIT_ROW}")
    assert fields is not None
    assert fields["full_name"] is None


def test_the_legal_notes_never_become_a_field():
    fields = parse_visa(
        f"LIMITED STAY PERMIT\nJOHN SAMPLE\n{_PERMIT_ROW}\nSTAY PERMIT INDEX D12ZZ5\n"
        "Guarantor Penjamin : -\nDISCLAIMER:\n1. Every changes of civil status, occupation,\n"
        "Guarantor, or change of address must be reported\nSponsor must report : within 90 days\n"
        "Jakarta, 12 December 2026"
    )
    assert fields is not None
    assert fields["sponsor"] is None
    assert fields["issue_date"] == "2026-12-12"
    no_header = parse_visa(
        f"JOHN SAMPLE\n{_PERMIT_ROW}\nGuarantor, or change of address must be reported"
    )
    assert no_header is not None
    assert no_header["sponsor"] is None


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
    "visa_type": {"ITAS", "D12ZZ5"},
    "visa_number": {"D12ZZ500ZZ260500001"},
    "expiry_date": {"2027-06-08"},
    "issue_date": {"2026-12-11"},
    "passport_number": {"X1234567"},
}
_WORDS = {"full_name": {"JANE", "TESTER"}, "sponsor": {"PT", "SYNTHETIC", "SAMPLE"}}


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


def test_two_holder_candidates_that_differ_give_no_holder():
    out = parse_visa(ITAS.replace(_GUARANTOR + "PT SYNTHETIC SAMPLE", "Name : MARIO ROSSI"))
    assert out["full_name"] is None
    assert out["expiry_date"] == "2027-06-08"
    same = parse_visa(ITAS.replace(_GUARANTOR + "PT SYNTHETIC SAMPLE", "Name : Jane Tester"))
    assert same["full_name"].upper() == "JANE TESTER"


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
    assert clean["full_name"] == "JANE TESTER"
    assert clean["sponsor"] in {"PT SYNTHETIC SAMPLE", None}
    seen = 0
    for rows in _damaged(page.splitlines()):
        out = parse_visa("\n".join(rows))
        seen += out is not None
        for field, allowed in _TRUE.items() if out else ():
            assert out[field] is None or out[field] in allowed, (field, out[field], rows)
        for field, allowed in _WORDS.items() if out else ():
            assert set((out[field] or "").split()) <= allowed, (field, out[field], rows)
    assert seen > 100


def test_oversized_text_is_refused_and_long_rows_ignored():
    assert parse_visa("x" * 20_001) is None
    assert parse_visa(ITAS + "a" * 500 + "\n") == parse_visa(ITAS)


@pytest.mark.parametrize(
    "unit", ["PERMIT NUMBER : A ", "STAY PERMIT EXPIRY : 1 ", "Guarantor : A "]
)
def test_parsing_cost_stays_linear(unit):
    start = time.monotonic()
    parse_visa(BASE + unit * 4000)
    parse_visa(BASE + (unit.strip() + "\n") * 4000)
    parse_visa((BASE + (unit.strip() + "\n") * 900)[:20_000])
    assert time.monotonic() - start < 0.5


def test_a_cyrillic_twin_letter_reads_as_latin_and_never_as_a_digit():
    out = parse_visa(ITAS.replace("PT SYNTHETIC SAMPLE", "PT CONTOH PRATA\u041c\u0410"))
    assert out["sponsor"] == "PT CONTOH PRATAMA"
    assert parse_visa(f"{_PERMIT_ROW[:-4]}2\u041e27") is None


@pytest.mark.parametrize("digit", ["\uff11", "\u0661", "\u0967"])
def test_only_ascii_digits_are_digits(digit):
    late = f"PERMIT NUMBER : D12ZZ500ZZ260500001\nSTAY PERMIT EXPIRY : 08/06/202{digit}"
    assert parse_visa(late) is None


def test_a_caption_without_its_colon_still_ends_the_value_before_it():
    out = parse_visa(f"{_PERMIT_ROW}\nGuarantor : PT SAMPLE Passport Number X1234567")
    assert out["sponsor"] == "PT SAMPLE"
    assert out["passport_number"] == "X1234567"


@pytest.mark.parametrize("above", ["ITAS", "LIMITED STAY PERMIT", "KANTOR IMIGRASI KELAS I CONTOH"])
def test_an_unread_holder_row_never_makes_a_title_the_holder(above):
    assert parse_visa(f"{above}\n{_PERMIT_ROW}")["full_name"] is None
