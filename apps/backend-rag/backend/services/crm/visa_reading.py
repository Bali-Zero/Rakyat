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


def _address(page: str) -> str | None:
    # One labelled address, sometimes continued beneath a second caption.
    rows = re.findall(r"(?im)^[ \t]*(?:Address|Alamat)[ \t]+(:?[^\r\n]*)", page)
    parts = [r.strip() for r in rows if r.strip()]
    if not parts or not parts[0].startswith(":") or any(":" in r for r in parts[1:]):
        return None
    text = " ".join(" ".join(parts).lstrip(": ").split())
    return text if 6 <= len(text) <= 500 else None


def _white_sheet(data: bytes, position: int) -> bool:
    """A textless page can be a second scan. Ignore only a completely white render."""
    import pypdfium2

    with _RENDER_LOCK, pypdfium2.PdfDocument(data) as sheet:
        page = sheet[position]
        if not all(0 < n <= 2000 for n in page.get_size()):
            return False
        return page.render(scale=1, grayscale=True, draw_annots=True).to_pil().getextrema() == (
            255,
            255,
        )


def _single_record(page: str) -> bool:
    # Missing text is recoverable. Never let the image reader choose between
    # competing identities, dates or indices in the text layer.
    fields = (
        r"(?:full )?name",
        r"passport (?:number|no\.?)|nomor paspor",
        r"(?:place\s*/\s*)?date of birth",
        r"(?:stay )?permit number|visa (?:no\.?|number)|nomor visa|nomor izin tinggal",
        r"re[- ]?entry permit number",
        r"reference no\.",
        r"(?:(?:stay|re[- ]?entry) )?permit index|indeks",
        r"date of issue|issue date",
        r"(?:stay (?:/ multiple (?:entries|re-entry) )?)?permit expiry|date of expiry",
        r"(?:multiple )?re[- ]?entry permit expiry",
        r"must be used before",
    )
    return all(
        len(re.findall(rf"(?im)(?:^[ \t]*|[ \t]{{2,}})(?:{label})[ \t]*:", page)) <= 1
        for label in fields
    )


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
    if not _single_record(identity):
        raise ValueError("conflicting_permit_captions")
    single_page = len(pages) == 1
    # A legacy grant has a detachable receipt containing only this heading and
    # timestamp. Accept it only here, never loosen the delivery parser.
    if len(pages) == 2 and re.fullmatch(
        r"\s*E-?VISA\s+RECEIPT\s+\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2}\s*",
        pages[1],
        re.I,
    ):
        pages.pop()
    if len(pages) == 2 and re.search(
        r"(?im)^\s*(?:(?:stay |re[- ]?entry )?permit (?:number|index|expiry)|"
        r"passport (?:number|no\.?)|date of birth|(?:full )?name|visa (?:no\.?|number))\s*:",
        pages[1],
    ):
        raise ValueError("ambiguous_permit")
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
            "sponsor": _caption(identity, "Sponsor"),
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
        "sponsor": _caption(identity, "(?:Guarantor|Sponsor|Penjamin)"),
        "permit_address": _address(identity),
    }
