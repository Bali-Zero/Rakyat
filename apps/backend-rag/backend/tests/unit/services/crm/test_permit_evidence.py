"""Synthetic examples of grants, permissions to stay and separate re-entry documents."""

from datetime import date

import pytest

from backend.services.crm.permit_label import resolve_permit_label
from backend.services.crm.visa_reading import index_for, read_pdf
from backend.services.passport_scan.doc_fields import agree_visa, parse_visa
from backend.tests.unit.routers.test_issued_stay_permits import layout, pdf

CATALOGUE = {
    "D12": "D12 - Pre-Investment (Multiple Entry)",
    "E28A": "E28A - Investor KITAS (Standard)",
    "C1": "C1 - Tourism",
    "C12": "C12 - Other",
}


@pytest.mark.parametrize(
    ("kind", "index", "code", "family"),
    [
        ("itk", "D122B15", "D12", "itk"),
        ("itas", "E28A2C11", "E28A", "kitas"),
        ("itk", "C12B14", "C1", "itk"),
        ("imk", "E28A", "E28A", "merp"),
        ("evisa", "C1", "C1", "evisa"),
    ],
)
def test_index_and_family_are_independent(kind, index, code, family):
    raw = {"permit_kind": kind, "visa_index": index, "visa_type": "VISIT STAY PERMIT"}
    assert index_for(raw, CATALOGUE) == code
    display = resolve_permit_label("visa", {"raw_response": raw}, CATALOGUE)
    assert display["permit_code"] == code
    assert display["permit_family"] == family
    assert display["permit_label"] == CATALOGUE[code].replace(" - ", " — ")


@pytest.mark.parametrize("value", ["VISA", "VISIT STAY PERMIT", "D122B15009999", "D12 E28A", "E97"])
def test_never_guess_from_a_title_serial_or_conflicting_index(value):
    assert index_for({"visa_index": value, "visa_number": "D122B15009999"}, CATALOGUE) is None


def test_both_reads_must_agree_on_the_printed_index_even_with_a_title():
    sample = """VISIT STAY PERMIT
PERMIT NUMBER : SYN12345678
STAY PERMIT EXPIRY : 06/04/2027
STAY PERMIT INDEX
D122B15
Passport Number : Z1122334
"""
    a = parse_visa(sample)
    b = parse_visa(sample.replace("VISIT STAY PERMIT", ""))
    assert agree_visa(a, b)["visa_index"] == "D122B15"
    c = parse_visa(sample.replace("D122B15", "D132B15"))
    assert not agree_visa(a, c).get("visa_index")


def test_native_stay_fields_are_used_without_vision():
    lines = [x for x in layout() if "INDEX" not in x]
    lines += [
        "STAY PERMIT INDEX",
        "D122B15",
        "Guarantor : PT EXAMPLE",
        "Penjamin",
        "Address : TEST STREET",
        "Address    EXAMPLE CITY",
        "Occupation : -",
    ]
    result = read_pdf(pdf(lines))
    assert result["visa_index"] == "D122B15"
    assert result["permit_kind"] == "itk"
    assert result["sponsor"] == "PT EXAMPLE"
    assert result["permit_address"] == "TEST STREET EXAMPLE CITY"
    assert date.fromisoformat(result["issue_date"]) < date.fromisoformat(result["expiry_date"])


def test_native_grant_receipt_is_only_a_timestamp():
    from io import BytesIO

    from pypdf import PdfWriter

    grant = pdf(
        [
            "DIREKTORAT JENDERAL IMIGRASI",
            "E-VISA",
            "Dear",
            "SAMPLE HOLDER",
            "D12",
            "Name : SAMPLE HOLDER",
            "Sex : M",
            "Reference No. : REFSYN123",
            "Nomor Referensi",
            "Visa No. : SYNTH12345",
            "Nomor Visa",
            "Tipe Visa",
            "Date of Birth : 06/02/1980",
            "Passport No. : TEST12345",
            "Date of issue : 01/11/2026",
            "Must be used before : 31/10/2027",
        ]
    )

    def attach(*lines):
        writer, out = PdfWriter(), BytesIO()
        writer.append(BytesIO(grant))
        writer.append(BytesIO(pdf(list(lines))))
        writer.write(out)
        return out.getvalue()

    receipt = "EVISA RECEIPT 02/11/2026 11:34:56"
    fields = read_pdf(attach(receipt))
    assert fields["permit_kind"] == "evisa"
    assert fields["entry_deadline"] == "2027-10-31"
    assert fields["visa_index"] == "D12"
    assert "expiry_date" not in fields
    with pytest.raises(ValueError):
        read_pdf(attach(receipt, "Passport No. : TEST99999"))
    with pytest.raises(ValueError):
        read_pdf(attach("PERMIT NUMBER: TEST00003", "Passport Number: TEST99999", "DISCLAIMER"))


def test_photographed_grant_and_imk_use_their_own_captions():
    grant = """E-VISA
C1
Visa No. : SYNTH12345
Date of issue : 01/11/2026
Passport No. : TEST12345
Must be used before : 31/01/2027
"""
    result = parse_visa(grant)
    assert result["expiry_date"] is None
    assert result["permit_kind"] == "evisa"
    assert result["entry_deadline"] == "2027-01-31"
    assert result["visa_index"] == "C1"
    assert agree_visa(result, parse_visa(grant.replace("C1", "D12")))["visa_index"] is None
    imk = parse_visa("""RE-ENTRY PERMIT
RE-ENTRY PERMIT NUMBER : SYNTH12345
RE-ENTRY PERMIT EXPIRY : 01/01/2027
RE-ENTRY PERMIT INDEX : E28A
Passport Number : TEST12345
Date of issue : 01/11/2026
""")
    assert imk["visa_type"] == "RE-ENTRY PERMIT"
    assert imk["visa_index"] == "E28A"
    assert imk["expiry_date"] == "2027-01-01"


def test_unknown_printed_code_does_not_get_catalogue_status():
    raw = {"permit_kind": "itk", "visa_type": "E97", "visa_index": "E97"}
    assert resolve_permit_label("visa", {"raw_response": raw}, CATALOGUE)["permit_code"] == "ITK"
    assert index_for({"visa_index": "E28A 2C11"}, CATALOGUE) == "E28A"
    assert index_for({"visa_index": "C12B"}, {**CATALOGUE, "C12B": "another"}) is None


@pytest.mark.parametrize(
    ("label", "kind", "family"),
    [
        ("ITAS 2 years", "imk", "merp"),
        ("ITK 180 days", "evisa", "evisa"),
        ("E-Visa 2 years", "itk", "itk"),
        ("D12 - Pre Investment", "imk", "merp"),
    ],
)
def test_typed_buckets_cannot_reclassify_a_bound_reading(label, kind, family):
    raw = {"visa_index": "D122B15", "permit_kind": kind}
    assert resolve_permit_label(label, {"raw_response": raw}, CATALOGUE)["permit_family"] == family


def test_bare_entry_index_must_precede_body_and_deadline_must_be_valid():
    page = """E-VISA
Name : TEST HOLDER
Address : SYNTHETIC STREET
B1
Visa No. : SYNTH12345
Passport No. : TEST12345
Date of issue : 01/11/2026
Must be used before : 12/01/2027
"""
    a = parse_visa(page)
    assert agree_visa(a, a)["visa_index"] is None
    with_header = page.replace("E-VISA", "E-VISA\nC1")
    assert parse_visa(with_header)["visa_index"] == "C1"
    assert parse_visa(with_header.replace("12/01/2027", "12/01/2026")) is None
    assert parse_visa(with_header + "Must be used before : 04/10/2027\n") is None


def test_spaced_stay_index_and_corroborated_caption_fields():
    page = """LIMITED STAY PERMIT
PERMIT NUMBER : SYN9876543
STAY PERMIT EXPIRY : 10/11/2027
STAY PERMIT INDEX : E28A 2C11
Date of Birth : 01/04/1980
Guarantor : PT SAMPLE
Address : TEST STREET
Passport Number : TEST12345
"""
    first = parse_visa(page)
    second = parse_visa(page.replace(" : E28A", "\nE28A"))
    both = agree_visa(first, second)
    assert index_for(both, CATALOGUE) == "E28A"
    assert "PT SAMPLE" not in both.values()
    assert "TEST STREET" not in both.values()
    assert both["birth_date"] == "1980-04-01"
    assert agree_visa(first, parse_visa(page.replace("1980", "1981"))) is None
    assert index_for({"visa_type": "C1", "visa_index": None}, CATALOGUE) is None


def test_only_an_unambiguous_incomplete_text_layer_can_fall_back_to_vision():
    partial = pdf([r for r in layout() if "Birth" not in r])
    assert read_pdf(partial) == partial
    with pytest.raises(ValueError):
        read_pdf(pdf(layout() + ["Passport Number: TEST33333"]))
    with pytest.raises(ValueError):
        read_pdf(pdf(layout() + ["STAY PERMIT INDEX: E28A"]))


@pytest.mark.parametrize("blank_first", [True, False])
def test_ignore_only_empty_sheets_and_never_select_between_two_permits(blank_first):
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter

    def join(a, b):
        writer, out = PdfWriter(), BytesIO()
        for page in (a, b):
            writer.append(BytesIO(page))
        writer.write(out)
        return out.getvalue()

    permit = pdf(layout())
    empty = pdf([""])
    result = read_pdf(join(empty, permit) if blank_first else join(permit, empty))
    assert result["permit_kind"] == "itk"
    raster = read_pdf(join(empty, empty))
    assert isinstance(raster, bytes) and len(PdfReader(BytesIO(raster)).pages) == 1
    with pytest.raises(ValueError):
        read_pdf(join(permit, pdf(layout("imk"))))


@pytest.mark.parametrize("title", ["PERMANENT STAY PERMIT", "LIMITED STAY PERMIT"])
@pytest.mark.parametrize(
    ("extra", "key"),
    [
        ("PASSPORT NUMBER : TEST-99999", "passport_number"),
        ("Passport No. :", "passport_number"),
        ("STAY PERMIT EXPIRY : 31/02/2027", "expiry_date"),
        ("DATE OF ISSUE : unreadable", "issue_date"),
        ("PERMIT NUMBER : ?", "visa_number"),
        ("STAY PERMIT INDEX : ???", "visa_index"),
    ],
)
def test_ambiguous_text_never_selects_the_only_parseable_value(title, extra, key):
    lines = [x.replace("VISIT STAY PERMIT", title) for x in layout()]
    positive = parse_visa("\n".join(lines))
    assert positive and positive[key] and isinstance(read_pdf(pdf(lines)), bytes)
    rows = lines + [extra]
    partial = parse_visa("\n".join(rows))
    assert partial is None or not partial.get(key)
    with pytest.raises(ValueError):
        read_pdf(pdf(rows))


def test_ambiguous_grant_never_falls_through_to_the_scan_reader():
    lines = [
        "E-VISA",
        "D12",
        "Visa No. : TEST87654",
        "Date of issue : 01/11/2026",
        "Passport No. : TEST12345",
    ]
    assert isinstance(read_pdf(pdf(lines)), bytes)
    with pytest.raises(ValueError):
        read_pdf(pdf(lines + ["Passport No. : ?"]))


def test_two_column_grant_corroborates_the_code_by_the_named_salutation():
    sheet = """DIREKTORAT JENDERAL IMIGRASI
Dear SAMPLE TEST HOLDER D12
E-VISA
Name : SAMPLE TEST Reference No. : XYZ67890
Nama HOLDER Nomor Referensi
Sex : X Visa No. : TEST1234567
Jenis Kelamin Nomor Visa
Place of Birth : TEST CITY
Date of Birth : 06/02/1980 Visa Type : Multiple Entry
Tanggal Lahir Tipe Visa
Nationality : SAMPLE Date of issue : 01/11/2026
Passport No. : TEST12345 Must be used before : 01/12/2027
No. Paspor Harus digunakan sebelum
Passport Expiry : 28/07/2032
"""
    first = parse_visa(sheet)
    second = parse_visa(sheet.replace("Dear SAMPLE TEST HOLDER", "SAMPLE TEST HOLDER Dear"))
    fields = agree_visa(first, second)
    assert fields["visa_index"] == "D12"
    assert fields["passport_number"] == "TEST12345"
    assert fields["birth_date"] == "1980-02-06"
    assert (fields["entry_deadline"], fields["expiry_date"]) == ("2027-12-01", None)
    assert parse_visa(sheet.replace("Dear SAMPLE", "Dear DIFFERENT")) is None
    assert not parse_visa(sheet.replace("D12", "") + "Address : SAMPLE\nB1\n")["visa_index"]
    assert "name" not in fields


@pytest.mark.parametrize(
    "extra",
    [
        "No. Paspor : BAD98765",
        "No. Paspor :",
        "Nomor Paspor : ???",
        "Nama : SECOND HOLDER",
        "NAMA LENGKAP :",
        "Sex : M Passport No. : BAD98765",
        "Tanggal Habis Berlaku Izin Tinggal : 01/01/2029",
        "Masa Berlaku Izin Tinggal :",
        "Tanggal Penerbitan : 03/02/2014",
        "Tanggal Dikeluarkan :",
        "Tanggal Lahir : 10/04/2001",
        "Nomor Izin : ???",
        "Index : E28A",
        "STAY PERMIT INDEX",
        "STAY PERMIT INDEX ???",
        "Passport Number Passport Number :",
        "Name: FIRST HOLDER Full Name: SECOND HOLDER",
        "PASSPORT NO : " + "X" * 410,
    ],
)
@pytest.mark.parametrize("title", ["VISIT STAY PERMIT", "LIMITED STAY PERMIT"])
def test_one_caption_grammar_precedes_reading_and_fallback(extra, title):
    lines = layout()
    lines[1] = title
    with pytest.raises(ValueError):
        read_pdf(pdf(lines + [extra]))
    scan = parse_visa("\n".join(lines + [extra]))
    assert scan is None


@pytest.mark.parametrize(
    "title",
    ["VISIT STAY PERMIT", "LIMITED STAY PERMIT", "PERMANENT STAY PERMIT", "RE-ENTRY PERMIT"],
)
def test_no_second_holder_on_a_permit_even_if_both_readings_agree(title):
    lines = layout()
    lines[1] = title
    lines[2] = "FULL NAME : FIRST HOLDER"
    assert parse_visa("\n".join(lines + ["FULL NAME : SECOND HOLDER"])) is None
    assert parse_visa("\n".join(lines + ["Nama Lengkap :"])) is None


def test_translation_and_passport_dates_are_not_separate_holders_or_stays():
    lines = layout() + [
        "Nomor Referensi: REF1234",
        "Passport Issue Date: 07/11/2017",
        "Passport Expiry Date : 08/06/2031",
    ]
    lines.insert(lines.index("Passport Number: TEST12345") + 1, "Nomor Paspor")
    assert read_pdf(pdf(lines))["passport_number"] == "TEST12345"
    lines.remove("Nomor Paspor")
    sheet = "\n".join(lines).replace("Passport Number:", "Passport Number / Nomor Paspor:")
    assert parse_visa(sheet)["passport_number"] == "TEST12345"


def test_only_two_corroborated_names_cross_the_scan_boundary():
    from backend.services.passport_scan.doc_fields import scan_visa

    page = "\n".join(layout())
    first = scan_visa(page)
    assert first
    assert "SAMPLE HOLDER" not in repr(first).upper()
    agreed = agree_visa(first, scan_visa(page))
    assert agreed.pop("holder_corroborated") is True and "_holder" not in agreed
    for variant in ["Name: OTHER PERSON", "Name:", "", "Name: -"]:
        partial = scan_visa(page.replace("Name: SAMPLE HOLDER", variant))
        for a, b in ((first, partial), (partial, first)):
            result = agree_visa(a, b) if a else None
            assert not result or ("_holder" not in result and not result.get("holder_corroborated"))
    assert scan_visa(page.replace("06-02-1980", "?")) is None
    plain = scan_visa(page.replace("Name: ", ""))
    assert agree_visa(plain, first)["holder_corroborated"]
    assert scan_visa(page + "\nTanggal Lahir : 01/01/2000") is None


def test_bilingual_deadline_translations_belong_to_one_grant():
    sheet = """E-VISA
C1
Name: TEST HOLDER
Visa No. : TEST87654
Date of issue : 01/11/2026
Passport No. : TEST12345 Must be used before : 01/12/2027
No. Paspor Harus digunakan paling lambat sebelum
"""
    assert parse_visa(sheet)["entry_deadline"] == "2027-12-01"
    assert parse_visa(sheet + "Harus digunakan sebelum : 15/12/2027") is None
    assert parse_visa(sheet + "Harus digunakan paling lambat sebelum :") is None


@pytest.mark.parametrize(
    "extra",
    [
        "STAY PERMIT INDEX : E28A",
        "Indeks : ???",
        "ITAS",
        "VISIT STAY PERMIT",
        "RE-ENTRY PERMIT EXPIRY : 14/03/2027",
        "STAY PERMIT EXPIRY :",
    ],
)
def test_a_grant_cannot_hide_stay_evidence_or_a_second_index(extra):
    grant = [
        "E-VISA",
        "C1",
        "Name : SAMPLE HOLDER",
        "Visa No. : TEST87654",
        "Date of issue : 01/11/2026",
        "Passport No. : TEST12345",
    ]
    with pytest.raises(ValueError):
        read_pdf(pdf(grant + [extra]))
