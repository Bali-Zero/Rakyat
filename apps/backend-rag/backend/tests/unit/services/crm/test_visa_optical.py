"""Deterministic optical controls. The offline binary is exercised on the packaged runtime."""

import asyncio
import io
from unittest.mock import AsyncMock

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject, NumberObject

from backend.services.crm import visa_optical as optical
from backend.services.crm import visa_optical_child as raster
from backend.services.crm.visa_reading import RasterPage, read_pdf
from backend.tests.unit.routers.test_issued_stay_permits import pdf
from backend.tests.unit.services.crm.test_permit_evidence import grant, stay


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
    assert raster.page_text(tsv(A, B, C), 1500, 2000) == "INDEX D12\nNEXT"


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
        raster.page_text(tsv(*lines), 1500, 2000)


@pytest.mark.parametrize(
    "kind,index",
    [("itk", "D122B15"), ("itas", "E28A2C11"), ("itap", "E28A"), ("imk", "E28A"), ("evisa", "D12")],
)
def test_two_complete_readings_must_match_native_fields(kind, index):
    rows = grant() if kind == "evisa" else stay(kind, index)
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
        lambda s: s.replace("ITAS-D123456", "ITAS-D123457"),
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
    text = "\n".join(stay())
    assert text != alter(text)
    with pytest.raises(ValueError):
        optical.agreement([text, alter(text)])


@pytest.mark.parametrize(
    "rows",
    [
        stay()[2:],
        stay() + ["STAY PERMIT INDEX : C1"],
        grant() + ["IMK"],
        [r.replace("31/01/2027", "01/01/2030") for r in stay("itas", "E28A")],
        [r.replace("31/01/2027", "01/01/2010") for r in stay("itas", "E28A")],
    ],
)
def test_invalid_evidence_twice_is_not_agreement(rows):
    text = "\n".join(rows)
    with pytest.raises(ValueError):
        optical.agreement([text, text])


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
