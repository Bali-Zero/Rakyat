"""Read the labelled fields of an issued Indonesian visit or re-entry permit."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, datetime
from io import BytesIO
from threading import Lock
from zoneinfo import ZoneInfo

import pypdfium2
from pypdf import PdfReader

# SHA-256 of the rendered, impersonal Ministry letterhead, verified against
# its printed title. The title in this edition is entirely in the artwork.
_RENDER_LOCK = Lock()  # PDFium is not thread-safe, even across documents.
_VISIT_LETTERHEAD = "d98b715f5c95e0c3d5919fbc139e71dd00138220894831946b044292c882903e"
_HEADERS = {
    _VISIT_LETTERHEAD: "itk",
    "352e2225d17470dc6d016a631233302e7efbfe810b1815451b33338b3503affc": "imk",
    "ebd7de1f31a439b6c6e3519c6846e37b0456d6447bd63669a56091913d7bd9fe": "imk",
}
# Limited stay editions whose title is only artwork: indexing only, never issuance.
_CRM_HEADERS = {
    **_HEADERS,
    "02500950bc34fa48827d6d9a86c718b1267023d38d7eeaf2b10e278bc5aecadd": "itas",  # pragma: allowlist secret
    "afd717a9d13dacaecfe82c4cdd5e2ea1f9d60941c4dab2544f0e33d40fe03ab8": "itas",  # pragma: allowlist secret
}
_TITLES = {
    "LIMITED STAY PERMIT": "itas",
    "ELECTRONIC LIMITED STAY PERMIT": "itas",
    "IZIN TINGGAL TERBATAS": "itas",
    "IZIN TINGGAL TERBATAS ELEKTRONIK": "itas",
    "IZIN TINGGAL KUNJUNGAN": "itk",
    "VISIT STAY PERMIT": "itk",
    "IZIN MASUK KEMBALI": "imk",
    "RE-ENTRY PERMIT": "imk",
    "MULTIPLE RE-ENTRY PERMIT": "imk",
}
# CRM indexing can recognise a permanent permit without changing issuance eligibility.
_CRM_TITLES = {**_TITLES, "PERMANENT STAY PERMIT": "itap", "IZIN TINGGAL TETAP": "itap"}
_MONTHS = dict(
    zip(
        "january february march april may june july august september october november december".split(),
        range(1, 13),
        strict=True,
    )
)
_MONTHS.update(
    januari=1, februari=2, maret=3, mei=5, juni=6, juli=7, agustus=8, oktober=10, desember=12
)


class UnverifiedPermit(ValueError):
    """The document resembles a permit but does not prove one unique issuance."""


def _kind(data: bytes, headings: list[str], *, for_crm: bool = False) -> str | None:
    directorate = any(
        h in {"DIRECTORATE GENERAL OF IMMIGRATION", "DIREKTORAT JENDERAL IMIGRASI"}
        for h in headings
    )
    titles = _CRM_TITLES if for_crm else _TITLES
    kinds = {titles[h] for h in headings if h in titles}
    legacy_itas = "itas" in kinds and "KEMENTERIAN HUKUM DAN HAK ASASI MANUSIA" in headings
    if not (directorate or legacy_itas):
        kinds.clear()
    with _RENDER_LOCK, pypdfium2.PdfDocument(data) as pdf:
        page = pdf[0]
        width, height = page.get_size()
        if 595 <= width <= 596 and 841 <= height <= 843:
            bitmap = page.render(scale=1, crop=(0, height - 67, 0, 0), grayscale=True)
            headers = _CRM_HEADERS if for_crm else _HEADERS
            title = headers.get(hashlib.sha256(bitmap.to_pil().convert("L").tobytes()).hexdigest())
            if title:
                kinds.add(title)
    if len(kinds) > 1:
        raise UnverifiedPermit("conflicting_titles")
    return next(iter(kinds), None)


def _date(raw: str) -> date:
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    match = re.fullmatch(r"(\d{1,2})\s+([A-Z]+)\s+(\d{4})", raw, re.I)
    if match and match[2].lower() in _MONTHS:
        try:
            return date(int(match[3]), _MONTHS[match[2].lower()], int(match[1]))
        except ValueError:
            pass
    raise UnverifiedPermit("unreadable_date")


def parse_stay_pdf(data: bytes, *, for_crm: bool = False) -> dict[str, str] | None:
    if not data.startswith(b"%PDF-"):
        return None
    try:
        return _parse_pdf(data, for_crm=for_crm)
    except UnverifiedPermit:
        raise
    except (
        ValueError,
        IndexError,
        KeyError,
        RuntimeError,
        OSError,
        OverflowError,
        TypeError,
    ) as exc:
        raise UnverifiedPermit("unreadable_pdf") from exc
    except Exception as exc:
        from pypdf.errors import PyPdfError

        if isinstance(exc, (PyPdfError, pypdfium2.PdfiumError)):
            raise UnverifiedPermit("unreadable_pdf") from exc
        raise


def _parse_pdf(data: bytes, *, for_crm: bool = False) -> dict[str, str] | None:
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted:
        raise UnverifiedPermit("encrypted_pdf")
    if not reader.pages:
        raise UnverifiedPermit("empty_pdf")
    page = reader.pages[0]
    text = page.extract_text(extraction_mode="layout")
    text = re.sub(r"(?<=\d)[ \t]+(?=STAY PERMIT INDEX)", "\n", text)
    lines = [
        " ".join(unicodedata.normalize("NFC", line).upper().split())
        for line in text.splitlines()
        if line.strip()
    ]
    number_rows = [
        i
        for i, line in enumerate(lines)
        if re.match(r"^(?:(?:RE-ENTRY|STAY) )?PERMIT NUMBER\s*:", line)
    ]
    if not number_rows:
        if any(line in _TITLES for line in lines[:10]) or not lines:
            raise UnverifiedPermit("unreadable_permit")
        return None
    head = lines[: number_rows[0]]
    kind = _kind(data, head, for_crm=for_crm)
    combined = r"STAY\s*/\s*MULTIPLE (?:ENTRIES|RE[- ]ENTRY) PERMIT EXPIRY"
    multiple = r"MULTIPLE (?:ENTRIES|RE[- ]ENTRY) PERMIT EXPIRY"
    combined_row = any(re.match(combined + r"\s*:", line) for line in lines)
    multiple_row = any(re.match(multiple + r"\s*:", line) for line in lines)
    # The artwork editions print no re-entry row; the CRM reads them without one.
    unprinted = for_crm and not any(line in _CRM_TITLES for line in head)
    if kind == "itas" and not (combined_row or multiple_row or unprinted):
        return None
    if (combined_row or multiple_row) and kind != "itas":
        raise UnverifiedPermit("embedded_reentry_title_unverified")
    if kind == "itas" and any(
        re.match(r"(?:STAY\s*/\s*)?SINGLE (?:ENTRY|RE[- ]ENTRY) PERMIT EXPIRY\s*:", line)
        for line in lines
    ):
        raise UnverifiedPermit("conflicting_entry_conditions")
    if not kind:
        if any(line in {"LIMITED STAY PERMIT", "PERMANENT STAY PERMIT"} for line in head):
            return None
        raise UnverifiedPermit("permit_title_unverified")
    if len(reader.pages) != 1 or len(number_rows) != 1:
        raise UnverifiedPermit("multiple_issuances")

    def field(label: str) -> str:
        found = [
            m[1].strip() for line in lines if (m := re.fullmatch(label + r"\s*:\s*(.+)", line))
        ]
        if len(found) != 1:
            raise UnverifiedPermit("missing_or_repeated_field")
        return found[0]

    captions = {"FULL NAME", "NAME", "NAMA", "NAMA LENGKAP", *_TITLES}
    if any(re.match(r"^(?:FULL NAME|NAME)\s*:", x) for x in (lines if kind == "itas" else head)):
        name = field(r"(?:FULL NAME|NAME)")
    else:
        name = " ".join(x for x in head if x not in captions)
    if not name or not all(c.isalpha() or c in " '-.," for c in name) or len(name) > 180:
        raise UnverifiedPermit("invalid_holder")
    number = field(r"(?:(?:RE-ENTRY|STAY) )?PERMIT NUMBER")
    passport = field(r"PASSPORT (?:NUMBER|NO\.?)")
    if not all(re.fullmatch(r"[A-Z0-9][A-Z0-9./-]{4,39}", x) for x in (number, passport)):
        raise UnverifiedPermit("invalid_identifier")
    birth_label = r"(?:PLACE\s*/\s*)?DATE OF BIRTH"
    if for_crm:  # one edition prints the value on the translation row
        birth_label = rf"(?:{birth_label}|TEMPAT\s*/\s*TANGGAL LAHIR)"
    birth = _date(field(birth_label).rsplit(" / ", 1)[-1])
    expiry_label = r"(?:STAY PERMIT EXPIRY|RE-ENTRY PERMIT EXPIRY|PERMIT EXPIRY|DATE OF EXPIRY)"
    if combined_row:
        expiry_label = rf"(?:{expiry_label}|{combined})"
    expiry = _date(field(expiry_label))
    entitlement = {}
    if combined_row or multiple_row:
        if combined_row and multiple_row:
            raise UnverifiedPermit("repeated_reentry_expiry")
        reentry_expiry = expiry if combined_row else _date(field(multiple))
        entitlement = {
            "embedded_reentry": "multiple",
            "reentry_expiry_date": reentry_expiry.isoformat(),
        }
    issue_format = r"\d{1,2}\s+[A-Z]+\s+\d{4}"
    if kind == "itas":
        issue_format += r"|\d{2}-\d{2}-\d{4}"
    dates = [
        _date(m[1])
        for line in lines
        if (m := re.fullmatch(r"[^,\d]{2,55},\s*(" + issue_format + ")", line))
    ]
    dates.extend(
        _date(m[1])
        for line in lines
        if (m := re.fullmatch(r"(?:ISSUE DATE|DATE OF ISSUE)\s*:\s*(.+)", line))
    )
    if (
        len(set(dates)) != 1
        or not birth < dates[0] <= expiry
        or dates[0] > datetime.now(ZoneInfo("Asia/Makassar")).date()
    ):
        raise UnverifiedPermit("issue_date_unverified")
    if entitlement and not dates[0] <= reentry_expiry <= expiry:
        raise UnverifiedPermit("reentry_expiry_outside_stay")
    indexes = []
    for i, line in enumerate(lines):
        m = re.fullmatch(r"(?:STAY|RE-ENTRY) PERMIT INDEX(?:\s*:\s*(.+))?", line)
        if m:
            indexes.append(m[1] or (lines[i + 1].lstrip(": ") if i + 1 < len(lines) else ""))
    index_format = r"[A-Z0-9]{1,16}(?: [A-Z0-9]{1,8})?" if kind == "itas" else r"[A-Z0-9]{2,16}"
    if len(indexes) > 1 or (indexes and not re.fullmatch(index_format, indexes[0])):
        raise UnverifiedPermit("index_unverified")
    return {
        **entitlement,
        "kind": kind,
        "permit_number": number,
        "passport": passport,
        "name": name,
        "birth_date": birth.isoformat(),
        "expiry_date": expiry.isoformat(),
        "issue_date": dates[0].isoformat(),
        "index": next(iter(indexes), ""),
    }
