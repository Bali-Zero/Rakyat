"""Render page 1 of a PDF (stdin) to PNG (stdout) in its own process.

Arguments: none (200 dpi); "fine" and a number of pixels (300 dpi, refused when the page is a scan
smaller than that on its long side); or "lines" (the text printed on page 1 as a JSON list of
{"text", "x", "y", "w", "h"}, one per line, the shape of a Vision observation, not a picture).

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
PAINTED = 16 | 32  # a span that is filled or stroked (it can still be fully transparent)


def _lines(page, pymupdf) -> list[dict]:
    """Whole printed lines: the words of two stacked captions would interleave by position. The
    invisible layer a scanner adds is its own reading of the scan, not printed characters. The boxes
    are turned as the page is shown (a tax card is a page rotated by 90 degrees). A slanted line is
    a watermark or the text of a tilted scan, where rows join wrongly: it is left out."""
    out = []
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    for block in page.get_text("dict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            seen = (s for s in line["spans"] if s["char_flags"] & PAINTED and s["alpha"])
            text = "".join(s["text"] for s in seen)
            straight = abs(line["dir"][0] * line["dir"][1]) < 0.01
            if straight and text.strip():
                b = pymupdf.Rect(line["bbox"]) * page.rotation_matrix
                out.append({"text": text, "x": b.x0, "y": b.y0, "w": b.width, "h": b.height})
    return out[:MAX_LINES]


def _coarse_scan(page, pymupdf, floor: int) -> bool:
    """The largest scan on the page has fewer pixels than this floor on its long side.

    Pictures that touch are one scan. Where some cover more than half of it (layers, or a logo laid
    on a scan) the pixels of the largest of those count, else (strips, two halves) the median over
    the area. On less than half a page a picture beside printed text is a logo."""
    gap = max(page.rect.width, page.rect.height) / 50
    scans: list = []  # (box, [(pixels per square point, area, long side in pixels)])
    for info in page.get_image_info():
        box = pymupdf.Rect(info["bbox"])
        if box.is_empty:
            continue
        wide, high = info["width"], info["height"]
        parts = [(wide * high / abs(box), abs(box), max(wide, high))]
        near = box + (-gap, -gap, gap, gap)
        for scan in [s for s in scans if near.intersects(s[0])]:
            scans.remove(scan)
            box, parts = box | scan[0], parts + scan[1]
        scans.append((box, parts))
    box, parts = max(scans, key=lambda s: abs(s[0]), default=(pymupdf.Rect(), []))
    share = abs(box) / abs(page.rect)
    if share < 1 / 20 or (share < 1 / 2 and _lines(page, pymupdf)):
        return False
    covering = [pixels for _, area, pixels in parts if area > 0.51 * abs(box)]
    if covering:
        return max(covering) < floor
    parts.sort()
    half = sum(area for _, area, _ in parts) / 2
    reached = accumulate(area for _, area, _ in parts)
    density = next(d for (d, _, _), area in zip(parts, reached, strict=True) if area >= half)
    return round(max(box.width, box.height) * density**0.5) < floor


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
            if mode == "lines":
                out = json.dumps(_lines(page, pymupdf)).encode()
            elif mode == "fine" and _coarse_scan(page, pymupdf, int(floor)):
                return 3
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
