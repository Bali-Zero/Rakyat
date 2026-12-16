"""CRM reading only. Issuance, delivery and re-entry entitlements have their own proofs."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from io import BytesIO
from typing import Any

from backend.services.crm.issued_stay_fields import parse_stay_pdf
from backend.services.crm.issued_visa_fields import parse_layout
from backend.services.crm.permit_label import catalogue_index


def index_for(raw: Mapping[str, Any], catalogue: Mapping[str, str]) -> str | None:
    """Accept one complete printed code or a catalogue code fused to its stay suffix."""
    token = str(raw.get("visa_index") or raw.get("visa_type") or "").strip().upper()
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


def read_pdf(data: bytes) -> dict[str, Any] | None:
    """Reuse the strict native PDF parsers. Never turn a grant deadline into a stay."""
    if not data.startswith(b"%PDF-"):
        return None
    from pypdf import PdfReader

    pdf = PdfReader(BytesIO(data))
    if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 2:
        raise ValueError("unsupported_pdf")
    pages = [page.extract_text(extraction_mode="layout") for page in pdf.pages]
    page = pages[0]
    identity = re.split(r"(?im)^\s*DISCLAIMER\b", page, maxsplit=1)[0]
    if not page.strip():
        if len(pages) != 1:
            raise ValueError("ambiguous_scan")
        return None
    # A legacy grant has a detachable receipt containing only this heading and
    # timestamp. Accept it only here, never loosen the delivery parser.
    if len(pages) == 2 and re.fullmatch(
        r"\s*E-?VISA\s+RECEIPT\s+\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2}\s*",
        pages[1],
        re.I,
    ):
        pages.pop()
    grant = parse_layout("\f".join(pages))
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
        if until:
            deadline = datetime.strptime(until, "%d/%m/%Y").date().isoformat()
            if deadline < grant["issue_date"]:
                raise ValueError("invalid_entry_deadline")
            result["entry_deadline"] = deadline
        return result
    if len(pdf.pages) != 1:
        raise ValueError("ambiguous_permit")
    stay = parse_stay_pdf(data)
    if not stay:
        return None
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
