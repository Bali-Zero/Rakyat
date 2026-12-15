"""Render page 1 of a PDF (stdin) to PNG (stdout) in its own process.

Arguments: none (200 dpi), or a mode and a number of pixels: "fine" (300 dpi) or "lines" (the
text layer of page 1 as a JSON list of {"text", "x", "y", "w", "h"}, one per printed line, the
shape of a Vision observation, instead of a picture). Both refuse a page that is only a scan
smaller than that number on the long side.

Run by pro_ocr under a wall-clock timeout and killed if it overruns: a hostile PDF
can keep MuPDF decoding for seconds while holding the GIL, so it must not run in the
service process. Standalone on purpose: standard library and pymupdf only.
stdout is the PNG channel, so fd 1 is pointed at stderr BEFORE the library loads (it
prints warnings and MuPDF messages to stdout); the PNG goes out on a dup of the real fd 1.
Exit codes: 0 ok, 2 unreadable PDF, 3 page box out of bounds, input too large or scan too coarse.
"""

import json
import os
import sys
from itertools import accumulate

PNG_OUT = os.fdopen(os.dup(1), "wb")
os.dup2(2, 1)

MAX_INPUT = 15_000_000
MAX_PAGE_PT = 20000
MAX_RENDER_PX = 2600
MAX_FINE_PX = 3900
MAX_LINES = 2000


def _lines(page, pymupdf) -> list[dict]:
    """Whole printed lines: the words of two stacked captions would interleave by position. The
    boxes are turned as the page is shown (a tax card is a page rotated by 90 degrees)."""
    out = []
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    for block in page.get_text("dict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            box = pymupdf.Rect(line["bbox"]) * page.rotation_matrix
            text = "".join(span["text"] for span in line["spans"])
            out.append({"text": text, "x": box.x0, "y": box.y0, "w": box.width, "h": box.height})
    return out[:MAX_LINES]


def _coarse_scan(page, pymupdf, floor: int) -> bool:
    """A page made of pictures only whose largest scan has fewer pixels than this on its long side.

    Pictures that touch are one scan: strips, or a logo laid on it. Its density is the median over
    the area, so a sharp logo does not hide a coarse scan. Text that is drawn (not the invisible
    layer a scanner adds, type 3) makes the pictures a background or a logo."""
    if any(span["type"] != 3 for span in page.get_texttrace()):
        return False
    gap = max(page.rect.width, page.rect.height) / 50
    scans: list = []  # (box, [(pixels per square point, area) of each picture])
    for info in page.get_image_info():
        box = pymupdf.Rect(info["bbox"])
        if box.is_empty:
            continue
        parts = [(info["width"] * info["height"] / abs(box), abs(box))]
        near = box + (-gap, -gap, gap, gap)
        for scan in [s for s in scans if near.intersects(s[0])]:
            scans.remove(scan)
            box, parts = box | scan[0], parts + scan[1]
        scans.append((box, parts))
    box, parts = max(scans, key=lambda s: abs(s[0]), default=(pymupdf.Rect(), []))
    if abs(box) < abs(page.rect) / 20:
        return False  # a logo at most: the document itself is drawn
    parts.sort()
    half = sum(area for _, area in parts) / 2
    reached = accumulate(area for _, area in parts)
    density = next(d for (d, _), area in zip(parts, reached, strict=True) if area >= half)
    return max(box.width, box.height) * density**0.5 < floor


def main(mode: str = "", floor: str = "0") -> int:
    import pymupdf

    data = sys.stdin.buffer.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        return 3
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            page = doc[0]
            longest = max(page.rect.width, page.rect.height)
            if longest <= 0 or longest > MAX_PAGE_PT:
                return 3
            if mode and _coarse_scan(page, pymupdf, int(floor)):
                return 3
            if mode == "lines":
                out = json.dumps(_lines(page, pymupdf)).encode()
            else:
                dpi, cap = (300, MAX_FINE_PX) if mode == "fine" else (200, MAX_RENDER_PX)
                zoom = min(dpi / 72, cap / longest)
                out = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")
    except Exception:
        return 2
    PNG_OUT.write(out)
    PNG_OUT.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
