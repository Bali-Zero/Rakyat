"""Render page 1 of a PDF (stdin) to PNG (stdout) in its own process.

Argument: none (200 dpi), "fine" (300 dpi) or "words" (the text layer of page 1 as a JSON list
of {"text", "x", "y", "w", "h"}, the shape of a Vision observation, instead of a picture).

Run by pro_ocr under a wall-clock timeout and killed if it overruns: a hostile PDF
can keep MuPDF decoding for seconds while holding the GIL, so it must not run in the
service process. Standalone on purpose: imports only json, os, sys and pymupdf.
stdout is the PNG channel, so fd 1 is pointed at stderr BEFORE the library loads (it
prints warnings and MuPDF messages to stdout); the PNG goes out on a dup of the real fd 1.
Exit codes: 0 ok, 2 unreadable PDF, 3 page box out of bounds or input too large.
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
MAX_WORDS = 5000


def main(mode: str = "") -> int:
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
            if mode == "words":
                words = page.get_text("words")[:MAX_WORDS]
                out = json.dumps(
                    [
                        {"text": w[4], "x": w[0], "y": w[1], "w": w[2] - w[0], "h": w[3] - w[1]}
                        for w in words
                    ]
                ).encode()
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
    sys.exit(main(*sys.argv[1:2]))
