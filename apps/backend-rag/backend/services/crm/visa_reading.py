"""CRM reading only. Issuance, delivery and re-entry entitlements have their own proofs."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from io import BytesIO
from typing import Any

from backend.services.crm.issued_stay_fields import _RENDER_LOCK, UnverifiedPermit, parse_stay_pdf
from backend.services.crm.issued_visa_fields import UnverifiedIssuedPDF, parse_layout
from backend.services.crm.permit_label import catalogue_index
from backend.services.passport_scan.doc_fields import permit_details, single_visa_record


def index_for(raw: Mapping[str, Any], catalogue: Mapping[str, str]) -> str | None:
    """Accept one complete printed code or a catalogue code fused to its stay suffix."""
    token = str(raw.get("visa_index", raw.get("visa_type")) or "").strip().upper()
    parsed = catalogue_index(token, catalogue)
    return parsed[0] if parsed else None


def _caption(page: str, label: str) -> str | None:
    values = re.findall(rf"(?im)(?:^|[ \t]{{2,}}){label}[ \t]*:[ \t]*([^\r\n]+)", page)
    if len(values) != 1:
        return None
    value = " ".join(values[0].split())
    return value if 1 < len(value) <= 255 else None


def _white_sheet(data: bytes, position: int, *, receipt: bool = False) -> bool:
    """Require a white page, or a white body below an exact timestamp receipt."""
    import pypdfium2

    with _RENDER_LOCK, pypdfium2.PdfDocument(data) as sheet:
        page = sheet[position]
        if not all(0 < n <= 2000 for n in page.get_size()):
            return False
        rendered = page.render(scale=1, grayscale=True, draw_annots=True).to_pil()
        if receipt:
            rendered = rendered.crop((0, rendered.height // 5, rendered.width, rendered.height))
        return rendered.getextrema() == (255, 255)


def read_pdf(data: bytes) -> dict[str, Any] | bytes:
    """Return native fields, or the one unambiguous page to read on Pro."""
    if not data.startswith(b"%PDF-"):
        return data
    from pypdf import PdfReader, PdfWriter

    pdf = PdfReader(BytesIO(data))
    if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 2:
        raise ValueError("unsupported_pdf")
    pages = [page.extract_text(extraction_mode="layout") for page in pdf.pages]
    if len(pages) == 2:
        for position in (1, 0):
            if not pages[position].strip() and _white_sheet(data, position):
                writer, single = PdfWriter(), BytesIO()
                writer.add_page(pdf.pages[1 - position])
                writer.write(single)
                data = single.getvalue()
                pages.pop(position)
                break
    page = pages[0]
    identity = re.split(r"(?im)^\s*DISCLAIMER\b", page, maxsplit=1)[0]
    if not page.strip():
        if len(pages) != 1:
            raise ValueError("ambiguous_scan")
        return data
    if not single_visa_record(page):
        raise ValueError("conflicting_permit_captions")
    if len(pages) == 2:
        # Never let parse_layout strip an empty text layer that is a scan.
        if not pages[1].strip():
            raise ValueError("ambiguous_scan")
        if re.search(r"(?im)^\s*E-?VISA\s*$", page) and re.fullmatch(
            r"\s*E-?VISA\s+RECEIPT\s+\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2}\s*",
            pages[1],
            re.I,
        ):
            if not _white_sheet(data, 1, receipt=True):
                raise ValueError("ambiguous_receipt")
            # Remove the detachable timestamp in the bytes as well as the text
            # before allowing a paired read of an incomplete grant.
            writer, single = PdfWriter(), BytesIO()
            writer.add_page(pdf.pages[0])
            writer.write(single)
            data = single.getvalue()
            pages.pop()
        elif (
            not re.search(r"(?im)^\s*DISCLAIMER\b", pages[1])
            or not single_visa_record(pages[1], appendix=True)
            or len(pdf.pages[1].images)
        ):
            raise ValueError("ambiguous_permit")
    single_page = len(pages) == 1
    try:
        grant = parse_layout("\f".join(pages))
    except UnverifiedIssuedPDF as exc:
        if single_page and str(exc.__cause__) in {
            "missing_bilingual_caption",
            "field_count",
            "holder_count",
        }:
            return data
        raise
    if grant:
        result = {
            "permit_kind": "evisa",
            "visa_index": grant["visa_type"],
            "visa_type": grant["visa_type"],
            "visa_number": grant["visa_number"],
            "passport_number": grant["passport"],
            "issue_date": grant["issue_date"],
            "birth_date": grant["birth_date"],
            "sponsor": permit_details(identity)["sponsor"],
        }
        until = _caption(page, "Must be used before")
        if not until and re.search(r"(?im)Must be used before[ \t]*:", page):
            raise ValueError("ambiguous_entry_deadline")
        if until:
            deadline = datetime.strptime(until, "%d/%m/%Y").date().isoformat()
            if deadline < grant["issue_date"]:
                raise ValueError("invalid_entry_deadline")
            result["entry_deadline"] = deadline
        return result
    if not single_page:
        raise ValueError("ambiguous_permit")
    try:
        stay = parse_stay_pdf(data)
    except UnverifiedPermit as exc:
        if str(exc) in {
            "unreadable_permit",
            "missing_or_repeated_field",
            "permit_title_unverified",
        }:
            return data
        raise
    if not stay:
        return data
    return {
        "permit_kind": stay["kind"],
        "visa_type": stay["index"] or stay["kind"].upper(),
        "visa_index": stay["index"],
        "visa_number": stay["permit_number"],
        "expiry_date": stay["expiry_date"],
        "issue_date": stay["issue_date"],
        "passport_number": stay["passport"],
        "birth_date": stay["birth_date"],
        **permit_details(identity),
    }
