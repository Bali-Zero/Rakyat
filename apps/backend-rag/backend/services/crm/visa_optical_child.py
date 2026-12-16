"""Isolated raster and OCR process. Receives one file on stdin, returns two observations."""

from __future__ import annotations

import io
import json
import math
import resource
import subprocess
import sys

from PIL import Image
from pypdf import PdfReader

_MAX_INPUT = 15 * 1024 * 1024
_MAX_TSV = 192 * 1024


def _require(condition: object) -> None:
    if not condition:
        raise ValueError("unsupported_optical_observation")


def _image_page(data: bytes) -> tuple[bytes, tuple[int, int], str]:
    """Only the common q / full-page image / Q form. Never rasterize a mixed PDF."""
    _require(data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF"))
    _require(data.count(b"%PDF-") == data.count(b"%%EOF") == data.count(b"startxref") == 1)
    pdf = PdfReader(io.BytesIO(data), strict=True)
    root = pdf.trailer["/Root"]
    _require(not pdf.is_encrypted and len(pdf.pages) == 1)
    _require(not {"/AcroForm", "/OCProperties", "/OpenAction", "/AA"}.intersection(root))
    page = pdf.pages[0]
    _require(not {"/Annots", "/Group", "/AA", "/UserUnit", "/PresSteps"}.intersection(page))
    box = page.mediabox
    _require(not page.rotation and list(box) == list(page.cropbox) and list(box)[:2] == [0, 0])
    _require(box.width > 0 and box.height > 0)
    assets = page["/Resources"]
    _require(set(assets) <= {"/ProcSet", "/XObject"})
    images = assets["/XObject"]
    _require(len(images) == 1)
    operations = page.get_contents().operations
    _require([op for _, op in operations] == [b"q", b"cm", b"Do", b"Q"])
    _require(not operations[0][0] and not operations[3][0])
    _require(operations[1][0] == [box.width, 0, 0, box.height, 0, 0])
    _require(operations[2][0] == list(images))
    obj = images[operations[2][0][0]]
    _require(obj["/Subtype"] == "/Image" and obj["/Filter"] == "/DCTDecode")
    _require(obj["/ColorSpace"] in ("/DeviceGray", "/DeviceRGB") and obj["/BitsPerComponent"] == 8)
    _require(
        set(obj)
        <= {
            "/Type",
            "/Subtype",
            "/Width",
            "/Height",
            "/Filter",
            "/BitsPerComponent",
            "/ColorSpace",
        }
    )
    w, h = obj["/Width"], obj["/Height"]
    _require(isinstance(w, int) and isinstance(h, int))
    _require(
        w > 0 and h > 0 and math.isclose(float(box.width) * h, float(box.height) * w, rel_tol=0.001)
    )
    mode = "RGB" if obj["/ColorSpace"] == "/DeviceRGB" else "L"
    return obj.get_data(), (w, h), mode


def open_raster(data: bytes, mime: str) -> Image.Image:
    """Check the declared container, single frame and dimensions before pixel allocation."""
    expected = mode = None
    _require(0 < len(data) <= _MAX_INPUT)
    if mime == "application/pdf":
        data, expected, mode = _image_page(data)
        mime = "image/jpeg"
    if mime == "image/jpeg":
        _require(data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"))
        fmt = "JPEG"
    else:
        _require(
            mime == "image/png"
            and data.startswith(b"\x89PNG\r\n\x1a\n")
            and data.endswith(b"\0\0\0\0IEND\xaeB\x60\x82")
        )
        fmt = "PNG"
        _require(data.find(b"\0\0\0\0IEND") == len(data) - 12)
        try:
            with Image.open(io.BytesIO(data), formats=[fmt]) as png:
                png.verify()
        except (SyntaxError, OSError) as exc:
            raise ValueError("invalid_png") from exc
    stream = io.BytesIO(data)
    with Image.open(stream, formats=[fmt]) as img:
        if fmt == "JPEG":
            # The header may include its own thumbnail. After that, only
            # one image may end and it must occupy the rest of this file.
            _require(data.find(b"\xff\xd9", stream.tell()) == len(data) - 2)
            _require(data.find(b"\xff\xd8", stream.tell()) == -1)
        w, h = img.size
        _require(
            1000 <= w <= 3400 and 1400 <= h <= 4600 and w * h <= 12_500_000 and 1.2 < h / w < 1.7
        )
        _require(expected is None or (img.size == expected and img.mode == mode))
        _require(
            img.mode in ("L", "RGB")
            and "transparency" not in img.info
            and getattr(img, "n_frames", 1) == 1
        )
        _require(img.getexif().get(274, 1) == 1)
        return img.convert("L")


def page_text(data: bytes, image: Image.Image) -> str:
    """Reject partial output, reading-order changes, word collisions and uncertain identifiers."""
    _require(0 < len(data) <= _MAX_TSV and image.mode == "L")
    width, height = image.size
    tones = image.histogram()
    paper = tones.index(max(tones))
    _require(paper >= 220)
    residual = image.copy()
    lines = data.decode("utf-8").splitlines()
    _require(
        1 < len(lines) <= 2000
        and lines[0].split()
        == "level page_num block_num par_num line_num word_num left top width height conf text".split()
    )
    rows: list[list[str]] = []
    prev = None
    right = bottom = top = anchor_bottom = prior_bottom = 0
    for raw in lines[1:]:
        cells = raw.split("\t")
        _require(len(cells) == 12 and cells[0] in ("1", "2", "3", "4", "5") and cells[1] == "1")
        text = cells[11]
        if cells[0] != "5":
            _require(not text)
            continue
        _require(bool(text) and text.isprintable() and len(text) <= 125)
        key = cells[2:5]
        x, y, w, h = map(int, cells[6:10])
        _require(0 <= x < x + w <= width and 0 <= y < y + h <= height)
        confidence = float(cells[10])
        threshold = 75 if any(c.isdigit() for c in text) else 45
        _require(0 <= confidence <= 100)
        if any(c.isalnum() for c in text):
            _require(confidence >= threshold and h >= 8)
        if key != prev:
            _require(y >= bottom and len(rows) < 100)
            rows.append([])
            prev = key
            prior_bottom = bottom
            top = y
            anchor_bottom = y + h
            right = 0
        _require(x >= right or (text == ":" and right - x <= 8 and x + w > right))
        _require(prior_bottom <= y < anchor_bottom and y + h > top)
        right = x + w
        bottom = max(bottom, y + h)
        rows[-1].append(text)
        # Blank the recognized words with a four-pixel margin for resampling.
        residual.paste(paper, (x - 4, y - 4, x + w + 4, y + h + 4))
    # Both passes can omit an entire cancellation stamp or a pale watermark.
    # Bound stray edges at either normalized page size. Count both visible
    # pixels and the accumulated contrast of large, very faint marks.
    remainder = residual.histogram()
    _require(sum(count for tone, count in enumerate(remainder) if abs(tone - paper) >= 10) <= 96)
    _require(sum(abs(tone - paper) * count for tone, count in enumerate(remainder)) <= 96 * 255)
    result = "\n".join(" ".join(words) for words in rows)
    _require(0 < len(result) <= 12000)
    return result


def _observe(image: Image.Image, width: int, psm: str) -> str:
    height = round(image.height * width / image.width)
    buf = io.BytesIO()
    observed = image.resize((width, height), Image.Resampling.LANCZOS)
    observed.save(buf, "PNG")
    args = ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", psm, "tsv"]
    with subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc:
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(buf.getbuffer())
        proc.stdin.close()
        data = proc.stdout.read(_MAX_TSV + 1)
        if len(data) > _MAX_TSV:
            proc.kill()
            raise ValueError("excessive_ocr_output")
        if proc.wait(timeout=10) != 0:
            raise RuntimeError("ocr_unavailable")
    return page_text(data, observed)


def _run() -> int:
    resource.setrlimit(resource.RLIMIT_CPU, (28, 30))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.platform == "linux":
        limit = 384 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    try:
        image = open_raster(sys.stdin.buffer.read(_MAX_INPUT + 1), sys.argv[1])
    except Exception:
        return 2
    try:
        readings = [_observe(image, 2086, "3"), _observe(image, 1907, "4")]
        output = json.dumps(readings, ensure_ascii=False).encode("utf-8")
        _require(len(output) <= 65536)
        sys.stdout.buffer.write(output)
    except ValueError:
        return 2
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(_run())
