"""The archive reader on the designs that the immigration printed since 2022. Invented people."""

from datetime import date
from io import BytesIO

import pytest
from PIL import Image
from pypdf import PageObject, PdfReader, PdfWriter, Transformation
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

NOTE = "2. This stay permit can be extended or converted it into permanent stay permit.\n"
VISIT = "2. This stay permit can be extended or converted it into limited stay permit.\n"
PERMANENT = "2. This electronic permanent stay permit is not a proof of citizenship.\n"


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
    ("note", "index", "kind"),
    [
        *((NOTE, "E33F2C22", "itas"), (NOTE, "2CXX", "itas"), ("", "E33F2C22", "itas")),
        *((VISIT, "C8A2B14", "itk"), (VISIT, "B12E21", "itk"), ("", "C8A2B14", "itk")),
        *((PERMANENT, "2C2C2D41", "itap"), ("", "2C2C2D41", "itap"), ("", "E33F", None)),
        *((VISIT, "211A 2B14", "itk"), ("", "E28A 2D41", "itap"), ("", "E28A 2M11", "imk")),
        # The re-entry permit only in a note.
        ("2. Pemegang wajib memiliki Izin Masuk Kembali.\n", "E33F", None),
        # The words and the index do not agree.
        *((NOTE, "E28A 2D41", None), (NOTE, "C314 2E21", None), (NOTE, "2C2C 2D41", None)),
        *((NOTE, "C12 B14", None), (NOTE, "E33F2 C22", "itas")),
        *((VISIT, "E33F2C22", None), (NOTE, "B12E21", None), (PERMANENT, "E33F2C22", None)),
        ("A Visit Stay Permit originating from a Visit Visa.\n" + NOTE, "2CXX", None),
        ("PERMANENT STAY PERMIT\n" + NOTE, "2CXX", None),
    ],
)
def test_the_words_and_the_index_say_which_permit_it_is(note, index, kind):
    page = parse_page(CARD.replace(NOTE, note).replace("INDEX\nE33F2C22", f"INDEX\n{index}"))
    assert (page and page["permit_kind"]) == kind


# The design of the re-entry permit: a title that is artwork, the end of the stay, the notes of a
# visit. Only the number, or the index, says what it is.
RE_ENTRY = CARD.replace(NOTE, VISIT).replace("E33F2C22EA000111-C", "E33F2M11EA000111-C")


def test_a_re_entry_permit_with_the_notes_of_a_visit():
    page = {**READ[CARD], "permit_kind": "imk", "visa_number": "E33F2M11EA000111-C"}
    assert read_archive_pdf(printed(RE_ENTRY)) == page
    by_index = CARD.replace(NOTE, VISIT).replace("INDEX\nE33F2C22", "INDEX\nE33F2M11")
    assert parse_page(by_index)["permit_kind"] == "imk"
    for title in ("RE-ENTRY PERMIT", "MULTIPLE RE-ENTRY PERMIT", "Izin Masuk Kembali"):
        titled = OFFICE.replace("ELECTRONIC LIMITED STAY PERMIT", title)
        assert parse_page(titled) == {**READ[OFFICE], "permit_kind": "imk"}
    # Filed with its stay, the stay speaks, also when the re-entry is newer.
    newer = RE_ENTRY.replace("12 January 2026", "13 January 2026")
    for other in (RE_ENTRY, newer):
        for pages in ((CARD, other), (other, CARD)):
            assert read_archive_pdf(sheets(*map(printed, pages))) == READ[CARD]
    # A stay that ends later than the one in the file: there is a newer stay, and it is not here.
    visa = VISA.replace("770000001", "45000001")
    for other in (OLDER, visa):
        for pages in ((other, RE_ENTRY), (RE_ENTRY, other)):
            with pytest.raises(NotAPermit, match="re_entry_of_another_stay"):
                read_archive_pdf(sheets(*map(printed, pages)))
    # Not a doubt: it was over before the visa, or its own stay is in the file too.
    visa, stay, entry = map(parse_page, (visa, CARD, RE_ENTRY))
    early = {**entry, "issue_date": "2024-06-01", "expiry_date": "2025-02-27"}
    assert reader.latest([visa, early]) == reader.latest([early, visa]) == visa
    # A renewal before the end: the entry of the stay that it replaced is no doubt.
    before = {**entry, "issue_date": "2025-02-12", "expiry_date": "2026-02-04"}
    assert reader.latest([before, stay]) == stay
    # Issued after the stay in the file, with an end of its own, later or not: there is another stay.
    for day, end in (
        *(("2026-06-01", "2026-12-01"), ("2026-06-01", "2027-06-01")),
        (stay["issue_date"], "2026-12-01"),
    ):
        after = {**entry, "issue_date": day, "expiry_date": end}
        with pytest.raises(NotAPermit, match="re_entry_of_another_stay"):
            reader.latest([stay, after])
    with pytest.raises(NotAPermit, match="re_entry_of_another_stay"):
        reader.latest([stay, {**before, "expiry_date": "2027-06-01"}])
    visa |= {"issue_date": "2026-02-01", "entry_deadline": "2026-05-01"}
    assert reader.latest([entry, stay, visa]) == visa
    # Without its stay, the re-entry says more than the visa when it ends after the last day to enter.
    assert reader.latest([{**entry, "expiry_date": "2026-05-01"}, visa]) == visa
    with pytest.raises(NotAPermit, match="re_entry_of_another_stay"):
        reader.latest([{**entry, "expiry_date": "2026-05-02"}, visa])


@pytest.mark.parametrize("kind", ["itk", "imk"])
def test_a_re_entry_permit_is_not_a_stay(kind):
    """Its index is the one of a stay: the title says what it is."""
    titles = "IZIN TINGGAL TERBATAS ELEKTRONIK\nELECTRONIC LIMITED STAY PERMIT"
    card = OFFICE.replace(titles, "VISIT STAY PERMIT" if kind == "itk" else "RE-ENTRY PERMIT")
    card = card.replace("This Limited Stay Permit", "This permit").replace(": I C", ": C12B14")
    page = read_archive_pdf(printed(card))
    assert (page["permit_kind"], page["visa_index"]) == (kind, "C12B14")


@pytest.mark.parametrize(
    ("text", "old", "new", "index"),
    [
        (OFFICE, "I C", "III B", "III B"),
        (OFFICE, "I C", "2C12", "2C12"),
        (OFFICE, " I C", "", ""),
        (CARD, "INDEX\nE33F2C22\n", "INDEX\n", ""),
        (CARD, "INDEX\nE33F2C22\n", "INDEX\nE28A 2C11\n", "E28A 2C11"),
        (CARD, "INDEX\nE33F2C22\n", "INDEX\nC314 2C11\n", "C314 2C11"),
        # The number of the house is not an index.
        (LETTER, "SAMPLE VILLAS 8", "SAMPLE VILLAS B12", "C314"),
        (LETTER, "Yth, C314\nADA MARIA EXAMPLE", "Yth,\nADA MARIA EXAMPLE\nJL. SAMPLE\n123", ""),
        (
            LETTER,
            "Yth, C314\nADA MARIA EXAMPLE\nSAMPLE VILLAS 8",
            "Yth,\nADA MARIA EXAMPLE\nSAMPLE VILLAS 123",
            "",
        ),
        (
            LETTER,
            "Yth, C314\nADA MARIA EXAMPLE\nSAMPLE VILLAS 8, SAMPLE REGION",
            "Yth,\nADA MARIA EXAMPLE\nJL. SAMPLE BALI\nB211A",
            "B211A",
        ),
    ],
)
def test_the_index_is_an_index_or_is_missing(text, old, new, index):
    assert old in text
    assert parse_page(text.replace(old, new)) == {**READ[text], "visa_index": index}


@pytest.mark.parametrize(
    ("text", "old", "new"),
    [
        # A name that can be longer than what is read.
        (OFFICE, "ADA MARIA EXAMPLE", "ADA MARIA\nEXAMPLE"),
        (OFFICE, "ADA MARIA EXAMPLE", "ADA MARIA\nNama Lengkap\nEXAMPLE"),
        (CARD, "ADA MARIA EXAMPLE", "ADA MARIA\nNAMA LENGKAP\nEXAMPLE"),
        (CARD, "ADA MARIA EXAMPLE", "FULL NAME\nADA MARIA\nNAMA LENGKAP\nEXAMPLE"),
        (CARD, "ADA MARIA EXAMPLE", "ADA MARIA EXAMPLESON\nNAMA LENGKAP"),
        (CARD, "ADA MARIA EXAMPLE", "SAMPLE SYNTHETIC\nHOLDER\nCANCELLED"),
        (CARD, "ADA MARIA EXAMPLE", "SAMPLE\nSYNTHETIC HOLDER NAMED\nCANCELLED"),
        (LETTER, "ADA MARIA EXAMPLE", "ADA MARIA\nEXAMPLE"),
        (LETTER, "B. DATA ORANG ASING", "B. DATA ORANG ASING\nNama\nJOHN SAMPLE"),
        (LETTER, "B. DATA ORANG ASING", "B. DATA ORANG ASING\n1. Nama Lengkap : JOHN SAMPLE"),
        # A stray row near the name, or another name on the page.
        (CARD, "ADA MARIA EXAMPLE", "ADA MARIA EXAMPLE\nCANCELLED"),
        (OFFICE, "NIORA :", "Full Name : ADA EXAMPLE\nNIORA :"),
        (OFFICE, "NIORA :", "Nama Lengkap : JOHN SAMPLE\nNIORA :"),
        (OFFICE, "DISCLAIMER", "Nama Lengkap\nJOHN SAMPLE\nDISCLAIMER"),
        (CARD, "DISCLAIMER", "Nama : JOHN SAMPLE\nDISCLAIMER"),
        (CARD, "DISCLAIMER", "Name : JOHN SAMPLE\nDISCLAIMER"),
        (CARD, "DISCLAIMER", "Nama Pemegang : JOHN SAMPLE\nDISCLAIMER"),
        (OFFICE, "Full Name :", "Nama Pemegang : ADA MARIA EXAMPLE\nNama : PT. SAMPLE\nX :"),
        (OFFICE, "Full Name :", "Name of the sponsor :"),
        (OFFICE, "Full Name :", "Full Name of the sponsor :"),
        (CARD, "ADA MARIA EXAMPLE", "ADA MARIA EXAMPLES\nSAMPLE"),
        (CARD, "ADA MARIA EXAMPLE", "KANTOR IMIGRASI SAMPLE"),
        (CARD, "ADA MARIA EXAMPLE", "ADA MARIA EXAMPLESON\nSAMPLE SYNTHETIC HOLDER\nEXAMPLE"),
        (OFFICE, "Full Name :", "Nama Lengkap :"),
        (OFFICE, "Full Name :", "Holder Name : ADA MARIA EXAMPLE\nNama :"),
        (CARD, "DISCLAIMER", "Nama : ADA MARIA EXAMPLE\nDISCLAIMER"),
        (CARD, "ADA MARIA EXAMPLE", "ADA MARIA EXAMPLESON\nREPUBLIK INDONESIA"),
        (CARD, "ADA MARIA EXAMPLE", "JALAN SAMPLE INDAH RAYA\nADA MARIA EXAMPLE"),
        (CARD, "ADA MARIA EXAMPLE", "Full Name ADA MARIA EXAMPLE"),
        (CARD, "ADA MARIA EXAMPLE", "FULL NAME OF THE HOLDER\nADA MARIA EXAMPLE"),
        (CARD, "ADA MARIA EXAMPLE", "ADA MARIA\nFull Name / Nama Lengkap :\nEXAMPLE"),
        (CARD, "ADA MARIA EXAMPLE", "Full Name / Nama Lengkap : ADA MARIA\nEXAMPLE"),
        # A note can name the re-entry permit: the page is not one.
        (CARD, NOTE, NOTE + "3. Pemegang wajib memiliki Izin Masuk Kembali.\n"),
        (CARD, NOTE, NOTE + "3. Pemegang wajib memiliki\nIzin Masuk Kembali\n"),
        (CARD, NOTE, "Izin Masuk Kembali\n" + NOTE),
        (CARD, f"DISCLAIMER:\n{NOTE}", f"Date of issue : 12/01/2026\n{NOTE}Izin Masuk Kembali\n"),
        (VISA, "Name : ADA MARIA", "Name : JOHN"),
        (VISA, "ADA MARIA EXAMPLE\nE33F", "ADA MARIA EXAMPLE\nCANCELLED\nE33F"),
        (VISA, "Name : ADA MARIA Reference No.", "Reference No."),
        # Two days of issue.
        (CARD, "Kab. Sample, ", "DATE OF ISSUE : 11/01/2026\nKab. Sample, "),
        (VISA, "27/02/2025", "27/02/2025\nDate of issue : 28/02/2025\nJakarta, 26/02/2025"),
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


def test_two_engines_must_give_the_same_page(monkeypatch):
    real = PageObject.extract_text

    def reads_another_day(self, *args, **kwargs):
        return real(self, *args, **kwargs).replace("04/02/2027", "05/02/2027")

    monkeypatch.setattr(PageObject, "extract_text", reads_another_day)
    with pytest.raises(NotAPermit, match="unread_permit"):
        read_archive_pdf(printed(CARD))


WORDS = """MINISTRY DIRECTORATE IMMIGRATION REPUBLIC GOVERNMENT ELECTRONIC STAY PERMIT VISA ITAS ITAP
ITK KEMENTERIAN DIREKTORAT DITJEN IMIGRASI KANTOR KANIM REPUBLIK INDONESIA IZIN TINGGAL NIORA JALAN
JLN JL NAME NAMA LENGKAP"""
NEAR = [
    *(
        "FULL NAME",
        "NAMA",
        "REPUBLIK INDONESIA",
        "FULL NAME / NAMA LENGKAP",
        "FULL NAME\nNAMA LENGKAP",
    ),
    *("JALAN SAMPLE INDAH RAYA", "GEDUNG SAMPLE JALAN MERDEKA", "JL. SAMPLE INDAH RAYA"),
    *(
        "KANTOR IMIGRASI SAMPLE",
        "JALAN SAMPLE NO. 8",
        "MINISTRY OF LAW OF THE REPUBLIC",
        "CANCELLED",
    ),
]


@pytest.mark.parametrize("row", NEAR)
@pytest.mark.parametrize("name", ["ADA MARIA EXAMPLE", "ADA MARIA EXAMPLESON"])
def test_any_other_row_near_the_name_gives_no_page(row, name):
    """The name is all that stands above the number, or the row between its caption and the birth."""
    for text in (CARD, OFFICE):
        assert parse_page(text.replace("ADA MARIA EXAMPLE", name))["holder_name"] == name
        assert parse_page(text.replace("ADA MARIA EXAMPLE", f"{name}\n{row}")) is None or (
            text == CARD and (row, name) == ("CANCELLED", "ADA MARIA EXAMPLESON")
        )
    assert parse_page(f"{row}\n{CARD.replace('ADA MARIA EXAMPLE', name)}") is None


@pytest.mark.parametrize(
    "rows",
    [
        "ADA MARIA JOSEPHA KANTOR\nEXAMPLE",
        "ADA MARIA JOSEPHA EXAMPLE\nVISA",
        "ADA JALAN EXAMPLESON\nSAMPLE",
    ],
)
def test_a_name_is_never_cut(rows):
    for text in (CARD, OFFICE):
        assert parse_page(text.replace("ADA MARIA EXAMPLE", rows)) is None


@pytest.mark.parametrize("word", WORDS.split())
def test_a_row_with_the_word_of_a_heading_is_not_a_name(word):
    assert parse_page(CARD.replace("MARIA", "MARIAN"))["holder_name"] == "ADA MARIAN EXAMPLE"
    assert parse_page(CARD.replace("MARIA", word)) is None


@pytest.mark.parametrize(
    "caption",
    [
        *("NIORA", "Permit Number", "Stay/Multiple Entries Permit Expiry", "Stay Permit Index"),
        *("Full Name", "Place / Date of Birth"),
    ],
)
@pytest.mark.parametrize("row", ["JOHN SAMPLE", "ADA MARIA EXAMPLE JOSEPHA", "ADA", "X : ADA"])
def test_the_table_around_the_name_is_always_the_same(caption, row):
    assert OFFICE.count(f"\n{caption} :") == 1
    other = parse_page(OFFICE.replace(f"\n{caption} :", f"\n{row}\n{caption} :"))
    # Above the table there are only headings.
    assert other == (READ[OFFICE] if caption == "NIORA" else None)


def test_a_name_in_both_places_gives_no_page():
    both = "Full Name : ADA MARIA EXAMPLE\nPlace / Date of Birth"
    twice = CARD.replace("Place / Date of Birth", both)
    assert parse_page(twice) is None
    assert parse_page(f"ADA MARIA EXAMPLESON\n{twice}") is None


def test_a_long_name_goes_on_in_a_second_row():
    page = parse_page(CARD.replace("ADA MARIA EXAMPLE", "ADA MARIA EXAMPLESON\nSAMPLE"))
    assert page == {**READ[CARD], "holder_name": "ADA MARIA EXAMPLESON SAMPLE"}


def test_the_index_alone_may_be_missing():
    page = READ[CARD]
    assert reader.agreed(page, {**page, "visa_index": ""}) == {**page, "visa_index": ""}
    assert reader.agreed(page, {**page, "holder_name": "ADA"}) is None


OLDER = CARD.replace("2027", "2026").replace("2026\nKANTOR", "2025\nKANTOR")


def test_more_permits_in_a_file():
    for pages in ((CARD, OLDER), (OLDER, CARD)):
        assert read_archive_pdf(sheets(*map(printed, pages))) == READ[CARD]
    with pytest.raises(NotAPermit, match="two_people"):
        read_archive_pdf(sheets(printed(CARD), printed(CARD.replace("45000001", "45000002"))))


def test_a_permit_that_is_not_read_can_be_the_newest():
    for old, new in (
        ("Passport Number : 45000001", "Passport Number :"),
        ("STAY PERMIT EXPIRY", "DATE OF EXPIRY"),
    ):
        unread = CARD.replace(old, new)
        for pages in ((OLDER, unread), (unread, OLDER)):
            with pytest.raises(NotAPermit, match="unread_permit"):
                read_archive_pdf(sheets(*map(printed, pages)))


def test_a_visa_and_the_stay_that_it_gave_on_the_same_day():
    visa = VISA.replace("770000001", "45000001").replace("27/02/2025", "12/01/2026")
    visa = visa.replace("27/05/2025", "12/04/2026")
    for pages in ((visa, CARD), (CARD, visa)):
        assert read_archive_pdf(sheets(*map(printed, pages))) == READ[CARD]
    assert read_archive_pdf(sheets(printed(CARD), printed(CARD))) == READ[CARD]
    with pytest.raises(NotAPermit, match="one_day"):
        read_archive_pdf(sheets(printed(CARD), printed(CARD.replace("04/02/2027", "05/02/2027"))))


def test_a_file_too_long_is_not_read(monkeypatch):
    monkeypatch.setattr(reader, "MAX_PAGES", 2)
    assert read_archive_pdf(sheets(pdf([]), printed(CARD))) == READ[CARD]
    with pytest.raises(NotAPermit, match="too_many_pages"):
        read_archive_pdf(sheets(pdf([]), pdf([]), printed(CARD)))


@pytest.mark.parametrize(
    ("places", "side", "read"),
    [
        *(([0], 0.5, True), ([0], 1, False), ([0.8], 3, True), ([-0.2], 1.2, False)),
        # A scan in strips.
        ([0, 0.4], 0.6, False),
    ],
)
def test_the_text_under_a_picture_of_the_page_is_not_read(places, side, read):
    """Small pictures, as a crest or a photograph, are on every permit; some go over the edge."""
    writer = PdfWriter()
    page = writer.add_page(PdfReader(BytesIO(printed(CARD))).pages[0])
    width, height = float(page.mediabox.width), float(page.mediabox.height)
    picture = BytesIO()
    size = (round(width * side), round(height * side))
    Image.new("RGB", size, "white").save(picture, "PDF", resolution=72)
    for at in places:
        page.merge_transformed_page(
            PdfReader(picture).pages[0], Transformation().translate(width * at, height * at)
        )
    out = BytesIO()
    writer.write(out)
    if read:
        assert read_archive_pdf(out.getvalue()) == READ[CARD]
    else:
        with pytest.raises(NotAPermit, match="unread_permit"):
            read_archive_pdf(out.getvalue())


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
