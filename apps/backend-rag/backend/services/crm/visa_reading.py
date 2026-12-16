"""Evidence for the CRM only. Unknown digital templates require staff review."""

from __future__ import annotations

import hashlib
import re
from collections import Counter, deque
from collections.abc import Mapping
from datetime import datetime
from io import BytesIO
from typing import Any

from backend.services.crm.issued_stay_fields import (
    _CRM_TITLES,
    _MONTHS,
    _RENDER_LOCK,
    _date,
    parse_stay_pdf,
)
from backend.services.crm.issued_visa_fields import business_today, normalized, parse_layout
from backend.services.crm.permit_label import catalogue_index, permit_families

# Only the invariant text of the printed legal notes and office imprint.
# Check them separately, leaving the variable issue date in a typed slot.
_STAY_NOTES = "e88b5a6dc6ce2bb20c592292841014b20bd9798b90cd65b112119ea87cfb0ff0"
_STAY_OFFICE = "ac60b786a08842bb606c82f44116e2a301728294a5df7725e60d6616ac814517"
_GRANT_NOTES = "f9225ad852d3b52fa9f16fc5712d2dec3acd0107c29df2afd650f6a8b36e1683"

_ID = r"[A-Z0-9][A-Z0-9./-]{4,39}"
_DATE = r"(?:\d{2}[/-]\d{2}[/-]\d{4}|\d{4}-\d{2}-\d{2})"
_PLACE = r"[A-Z][A-Z .'-]{0,79}"
_NAME = r"[^\W\d_]+"
_WORDS = rf"{_NAME}(?:[ ,.'-]+{_NAME})*\.?"
_INDEX = r"(?:[A-E][0-9]{1,2}[A-Z]?|F[14])(?: ?2[A-Z][0-9]{0,2})?"
_TITLE_WORD = re.compile(
    r"\b(?:E?VISA|E?K?IT(?:K|AS|AP)|IMK|MERP|PERMIT|IZIN|IJIN|PASSPORT|PASPOR|"
    r"STAY|TINGGAL|ENTRY|REENTRY|DATE|TANGGAL|BIRTH|LAHIR|KEMBALI|BERLAKU|"
    r"GUARANTOR|SPONSOR|PENJAMIN|NAME|NAMA|INDEX|INDEKS|NOMOR|NUMBER|EXPIRY|VALIDITY)\b"
)


def index_for(raw: Mapping[str, Any], catalogue: Mapping[str, str]) -> str | None:
    """Resolve the whole printed token, never a substring of a serial number."""
    token = str(raw.get("visa_index", raw.get("visa_type")) or "").strip().upper()
    parsed = catalogue_index(token, catalogue)
    return parsed[0] if parsed else None


def _require(condition: object) -> None:
    if not condition:
        raise ValueError("unverified_visa_layout")


def _digest(rows: list[str]) -> str:
    return hashlib.sha256(" ".join(rows).encode()).hexdigest()


class _Rows:
    """Consume each row once, including both halves of a translated column pair."""

    def __init__(self, page: str) -> None:
        self.lines = deque(normalized(row) for row in page.splitlines() if row.strip())

    def take(self, pattern: str) -> re.Match[str]:
        if self.lines and (m := re.fullmatch(pattern, self.lines[0])):
            self.lines.popleft()
            return m
        raise ValueError("unrecognized_visa_row")

    def optional(self, pattern: str) -> re.Match[str] | None:
        if self.lines and re.fullmatch(pattern, self.lines[0]):
            return self.take(pattern)
        return None

    def field(self, label: str, value: str) -> str:
        return self.take(rf"(?:{label}) ?: ?({value})")[1]

    def next_is(self, prefix: str | tuple[str, ...]) -> bool:
        return bool(self.lines and self.lines[0].startswith(prefix))


_MONTH_WORDS = {word.upper() for word in _MONTHS}
_MONTH_WORDS |= {word[:3] for word in _MONTH_WORDS} | {
    "SEPT",
    "AGT",
    "MRT",
    "NOP",
    "NOPEMBER",
    "PEB",
    "PEBR",
    "PEBRUARI",
}
_MONTH_WORDS |= set("I II III IV V VI VII VIII IX X XI XII".split())


def _date_in_address(value: str) -> bool:
    # Date components may be in any order, with or without punctuation.
    parts = [word for word in re.findall(r"\w+", value) if word != "OF"]
    for i in range(len(parts) - 2):
        triple = parts[i : i + 3]
        numbers = sum(word.isdigit() for word in triple)
        if numbers == 3 or (numbers == 2 and _MONTH_WORDS.intersection(triple)):
            return True
    return False


def _text(value: str, *, address: bool = False) -> str:
    _require(0 < len(value) <= 255 and not _TITLE_WORD.search(value))
    _require(not permit_families(value))
    _require(re.fullmatch(r"[\w .,'#/()&+-]+", value) and "_" not in value)
    # A literal street/unit marker may be followed by one short lot designation.
    # Other numeric words must be a house number or a postal code. In particular,
    # no translation line may smuggle in a bare second index or calendar date.
    rest = value
    if address:
        rest = re.sub(
            r"\b(?:STREET|ROAD|UNIT|BLOCK|BLOK|LOT|JL|NO)\.? [A-Z][0-9]{1,2}\b", " ", value, count=1
        )
        _require(not _date_in_address(value))
        rest = re.sub(r"\b[0-9]{1,6}[A-Z]?\b", " ", rest)
    _require(not any(ch.isdigit() for ch in rest))
    return value


def _dates(birth: str, issue: str, expiry: str) -> dict[str, str]:
    born, start, end = map(_date, (birth, issue, expiry))
    _require(born < start <= end and start <= business_today())
    return {
        "birth_date": born.isoformat(),
        "issue_date": start.isoformat(),
        "expiry_date": end.isoformat(),
    }


def _check(fields: dict[str, str] | None, **expected: str) -> None:
    if fields is None or any(fields.get(k) != v for k, v in expected.items()):
        raise ValueError("visa_readers_disagree")


def _stay_details(rows: _Rows, issue: str | None) -> dict[str, str]:
    details = {}
    if rows.next_is("PASSPORT EXPIRY"):
        details["passport_expiry"] = _date(rows.field("PASSPORT EXPIRY", _DATE)).isoformat()
        rows.optional("TANGGAL HABIS BERLAKU PASPOR")
    if rows.next_is("NATIONALITY"):
        _text(rows.field("NATIONALITY", _WORDS))
        rows.optional("KEBANGSAAN")
    if rows.next_is("GENDER"):
        rows.field("GENDER", r"MALE|FEMALE|M|F|X")
        rows.optional("JENIS KELAMIN")
    if rows.next_is("ADDRESS"):
        address = _text(rows.field("ADDRESS", r".+"), address=True)
        if extra := rows.optional(r"(?:ADDRESS|ALAMAT) ([^:].*)"):
            address = f"{address} {_text(extra[1], address=True)}"
        else:
            rows.optional("ALAMAT")
        details["permit_address"] = _text(address, address=True)
    if rows.next_is("OCCUPATION"):
        _text(rows.field("OCCUPATION", r".+"))
        rows.optional("JABATAN|PEKERJAAN")
    if rows.next_is("GUARANTOR"):
        value = _text(rows.field("GUARANTOR", r".+"))
        if value != "-":
            details["sponsor"] = value
        rows.optional("PENJAMIN")
    if rows.next_is("ACTIVITY"):
        _text(rows.field("ACTIVITY", r"[A-Z -]+ ?}?").rstrip(" }"))
        rows.optional("AKTIVITAS|KEGIATAN")
    if rows.next_is("DISCLAIMER"):
        rest = list(rows.lines)
        _require(len(rest) >= 5 and _digest(rest[-3:]) == _STAY_OFFICE)
        _require(_digest(rest[:-4]) == _STAY_NOTES)
        rows.lines = deque([rest[-4]])
    if issue is None:
        stamp = rows.optional(rf"({_PLACE}), ?(\d{{1,2}} [A-Z]+ \d{{4}}|\d{{2}}-\d{{2}}-\d{{4}})")
        if stamp:
            _text(stamp[1])
            issue = stamp[2]
        else:
            issue = rows.field("DATE OF ISSUE|ISSUE DATE", _DATE)
    _require(not rows.lines)
    details["issue_date"] = _date(issue).isoformat()
    if "passport_expiry" in details:
        _require(details["passport_expiry"] > details["issue_date"])
    return details


def _stay(rows: _Rows, data: bytes | None) -> dict[str, str]:
    printed = None
    heading = rows.optional(
        "DIRECTORATE GENERAL OF IMMIGRATION|DIREKTORAT JENDERAL IMIGRASI|"
        "KEMENTERIAN HUKUM DAN HAK ASASI MANUSIA"
    )
    if heading:
        printed = _CRM_TITLES.get(rows.take("[A-Z -]+")[0])
        _require(printed)
        name = rows.field("FULL NAME|NAME", _WORDS)
    else:
        # On the artwork-only edition the independent reader checks the rendered letterhead.
        name = rows.take(_WORDS)[0]
    _text(name)
    # Optical reads must have an explicit caption. Only the native reader
    # can corroborate an artwork-only edition by its verified letterhead.
    if data is None:
        if not printed:
            raise ValueError("missing_optical_title")
        if heading and heading[0] == "KEMENTERIAN HUKUM DAN HAK ASASI MANUSIA":
            _require(printed == "itas")
        stay = None
        kind = printed
    else:
        stay = parse_stay_pdf(data, for_crm=True)
        if not stay:
            raise ValueError("unsupported_stay_layout")
        kind = stay["kind"]
        _require(printed == kind if printed else kind in {"itk", "imk"})
    label = "RE-ENTRY" if kind == "imk" else "STAY"
    number = rows.field(rf"(?:{label} )?PERMIT NUMBER", _ID)
    multiple = r"MULTIPLE (?:ENTRIES|RE[- ]ENTRY) PERMIT EXPIRY"
    combined = rows.next_is(("STAY/", "STAY /"))
    if combined:
        _require(kind == "itas")
        expiry = rows.field(r"STAY ?/ ?" + multiple, _DATE)
    else:
        expiry = rows.field(rf"{label} PERMIT EXPIRY|PERMIT EXPIRY|DATE OF EXPIRY", _DATE)
    reentry = {}
    if kind == "itas":
        until = _date(expiry if combined else rows.field(multiple, _DATE)).isoformat()
        if stay is not None:
            _check(stay, reentry_expiry_date=until)
        reentry["reentry_expiry_date"] = until
    index_label = r"(?:STAY|RE-ENTRY) PERMIT INDEX" if kind == "imk" else "STAY PERMIT INDEX"
    if rows.optional(index_label):
        index = rows.take(_INDEX)[0]
    else:
        index = rows.field(index_label, _INDEX)
    if rows.next_is("PLACE"):
        place, birth = rows.take(rf"PLACE ?/ ?DATE OF BIRTH ?: ?({_PLACE}) / ({_DATE})").groups()
        _text(place)
        rows.optional("TEMPAT / TANGGAL LAHIR")
    else:
        birth = rows.field("DATE OF BIRTH", _DATE)
        rows.optional("TANGGAL LAHIR")
    passport = rows.field(r"PASSPORT (?:NUMBER|NO\.?)", _ID)
    rows.optional(r"NOMOR PASPOR|NO\. PASPOR")
    issue = (
        rows.field("DATE OF ISSUE|ISSUE DATE", _DATE)
        if rows.next_is(("DATE OF ISSUE", "ISSUE DATE"))
        else None
    )
    details = _stay_details(rows, issue)
    dates = _dates(birth, details.pop("issue_date"), expiry)
    if stay is not None:
        _check(stay, name=name, permit_number=number, passport=passport, index=index, **dates)
    elif reentry:
        _require(dates["issue_date"] <= reentry["reentry_expiry_date"] <= dates["expiry_date"])
    return {
        "permit_kind": kind,
        "visa_index": index,
        "visa_type": index,
        "visa_number": number,
        "passport_number": passport,
        "holder_name": name,
        **dates,
        **details,
        **reentry,
    }


def _grant(rows: _Rows, text: str) -> dict[str, str]:
    rows.optional("KEMENTERIAN HUKUM DAN HAM RI")
    rows.take("DIREKTORAT JENDERAL IMIGRASI")
    title_first = bool(rows.optional("E-?VISA"))
    rows.take(r"DEAR(?: (?:MR|MRS|MS)\.?)?")
    salute = _text(rows.take(_WORDS)[0])
    index = rows.take(r"[A-E][0-9]{1,2}[A-Z]?|F[14]")[0]
    if not title_first:
        rows.take("E-?VISA")
    name, ref = rows.take(rf"NAME ?: ?({_WORDS}) REFERENCE NO\. ?: ?({_ID})").groups()
    tail = rows.take(rf"NAMA(?: ({_WORDS}))? NOMOR REFERENSI")[1]
    if tail:
        name += " " + tail
    _require(name == salute)
    number = rows.take(rf"SEX ?: ?(?:MALE|FEMALE|M|F|X) VISA NO\. ?: ?({_ID})")[1]
    rows.take("JENIS KELAMIN NOMOR VISA")
    if rows.next_is("PLACE OF BIRTH"):
        place = rows.take(rf"PLACE OF BIRTH ?: ?({_PLACE}) PAYMENT RECEIPT NO\. ?: ?{_ID}")[1]
        _text(place)
        rows.take("TEMPAT LAHIR NOMOR RESI PEMBAYARAN")
    birth = rows.take(rf"DATE OF BIRTH ?: ?({_DATE}) VISA TYPE ?: ?(?:MULTIPLE|SINGLE) ENTRY")[1]
    rows.take("TANGGAL LAHIR TIPE VISA")
    nationality, issue = rows.take(
        rf"NATIONALITY ?: ?({_WORDS}) DATE OF ISSUE ?: ?({_DATE})"
    ).groups()
    _text(nationality)
    rows.take("KEBANGSAAN TANGGAL PENERBITAN")
    passport, deadline = rows.take(
        rf"PASSPORT NO\. ?: ?({_ID}) MUST BE USED BEFORE ?: ?({_DATE})"
    ).groups()
    rows.take(r"NO\. PASPOR HARUS DIGUNAKAN (?:PALING LAMBAT )?SEBELUM")
    extra = {}
    if rows.next_is("PASSPORT EXPIRY"):
        validity = _date(rows.field("PASSPORT EXPIRY", _DATE))
        _require(validity > _date(issue))
        extra["passport_expiry"] = validity.isoformat()
        rows.take(r"DATE DURATION OF STAY ?: ?[0-9]{1,4} (?:DAYS?|MONTHS?|YEARS?)")
        rows.take(r"TGL\. HABIS BERLAKU PASPOR LAMA TINGGAL")
    if rows.next_is("ADDRESS IN"):
        rows.take("ADDRESS IN ?:")
        rows.take("INDONESIA")
        rows.take("ALAMAT DI INDONESIA")
        address = []
        while rows.lines and not re.search(r"\bSPONSOR ?:", rows.lines[0]):
            _require(len(address) < 5)
            address.append(_text(rows.take(".+")[0], address=True))
        part, sponsor = rows.take(r"(?:(.+) )?SPONSOR ?: ?(.+)").groups()
        last = rows.take(r"(?:(.+) )?PENJAMIN")[1]
        for part_of_address in (part, last):
            if part_of_address:
                address.append(_text(part_of_address, address=True))
        extra["permit_address"] = _text(" ".join(address), address=True)
        if sponsor != "-":
            extra["sponsor"] = _text(sponsor)
    _require(not rows.lines or _digest(list(rows.lines)) == _GRANT_NOTES)
    dates = _dates(birth, issue, deadline)
    deadline = dates.pop("expiry_date")
    _check(
        parse_layout(text, for_crm=True),
        name=name,
        passport=passport,
        visa_type=index,
        reference=ref,
        visa_number=number,
        **dates,
    )
    return {
        "permit_kind": "evisa",
        "visa_type": index,
        "visa_index": index,
        "visa_number": number,
        "passport_number": passport,
        "holder_name": name,
        "entry_deadline": deadline,
        **dates,
        **extra,
    }


def _native_layers(data: bytes, pages: list[str]) -> None:
    """Reject invisible OCR layers and scanned pages, including tiled scans."""
    import pypdfium2
    import pypdfium2.raw as api

    with _RENDER_LOCK, pypdfium2.PdfDocument(data) as pdf:
        _require(len(pdf) == len(pages))
        for position, text in enumerate(pages):
            page = pdf[position]
            width, height = page.get_size()
            _require(300 <= width <= 1200 and 500 <= height <= 1800)
            area = 0.0
            has_logo = False
            for i, obj in enumerate(page.get_objects()):
                _require(i < 1500)
                if obj.type == api.FPDF_PAGEOBJ_IMAGE:
                    x, y, right, top = obj.get_bounds()
                    area += (right - x) * (top - y)
                    if position:
                        # The detachable timestamp only carries a small fixed logo.
                        _require(not has_logo and obj.get_px_size() == (236, 35))
                        logo = obj.get_bitmap().to_pil().tobytes()
                        _require(
                            hashlib.sha256(logo).hexdigest()
                            == "c6c28215eca1292bc023a0c853fb5bbb80c500142a2c5189553be44448cd5dcd"
                        )
                        has_logo = True
                elif obj.type == api.FPDF_PAGEOBJ_TEXT:
                    _require(api.FPDFTextObj_GetTextRenderMode(obj) == 0)
                else:
                    _require(obj.type == api.FPDF_PAGEOBJ_PATH)
            # Photographs, crests, QR codes and letterhead occupy small areas.
            _require(area <= width * height * (0.16 if position == 0 else 0.005))
            # A second layout engine must see all of the same printed characters.
            visible = page.get_textpage().get_text_bounded()
            _require(Counter("".join(text.split())) == Counter("".join(visible.split())))
            if position:
                _require(
                    re.fullmatch(
                        r"E-?VISA RECEIPT [0-9]{2}/[0-9]{2}/[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2}",
                        normalized(text),
                    )
                )
                datetime.strptime(normalized(text).split("RECEIPT ")[1], "%d/%m/%Y %H:%M:%S")
                bitmap = page.render(scale=1, grayscale=True, draw_annots=True).to_pil()
                _require(
                    bitmap.crop((0, bitmap.height // 5, bitmap.width, bitmap.height)).getextrema()
                    == (255, 255)
                )


def read_scan_page(text: str) -> dict[str, str]:
    """Apply the complete CRM grammar independently to each raster reading."""
    rows = _Rows(text)
    if any(re.fullmatch("E-?VISA", r) for r in rows.lines):
        fields = _grant(rows, text)
    else:
        fields = _stay(rows, None)
    # One engine can give the same wrong serial twice, even at high confidence.
    # Hold O/0, I/l/1, S/5 and joined VV/W in either direction. The passport
    # number has separate holder evidence. A permit serial may have none.
    if re.search(r"[0O1ILS5W]|VV", fields["visa_number"]):
        raise ValueError("ambiguous_optical_number")
    return fields


class RasterPage(ValueError):
    """No native text on a single page. The raster worker must prove its contents."""


def read_pdf(data: bytes) -> dict[str, str]:
    """No partial parse, no fallback to a second interpretation of the file."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    from pypdfium2 import PdfiumError

    _require(data.startswith(b"%PDF-"))
    try:
        pdf = PdfReader(BytesIO(data))
        _require(not pdf.is_encrypted and 1 <= len(pdf.pages) <= 2)
        for page in pdf.pages:
            _require(
                all(a.get_object().get("/Subtype") == "/Link" for a in page.get("/Annots", []))
            )
        pages = [page.extract_text(extraction_mode="layout") for page in pdf.pages]
        if len(pages) == 1 and not pages[0].strip():
            raise RasterPage("no_native_text")
        _require(all(0 < len(p) <= 50000 for p in pages))
        _native_layers(data, pages)
        text = pages[0]
        rows = _Rows(text)
        if any(re.fullmatch("E-?VISA", r) for r in rows.lines):
            return _grant(rows, text)
        _require(len(pdf.pages) == 1)
        return _stay(rows, data)
    except (
        PyPdfError,
        PdfiumError,
        AttributeError,
        IndexError,
        TypeError,
        KeyError,
        OverflowError,
        RuntimeError,
        OSError,
    ) as exc:
        raise ValueError("unreadable_visa_pdf") from exc
