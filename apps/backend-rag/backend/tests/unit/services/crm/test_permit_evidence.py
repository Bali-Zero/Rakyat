"""Only complete native forms may populate the CRM. All examples are synthetic."""

import hashlib
from io import BytesIO

import pypdfium2
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from backend.services.crm import issued_stay_fields as issued
from backend.services.crm import visa_reading as reading
from backend.services.crm.issued_stay_fields import parse_stay_pdf
from backend.services.crm.issued_visa_fields import UnverifiedIssuedPDF, parse_layout
from backend.services.crm.permit_label import resolve_permit_label
from backend.services.crm.visa_reading import index_for, read_pdf
from backend.tests.unit.routers.test_issued_stay_permits import layout, pdf

CATALOGUE = {
    "C1": "C1 - Tourism",
    "C12": "C12 - Other",
    "D12": "D12 - Pre-Investment (Multiple Entry)",
    "E28A": "E28A - Investor KITAS (Standard)",
    "F1": "F1 - Tourism (Riau Islands)",
    "F4": "F4 - Government Assignment (Riau Islands)",
}


def stay(kind="itk", token="D122B15"):
    rows = layout()
    rows[1] = {
        "itk": "VISIT STAY PERMIT",
        "itas": "LIMITED STAY PERMIT",
        "itap": "PERMANENT STAY PERMIT",
        "imk": "RE-ENTRY PERMIT",
    }[kind]
    rows[3] = "PERMIT NUMBER : ITAS-D123456"
    rows[5:6] = ["STAY PERMIT INDEX", token]
    if kind == "imk":
        rows[4] = "RE-ENTRY PERMIT EXPIRY : 14/05/2027"
    if kind == "itas":
        rows.insert(5, "MULTIPLE RE-ENTRY PERMIT EXPIRY : 31/01/2027")
    rows.insert(-2, "Tempat / Tanggal Lahir")
    rows[-1:] = [
        "Nomor Paspor",
        "Passport Expiry : 13-09-2031",
        "Tanggal Habis Berlaku Paspor",
        "Nationality : EXAMPLE",
        "Kebangsaan",
        "Gender : M",
        "Jenis Kelamin",
        "Address : TEST STREET C1,",
        "Address SAMPLE CITY",
        "Occupation : -",
        "Jabatan",
        "Guarantor : PT SYNTHETIC EXAMPLE",
        "Penjamin",
        "Activity : TEST }",
        "Aktivitas",
        "SAMPLE CITY, 05 NOVEMBER 2026",
    ]
    return rows


def grant(token="D12"):
    return [
        "KEMENTERIAN HUKUM DAN HAM RI",
        "DIREKTORAT JENDERAL IMIGRASI",
        "Dear Mrs.",
        "SAMPLE TEST HOLDER",
        token,
        "EVISA",
        "Name : SAMPLE TEST   Reference No. : TEST90011",
        "Nama HOLDER   Nomor Referensi",
        "Sex : FEMALE   Visa No. : TEST54321",
        "Jenis Kelamin   Nomor Visa",
        "Place of Birth : EXAMPLE   Payment Receipt No. : TEST90123",
        "Tempat Lahir   Nomor Resi Pembayaran",
        "Date of Birth : 06/02/1980   Visa Type : Multiple Entry",
        "Tanggal Lahir   Tipe Visa",
        "Nationality : EXAMPLE   Date of issue : 01/11/2026",
        "Kebangsaan   Tanggal Penerbitan",
        "Passport No. : TEST12345   Must be used before : 01/12/2027",
        "No. Paspor   Harus digunakan paling lambat sebelum",
        "Passport Expiry : 28/07/2032",
        "Date   Duration of Stay : 180 DAY",
        "Tgl. Habis Berlaku Paspor   Lama Tinggal",
        "Address in :",
        "Indonesia",
        "Alamat di Indonesia",
        "TEST STREET C1,",
        "TEST CITY   Sponsor : PT EXAMPLE",
        "TEST REGION   Penjamin",
    ]


@pytest.mark.parametrize(
    ("kind", "token", "code", "family"),
    [
        ("itk", "D122B15", "D12", "itk"),
        ("itas", "E28A2C11", "E28A", "kitas"),
        ("itas", "E28A 2C11", "E28A", "kitas"),
        ("itk", "C12B14", "C1", "itk"),
        ("itap", "E28A", "E28A", "kitap"),
        ("imk", "E28A", "E28A", "merp"),
        ("itk", "F12B14", "F1", "itk"),
    ],
)
def test_permit_evidence(kind, token, code, family):
    evidence = read_pdf(pdf(stay(kind, token)))
    assert evidence["visa_index"] == token and evidence["permit_kind"] == kind
    assert evidence["visa_number"] == "ITAS-D123456"
    assert evidence["passport_expiry"] == "2031-09-13"
    assert evidence["sponsor"] == "PT SYNTHETIC EXAMPLE"
    assert evidence["permit_address"] == "TEST STREET C1, SAMPLE CITY"
    assert evidence["issue_date"] == "2026-11-05"
    assert evidence["expiry_date"] == "2027-05-14"
    assert evidence.get("reentry_expiry_date") == ("2027-01-31" if kind == "itas" else None)
    assert index_for(evidence, CATALOGUE) == code
    display = resolve_permit_label("visa", {"raw_response": evidence}, CATALOGUE)
    assert display["permit_code"] == code and display["permit_family"] == family
    assert display["permit_label"] == CATALOGUE[code].replace(" - ", " — ")


def test_itas_with_one_combined_expiry():
    rows = stay("itas", "E28A2C11")
    rows[4:6] = ["STAY/MULTIPLE ENTRIES PERMIT EXPIRY: 14/05/2027"]
    assert read_pdf(pdf(rows))["reentry_expiry_date"] == "2027-05-14"


@pytest.mark.parametrize("token", ["C1", "D12", "E28A", "F1", "F4"])
def test_two_column_grant(token):
    evidence = read_pdf(pdf(grant(token)))
    assert evidence["permit_kind"] == "evisa" and index_for(evidence, CATALOGUE) == token
    assert evidence["holder_name"] == "SAMPLE TEST HOLDER"
    assert evidence["entry_deadline"] == "2027-12-01" and "expiry_date" not in evidence
    assert evidence["passport_expiry"] == "2032-07-28"
    assert evidence["permit_address"] == "TEST STREET C1, TEST CITY TEST REGION"
    assert evidence["sponsor"] == "PT EXAMPLE"


def test_crm_only_titles_do_not_expand_issuance():
    assert parse_stay_pdf(pdf(stay("itap", "E28A"))) is None
    with pytest.raises(UnverifiedIssuedPDF):
        parse_layout("\n".join(grant("F4")))


@pytest.mark.parametrize(
    "token", ["VISA", "VISIT STAY PERMIT", "D122B15009999", "D12 E28A", "C1-TEST", "E97", "F2", ""]
)
def test_no_guess_from_a_title_or_number(token):
    assert index_for({"visa_index": token, "visa_number": "D122B15009999"}, CATALOGUE) is None


def attach(*sheets):
    writer = PdfWriter()
    for data in sheets:
        writer.append(BytesIO(data))
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def test_timestamp_receipt_can_only_follow_a_grant():
    receipt = pdf(["EVISA RECEIPT 06/11/2026 12:01:25"])
    assert read_pdf(attach(pdf(grant()), receipt))["visa_index"] == "D12"
    for sheets in [
        (pdf(stay()), receipt),
        (pdf(grant()), pdf(stay())),
        (pdf(stay()), pdf(stay())),
        (pdf(grant()), pdf(["DISCLAIMER:", "E28A2C11"])),
        (pdf(grant()), pdf(["EVISA RECEIPT 06/11/2026 12:01:25", "SECOND HOLDER"])),
        (pdf(grant()), pdf([])),
        (pdf(grant()), receipt, receipt),
    ]:
        with pytest.raises(ValueError):
            read_pdf(attach(*sheets))


@pytest.mark.parametrize(
    ("caption", "conflict"),
    [
        ("Name:", "   E-VISA"),
        ("Guarantor", " RE-ENTRY PERMIT"),
        ("Guarantor", " KITAS"),
        ("Address :", "   NOMOR PASPOR : TEST87654"),
        ("PERMIT NUMBER", "   VISA NO. : TEST97865"),
        ("VISIT STAY PERMIT", " / E-VISA"),
        ("VISIT STAY PERMIT", "   IZIN TINGGAL TETAP"),
        ("Nomor Paspor", " E28A2C11"),
        ("Jenis Kelamin", " Nomor Visa"),
        ("STAY PERMIT INDEX", " : E28A2C11"),
        ("D122B15", " C1"),
        ("SAMPLE CITY,", "   02 NOVEMBER 2026"),
        ("Penjamin", " HOLDER"),
        ("Gender", " RE-ENTRY PERMIT EXPIRY : 30/12/2028"),
    ],
)
def test_mixed_stay_fields(caption, conflict):
    with pytest.raises(ValueError):
        read_pdf(pdf([x + conflict if x.startswith(caption) else x for x in stay()]))


@pytest.mark.parametrize(
    "extra",
    [
        "E28A2C11",
        "F4",
        "C1",
        "D12",
        "NAME : SECOND HOLDER",
        "Nama SECOND HOLDER",
        "IZIN MASUK KEMBALI",
        "IZIN TINGGAL TERBATAS ELEKTRONIK",
        "PASPOR : TEST76543",
        "PASSPORT NUMBER / NOMOR PASPOR : TEST87654",
        "NO. VISA : SAMPLE991",
        "ISSUE DATE : 02/11/2026",
        "VISA INDEX : C1",
        "STAY PERMIT INDEX",
        "TANGGAL BERAKHIR IZIN TINGGAL : 31/12/2028",
        "VISA NO. : SAMPLE664",
        "PASSPORT NO.",
        "DATE OF BIRTH",
        "E-VISA",
        "RE-ENTRY PERMIT",
    ],
)
@pytest.mark.parametrize(
    "following", ["Nomor Paspor", "Jenis Kelamin", "Nama HOLDER", "SAMPLE TEST HOLDER"]
)
def test_translation_cannot_consume_another_field(following, extra):
    rows = stay() if following in ("Nomor Paspor", "Jenis Kelamin") else grant()
    pos = next(i for i, x in enumerate(rows) if x.startswith(following))
    rows.insert(pos + 1, extra)
    with pytest.raises(ValueError):
        read_pdf(pdf(rows))


@pytest.mark.parametrize("pos", [3, 4, 6, 7, 8, 9, 10, 13, 14, 16, 17, 18, 20, 23, 26])
def test_no_partial_grant(pos):
    rows = grant()
    del rows[pos]
    with pytest.raises(ValueError):
        read_pdf(pdf(rows))


@pytest.mark.parametrize(
    "extra", ["DISCLAIMER:", "DISCLAIMER: E28A2C11", "VISA NO: TEST87654", "NO. PASPOR"]
)
def test_unknown_footer_or_orphan_code_requires_review(extra):
    for rows in (grant(), stay()):
        with pytest.raises(ValueError):
            read_pdf(pdf([*rows, extra]))


def test_scans_or_invisible_text_do_not_authorize_writes():
    reader = PdfReader(BytesIO(pdf(stay())))
    writer = PdfWriter()
    page = writer.add_page(reader.pages[0])
    stream = DecodedStreamObject()
    stream.set_data(page.get_contents().get_data().replace(b"BT ", b"BT 3 Tr "))
    page[NameObject("/Contents")] = writer._add_object(stream)
    out = BytesIO()
    writer.write(out)
    for data in (out.getvalue(), pdf([]), b"image", b"%PDF-broken"):
        with pytest.raises(ValueError):
            read_pdf(data)


@pytest.mark.parametrize(
    "extra",
    [
        "SAMPLE CITY E28A2C11",
        "E28A D12",
        "SAMPLE CITY F4",
        "D12",
        "C1 D12",
        "TEST STREET, MULTIPLE RE-ENTRY 31/12/2028",
        "PERMANENT STAY",
        "STAY",
        "TEST REGION, 31 DECEMBER 2028",
        "VISA TINGGAL TERBATAS",
        "E28A 2C11",
        "TEST CITY 2029-09-09",
        "TEST CITY 31.12.2028",
        "EXAMPLE STREET C1, UNIT D12",
    ],
)
@pytest.mark.parametrize("slot", ["translation", "grant", "address", "sponsor"])
def test_secondary_evidence_is_not_a_location_or_sponsor(slot, extra):
    rows = grant() if slot == "grant" else stay()
    replace = {
        "translation": ("Address SAMPLE CITY", f"Alamat {extra}"),
        "grant": ("TEST REGION   Penjamin", f"{extra}   Penjamin"),
        "address": ("Address : TEST STREET C1,", f"Address : {extra}"),
        "sponsor": ("Guarantor : PT SYNTHETIC EXAMPLE", f"Guarantor : {extra}"),
    }
    old, new = replace[slot]
    rows[rows.index(old)] = new
    with pytest.raises(ValueError):
        read_pdf(pdf(rows))


def test_postal_numbers_and_one_explicit_unit_do_not_replace_the_index():
    rows = stay()
    rows[rows.index("Address : TEST STREET C1,")] = "Address : LOT 123, BLOCK C1, 12345"
    fields = read_pdf(pdf(rows))
    assert fields["permit_address"] == "LOT 123, BLOCK C1, 12345 SAMPLE CITY"
    assert fields["visa_index"] == "D122B15"


def test_spaced_index_keeps_code_and_suffix_without_catalogue():
    evidence = read_pdf(pdf(stay("itas", "E28A 2C11")))
    doc = resolve_permit_label("visa", {"raw_response": evidence}, None)
    assert (doc["permit_code"], doc["permit_stay_index"]) == ("E28A", "2C11")


@pytest.mark.parametrize(
    "when",
    [
        "14/MAY/2027",
        "MAY 14, 2027",
        "2027.NOV.14",
        "14-OKTOBER-2027",
        "22 AGU 2027",
        "2027/9/30",
        "7 September, 2028",
        "Apr. 06 2027",
        "Mei 14 2027",
        "14.05.27",
        "14 OF MAY 2027",
        "14 PEBRUARI 2027",
        "PEB 14 2027",
        "14/NOP/2027",
        "14/V/2027",
        "14th MAY 2027",
        "14-VII-27",
    ],
)
def test_address_cannot_contain_a_calendar_date(when):
    for rows in (stay(), grant()):
        with pytest.raises(ValueError):
            read_pdf(pdf([row.replace("TEST STREET C1,", f"TEST ROAD {when}") for row in rows]))


@pytest.mark.parametrize("prefix", ["E25", "E28", "E30", "E31", "E32", "E33"])
def test_distinct_catalogue_entry_ending_in_e(prefix):
    from backend.services.crm.permit_authority import LaterRecord, document_agrees, later_record

    code = prefix + "E"
    catalogue = {prefix: prefix + " - Investor", code: code + " - Visa Sector Investor"}
    assert document_agrees(code + " Visa", "itas", (code, None), catalogue)
    assert document_agrees(prefix + " e-Visa", "evisa", (prefix, None), catalogue)
    assert document_agrees(code + " e-Visa", "evisa", (code, None), catalogue)
    assert document_agrees(catalogue[code], "itas", (code, None), catalogue)
    for sep in ("", " ", "-", "_", " — "):
        label = code + sep + "Visa"
        assert not document_agrees(label, "evisa", (prefix, None), catalogue)
        assert later_record({"document_type": label}, catalogue) is LaterRecord.KEEP_SUMMARY
    for label in (code + " e-visa", prefix + " e-visa", "ElectronicVisa" + code, code + "IMK"):
        assert (
            later_record({"document_type": "visa", "title": label}, catalogue)
            is LaterRecord.ENTRY_OR_REENTRY
        )


@pytest.mark.parametrize(
    "stem", ["IMK2years", "xyz", "Telex", "MultipleExit", "ｅＶｉｓａ", "E28E", "Investor"]
)
def test_entry_exemption_cannot_swallow_a_second_fused_permit(stem):
    from backend.services.crm.permit_authority import LaterRecord, later_record

    for title in (
        "ITAS",
        "ＥＩＴＡＳ",
        "ITK",
        "itap",
        "KITAP",
        "IzinTinggalTetap",
        "LimitedStayPermit",
    ):
        for value in (stem + title, title + stem):
            for field in ("document_type", "title", "prior_title", "kind", "prior_kind"):
                assert (
                    later_record(
                        {
                            "kind": "evisa",
                            "prior_title": "D12",
                            "document_type": "visa",
                            field: value,
                        },
                        CATALOGUE,
                    )
                    is LaterRecord.KEEP_SUMMARY
                )


def test_an_indivisible_index_takes_precedence_over_a_missing_separator():
    from backend.services.crm.permit_authority import LaterRecord, document_agrees, later_record

    catalogue = {**CATALOGUE, "D1": "D1 - Tourism"}
    assert document_agrees("D12 e-KITAS", "itas", ("D12", "2B15"), catalogue)
    # D12E on its own also parses as D1 followed by suffix 2E.
    assert not document_agrees("D12e-KITAS", "itas", ("D12", "2B15"), catalogue)
    assert later_record({"document_type": "D12E-Visa"}, catalogue) is LaterRecord.KEEP_SUMMARY
    assert later_record({"document_type": "D12EVISA"}, catalogue) is LaterRecord.ENTRY_OR_REENTRY
    for title in (
        "Kartu Identitas",
        "Kartu Identitas Anak",
        "passport",
        "id card",
        "akta",
        "tax invoice",
    ):
        assert later_record({"document_type": title}, catalogue) is LaterRecord.UNRELATED


@pytest.mark.parametrize("code", ["E23", "C2", "C10", "D14", "F1", "F4", "E28A", "E33G", "D12"])
@pytest.mark.parametrize("suffix", ["", "2C11"])
def test_an_unknown_trailing_letter_is_part_of_the_token(code, suffix):
    from backend.services.crm.permit_authority import LaterRecord, document_agrees, later_record

    catalogue = {code: code + " - Test product"}
    printed = code, suffix or None
    index = code + suffix
    for family, kind in [
        ("Visa", "evisa"),
        ("ITAS", "itas"),
        ("KITAS", "itas"),
        ("ITAP", "itap"),
        ("ITK", "itk"),
        ("IMK", "imk"),
        ("MERP", "imk"),
        ("VOA", "itk"),
    ]:
        for separator in (" ", "-", " / ", " — "):
            label = index + "Ｅ" + separator + family
            assert not document_agrees(label, kind, printed, catalogue), label
            for field in ("document_type", "title", "prior_title"):
                for row in ({field: label}, {field: label, "kind": "evisa"}):
                    assert later_record(row, catalogue) is LaterRecord.KEEP_SUMMARY, row
        assert document_agrees(index + " e-" + family, kind, printed, catalogue)
    for label in (index + " e-Visa", index + "eVisa", index + " e-IMK"):
        assert later_record({"document_type": label}, catalogue) is LaterRecord.ENTRY_OR_REENTRY


def test_catalogue_boundaries_survive_fused_families_and_other_receipt_fields():
    from backend.services.crm.permit_authority import LaterRecord, document_agrees, later_record

    catalogue = dict.fromkeys(("E28", "E28E", "D12", "C1", "BRIDGING"), "Test product")
    for family, kind in [("ITK", "itk"), ("ITAS", "itas"), ("KITAP", "itap"), ("IMK", "imk")]:
        assert not document_agrees("E28E" + family, kind, ("E28", None), catalogue)
        assert document_agrees("E28E" + family, kind, ("E28E", None), catalogue)
        assert document_agrees("E28 e-" + family, kind, ("E28", None), catalogue)
    for token in ("C1EIMK", "E28EIMK", "D12EIMK2B15", "C1EIMK2C11"):
        assert later_record({"title": token}, catalogue) is LaterRecord.ENTRY_OR_REENTRY
    record = {"title": "D122B15 e-Visa", "prior_title": "D12", "prior_index": "D122B15"}
    assert later_record(record, catalogue) is LaterRecord.ENTRY_OR_REENTRY
    for conflict in ("C1", "D122C11", "C1 eVisa", "Unknown", "E28AE Visa"):
        assert (
            later_record({**record, "prior_index": conflict}, catalogue) is LaterRecord.KEEP_SUMMARY
        )
    for label in ("BRIDGING", "Immigration", "Izin Tinggal Peralihan", "Temporary Permit"):
        assert later_record({"document_type": label}, catalogue) is LaterRecord.KEEP_SUMMARY


def edition(*swaps, drop=()):
    """The synthetic visit permit with some rows replaced by another edition's rows."""
    rows = [row for row in stay() if row not in drop]
    for old, new in swaps:
        at = rows.index(old)
        rows[at : at + 1] = new
    return rows


VALUES_ON_TRANSLATION_ROWS = [
    (
        "Passport Expiry : 13-09-2031",
        ["Passport Expiry", "Tanggal Habis Berlaku Paspor : 13-09-2031"],
    ),
    ("Gender : M", ["Gender", "Jenis Kelamin : M"]),
    ("Occupation : -", ["Occupation", "Jabatan : -"]),
    (
        "Guarantor : PT SYNTHETIC EXAMPLE",
        ["Guarantor", "Penjamin : PT SYNTHETIC EXAMPLE"],
    ),
    ("Activity : TEST }", ["Activity", "Aktivitas : TEST }"]),
]
SPARE_TRANSLATIONS = (
    "Tanggal Habis Berlaku Paspor",
    "Jenis Kelamin",
    "Jabatan",
    "Penjamin",
    "Aktivitas",
)


@pytest.mark.parametrize(
    "rows",
    [
        edition(
            ("Address : TEST STREET C1,", ["Address : -"]), ("Address SAMPLE CITY", ["Address"])
        ),
        edition(("Passport Expiry : 13-09-2031", ["Passport Expiry :13-09-2031"])),
        edition(("Activity : TEST }", ["Activity :TESTING, MEETING & MORE"])),
        edition(drop=("Guarantor : PT SYNTHETIC EXAMPLE", "Penjamin")),
        edition(drop=("Occupation : -", "Jabatan")),
        edition(*VALUES_ON_TRANSLATION_ROWS, drop=SPARE_TRANSLATIONS),
    ],
)
def test_other_editions_of_the_visit_permit(rows):
    evidence = read_pdf(pdf(rows))
    assert evidence["expiry_date"] == "2027-05-14" and evidence["issue_date"] == "2026-11-05"
    assert evidence["passport_expiry"] == "2031-09-13"


def test_index_label_on_the_expiry_row():
    rows = stay()
    at = rows.index("STAY PERMIT INDEX")
    rows[at - 1 : at + 1] = [f"{rows[at - 1]} STAY PERMIT INDEX"]
    assert read_pdf(pdf(rows))["visa_index"] == "D122B15"
    rows.insert(at, "STAY PERMIT INDEX")
    with pytest.raises(ValueError):
        read_pdf(pdf(rows))


@pytest.mark.parametrize(
    ("born", "birth_row"),
    [
        ("SAMPLE TOWN, EXAMPLE / ", None),
        ("", None),
        ("SAMPLE TOWN / ", "Tempat / Tanggal Lahir : "),
    ],
)
def test_birthplace_editions(born, birth_row):
    rows = stay()
    at = next(i for i, row in enumerate(rows) if "Date of Birth" in row or "DATE OF BIRTH" in row)
    date = rows[at].rsplit(" ", 1)[-1]
    if birth_row:
        rows.remove("Tempat / Tanggal Lahir")
        rows[at : at + 1] = ["Place / Date of Birth", f"{birth_row}{born}{date}"]
    else:
        rows[at] = f"Place / Date of Birth : {born}{date}"
    assert read_pdf(pdf(rows))["birth_date"] == parse_stay_pdf(pdf(stay()))["birth_date"]


def test_address_wrapped_around_its_label():
    wrapped = edition(
        ("Address : TEST STREET C1,", ["Address SAMPLE HOUSE,", "Address : TEST STREET C1,"]),
        ("Address SAMPLE CITY", ["REGION, BALI"]),
    )
    assert read_pdf(pdf(wrapped))["permit_address"] == (
        "SAMPLE HOUSE, TEST STREET C1, REGION, BALI"
    )
    for unknown in ["CANCELLED", "SAMPLE 31 DECEMBER BALI", "E28A BALI"]:
        with pytest.raises(ValueError):
            read_pdf(pdf([unknown if r == "REGION, BALI" else r for r in wrapped]))


NOTES = ["DISCLAIMER:", "1.A synthetic note about", "2. another synthetic note."]
OFFICE = "KANTOR IMIGRASI KELAS II NON TPI SAMPLE"


def noted(monkeypatch, *tail, notes=NOTES):
    known = reading._notes_digest(
        ["DISCLAIMER:", "A SYNTHETIC NOTE ABOUT", "ANOTHER SYNTHETIC NOTE."]
    )
    monkeypatch.setattr(reading, "_STAY_NOTES", {known})
    rows = stay()
    return pdf(rows[:-1] + notes + rows[-1:] + list(tail))


@pytest.mark.parametrize(
    "tail",
    [
        (OFFICE,),
        (OFFICE, OFFICE),
        (OFFICE, OFFICE, "JL. UDAYANA NO.2 MATARAM"),
    ],
)
def test_known_notes_and_any_immigration_office(monkeypatch, tail):
    assert read_pdf(noted(monkeypatch, *tail))["issue_date"] == "2026-11-05"


@pytest.mark.parametrize(
    "tail",
    [
        (),
        ("SAMPLE OFFICE",),
        (OFFICE, "KANTOR IMIGRASI KELAS I TPI OTHER"),
        (OFFICE, OFFICE, "JL. UNKNOWN NO. 1"),
        (OFFICE, OFFICE, "JL. UDAYANA NO.2 MATARAM", "CANCELLED"),
        (OFFICE, "SAMPLE CITY, 06 NOVEMBER 2026"),
    ],
)
def test_unknown_office_block(monkeypatch, tail):
    with pytest.raises(ValueError):
        read_pdf(noted(monkeypatch, *tail))


def test_unknown_notes(monkeypatch):
    with pytest.raises(ValueError):
        read_pdf(noted(monkeypatch, OFFICE, notes=[*NOTES, "Valid until 2030."]))


def artwork(monkeypatch, kind="itas", name=("SAMPLE TEST HOLDER",)):
    rows = stay()
    rows[:3] = name
    data = pdf(rows)
    with pypdfium2.PdfDocument(data) as document:
        top = document[0].render(scale=1, crop=(0, 842 - 67, 0, 0), grayscale=True)
        digest = hashlib.sha256(top.to_pil().convert("L").tobytes()).hexdigest()
    monkeypatch.setattr(issued, "_CRM_HEADERS", {digest: kind})
    return data


def test_artwork_limited_permit_without_a_reentry_row(monkeypatch):
    data = artwork(monkeypatch)
    evidence = read_pdf(data)
    assert evidence["permit_kind"] == "itas" and evidence["expiry_date"] == "2027-05-14"
    assert "reentry_expiry_date" not in evidence
    with pytest.raises(issued.UnverifiedPermit, match="permit_title_unverified"):
        parse_stay_pdf(data)  # issuance never learns the CRM-only letterheads


def test_a_text_titled_limited_permit_still_needs_its_reentry_row():
    rows = [row for row in stay("itas", "E28A2C11") if not row.startswith("MULTIPLE")]
    with pytest.raises(ValueError, match="unsupported_stay_layout"):
        read_pdf(pdf(rows))


def test_unknown_letterhead(monkeypatch):
    data = artwork(monkeypatch)
    monkeypatch.setattr(issued, "_CRM_HEADERS", {})
    with pytest.raises(ValueError, match="permit_title_unverified"):
        read_pdf(data)


def test_a_long_name_may_wrap_once(monkeypatch):
    long_name = ("SAMPLE SYNTHETIC TEST", "HOLDER")
    data = artwork(monkeypatch, name=long_name)
    assert read_pdf(data)["holder_name"] == " ".join(long_name)
    for name in [("SAMPLE TEST", "HOLDER"), (*long_name, "CANCELLED")]:
        with pytest.raises(ValueError):
            read_pdf(artwork(monkeypatch, name=name))


@pytest.mark.parametrize("field", ["expiry_date", "index", "passport"])
def test_the_two_readers_must_still_agree(monkeypatch, field):
    data = artwork(monkeypatch)
    second = issued.parse_stay_pdf(data, for_crm=True)
    monkeypatch.setattr(reading, "parse_stay_pdf", lambda *a, **k: {**second, field: "2028-01-01"})
    with pytest.raises(ValueError, match="visa_readers_disagree"):
        read_pdf(data)
