"""Render page 1 of a PDF (stdin) to PNG (stdout) in its own process.

Arguments: none (200 dpi), or a mode and a number of pixels: "fine" (300 dpi) or "lines" (the
text layer of page 1 as a JSON list of {"text", "x", "y", "w", "h"}, one per printed line, the
shape of a Vision observation, instead of a picture). Both refuse a page that is only a scan
smaller than that number on the long side.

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
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    for block in page.get_text("dict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            box = pymupdf.Rect(line["bbox"]) * page.rotation_matrix
            text = "".join(span["text"] for span in line["spans"])
            out.append({"text": text, "x": box.x0, "y": box.y0, "w": box.width, "h": box.height})
    return out[:MAX_LINES]


def _coarse_scan(page, floor: int) -> bool:
    """A page made of pictures only, with fewer pixels than this on the long side of what they
    cover: one scan, a scan in strips, or one on a part of the page. Text that is drawn (not the
    invisible layer a scanner adds, type 3) makes the pictures a background or a logo."""
    if any(span["type"] != 3 for span in page.get_texttrace()):
        return False
    pictures = [(i["width"] * i["height"], i["bbox"]) for i in page.get_image_info()]
    pictures = [(pixels, box) for pixels, box in pictures if box[2] > box[0] and box[3] > box[1]]
    area = sum((box[2] - box[0]) * (box[3] - box[1]) for _, box in pictures)
    if area < abs(page.rect) / 20:
        return False  # a logo at most: the document itself is drawn
    sizes = [(pixels, (box[2] - box[0]) * (box[3] - box[1])) for pixels, box in pictures]
    density = 0.0
    for pixels, size in sorted(sizes, key=lambda s: s[0] / s[1]):
        density, area = (pixels / size) ** 0.5, area - 2 * size
        if area <= 0:
            break  # the median over the area: a sharp logo beside the scan does not count
    boxes = [box for (pixels, size), (_, box) in zip(sizes, pictures, strict=True)
             if (pixels / size) ** 0.5 <= density * 1.5]  # fmt: skip
    lows, highs = zip(*((box[:2], box[2:]) for box in boxes), strict=True)
    long_side = max(max(h[n] for h in highs) - min(low[n] for low in lows) for n in (0, 1))
    return long_side * density < floor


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
            if mode and _coarse_scan(page, int(floor)):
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
