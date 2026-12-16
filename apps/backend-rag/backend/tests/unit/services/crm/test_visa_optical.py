"""Deterministic optical controls. The offline binary is exercised on the packaged runtime."""

import asyncio
import io
import json
import shutil
from pathlib import Path
from unittest.mock import AsyncMock

import pypdfium2
import pytest
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject, NumberObject

from backend.services.crm import visa_optical as optical
from backend.services.crm import visa_optical_child as raster
from backend.services.crm.visa_reading import RasterPage, read_pdf
from backend.tests.unit.routers.test_issued_stay_permits import pdf
from backend.tests.unit.services.crm.test_permit_evidence import grant, stay


def scan_stay(kind="itk", token="D122B15", number="AXRT74734"):
    return [line.replace("ITAS-D123456", number) for line in stay(kind, token)]


def scan_grant(number="AXRT44379"):
    return [line.replace("TEST54321", number) for line in grant()]


def image_data(fmt="PNG", *, size=(1200, 1700), mode="RGB"):
    buffer = io.BytesIO()
    Image.new(mode, size, "white").save(buffer, format=fmt)
    return buffer.getvalue()


def mutated_pdf(*, tail=None, rotate=False, small=False, second=False, annotation=False):
    reader = PdfReader(io.BytesIO(image_data("PDF")))
    writer = PdfWriter()
    page = writer.add_page(reader.pages[0])
    if tail is not None:
        stream = DecodedStreamObject()
        stream.set_data(page.get_contents().get_data() + b"\n" + tail)
        page[NameObject("/Contents")] = writer._add_object(stream)
    if rotate:
        page[NameObject("/Rotate")] = NumberObject(90)
    if small:
        page.mediabox.upper_right = (1800, 2600)
    if second:
        writer.add_page(reader.pages[0])
    if annotation:
        from pypdf.annotations import Text

        writer.add_annotation(0, Text(rect=(5, 5, 100, 100), text="hidden"))
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


@pytest.mark.parametrize(
    "fmt,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("PDF", "application/pdf")]
)
def test_raster_preflight(fmt, mime):
    src = image_data(fmt)
    img = raster.open_raster(src, mime)
    assert img.mode == "L" and img.size == (1200, 1700)
    if fmt == "PDF":
        with pytest.raises(RasterPage):
            read_pdf(src)


@pytest.mark.parametrize(
    "alter",
    [
        {"tail": b"BT ET"},
        {"tail": b"0 0 20 20 re f"},
        {"tail": b"q Q"},
        {"rotate": True},
        {"small": True},
        {"second": True},
        {"annotation": True},
    ],
)
def test_pdf_must_be_one_full_page_raster(alter):
    with pytest.raises(ValueError):
        raster.open_raster(mutated_pdf(**alter), "application/pdf")


@pytest.mark.parametrize(
    "fmt,options,mime",
    [
        ("PNG", {}, "image/jpeg"),
        ("JPEG", {}, "image/png"),
        ("PNG", {}, "application/pdf"),
        ("PNG", {"size": (700, 1040)}, "image/png"),
        ("PNG", {"size": (1450, 1400)}, "image/png"),
        ("PNG", {"mode": "RGBA"}, "image/png"),
        ("GIF", {}, "image/png"),
    ],
)
def test_reject_invalid_media_before_engine(fmt, options, mime):
    with pytest.raises(ValueError):
        raster.open_raster(image_data(fmt, **options), mime)


def tsv(*lines):
    return (
        "\n".join(
            [
                "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
                *lines,
            ]
        )
        + "\n"
    ).encode()


A = "5\t1\t1\t1\t1\t1\t30\t40\t100\t20\t87\tINDEX"
B = "5\t1\t1\t1\t1\t2\t150\t40\t80\t20\t90\tD12"
C = "5\t1\t1\t1\t2\t1\t30\t80\t65\t20\t88\tNEXT"


def test_geometry_orders_all_words():
    assert raster.page_text(tsv(A, B, C), Image.new("L", (1500, 2000), 255)) == "INDEX D12\nNEXT"


@pytest.mark.parametrize(
    "lines",
    [
        (A, B.replace("90", "62")),
        (A.replace("87", "34"), B),
        (A, B.replace("150", "90")),
        (A, B, C.replace("80", "48")),
        (A, B.replace("150", "1480")),
        (A, B.replace("90", "NaN")),
        (A, B.replace("D12", "C1\nD12")),
        (C, A),
        (A, A),
        (A, B.replace("D12", "D\u200b12")),
    ],
)
def test_geometry_confidence_and_text_are_mandatory(lines):
    with pytest.raises(ValueError):
        raster.page_text(tsv(*lines), Image.new("L", (1500, 2000), 255))


@pytest.mark.parametrize(
    "kind,index",
    [("itk", "D122B15"), ("itas", "E28A2C11"), ("itap", "E28A"), ("imk", "E28A"), ("evisa", "D12")],
)
def test_two_complete_readings_must_match_native_fields(kind, index):
    rows = scan_grant() if kind == "evisa" else scan_stay(kind, index)
    first = "\n".join(rows)
    second = first.replace(" : ", ": ")
    actual = optical.agreement([first, second])
    assert actual == read_pdf(pdf(rows))
    assert actual["visa_index"] == index
    if kind == "itas":
        assert actual["reentry_expiry_date"] == "2027-01-31"
        assert actual["expiry_date"] == "2027-05-14"
    if kind == "evisa":
        assert actual["entry_deadline"] and "expiry_date" not in actual


@pytest.mark.parametrize(
    "alter",
    [
        lambda s: s.replace("D122B15", "C12B14"),
        lambda s: s.replace("AXRT74734", "AXRT74739"),
        lambda s: s.replace("TEST STREET", "NEW STREET"),
        lambda s: s.replace("SYNTHETIC", "REAL"),
        lambda s: s.replace("SAMPLE HOLDER", "SAMPLE OTHER"),
        lambda s: s.replace("14/05/2027", "15/05/2027"),
        lambda s: s + "\nRE-ENTRY PERMIT",
        lambda s: s.replace("D122B15", ""),
        lambda s: s + "\nE28A",
    ],
)
def test_disagreement_or_incomplete_fields_are_not_repaired(alter):
    text = "\n".join(scan_stay())
    assert text != alter(text)
    with pytest.raises(ValueError):
        optical.agreement([text, alter(text)])


@pytest.mark.parametrize(
    "rows",
    [
        scan_stay()[2:],
        scan_stay() + ["STAY PERMIT INDEX : C1"],
        scan_grant() + ["IMK"],
        [r.replace("31/01/2027", "01/01/2030") for r in scan_stay("itas", "E28A")],
        [r.replace("31/01/2027", "01/01/2010") for r in scan_stay("itas", "E28A")],
    ],
)
def test_invalid_evidence_twice_is_not_agreement(rows):
    text = "\n".join(rows)
    with pytest.raises(ValueError):
        optical.agreement([text, text])


@pytest.mark.parametrize("number", [f"2C77AG{glyph}746-R" for glyph in (*"O0Il1S5W", "VV")])
@pytest.mark.parametrize("form", [scan_stay, scan_grant])
def test_two_identical_observations_cannot_settle_confusable_numbers(form, number):
    lines = form(number=number)
    text = "\n".join(lines)
    with pytest.raises(ValueError, match="ambiguous_optical_number"):
        optical.agreement([text, text])
    assert read_pdf(pdf(lines))["visa_number"] == number.upper()


@pytest.mark.parametrize("kind", ["itk", "imk", "itap", "itas"])
def test_legacy_heading_is_exclusive_to_itas(kind):
    rows = scan_stay(kind, "E28A")
    rows[0] = "KEMENTERIAN HUKUM DAN HAK ASASI MANUSIA"
    observations = ["\n".join(rows)] * 2
    if kind == "itas":
        assert optical.agreement(observations) == read_pdf(pdf(rows))
    else:
        with pytest.raises(ValueError):
            optical.agreement(observations)


@pytest.mark.parametrize("gray", [0, 80, 215, 240])
def test_unrecognized_marks_outside_word_boxes_require_review(gray):
    sheet = Image.new("L", (1500, 2000), 255)
    draw = ImageDraw.Draw(sheet)
    draw.rectangle((31, 41, 129, 59), fill=gray)
    assert raster.page_text(tsv(A, B, C), sheet) == "INDEX D12\nNEXT"
    draw.line((160, 1050, 950, 1100), fill=gray, width=3)
    with pytest.raises(ValueError):
        raster.page_text(tsv(A, B, C), sheet)


def test_scattered_rounding_noise_does_not_count_as_an_unread_mark():
    sheet = Image.new("L", (1500, 2000), 255)
    ImageDraw.Draw(sheet).point(
        [(x, y) for x in range(0, 1500, 8) for y in range(0, 2000, 8)], fill=253
    )
    assert raster.page_text(tsv(A, B, C), sheet) == "INDEX D12\nNEXT"


@pytest.mark.parametrize(
    "text,gray", [("CANCELLED", 80), ("BATAL", 215), ("BATAL", 250), ("BATAL", 253)]
)
def test_diagonal_stamp_ignored_by_ocr_is_visible_in_the_image(text, gray):
    sheet = Image.new("L", (1500, 2000), 255)
    stamp = Image.new("L", (1200, 250), 255)
    ImageDraw.Draw(stamp).text((20, 5), text, font_size=170, fill=gray)
    sheet.paste(stamp.rotate(32, expand=True, fillcolor=255), (55, 850))
    with pytest.raises(ValueError):
        raster.page_text(tsv(A, B, C), sheet)


@pytest.mark.parametrize(
    "printed,observed",
    [
        ("AXRT74734", "AXRT74734"),
        ("2C05LX0826-R", "2CO5LX0826-R"),
        ("2C11OR8612-K", "2C110R8612-K"),
        ("2CI7BX8826-R", "2C17BX8826-R"),
        ("2C17BX8826-R", "2CI7BX8826-R"),
    ],
)
async def test_raster_serials_in_both_directions(monkeypatch, printed, observed):
    data = pdf(scan_stay(number=printed))
    with pypdfium2.PdfDocument(data) as doc:
        out = io.BytesIO()
        doc[0].render(scale=3.5, grayscale=True).to_pil().save(out, "PNG")
    if not shutil.which("tesseract"):
        # Hosted jobs without the binary replay the correlated error.
        child = AsyncMock()
        child.returncode = 0
        child.communicate.return_value = (
            json.dumps(["\n".join(scan_stay(number=observed))] * 2).encode(),
            None,
        )
        monkeypatch.setattr(
            optical.asyncio, "create_subprocess_exec", AsyncMock(return_value=child)
        )
    if printed == observed:
        assert await optical.read_scan(out.getvalue(), "image/png") == read_pdf(data)
    else:
        with pytest.raises(ValueError):
            await optical.read_scan(out.getvalue(), "image/png")


@pytest.mark.parametrize(
    "kind,printed,observed",
    [
        ("itap", "AXRT74734", "AXRT74734"),
        ("itap", "2C55AG5656-S", "2CSSAGS656-S"),
        ("itap", "2CSSAGS656-S", "2C55AG5656-S"),
        ("itas", "AXRT74734", "AXRT74734"),
        ("itas", "2CVVAUV747-U", "2CWAUV747-U"),
        ("itas", "2CWAUV747-U", "2CVVAUV747-U"),
    ],
)
async def test_blurred_stay_with_correlated_serial_error(kind, printed, observed):
    # The original example held for unrelated words in the address and issue line.
    rows = [
        r.replace("STREET C1,", "STREET 22,").replace("05 NOVEMBER", "12 NOVEMBER")
        for r in scan_stay(kind, "E28A", printed)
    ]
    expected = read_pdf(pdf(rows))
    assert expected["visa_number"] == printed
    filename, x, y, step, blur = {
        "itap": ("Geneva.ttf", 100, 110, 42, 0.8),
        "itas": ("Avenir.ttc", 83, 70, 47, 1.1),
    }[kind]
    face = Path("/System/Library/Fonts") / filename

    async def read():
        if not face.is_file() or not shutil.which("tesseract"):
            # The hosted image need not provide the font or binary.
            text = "\n".join(rows).replace(printed, observed)
            return optical.agreement([text, text])
        font = ImageFont.truetype(str(face), 21)
        image = Image.new("L", (1300, 1838), 255)
        draw = ImageDraw.Draw(image)
        for i, line in enumerate(rows):
            draw.text((x, y + i * step), line, font=font, fill=0)
        out = io.BytesIO()
        image.filter(ImageFilter.GaussianBlur(blur)).save(out, "PNG")
        return await optical.read_scan(out.getvalue(), "image/png")

    if printed == observed:
        assert await read() == expected
    else:
        with pytest.raises(ValueError, match="ambiguous_optical_number"):
            await read()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "rc,data,error",
    [
        (2, b"", ValueError),
        (3, b"", RuntimeError),
        (-9, b"", RuntimeError),
        (0, b"{}", ValueError),
        (0, b"1" * 70000, ValueError),
    ],
)
async def test_isolated_child_outcomes(monkeypatch, rc, data, error):
    process = AsyncMock()
    process.returncode = rc
    process.communicate.return_value = (data, None)
    spawn = AsyncMock(return_value=process)
    monkeypatch.setattr(optical.asyncio, "create_subprocess_exec", spawn)
    with pytest.raises(error):
        await optical.read_scan(b"test", "image/png")
    env = spawn.await_args.kwargs["env"]
    assert set(env) == {"PYTHONPATH", "PATH", "LANG", "OMP_THREAD_LIMIT"}
    assert env["PYTHONPATH"] == optical._libraries() and env["PYTHONPATH"]
    assert spawn.await_args.args[1:4] == ("-P", "-s", "-B")
    assert spawn.await_args.kwargs["start_new_session"] is True


@pytest.mark.asyncio
async def test_cancelled_scan_reaps_the_process_group(monkeypatch):
    process = AsyncMock()
    process.pid = 123
    process.returncode = None
    process.communicate.side_effect = asyncio.CancelledError
    calls = []
    monkeypatch.setattr(optical.asyncio, "create_subprocess_exec", AsyncMock(return_value=process))
    monkeypatch.setattr(optical.os, "killpg", lambda pid, sig: calls.append(pid))
    with pytest.raises(asyncio.CancelledError):
        await optical.read_scan(b"source", "image/jpeg")
    assert calls == [123]
    process.wait.assert_awaited_once()


@pytest.mark.parametrize(
    ("fmt", "mime"), [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("PDF", "application/pdf")]
)
def test_no_second_container_after_a_complete_form(fmt, mime):
    source = image_data(fmt)
    for extra in (source, b"extra", b"\xff\xd9", b"\0\0\0\0IEND\xaeB\x60\x82", b"\n%%EOF"):
        with pytest.raises(ValueError):
            raster.open_raster(source + extra, mime)


@pytest.mark.parametrize(
    "key,declared",
    [("/ColorSpace", "/DeviceGray"), ("/Width", 1000), ("/SMaskInData", 1), ("/Interpolate", 1)],
)
def test_raster_pdf_must_describe_the_same_unmodified_jpeg(key, declared):
    writer = PdfWriter()
    page = writer.add_page(PdfReader(io.BytesIO(image_data("PDF"))).pages[0])
    assets = page["/Resources"]["/XObject"]
    obj = assets[next(iter(assets))]
    obj[NameObject(key)] = (
        NameObject(declared) if isinstance(declared, str) else NumberObject(declared)
    )
    output = io.BytesIO()
    writer.write(output)
    with pytest.raises(ValueError):
        raster.open_raster(output.getvalue(), "application/pdf")


def test_bad_checksum_and_exif_rotation_fail_preflight():
    source = bytearray(image_data())
    source[-15] ^= 1
    with pytest.raises(ValueError):
        raster.open_raster(bytes(source), "image/png")
    out = io.BytesIO()
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (1200, 1700)).save(out, format="JPEG", exif=exif)
    with pytest.raises(ValueError):
        raster.open_raster(out.getvalue(), "image/jpeg")


@pytest.mark.asyncio
async def test_concurrent_raster_uploads_only_run_one_engine_at_a_time(monkeypatch):
    active = peak = finished = 0

    async def observe(data):
        nonlocal active, peak, finished
        active += 1
        peak = max(active, peak)
        await asyncio.sleep(0)
        active -= 1
        finished += 1
        return b"", None

    process = AsyncMock()
    process.returncode = 2
    process.communicate.side_effect = observe
    monkeypatch.setattr(optical, "_SLOT", asyncio.Semaphore(1))
    monkeypatch.setattr(optical.asyncio, "create_subprocess_exec", AsyncMock(return_value=process))
    results = await asyncio.gather(
        *(optical.read_scan(b"test", "image/jpeg") for _ in range(4)), return_exceptions=True
    )
    assert all(isinstance(result, ValueError) for result in results)
    assert peak == 1 and finished == 4
