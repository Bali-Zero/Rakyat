"""Label reading of visa, NPWP and NIB pages. Every value here is synthetic."""

import pytest

from backend.services.passport_scan.doc_fields import parse_nib, parse_npwp, parse_visa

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
    out = parse_visa(text.replace(CITY_DATE, CAPTIONED))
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
    assert parse_visa(text.replace(CITY_DATE, CAPTIONED))["expiry_date"] is None


def test_combined_stay_and_multiple_reentry_expiry_is_the_stay_expiry():
    text = ITAS.replace(
        "STAY PERMIT EXPIRY : 08/06/2027", "STAY / MULTIPLE ENTRIES PERMIT EXPIRY : 08/06/2027"
    )
    assert parse_visa(text)["expiry_date"] == "2027-06-08"


def test_no_guarantor_is_no_sponsor():
    out = parse_visa(ITAS.replace("PT SYNTHETIC SAMPLE", "-"))
    assert out["sponsor"] is None


def test_two_permit_numbers_leave_no_visa():
    text = ITAS + "RE-ENTRY PERMIT NUMBER : D12ZZ500ZZ260500002\n"
    assert parse_visa(text) is None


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


NPWP_CARD = """KEMENTERIAN KEUANGAN REPUBLIK INDONESIA
KARTU NPWP
1000 0000 0000 0001
JANE TESTER
JL CONTOH NO 1, KEL SAMPEL, KOTA DENPASAR
KPP PRATAMA DENPASAR BARAT
TANGGAL TERDAFTAR 04/02/2026
"""


def test_npwp_card_without_labels_is_read():
    out = parse_npwp(NPWP_CARD)
    assert out == {
        "npwp_number": "1000000000000001",
        "full_name": "JANE TESTER",
        "address": "JL CONTOH NO 1, KEL SAMPEL, KOTA DENPASAR",
        "kpp_name": "KPP PRATAMA DENPASAR BARAT",
        "registration_date": "2026-02-04",
        "city": "Denpasar",
    }


def test_npwp_labelled_fifteen_digit_letter():
    text = """DIREKTORAT JENDERAL PAJAK
SURAT KETERANGAN TERDAFTAR
NPWP : 12.345.678.9-012.345
Nama : PT CONTOH SAMPEL
Alamat : JL TEST NO 2 BADUNG
Kantor Pelayanan Pajak : KPP PRATAMA BADUNG
Tanggal Terdaftar : 4 Februari 2026
"""
    out = parse_npwp(text)
    assert out["npwp_number"] == "123456789012345"
    assert out["full_name"] == "PT CONTOH SAMPEL"
    assert out["address"] == "JL TEST NO 2 BADUNG"
    assert out["kpp_name"] == "KPP PRATAMA BADUNG"
    assert out["registration_date"] == "2026-02-04"
    assert out["city"] is None


def test_npwp_tax_return_is_not_a_card():
    text = NPWP_CARD + "SPT TAHUNAN PPh\nTAHUN PAJAK 2025\nPERIODE PEMBUKUAN 01-2025\n"
    assert parse_npwp(text) is None


def test_npwp_without_a_tax_marker_is_none():
    assert parse_npwp("1000 0000 0000 0001\nJANE TESTER\n") is None


@pytest.mark.parametrize("number", ["1000 0000 0000 01", "1000 0000 0000 0001 5", "12345"])
def test_npwp_wrong_digit_count_is_none(number):
    assert parse_npwp(NPWP_CARD.replace("1000 0000 0000 0001", number)) is None


def test_npwp_two_different_numbers_is_none():
    assert parse_npwp(NPWP_CARD + "NPWP 12.345.678.9-012.345\n") is None


def test_npwp_same_number_twice_is_one_number():
    out = parse_npwp(NPWP_CARD + "NPWP 1000000000000001\n")
    assert out["npwp_number"] == "1000000000000001"


def test_npwp_two_cities_leave_the_city_empty():
    out = parse_npwp(NPWP_CARD.replace("KOTA DENPASAR", "KOTA DENPASAR, KAB BADUNG"))
    assert out["city"] is None


NIB_PAGE = """Nomor Induk Berusaha: 1234567890123
1. Nama Pelaku Usaha : PT CONTOH SAMPEL
Alamat Kantor : JL TEST NO 3 JAKARTA
KBLI 47711 56101
Kode 12345 Jumlah 99999
Diterbitkan di Jakarta, tanggal: 6 Februari 2026
"""


def test_nib_page_is_read():
    assert parse_nib(NIB_PAGE) == {
        "nib_number": "1234567890123",
        "company_name": "PT CONTOH SAMPEL",
        "kbli_codes": ["47711", "56101"],
        "address": "JL TEST NO 3 JAKARTA",
        "issue_date": "2026-02-06",
    }


def test_nib_kbli_codes_only_from_kbli_rows():
    out = parse_nib(NIB_PAGE.replace("KBLI 47711 56101", "Kegiatan 47711 56101"))
    assert out["kbli_codes"] == []


def test_nib_kbli_needs_exactly_five_digits():
    out = parse_nib(NIB_PAGE.replace("KBLI 47711 56101", "KBLI 4771 561011 47711"))
    assert out["kbli_codes"] == ["47711"]


@pytest.mark.parametrize("digits", ["123456789012", "12345678901234"])
def test_nib_wrong_digit_count_is_none(digits):
    assert parse_nib(NIB_PAGE.replace("1234567890123", digits)) is None


def test_nib_two_numbers_is_none():
    assert parse_nib(NIB_PAGE + "Nomor Induk Berusaha: 9999999999999\n") is None


def test_nib_two_company_names_leave_the_name_empty():
    out = parse_nib(NIB_PAGE + "1. Nama Pelaku Usaha : PT LAIN\n")
    assert out["company_name"] is None
    assert out["nib_number"] == "1234567890123"


def test_a_page_without_a_nib_is_none():
    assert parse_nib(NPWP_CARD) is None
    assert parse_nib("") is None


# --- round 2: every reproduction of the review, and the generated caption-pair check ---

import time  # noqa: E402

from backend.services.passport_scan import doc_fields  # noqa: E402

CITY_DATE, CAPTIONED = "Kab. Badung, 11 December 2026", "Date of issue : 11/12/2026"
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
    out = parse_visa(damaged.replace(CITY_DATE, CAPTIONED))
    assert out["expiry_date"] is None


def test_two_different_values_for_any_field_leave_it_empty():
    out = parse_visa(ITAS + "Passport Number : P0000001\nGuarantor : PT OTHER\n")
    assert out["passport_number"] is None and out["sponsor"] is None


def test_npwp_letter_in_the_number_is_not_repaired_or_shortened():
    assert parse_npwp("NPWP : 100000000000000O\nJANE TESTER") is None
    assert parse_npwp("NPWP : 1000000000000001O\nJANE TESTER") is None
    assert parse_npwp("NPWP : 10000000000000O1\nJANE TESTER") is None


def test_npwp_16_digit_form_of_the_15_digit_number_is_one_number():
    out = parse_npwp("NPWP : 12.345.678.9-012.345\nNPWP : 0123456789012345\nNama : PT X\n")
    assert out["npwp_number"] == "0123456789012345"
    assert parse_npwp("NPWP : 12.345.678.9-012.345\nNPWP : 1123456789012345\n") is None


def test_npwp_conflicting_addresses_are_none():
    out = parse_npwp("NPWP: 1000000000000001\nAlamat : JL ONE\nAlamat : JL TWO\n")
    assert out["address"] is None


def test_nib_merged_labels_do_not_contaminate_a_value():
    text = (
        "Nomor Induk Berusaha: 1234567890123\n"
        "1. Nama Pelaku Usaha : PT SAMPLE Alamat Kantor : JL TEST NO 1\n"
    )
    out = parse_nib(text)
    assert out["company_name"] == "PT SAMPLE"
    assert out["address"] == "JL TEST NO 1"


def test_nib_sink_captions_are_not_the_office_address():
    text = NIB_PAGE + "Alamat Usaha : JL LAIN\nNPWP : 1000000000000001\n"
    out = parse_nib(text)
    assert out["address"] == "JL TEST NO 3 JAKARTA"


@pytest.mark.parametrize("parser", [parse_visa, parse_npwp, parse_nib])
def test_oversized_text_is_refused_and_long_rows_ignored(parser):
    assert parser("x" * 20_001) is None
    assert parser("Nomor Induk Berusaha: 1234567890123\n" + "a" * 500 + "\n") in (
        None,
        parser("Nomor Induk Berusaha: 1234567890123"),
    )


@pytest.mark.parametrize(
    ("parser", "unit", "head"),
    [
        (parse_nib, "Diterbitkan di A ", "Nomor Induk Berusaha: 1234567890123\n"),
        (parse_nib, "Nama Pelaku Usaha : A ", "Nomor Induk Berusaha: 1234567890123\n"),
        (parse_visa, "PERMIT NUMBER : A ", BASE),
        (parse_visa, "STAY PERMIT EXPIRY : 1 ", BASE),
        (parse_npwp, "NPWP : 1 ", "KPP X\n"),
        (parse_npwp, "Alamat : 1 ", "KPP X\n"),
    ],
)
def test_parsing_cost_stays_linear(parser, unit, head):
    start = time.monotonic()
    parser(head + unit * 4000)
    parser(head + (unit.strip() + "\n") * 4000)
    assert time.monotonic() - start < 0.2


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


def test_a_company_name_with_a_caption_word_is_kept_whole():
    out = parse_nib(NIB_PAGE.replace("PT CONTOH SAMPEL", "PT NAMA ALAMAT KBLI SAMPEL"))
    assert out["company_name"] == "PT NAMA ALAMAT KBLI SAMPEL"


def test_a_cyrillic_twin_letter_reads_as_latin_and_never_as_a_digit():
    fields = parse_nib(
        "NOMOR INDUK BERUSAHA: 0000000000017\nNama Pelaku Usaha : PT CONTOH PRATA\u041c\u0410"
    )
    assert fields is not None
    assert fields["company_name"] == "PT CONTOH PRATAMA"
    assert parse_npwp("NPWP : 100000000000000\u041e\nCONTOH") is None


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


@pytest.mark.parametrize("digit", ["\uff11", "\u0661", "\u0967"])
def test_only_ascii_digits_are_digits(digit):
    assert parse_npwp(f"NPWP : 100000000000000{digit}\nJANE TESTER") is None
    assert parse_npwp(f"NPWP : 10000000000000{digit}\nJANE TESTER") is None
    assert parse_nib(f"NOMOR INDUK BERUSAHA: 123456789012{digit}") is None
    late = f"PERMIT NUMBER : D12ZZ500ZZ260500001\nSTAY PERMIT EXPIRY : 08/06/202{digit}"
    assert parse_visa(late) is None


def test_a_caption_without_its_colon_still_ends_the_value_before_it():
    fields = parse_nib(
        "NIB: 1234567890123\nNama Pelaku Usaha : PT SAMPLE Alamat Kantor JL TEST NO 1"
    )
    assert fields is not None
    assert fields["company_name"] == "PT SAMPLE"
    assert fields["address"] == "JL TEST NO 1"


@pytest.mark.parametrize("above", ["NIK", "No. Rekening", "JANE TESTER"])
def test_a_digit_row_that_is_not_under_the_tax_office_is_not_an_npwp(above):
    assert parse_npwp(f"KPP PRATAMA CONTOH\n{above}\n3171000000000001\nJANE TESTER") is None


@pytest.mark.parametrize("above", ["KANTOR PELAYANAN PAJAK PRATAMA CONTOH", "NPWP"])
def test_a_digit_row_under_the_tax_office_is_the_npwp(above):
    fields = parse_npwp(f"{above}\n1000 0000 0000 0001\nPT CONTOH")
    assert fields is not None
    assert fields["npwp_number"] == "1000000000000001"
    assert fields["full_name"] == "PT CONTOH"


@pytest.mark.parametrize(
    "below",
    ["KPP PRATAMA CONTOH", "KANTOR WILAYAH CONTOH", "KEMENTERIAN KEUANGAN REPUBLIK INDONESIA"],
)
def test_an_office_under_the_npwp_is_not_the_taxpayer(below):
    fields = parse_npwp(f"NPWP : 1000000000000001\n{below}\nJALAN CONTOH 1")
    assert fields is not None
    assert fields["full_name"] is None
    assert fields["address"] is None
