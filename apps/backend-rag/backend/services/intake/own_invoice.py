"""Our own invoices, which come back to the intake from the chats they were sent in.

Kita makes the PDF, a colleague sends it to the client, and the intake reads it like any paper that
passes. It prints our tax number and the name of the service, so the reader takes it for a tax card,
a stay permit or a passport. It is no paper of the client, and Kita keeps its own invoices: nobody
has to file it, and no gate may file it on a person.

Only the whole PDF is known here, as Kita wrote it: by its own text, by what ``invoicing`` knows of
the issuers and by what else the file holds. A photo or a screenshot of an invoice, a draft, one on
two pages, and one that somebody wrote, drew or pasted on or saved again wait for a person: that can
be the paper, or an invoice that Kita does not have.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger("zantara.intake.own_invoice")

_NUMBER = re.compile(r"\bINV-\d{6}-\d{5,}\b")
_PRACTICE = re.compile(r"\bPRACTICE ID:? ?# ?(\d+)\b")
_TAX_NUMBER = re.compile(r"\bNPWP: ?((?:\d ?){15,16})")
# The second line of every file that ReportLab writes. Other programs keep the producer, not this.
_FIRST_WORDS = b"ReportLab Generated PDF document"
_NEVER_IN_OURS = (b"/Annot", b"/EmbeddedFile", b"/ObjStm", b"/Pattern")


def prints_our_invoice(classify_out: dict[str, Any]) -> bool:
    """Any page, scanned or not, edited or not, with a number of ours and our tax number.

    Enough to keep a paper from the gates that file by themselves, and not to park it: what else is
    in it is for a person to see.
    """
    text = " ".join(
        str(page.get("text") or "").upper()
        for page in classify_out.get("ocr_text_per_page") or []
        if isinstance(page, dict)
    )
    if not _NUMBER.search(text):
        return False
    try:
        from backend.services.invoicing.entities import ENTITIES
    except Exception as exc:
        logger.warning("own_invoice: issuers not available (%s)", type(exc).__name__)
        return True
    bare = re.sub(r"[\s.-]", "", text)
    return any(ours and ours in bare for ours in (_digits(e.tax_id) for e in ENTITIES.values()))


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _as_it_was_made(path: str | None) -> bool:
    """One page that ReportLab wrote and nobody saved again: text, straight lines, a small logo."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    from backend.services.intake.preprocess import RENDER_LOCK

    try:
        data = Path(path or "").read_bytes()
        if _FIRST_WORDS not in data[:64]:
            return False
        if data.count(b"%%EOF") != 1 or any(word in data for word in _NEVER_IN_OURS):
            return False
        with RENDER_LOCK, pdfium.PdfDocument(data) as pdf:
            producer = pdf.get_metadata_dict().get("Producer", "")
            if len(pdf) != 1 or not producer.startswith("ReportLab"):
                return False
            page = pdf[0]
            width, height = page.get_size()
            lines = pictures = 0
            for part in page.get_objects(max_depth=1):
                if part.type == raw.FPDF_PAGEOBJ_PATH:
                    lines += 1
                    if raw.FPDFPath_CountSegments(part.raw) > 5:
                        return False
                elif part.type == raw.FPDF_PAGEOBJ_IMAGE:
                    pictures += 1
                    left, bottom, right, top = part.get_bounds()
                    if (right - left) * (top - bottom) > width * height * 0.02:
                        return False
                elif part.type != raw.FPDF_PAGEOBJ_TEXT:
                    return False
            return lines <= 30 and pictures <= 1
    except Exception as exc:  # a file that is gone, or is no PDF, is not known as ours
        logger.info("own_invoice: file not read (%s)", type(exc).__name__)
        return False


def own_invoice(classify_out: dict[str, Any], path: str | None) -> tuple[str | None, bool]:
    """The number of our invoice when its text is whole, and whether the file is as made.

    Nobody has to file what Kita made. A copy that was edited inside, or a file that is gone, waits
    for a person. Words added at either end, or a page more, make another text, which is not known
    here: ``prints_our_invoice`` still keeps it from the gates.
    """
    pages = classify_out.get("ocr_text_per_page") or []
    page = pages[0] if len(pages) == 1 and isinstance(pages[0], dict) else {}
    if page.get("via") != "textlayer":
        return None, False
    text = " ".join(str(page.get("text") or "").upper().split())
    numbers = list(dict.fromkeys(_NUMBER.findall(text)))
    # The number ends with the practice it was made for, which the form prints on its own line.
    practices = [practice.lstrip("0") for practice in _PRACTICE.findall(text)]
    if len(numbers) != 1 or [n.rpartition("-")[2].lstrip("0") for n in numbers] != practices:
        return None, False

    # Here and not above: the package needs the settings of the backend. Without them the invoice
    # waits for a person, as it always did.
    try:
        from backend.services.invoicing.entities import ENTITIES
    except Exception as exc:
        logger.warning("own_invoice: issuers not available (%s)", type(exc).__name__)
        return None, False

    printed = _TAX_NUMBER.search(text)
    for issuer in ENTITIES.values():
        name = issuer.company_name
        if (
            text.startswith(f"INVOICE {name} ")
            # The form of today, and the one that was used until November 2026.
            and text.endswith((" PAYMENT INFORMATION", f" {name} | BALI, INDONESIA"))
            and printed
            and _digits(printed[1]) == _digits(issuer.tax_id)
        ):
            return numbers[0], _as_it_was_made(path)
    return None, False
