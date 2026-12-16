"""Synthetic pages for the veto before the two Pro readings agree."""

import itertools
import json
import re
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


@pytest.mark.parametrize("key", ["Expiry", "Date of Issue"])
def test_passport_dates_have_their_own_bilingual_slots(key: str) -> None:
    expired = key == "Expiry"
    translated = "Tanggal Habis Berlaku Paspor" if expired else "Tanggal Penerbitan Paspor"
    heading = "Passport " + key
    value = "01/01/2030" if expired else "01/01/2020"
    sheet = STAY + f"\n{heading} {translated} : {value}"
    assert single_visa_record(sheet)
    for label in (
        heading,
        translated,
        "Passport Valid Until" if expired else "Date Issued of Passport",
    ):
        for extra in ("", ":", ": 01/01/2029"):
            assert not single_visa_record(sheet + "\n" + label + extra), label
            assert not single_visa_record("DISCLAIMER\n" + label + extra, appendix=True)


def test_split_passport_expiry_and_duration_translation() -> None:
    layer = (
        GRANT
        + "\nPassport Expiry    :    12/09/2029\nDate     Duration of Stay    : 30 DAY\nTgl. Habis Berlaku Paspor   Lama Tinggal"
    )
    assert single_visa_record(layer)
    assert not single_visa_record(layer + "\nKedaluwarsa Paspor :")


@pytest.mark.parametrize(
    "title",
    [
        "RE-ENTRY PERMIT",
        "MULTIPLE RE ENTRY PERMIT",
        "Reentry Permit",
        "SINGLE RE-ENTRY PERMIT",
        "Izin Masuk Kembali",
        "IMK",
        "MERP",
        "RE‑ENTRY PERMIT",
        "RE—ENTRY PERMIT",
        "RE ENTRY PERMIT",
    ],
)
def test_title_in_any_supported_spelling_always_counts(title: str) -> None:
    for decorated in (
        title,
        title + " :",
        title + " E28A",
        "E28A    " + title,
        title + " E28A 2C11",
    ):
        assert not single_visa_record(STAY + "\n" + decorated), decorated
        assert not single_visa_record(GRANT + "\n" + decorated), decorated
        assert not single_visa_record("DISCLAIMER\n" + decorated, appendix=True), decorated


@pytest.mark.parametrize("label", ["Full Name", "Name", "Nama", "Nama Lengkap", None])
def test_document_numbers_are_not_grant_heading_indexes(label: str | None) -> None:
    identity = "\n".join(
        [
            "Visa No. : D12ZZ500ZZ260500001",
            "Passport Number: E1234567",
            "Reference No. : C120251122",
            "Date of Issue : 07/03/2026",
        ]
    )
    holder = label + " : SAMPLE HOLDER\n" if label else ""
    for body in (holder + identity, identity + "\n" + holder):
        sheet = "ELECTRONIC VISA\nC1\n" + body
        assert single_visa_record(sheet), label
        parse, _, _ = pro_ocr._DOC_PARSERS["visa"]
        assert parse(sheet) == doc_fields.parse_visa(sheet)
        assert not single_visa_record(sheet.replace("C1", "C1 D12"))
        assert not single_visa_record(
            sheet.replace("D12ZZ500ZZ260500001", "D12ZZ500ZZ260500001 D12")
        )


@pytest.mark.parametrize("key", ["Visa Type", "Tipe Visa", "Visa Classification"])
def test_a_type_field_remains_a_type_when_it_prints_a_code(key: str) -> None:
    for first, second in [("E28A2C11", "Tourist"), ("Tourist", "D12"), ("C1", "C1")]:
        assert not single_visa_record(f"{key} : {first}\n{key} : {second}")
    assert single_visa_record("Visa Type : D12\nTipe Visa")
    assert not single_visa_record("Visa Category : C1\nIndex: D12")


@pytest.mark.parametrize(
    "label,paired,other",
    [
        ("Paspor", "Passport Number", "Nomor Paspor"),
        ("Dokumen Perjalanan No.", "Passport No.", "No. Paspor"),
        ("Kode", "STAY PERMIT INDEX", "Indeks"),
        ("Kedaluwarsa", "Expiry Date", "Masa Berlaku"),
        ("Kedaluwarsa Paspor", "Passport Expiry", "Tanggal Habis Berlaku Paspor"),
    ],
)
def test_indonesian_translation_requires_an_english_counterpart(
    label: str, paired: str, other: str
) -> None:
    assert single_visa_record(f"{paired} / {label} : D12")
    assert not single_visa_record(f"{other} / {label} : D12")
    assert not single_visa_record(f"{paired} / {label} : D12\n{other}")


@pytest.mark.parametrize("code", ["F1", "F4", "F12B15"])
def test_catalogue_tourism_and_assignment_codes_are_counted(code: str) -> None:
    assert single_visa_record(GRANT.replace("D12", code))
    assert not single_visa_record(GRANT.replace("D12", code + " D12"))
    assert not single_visa_record(GRANT + "\n" + code)
    assert not single_visa_record(STAY + "\nVisa Type : " + code)
    assert not single_visa_record("DISCLAIMER\n" + code, appendix=True)


@pytest.mark.parametrize("label", ["Valid Until", "Visa Valid Until", "Date of Expiration"])
def test_grant_validity_is_not_a_stay_expiry(label: str) -> None:
    grant = GRANT.replace("Must be used before", label).replace(
        "Harus digunakan sebelum", "Berlaku Sampai"
    )
    parse, _, _ = pro_ocr._DOC_PARSERS["visa"]
    assert single_visa_record(grant)
    assert parse(grant) == doc_fields.parse_visa(grant)
    assert parse(grant)["expiry_date"] is None
    assert not single_visa_record(grant + "\nSTAY PERMIT EXPIRY : 31/12/2026")
    assert not single_visa_record(grant + "\nValid Until: 31/12/2026")
    assert not single_visa_record(grant + "\nMust be used before :")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "title",
    [
        "LIMITED STAY PERMIT",
        "PERMANENT STAY PERMIT",
        "VISIT STAY PERMIT",
        "RE-ENTRY PERMIT",
        "E-VISA",
    ],
)
@pytest.mark.parametrize("reverse", [False, True])
async def test_only_residence_can_corroborate_untitled_embedded_reentry(
    monkeypatch, title: str, reverse: bool
) -> None:
    body = STAY.split("\n", 1)[1]
    untitled = body + "\nRE-ENTRY PERMIT NUMBER: IMK123456\nRE-ENTRY PERMIT EXPIRY: 10/05/2027"
    titled = title + "\n" + body
    if title in {"LIMITED STAY PERMIT", "PERMANENT STAY PERMIT"}:
        titled = title + "\n" + untitled
    first, second = (untitled, titled) if reverse else (titled, untitled)
    monkeypatch.setattr(pro_ocr.apple_vision_ocr, "available", lambda: True)
    monkeypatch.setattr(pro_ocr, "_prepare_image", AsyncMock(return_value=b"image"))
    monkeypatch.setattr(pro_ocr, "_vision_rows", AsyncMock(return_value=first))
    monkeypatch.setattr(pro_ocr, "_pdf_child", AsyncMock(return_value=b"[]"))
    monkeypatch.setattr(pro_ocr.apple_vision_ocr, "group_rows", lambda _: second)
    fallback = AsyncMock(return_value=b"other")
    monkeypatch.setattr(pro_ocr, "_pdf_first_page_png", fallback)
    fields = await pro_ocr.read_document(b"%PDF-test", "application/pdf", "visa")
    if title in {"LIMITED STAY PERMIT", "PERMANENT STAY PERMIT"}:
        assert fields and fields["expiry_date"] == "2027-05-14"
        assert fields == doc_fields.agree_visa(
            doc_fields.parse_visa(first), doc_fields.parse_visa(second)
        )
    else:
        assert fields is None
    fallback.assert_not_awaited()


@pytest.mark.parametrize(
    "note",
    [
        "The passport number must remain legible.",
        "You must check your stay permit expiry before travel.",
        "Passport expiry must be checked at the border.",
        "Sponsor must report any change of address.",
    ],
)
def test_instructions_do_not_supply_caption_values(note: str) -> None:
    assert single_visa_record("DISCLAIMER\n" + note, appendix=True)
    assert single_visa_record(STAY + "\nDISCLAIMER\n" + note)
    for suffix in (
        "Passport No.",
        "Passport Number : WRONG",
        "Passport Expiry : 01/01/2030",
        "E28A2C11",
    ):
        assert not single_visa_record("DISCLAIMER\n" + note + "\n" + suffix, appendix=True)


def test_bare_and_colon_passport_labels_share_the_same_slot() -> None:
    assert single_visa_record("Paspor\nPassport Number : A1234567")
    assert single_visa_record("Passport / Paspor : A1234567")
    assert not single_visa_record(STAY + "\nPassport")
    assert not single_visa_record("Nomor Paspor\nPaspor : WRONG123")


def _observations(page: str) -> list[dict]:
    return [
        {"text": value, "x": 0.1 + col * 0.5, "y": n * 0.034, "w": 0.29, "h": 0.02}
        for n, line in enumerate(page.splitlines())
        for col, value in enumerate(line.split("|"))
    ]


async def _grouped_read(monkeypatch, image: str, layer: str):
    # Real group_rows collapses a wide gutter to one space. Exercise both
    # Vision observations and PDF text observations through the real parser.
    monkeypatch.setattr(pro_ocr.apple_vision_ocr, "available", lambda: True)
    monkeypatch.setattr(pro_ocr, "_prepare_image", AsyncMock(return_value=b"image"))
    monkeypatch.setattr(
        pro_ocr.apple_vision_ocr,
        "recognize",
        AsyncMock(return_value={"observations": _observations(image)}),
    )
    monkeypatch.setattr(
        pro_ocr, "_pdf_child", AsyncMock(return_value=json.dumps(_observations(layer)).encode())
    )
    fallback = AsyncMock(return_value=b"another image")
    monkeypatch.setattr(pro_ocr, "_pdf_first_page_png", fallback)
    result = await pro_ocr.read_document(b"%PDF-synthetic", "application/pdf", "visa")
    fallback.assert_not_awaited()
    return result


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "column",
    [
        "E28A2C11",
        "F1",
        "Index",
        "Indeks",
        "Kode",
        "Code",
        "Name",
        "Nama",
        "Paspor",
        "Passport",
        "Paspor BAD99999",
        "Passport BAD99999",
        "Kadaluarsa : 01/01/2030",
    ],
)
async def test_single_space_columns_cannot_hide_competing_evidence(
    monkeypatch, column: str
) -> None:
    for single in (STAY, GRANT):
        mixed = single + "\nSex: M|" + column
        grouped = pro_ocr.apple_vision_ocr.group_rows(_observations(mixed))
        assert grouped.endswith("Sex: M " + column)
        assert not single_visa_record(grouped), column
        assert await _grouped_read(monkeypatch, mixed, single) is None
        assert await _grouped_read(monkeypatch, single, mixed) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "title", ["VISIT STAY PERMIT", "LIMITED STAY PERMIT", "RE-ENTRY PERMIT", ""]
)
async def test_stacked_codes_have_one_index_slot_on_any_layer(monkeypatch, title: str) -> None:
    page = STAY.replace("VISIT STAY PERMIT", title)
    stacked = page.replace("STAY PERMIT INDEX: D122B15", "STAY PERMIT INDEX\nE28A2C11")
    assert single_visa_record(stacked)
    assert await _grouped_read(monkeypatch, stacked, stacked)
    for collision in [
        page + "\nE28A2C11",
        page + "\nF4",
        page + "\nSex: X|C1",
        stacked + " \nD12",
        stacked.replace("E28A2C11", "E28A2C11 C1"),
        stacked.replace("E28A2C11", "F1\nC1"),
        stacked.replace("E28A2C11", "E28A 2C11 C1"),
    ]:
        assert not single_visa_record(collision), collision
        assert await _grouped_read(monkeypatch, collision, page) is None


@pytest.mark.asyncio
async def test_one_space_governed_codes_and_address_units_survive(monkeypatch) -> None:
    sheet = STAY.replace("TEST00001", "D12ZZ500ZZ260500001").replace("TEST12345", "F1234567")
    sheet = sheet.replace("D122B15", "F1") + "\nAddress : SAMPLE BLOCK|C1"
    clean = await _grouped_read(monkeypatch, sheet, sheet)
    assert (
        clean
        and clean["visa_number"] == "D12ZZ500ZZ260500001"
        and clean["passport_number"] == "F1234567"
    )
    for reference in ("SYNTH123", "C1234567"):
        pair = sheet.replace(
            "STAY PERMIT INDEX: F1", "Index / Indeks|Reference No. / No. Referensi\nF1|" + reference
        )
        assert single_visa_record(pro_ocr.apple_vision_ocr.group_rows(_observations(pair)))
        assert await _grouped_read(monkeypatch, pair, pair)
        assert not single_visa_record(pair.replace("F1|", "F1 C1|"))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "grant,field",
    [
        (True, "STAY PERMIT EXPIRY"),
        (True, "RE-ENTRY PERMIT EXPIRY"),
        (True, "Tanggal Habis Berlaku Izin Tinggal"),
        (True, "Masa Berlaku Izin Masuk Kembali"),
        (False, "RE-ENTRY PERMIT EXPIRY"),
        (False, "IMK Expiry"),
        (False, "Tanggal Berakhir Izin Masuk Kembali"),
        (False, "Must be used before"),
    ],
)
async def test_incompatible_fields_across_passes_are_commutative(
    monkeypatch, grant: bool, field: str
) -> None:
    first = GRANT if grant else STAY
    second = STAY.split("\n", 1)[1].replace("STAY PERMIT EXPIRY", field)
    if grant:
        second = (
            second.replace("TEST00001", "SYNTH5678")
            .replace("05/11/2026", "01/11/2026")
            .replace("D122B15", "D12")
        )
    # Isolate the date constraint on an otherwise neutral companion.
    second = re.sub(r"STAY PERMIT INDEX: \S+\n", "", second)
    assert single_visa_record(first)
    assert single_visa_record(second)
    assert await _grouped_read(monkeypatch, first, second) is None
    assert await _grouped_read(monkeypatch, second, first) is None


@pytest.mark.asyncio
async def test_different_codes_between_passes_cannot_be_dropped(monkeypatch) -> None:
    first = STAY.replace("D122B15", "E28A2C11")
    second = first.replace("E28A2C11", "E28A 2C11")
    assert await _grouped_read(monkeypatch, first, second)
    assert await _grouped_read(monkeypatch, first, STAY) is None
    assert await _grouped_read(monkeypatch, STAY, first) is None


@pytest.mark.parametrize(
    "english,one,two",
    [
        ("Reference Number", "No. Referensi", "Nomor Referensi"),
        ("Passport No.", "No. Dokumen Perjalanan", "Nomor Paspor"),
        ("Passport Expiry", "Paspor Kadaluarsa", "Tanggal Habis Berlaku Paspor"),
        ("Permit Number", "KITAS Nomor", "Nomor Izin Tinggal Terbatas"),
        ("Date of issue", "ITK Tanggal Terbit", "Tanggal Penerbitan"),
        ("Re-entry Permit Number", "IMK Nomor", "Nomor IMK"),
        ("Visa Index", "Visa Indeks", "Indeks Visa"),
        ("Permit Expiry", "ITAS Masa Berlaku", "Kedaluwarsa"),
        ("Expiry Date", "ITAP Kadaluarsa", "Masa Berlaku Izin Tinggal Tetap"),
    ],
)
def test_subject_and_qualifier_do_not_change_language(english: str, one: str, two: str) -> None:
    for sep in (" / ", " ", "\n"):
        assert single_visa_record(english + sep + one + " : OTHER123")
        assert single_visa_record(one + sep + english + " : OTHER123")
        assert not single_visa_record(one + sep + two + " : OTHER123")
        assert not single_visa_record(two + " : OTHER123\n" + one)
        assert not single_visa_record(one + sep + english + " : OTHER123\n" + two)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "extra",
    [
        "Sex: M|E-VISA",
        "Sex: M|RE-ENTRY PERMIT",
        "E-VISA|Sex: X",
        "Sex: X|KITAS",
        "VISIT STAY PERMIT|ELECTRONIC VISA",
        "E-VISA|IZIN MASUK KEMBALI",
    ],
)
async def test_a_title_survives_the_loss_of_the_gutter(monkeypatch, extra: str) -> None:
    assert await _grouped_read(monkeypatch, STAY, STAY + "\n" + extra) is None


@pytest.mark.parametrize(
    "extra",
    [
        "Guarantor : PT SAMPLE COMPANY NAME",
        "Address: JALAN PASPOR NO. 1",
        "Address: JALAN PASPOR 1",
        "Address: SAMPLE NAME STREET",
        "DISCLAIMER\nCheck the details in your passport before travel.",
        "DISCLAIMER\nKeep a copy of your Passport\nwhen travelling.",
        "DISCLAIMER\nTo travel, your passport must be valid for 6 months.",
    ],
)
def test_words_inside_text_values_are_not_new_captions(extra: str) -> None:
    assert single_visa_record(STAY + "\n" + extra)
    assert not single_visa_record(STAY + "\n" + extra + "\nPassport: BAD99999")


def test_missing_name_never_turns_address_units_into_grant_indexes() -> None:
    layer = "E-VISA\nD12\nVisa Number: D12ZZ500ZZ260500001\nPassport Number : F123456\nAddress: SAMPLE BLOCK C1"
    assert single_visa_record(layer)
    assert not single_visa_record(layer.replace("D12\n", "D12 F4\n"))
    assert not single_visa_record("E-VISA\nMust be used before: 01/01/2030\nSTAY PERMIT INDEX: D12")


def test_caption_constraints_on_a_grant_without_a_visible_title() -> None:
    layer = GRANT.replace("E-VISA\n", "")
    assert single_visa_record(layer)
    for label in ("Valid Until", "Date of Expiration", "Berlaku Hingga", "Visa Valid Until"):
        assert not single_visa_record(layer + "\n" + label + " : 01/01/2030")


def test_number_zero_misread_is_evidence_only() -> None:
    assert single_visa_record(STAY + "\nAddress : JALAN PASPOR N0. 1")
    assert not single_visa_record(STAY + "\nITK N0. : OTHER123")
    assert not single_visa_record(STAY + "\nN0.Izin Tinggal : OTHER123")
