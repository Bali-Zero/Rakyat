"""Render page 1 of a PDF (stdin) to PNG (stdout) in its own process.

Arguments: none (200 dpi), "fine" and a number of pixels (300 dpi, refused when the page is a
scan smaller than that on the long side) or "lines" (the text layer of page 1 as a JSON list of {"text", "x", "y", "w", "h"}, one per printed line,
the shape of a Vision observation, instead of a picture).

Run by pro_ocr under a wall-clock timeout and killed if it overruns: a hostile PDF
can keep MuPDF decoding for seconds while holding the GIL, so it must not run in the
service process. Standalone on purpose: imports only json, os, sys and pymupdf.
stdout is the PNG channel, so fd 1 is pointed at stderr BEFORE the library loads (it
prints warnings and MuPDF messages to stdout); the PNG goes out on a dup of the real fd 1.
Exit codes: 0 ok, 2 unreadable PDF, 3 page box out of bounds, input too large or scan too coarse.
"""

import json
import os
import sys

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
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            box = pymupdf.Rect(line["bbox"]) * page.rotation_matrix
            text = "".join(span["text"] for span in line["spans"])
            out.append({"text": text, "x": box.x0, "y": box.y0, "w": box.width, "h": box.height})
    return out[:MAX_LINES]


def _coarse_scan(page, floor: int) -> bool:
    """A page that is one picture and nothing else, under this many pixels on the long side."""
    if page.get_text("words"):
        return False  # printed text over a background picture
    half = abs(page.rect) / 2
    sides = [max(i["width"], i["height"]) for i in page.get_image_info() if _area(i["bbox"]) > half]
    return bool(sides) and max(sides) < floor


def _area(box) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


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
            elif mode == "fine" and _coarse_scan(page, int(floor)):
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
