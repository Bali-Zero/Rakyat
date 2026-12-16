"""Extract labelled fields from an issued immigration e-Visa using its native PDF layout."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from io import BytesIO

from pypdf import PdfReader


class UnverifiedIssuedPDF(ValueError):
    pass


def business_today() -> date:
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("Asia/Makassar")).date()


def normalized(value: str | None) -> str:
    return " ".join(unicodedata.normalize("NFC", value or "").upper().split())


def parse_layout(text: str, *, for_crm: bool = False) -> dict[str, str] | None:
    pages = text.rstrip("\f").split("\f")
    page = pages[0]
    lines = [line for line in page.splitlines() if line.strip()]
    if not any(re.fullmatch(r"\s*E-?VISA\s*", line, re.I) for line in lines):
        return None
    # The letterhead, salutation and independently labelled grant fields distinguish
    # an issuance from an application, receipt or stay permit mentioning e-Visa.
    if not re.search(r"DIREKTORAT\s+JENDERAL\s+IMIGRASI", page, re.I):
        return None
    try:
        if len(pages) > 2 or (
            len(pages) == 2
            and (
                "DISCLAIMER" not in pages[1].upper()
                or re.search(r"(?im)^\s*(?:Passport No\.|Visa No\.|Name)\s*:", pages[1])
            )
        ):
            raise ValueError("unexpected_appendix")
        for caption in ("Nomor Referensi", "Nomor Visa", "Tipe Visa"):
            if caption.upper() not in page.upper():
                raise ValueError("missing_bilingual_caption")

        def one(pattern: str) -> str:
            matches = re.findall(pattern, page, re.I | re.M)
            if len(matches) != 1:
                raise ValueError("field_count")
            return matches[0]

        def identifier(label: str) -> str:
            return normalized(one(r"\b" + label + r"[ \t]*:[ \t]*([A-Z0-9./-]{5,40})(?=\s|$)"))

        def calendar(label: str) -> date:
            raw = one(r"\b" + label + r"[ \t]*:[ \t]*(\d{2}/\d{2}/\d{4})(?=\s|$)")
            return datetime.strptime(raw, "%d/%m/%Y").date()

        named = [i for i, line in enumerate(lines) if re.match(r"^\s*Name\s*:", line, re.I)]
        if len(named) != 1:
            raise ValueError("holder_count")
        start = named[0]
        end = next(
            i for i in range(start + 1, len(lines)) if re.match(r"^\s*Sex\s*:", lines[i], re.I)
        )
        first = re.split(r"Reference\s+No\.", lines[start], flags=re.I)[0].split(":", 1)[1]
        rest = [
            re.sub(
                r"^\s*Nama\b",
                "",
                re.split("Nomor Referensi", line, flags=re.I)[0],
                flags=re.I,
            ).strip()
            for line in lines[start + 1 : end]
        ]
        holder = normalized(" ".join([first, *rest]))
        if not holder or not any(c.isalpha() for c in holder) or len(holder) > 200:
            raise ValueError("invalid_holder")
        # pdftotext -layout retains the left column containing the salutation.
        sal = next(i for i, line in enumerate(lines[:start]) if re.match(r"^\s*Dear\b", line, re.I))
        candidates = []
        for line in lines[sal + 1 : start]:
            left = re.split(r"\s{2,}", line.strip(), maxsplit=1)[0]
            if left:
                candidates.append(normalized(left))
        if not any(
            holder == " ".join(candidates[i:j])
            for i in range(len(candidates))
            for j in range(i + 1, min(len(candidates), i + 8) + 1)
        ):
            raise ValueError("holder_salutation_disagrees")
        base = r"[A-E]\d\d?[A-Z0-9]{0,3}"
        index = rf"(?:{base}|F[14])" if for_crm else base
        indexes = [
            match.group(1)
            for line in lines[:start]
            if (match := re.search(rf"(?:^|\s{{2,}})({index})\s*$", line))
        ]
        if len(indexes) != 1:
            raise ValueError("invalid_visa_type")
        birth, issue = calendar("Date of Birth"), calendar("Date of issue")
        if birth >= issue or issue > business_today():
            raise ValueError("invalid_calendar")
        passport = identifier(r"(?<!Expiry )Passport No\.")
        if not re.fullmatch(r"[A-Z0-9]{5,15}", passport):
            raise ValueError("invalid_passport")
        expiry_rows = re.findall(
            r"(?im)\bPassport Expiry Date[ \t]*:[ \t]*(\d{2}/\d{2}/\d{4})(?=\s|$)", page
        )
        expiry = {}
        if len(expiry_rows) == 1:
            expires = datetime.strptime(expiry_rows[0], "%d/%m/%Y").date()
            if expires > issue:
                expiry["passport_expiry"] = expires.isoformat()
        return {
            "name": holder,
            "passport": passport,
            "birth_date": birth.isoformat(),
            "visa_number": identifier(r"Visa No\."),
            "reference": identifier(r"Reference No\."),
            "visa_type": indexes[0],
            "issue_date": issue.isoformat(),
            **expiry,
        }
    except (ValueError, StopIteration, IndexError) as exc:
        raise UnverifiedIssuedPDF("unverified_issued_pdf") from exc


def read_grant(data: bytes, vision_fields: dict[str, str] | None = None) -> dict[str, str]:
    if not data.startswith(b"%PDF-"):
        raise UnverifiedIssuedPDF("not_pdf")
    try:
        pdf = PdfReader(BytesIO(data))
        if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 2:
            raise UnverifiedIssuedPDF("unsupported_pdf")
        layout = "\f".join(page.extract_text(extraction_mode="layout") for page in pdf.pages)
        if not layout.strip() and vision_fields is not None:
            # Only the dedicated authenticated Pro reader can attest a raster grant.
            # Never override contradictory native text with an OCR assertion.
            keys = {
                "name",
                "passport",
                "birth_date",
                "visa_number",
                "reference",
                "visa_type",
                "issue_date",
            }
            if set(vision_fields) not in (keys, keys | {"passport_expiry"}) or any(
                not v or normalized(v) != v for v in vision_fields.values()
            ):
                raise UnverifiedIssuedPDF("invalid_raster_attestation")
            if not all(page.images.keys() for page in pdf.pages):
                raise UnverifiedIssuedPDF("missing_page_image")
            if (
                not re.fullmatch(r"[A-Z0-9]{5,15}", vision_fields["passport"])
                or not re.fullmatch(r"[A-E]\d{1,2}[A-Z0-9]{0,3}", vision_fields["visa_type"])
                or not all(
                    re.fullmatch(r"[A-Z0-9./-]{5,40}", vision_fields[k])
                    for k in ("visa_number", "reference")
                )
                or not all(
                    re.fullmatch(r"\d{4}-\d{2}-\d{2}", vision_fields[k])
                    for k in ("birth_date", "issue_date")
                )
                or not date.fromisoformat(vision_fields["birth_date"])
                < date.fromisoformat(vision_fields["issue_date"])
                <= business_today()
                or len(vision_fields["name"]) > 200
            ):
                raise UnverifiedIssuedPDF("invalid_raster_fields")
            if "passport_expiry" in vision_fields and (
                not re.fullmatch(r"\d{4}-\d{2}-\d{2}", vision_fields["passport_expiry"])
                or date.fromisoformat(vision_fields["passport_expiry"])
                <= date.fromisoformat(vision_fields["issue_date"])
            ):
                raise UnverifiedIssuedPDF("invalid_passport_expiry")
            return vision_fields
        grant = parse_layout(layout)
    except Exception:
        raise UnverifiedIssuedPDF("unverified_grant") from None
    if not grant:
        raise UnverifiedIssuedPDF("missing_issuance_header")
    return grant
