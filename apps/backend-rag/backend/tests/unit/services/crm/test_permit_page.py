"""The archive reader on the designs that the immigration printed since 2022. Invented people."""

from datetime import date
from io import BytesIO

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from backend.services.crm import permit_page as reader
from backend.services.crm.permit_page import NotAPermit, parse_page, read_archive_pdf
from backend.tests.unit.routers.test_issued_stay_permits import pdf

CARD = """ADA MARIA EXAMPLE
PERMIT NUMBER : E33F2C22EA000111-C
STAY PERMIT EXPIRY : 04/02/2027
STAY PERMIT INDEX
E33F2C22
Place / Date of Birth : SAMPLE CITY / 30-07-1959
Tempat / Tanggal Lahir
Passport Number : 45000001
Nomor Paspor
Passport Expiry : 30-05-2031
Tanggal Habis Berlaku Paspor
Address : SAMPLE STREET NO. 8, SAMPLE REGION
Guarantor : SAMPLE SPONSOR
DISCLAIMER:
2. This stay permit can be extended or converted it into permanent stay permit.
Kab. Sample, 12 January 2026
KANTOR IMIGRASI KELAS I SAMPLE"""
OFFICE = """KANIM KELAS I KHUSUS SAMPLE
IZIN TINGGAL TERBATAS ELEKTRONIK
ELECTRONIC LIMITED STAY PERMIT
NIORA : IM2XXX00001
Permit Number : 2C12E00001-W
Stay/Multiple Entries Permit Expiry : 10-12-2024
Stay Permit Index : I C
Full Name : ADA MARIA EXAMPLE
Place / Date of Birth : SMP / 12-02-1988
Passport Number : C00000001
Passport Expiry : 17-07-2028
Guarantor Name : PT. SAMPLE
DISCLAIMER :
2. This Limited Stay Permit must be attach to the bearer's Passport at all times
Denpasar, 08-11-2022
Head of Kelas I Sample Immigration Office."""
VISA = """DIREKTORAT JENDERAL IMIGRASI
Dear Mrs.
ADA MARIA EXAMPLE
E33F
EVISA
Name : ADA MARIA Reference No. : 2250225E33F000001
Nama EXAMPLE Nomor Referensi
Sex : FEMALE Visa No. : 25E33F000001
Date of Birth : 03/08/1959 Visa Type : Limited Stay Visa
Tanggal Lahir Tipe Visa
Nationality : SAMPLE Date of issue : 27/02/2025
Passport No. : 770000001 Must be used before : 27/05/2025
No. Paspor Harus digunakan paling lambat sebelum
Passport Expiry Date : 16/11/2033 Duration of Stay : 1 YEAR
DISCLAIMER:
1. Please note, that information on any processed e-visa cannot be changed."""
LETTER = """DIREKTORAT JENDERAL IMIGRASI
Jakarta, 19/08/2022
Yth, C314
ADA MARIA EXAMPLE
SAMPLE VILLAS 8, SAMPLE REGION
Bersama ini kami sampaikan bahwa permohonan visa anda telah disetujui dengan data sebagai berikut:
A. DATA VISA
ID/Nomor Permohonan : 170000000000001
Nomor Register Visa : 2A13IM00001EW
Nomor e-Visa : EVW0000001LN
Tanggal Terakhir Visa dapat digunakan : 19/11/2022
B. DATA ORANG ASING
Tanggal, Bulan & Tahun Lahir : 10/06/1970
Nomor Paspor : YA0000001
Tanggal Berakhir Paspor : 29/06/2025"""


def expected(kind, number, index, passport, birth, issue, **last):
    return {
        "permit_kind": kind,
        "holder_name": "ADA MARIA EXAMPLE",
        "passport_number": passport,
        "visa_number": number,
        "visa_index": index,
        "birth_date": birth,
        "issue_date": issue,
        **last,
    }


READ = {
    CARD: expected(
        *("itas", "E33F2C22EA000111-C", "E33F2C22", "45000001", "1959-07-30", "2026-01-12"),
        expiry_date="2027-02-04",
    ),
    OFFICE: expected(
        *("itas", "2C12E00001-W", "I C", "C00000001", "1988-02-12", "2022-11-08"),
        expiry_date="2024-12-10",
    ),
    VISA: expected(
        *("evisa", "25E33F000001", "E33F", "770000001", "1959-08-03", "2025-02-27"),
        entry_deadline="2025-05-27",
    ),
    LETTER: expected(
        *("evisa", "EVW0000001LN", "C314", "YA0000001", "1970-06-10", "2022-08-19"),
        entry_deadline="2022-11-19",
    ),
}


def sheets(*pages):
    writer = PdfWriter()
    for page in pages:
        writer.append(BytesIO(page))
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def printed(text):
    return pdf([row.replace("(", "\\(").replace(")", "\\)") for row in text.splitlines()])


@pytest.mark.parametrize("text", READ, ids=["card", "office", "visa", "letter"])
def test_every_design_in_a_real_file(text):
    assert read_archive_pdf(printed(text)) == READ[text]
    # The receipt, a blank page or a letter beside the permit do not hide it.
    assert read_archive_pdf(sheets(pdf([]), pdf(["A LETTER"]), printed(text))) == READ[text]


def test_the_translation_can_come_before_the_value():
    text = VISA.replace("Passport No. : 770000001", "Passport No.\nNo. Paspor\n: 770000001")
    assert parse_page(text) == READ[VISA]


def test_an_arrival_visa_and_an_index_without_letter():
    text = VISA.replace("EVISA", "EVOA").replace("E33F\n", "211A\n")
    assert parse_page(text) == {**READ[VISA], "visa_index": "211A"}


@pytest.mark.parametrize(
    ("old", "new", "kind"),
    [
        ("converted it into permanent", "converted it into limited", "itk"),
        (
            "2. This stay permit can be extended or converted it into permanent stay permit.\n",
            "",
            "itas",
        ),
        ("2. This stay", "A Visit Stay Permit originating from a Visit Visa.\n2. This stay", None),
    ],
)
def test_the_notes_say_which_permit_it_is(old, new, kind):
    assert old in CARD
    page = parse_page(CARD.replace(old, new))
    assert (page and page["permit_kind"]) == kind


@pytest.mark.parametrize(
    ("text", "old", "new"),
    [
        (
            CARD,
            "Passport Number : 45000001",
            "Passport Number : 45000001\nPassport Number : 45000002",
        ),
        (CARD, "Passport Number : 45000001", "Passport Number :"),
        (CARD, "04/02/2027", "04/02/2027X"),
        (CARD, "04/02/2027", "31/02/2027"),
        (CARD, "04/02/2027", "04/02/2025"),
        (CARD, "04/02/2027", "04/02/2062"),
        (CARD, "12 January 2026", "12 January 2099"),
        (CARD, "12 January 2026", "12 January"),
        (CARD, "30-07-1959", "30-07-2026"),
        (CARD, "ADA MARIA EXAMPLE\n", ""),
        (CARD, "ADA MARIA EXAMPLE", "ADA 0 EXAMPLE"),
        (CARD, "45000001", "E33F2C22EA000111-C"),
        (VISA, "Visa No. : 25E33F000001", "Visa No."),
        (VISA, "27/05/2025", ""),
        (LETTER, "Yth, C314\nADA MARIA EXAMPLE\n", ""),
        (LETTER, "Jakarta, 19/08/2022\n", ""),
    ],
)
def test_a_missing_doubled_or_impossible_value_gives_no_page(text, old, new):
    assert parse_page(text) == READ[text]
    assert old in text
    assert parse_page(text.replace(old, new)) is None


def test_a_permit_is_not_issued_tomorrow(monkeypatch):
    monkeypatch.setattr(reader, "business_today", lambda: date(2026, 1, 11))
    assert parse_page(CARD) is None
    monkeypatch.setattr(reader, "business_today", lambda: date(2026, 1, 12))
    assert parse_page(CARD) == READ[CARD]


def test_two_readings_must_give_the_same_page(monkeypatch):
    real, seen = reader.parse_page, []

    def second_sees_another_day(text):
        page = real(text)
        seen.append(text)
        return {**page, "expiry_date": "2027-02-05"} if page and len(seen) > 1 else page

    monkeypatch.setattr(reader, "parse_page", second_sees_another_day)
    with pytest.raises(NotAPermit):
        read_archive_pdf(printed(CARD))


def test_the_index_alone_may_be_missing():
    page = READ[CARD]
    assert reader.agreed(page, {**page, "visa_index": ""}) == {**page, "visa_index": ""}
    assert reader.agreed(page, {**page, "holder_name": "ADA"}) is None


def test_more_permits_in_a_file():
    older = CARD.replace("2027", "2026").replace("2026\nKANTOR", "2025\nKANTOR")
    assert read_archive_pdf(sheets(printed(CARD), printed(older))) == READ[CARD]
    with pytest.raises(NotAPermit, match="two_people"):
        read_archive_pdf(sheets(printed(CARD), printed(CARD.replace("45000001", "45000002"))))


def test_the_text_behind_a_scan_is_not_read():
    page = PdfReader(BytesIO(printed(CARD))).pages[0]
    writer = PdfWriter()
    page = writer.add_page(page)
    stream = DecodedStreamObject()
    stream.set_data(page.get_contents().get_data().replace(b"BT ", b"BT 3 Tr "))
    page[NameObject("/Contents")] = writer._add_object(stream)
    out = BytesIO()
    writer.write(out)
    for data in (out.getvalue(), pdf([]), b"image", b"%PDF-broken"):
        with pytest.raises(NotAPermit):
            read_archive_pdf(data)
