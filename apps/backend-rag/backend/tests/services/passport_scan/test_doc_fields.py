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
    out = parse_visa(text)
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
    assert parse_visa(text)["expiry_date"] is None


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
