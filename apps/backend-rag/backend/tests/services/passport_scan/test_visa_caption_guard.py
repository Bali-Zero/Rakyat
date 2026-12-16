"""Synthetic pages for the veto before the two Pro readings agree."""

import itertools
from unittest.mock import AsyncMock

import pytest

from backend.services.passport_scan import doc_fields, pro_ocr
from backend.services.passport_scan.visa_evidence import single_visa_record

STAY = """VISIT STAY PERMIT
Name: SAMPLE HOLDER
PERMIT NUMBER: TEST00001
STAY PERMIT EXPIRY: 14/05/2027
STAY PERMIT INDEX: D122B15
Passport Number: TEST12345
DATE OF ISSUE: 05/11/2026"""
GRANT = """DIREKTORAT JENDERAL IMIGRASI
Dear SAMPLE HOLDER D12
E-VISA
Name : SAMPLE HOLDER
Sex: M   Visa No. : SYNTH5678
Jenis Kelamin Nomor Visa
Place of Birth: TEST CITY
Date of Birth : 06/02/1980   Visa Type : Multiple Entry
Tanggal Lahir   Tipe Visa
Passport No. : TEST12345    Must be used before : 31/10/2027
No. Paspor   Harus digunakan sebelum
Date of issue : 01/11/2026"""


@pytest.mark.parametrize(
    "code", ["C1", "D12", "B211A", "D122B15", "E28A2C11", "E33G2C12", "E28A 2C11"]
)
def test_one_governed_index_or_a_single_bare_code(code: str) -> None:
    no_code = GRANT.replace(" D12", "")
    assert single_visa_record(GRANT.replace("D12", code))
    assert single_visa_record(no_code + "\nIndex: " + code)
    assert single_visa_record(no_code.replace("E-VISA", "E-VISA\nVisa Index: " + code))
    assert single_visa_record(GRANT + "\nAddress: SAMPLE BLOCK\n" + code)
    for line in (
        code,
        "Visa Type : " + code,
        "Index : " + code,
        "Sex: X    Indeks Izin Tinggal " + code,
    ):
        assert not single_visa_record(GRANT + "\n" + line), line
    for separator in (" ", "       ", ", ", " / ", "\n"):
        assert not single_visa_record(GRANT.replace("D12", code + separator + "D12"))
    assert not single_visa_record("DISCLAIMER\n" + code, appendix=True)
    assert not single_visa_record(
        GRANT.replace("D12", "").replace("Name :", f"Place of Birth: SAMPLE\n{code}\nName :")
        + "\nIndex: C1"
    )


@pytest.mark.parametrize(
    "english,translated,other",
    [
        ("Passport No. : TEST12345", "Nomor Paspor", "Passport # : BAD99999"),
        ("Date of Birth : 06/02/1980", "Tanggal Lahir", "Birth Date : 01/01/2001"),
        ("STAY PERMIT EXPIRY: 14-05-2027", "Masa Berlaku Izin Tinggal", "Stay Expiry : 01-01-2030"),
        ("STAY PERMIT INDEX : D12", "Indeks Izin Tinggal", "Visa Index:"),
        ("Full Name: SAMPLE HOLDER", "Nama Lengkap", "Holder Name:"),
        ("Permit Number : ABC12345", "Nomor Izin Tinggal", "Permit No.:"),
        ("Date of Issue : 05/11/2026", "Tanggal Penerbitan", "Issued on :"),
        ("Reference No. : ABC123", "Nomor Referensi", "Reference Number :"),
    ],
)
def test_a_translation_can_match_only_once(english: str, translated: str, other: str) -> None:
    for sep in ("\n", " / ", " "):
        pair = translated + sep + english
        assert single_visa_record(pair), pair
        for extra in (other, english, translated + " :", translated):
            assert not single_visa_record(pair + "   Sex: X   " + extra), (pair, extra)
            assert not single_visa_record(pair + "\n" + extra), (pair, extra)
    assert single_visa_record(english + "\n" + translated)
    assert not single_visa_record(english + "\n" + translated + "  " + translated)


def test_numbers_in_both_orders_in_every_stay_family() -> None:
    names = [
        "Izin Tinggal",
        "Izin Tinggal Kunjungan",
        "Izin Tinggal Terbatas",
        "Izin Tinggal Tetap",
    ]
    for name, suffix, number in itertools.product(
        names, ["", " Elektronik"], ["No.", "No", "Nomor"]
    ):
        subject = name + suffix
        for label in (f"{subject} {number}", f"{number} {subject}"):
            assert not single_visa_record(STAY + "\nSex: M   " + label + " :"), label
            assert not single_visa_record(GRANT + "\n" + label + " : WRONG999"), label


@pytest.mark.parametrize(
    "extra",
    [
        "No.Paspor:",
        "STAY PERMIT\nNUMBER: WRONG123",
        "Nomor\nIzin :",
        "Sex: M    Indeks Izin Masuk Kembali : E28A",
        "Valid until: 03/03/2030",
        "Date of Expiration:",
        "Tanggal Berakhir Izin Tinggal :",
        "Passport-No.:",
        "Name:",
        "Date of issue",
        "Expiry Date : ???",
        "Nama Pemegang: OTHER HOLDER",
        "Re-entry permit number : WRONG999",
        "Passport Number\n: " + "Z" * 500,
        "STAY PERMIT INDEX : C1",
        "E-VISA",
        "Masa Berlaku Izin Masuk Kembali:",
    ],
)
def test_competing_fields_are_not_filtered_by_value(extra: str) -> None:
    assert not single_visa_record(STAY + "\n" + extra)


def test_separate_bilingual_columns_and_embedded_reentry_are_not_duplicates() -> None:
    rows = [
        "LIMITED STAY PERMIT",
        "Nama Lengkap                  Nomor Izin Tinggal",
        "Full name: SAMPLE HOLDER     Permit number: TEST00001",
        "STAY PERMIT EXPIRY: 14/05/2027   RE-ENTRY PERMIT EXPIRY : 05/05/2027",
        "Masa Berlaku Izin Tinggal        Masa Berlaku Izin Masuk Kembali",
        "Re-entry permit number / Nomor Izin Masuk Kembali : IMK99999",
        "Date of issue : 01/11/2026",
        "Passport Date of Issue: 02/02/2021  Passport Valid Until: 01/01/2030",
        "STAY PERMIT INDEX",
        "E28A2C11",
        "Address : SAMPLE ROAD   Occupation : DIRECTOR",
    ]
    assert single_visa_record("\n".join(rows))
    assert not single_visa_record("\n".join(rows + ["IMK No. :"]))
    assert not single_visa_record("\n".join(rows + ["Izin Masuk Kembali Berlaku Sampai :"]))
    assert single_visa_record("DISCLAIMER\nSponsor must report within 30 days.", appendix=True)
    assert not single_visa_record("DISCLAIMER\nPassport No.: BAD12345", appendix=True)
    assert not single_visa_record("E-VISA\nC1\nName: HOLDER\nITAS")
    assert single_visa_record(GRANT + "\nDuration of Stay: 30 DAYS  Payment Receipt No.: C1123456")


@pytest.mark.parametrize(
    "page",
    [
        STAY,
        GRANT,
        STAY.replace("VISIT STAY", "RE-ENTRY"),
        "LIMITED STAY PERMIT\nPERMIT NUMBER : TEST12345 STAY / MULTIPLE ENTRIES PERMIT EXPIRY : 08/06/2027\nPassport Number Nomor Paspor : X1234567",
        "no usable fields",
    ],
)
def test_a_clean_input_keeps_exact_legacy_fields(page: str) -> None:
    parse, agree, _ = pro_ocr._DOC_PARSERS["visa"]
    assert single_visa_record(page)
    assert parse(page) == doc_fields.parse_visa(page)
    assert agree is doc_fields.agree_visa


@pytest.mark.asyncio
@pytest.mark.parametrize("where", ["first", "text", "second", "missing", "clean"])
async def test_conflict_vetoes_the_whole_read_not_just_one_ocr_pass(
    monkeypatch, where: str
) -> None:
    bad = STAY + "\nIzin Tinggal Kunjungan No. : WRONG999"
    monkeypatch.setattr(pro_ocr.apple_vision_ocr, "available", lambda: True)
    monkeypatch.setattr(pro_ocr, "_prepare_image", AsyncMock(return_value=b"first"))
    alt = AsyncMock(return_value=b"second")
    monkeypatch.setattr(pro_ocr, "_pdf_first_page_png", alt)
    vision = AsyncMock(
        side_effect=[bad if where == "first" else STAY, bad if where == "second" else STAY]
    )
    monkeypatch.setattr(pro_ocr, "_vision_rows", vision)
    monkeypatch.setattr(pro_ocr, "_pdf_child", AsyncMock(return_value=b"[]"))
    monkeypatch.setattr(
        pro_ocr.apple_vision_ocr,
        "group_rows",
        lambda _: bad if where == "text" else STAY if where == "clean" else "",
    )
    fields = await pro_ocr.read_document(b"%PDF-test", "application/pdf", "visa")
    if where in {"clean", "missing"}:
        assert (
            fields
            and fields["visa_number"] == "TEST00001"
            and fields["expiry_date"] == "2027-05-14"
        )
    else:
        assert fields is None
    assert alt.await_count == int(where in {"second", "missing"})


@pytest.mark.parametrize(
    "extra",
    [
        "Sex: M   Index E28A2C11",
        "Sex: M Index C1",
        "Sex: M    Indeks",
        "Sex: M\tIndex = C1",
        "Sex: M     E28A2C11",
        "C1    Sex: M",
        "Code : D12",
        "Passport# : BAD",
        "Passport No.# : BAD",
        "Sex: M   Name",
        "Sex: M   Name = SECOND HOLDER",
        "Batas Akhir Masuk : 01/10/2027",
        "Visa Type : Tourist",
        "VISA TYPE :",
    ],
)
def test_empty_competing_headings_and_side_columns(extra: str) -> None:
    assert not single_visa_record(GRANT + "\n" + extra)


@pytest.mark.parametrize(
    "extra",
    [
        "Passport No. :     E1234567",
        "Payment Receipt No. :     C112345",
        "Visa No. :     D1234567",
        "Address: BLOCK   C1",
        "Address: EXAMPLE ROAD\nC1",
    ],
)
def test_separate_values_governed_by_another_field_are_not_indexes(extra: str) -> None:
    grant = GRANT.replace("Passport No. : TEST12345    ", "").replace("No. Paspor   ", "")
    grant = grant.replace("   Visa No. : SYNTH5678", "").replace(" Nomor Visa", "")
    assert single_visa_record(grant + "\n" + extra)


@pytest.mark.parametrize("kind", ["Nota", "Bukti", "Kode", "Resi"])
def test_birthplace_and_receipt_each_have_a_translation_in_their_column(kind: str) -> None:
    sheet = GRANT.replace(
        "Place of Birth: TEST CITY",
        "Place of Birth: TEST CITY     Payment Receipt No. : C1123456\n"
        f"Tempat Lahir                   Nomor {kind} Pembayaran",
    )
    assert single_visa_record(sheet)
    assert not single_visa_record(sheet + "\nPlace of Birth: WRONG")


@pytest.mark.parametrize(
    "tail",
    [
        "Date\nof\nBirth : ???",
        "Passport\nNo.: OTHER",
        "Nomor\nIzin\nTinggal:",
        "Address: SAMPLE STREET\nUnrelated field: VALUE\nE28A2C11",
    ],
)
def test_an_unreadable_wrap_or_end_of_address_does_not_hide_a_field(tail: str) -> None:
    assert not single_visa_record(GRANT + "\n" + tail)
