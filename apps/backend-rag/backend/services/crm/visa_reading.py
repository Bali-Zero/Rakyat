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

# The printed legal notes, one digest per exact wording (list numbers aside): they
# differ by permit type and year. The variable issue date stays in a typed slot.
_STAY_NOTES = {
    "862e450ad199594d88bcaf0f79bbcb543442c8c517f9c7662dc969b9ed3e9d4d",  # pragma: allowlist secret
    "34ff16977dd1b500cf7de9ddf39d02f5fdd120ffedc50318f9371a881b4316b5",  # pragma: allowlist secret
    "e78cef9957146d36e99ca57e4681ee0655f09da428dde646eda4beffb527b434",  # pragma: allowlist secret
    "c08ea46298972c9a3e3cf88becb31a9c807eb83bb5a6d7cb98cb0a4ae2b54b6f",  # pragma: allowlist secret
    "ee00d413a37624ee0aa59d54fe08e8361e8b8e69ac36c3355ec4c4bb71a38f41",  # pragma: allowlist secret
    "155ca89b4d76e07b16ac5c14941831c21e76314d3806b706504e088d5eb09899",  # pragma: allowlist secret
    "a238327987df9ebe8c52901a937b3f5ffd2265c55f6328cb9f2107a85c4bd351",  # pragma: allowlist secret
    "d5e0fb4d8fb4c0cb671921a0488baef023d8d190a9a1638b547219e85df6e30b",  # pragma: allowlist secret
    "da9f491de9051bc360d10aa66b93d0b0ad3cc6d07da464cf328a5079d00891f7",  # pragma: allowlist secret
    "583268c293d54b3868df18f28b6c644410b3c2bd2c0c61bc4c2a7df40af10a23",  # pragma: allowlist secret
    "7f2bc2d919ad93f7c47784cc1a2894961a8b13af14eb03ea4f653ee9d1bd5218",  # pragma: allowlist secret
    "5750781e30595f05edd46c7334e6a084a9d1d24b93e70c26e80d7c49a9f5bbd5",  # pragma: allowlist secret
}
_STAY_OFFICE = r"KANTOR IMIGRASI KELAS I{1,3}(?: KHUSUS)?(?: NON)?(?: TPI)?(?: [A-Z]+){1,3}"
_OFFICE_ADDRESSES = {
    "JALAN PERUMAHAN TAMAN JIMBARAN NO. 1 MUMBUL",
    "JL. D.I. PANJAITAN NO. 3, NITI MANDALA RENON DENPASAR",
    "JL. SERIRIT - SINGARAJA DESA PEMARON",
    "JL. UDAYANA NO.2 MATARAM",
    "JL. TMP. TARUNA NO. 10 TANGERANG",
    "JL. KHOTIB SULAIMAN NO. 50 BELANTI TIMUR",
    "JL. MESJID RAYA HBM SORONG",
    "ADI SUCIPTO KEL. PENFUI KEC. MAULAFA - KOTA KUPANG",
    "JL. WARUNG BUNCIT RAYA NO 207 JAKARTA SELATAN",
    "JL. SEKAR PUTIH TIMUR RT 04 RW 03 KEL. TONATAN",
    "JL.PERJUANGAN RT02 RW 01 TELUK PUCUNG KEC.BEKASI UTARA KOTA BEKASI",
}
_GRANT_NOTES = "f9225ad852d3b52fa9f16fc5712d2dec3acd0107c29df2afd650f6a8b36e1683"

_ID = r"[A-Z0-9][A-Z0-9./-]{4,39}"
_DATE = r"(?:\d{2}[/-]\d{2}[/-]\d{4}|\d{4}-\d{2}-\d{2})"
_PLACE = r"[A-Z][A-Z .'-]{0,79}"
_BIRTHPLACE = r"[A-Z][A-Z ,.'-]{0,79}"
_STAMP = rf"({_PLACE}), ?(\d{{1,2}} [A-Z]+ \d{{4}}|\d{{2}}-\d{{2}}-\d{{4}})"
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


def _notes_digest(rows: list[str]) -> str:
    # List numbers land on different rows between editions of the same wording.
    bare = (re.sub(r"^[1-9]\.(?!\d) ?", "", row) for row in rows)
    return _digest([row for row in bare if row])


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

    def pair(self, label: str, translation: str, value: str) -> str:
        """A labelled value; one edition prints it on the translation row instead."""
        if self.optional(rf"(?:{label})"):
            return self.field(translation, value)
        found = self.field(label, value)
        self.optional(rf"(?:{translation})")
        return found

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
        value = rows.pair("PASSPORT EXPIRY", "TANGGAL HABIS BERLAKU PASPOR", _DATE)
        details["passport_expiry"] = _date(value).isoformat()
    if rows.next_is("NATIONALITY"):
        _text(rows.field("NATIONALITY", _WORDS))
        rows.optional("KEBANGSAAN")
    if rows.next_is("GENDER"):
        rows.pair("GENDER", "JENIS KELAMIN", r"MALE|FEMALE|M|F|X")
    if rows.next_is("ADDRESS"):
        # A long address may wrap around its own label: value, label row, value.
        above = rows.optional(r"ADDRESS ([^:].*)")
        parts = [above[1]] if above else []
        parts.append(rows.field("ADDRESS", r".+"))
        if below := rows.optional(r"(?:ADDRESS|ALAMAT) ([^:].*)"):
            parts.append(below[1])
        elif not rows.optional("ALAMAT|ADDRESS") and above:
            province = r"(?:BALI|TIMUR|BARAT|TENGAH|SELATAN|UTARA)(?:, KAB\. [A-Z]+)?"
            if last := rows.optional(rf"(?:[A-Z]+,? )?{province}"):
                parts.append(last[0])
        address = " ".join(_text(part, address=True) for part in parts)
        details["permit_address"] = _text(address, address=True)
    if rows.next_is("OCCUPATION"):
        _text(rows.pair("OCCUPATION", "JABATAN|PEKERJAAN", r".+"))
    if rows.next_is("GUARANTOR"):
        value = _text(rows.pair("GUARANTOR", "PENJAMIN", r".+"))
        if value != "-":
            details["sponsor"] = value
    if rows.next_is("ACTIVITY"):
        activity = rows.pair("ACTIVITY", "AKTIVITAS|KEGIATAN", r"[A-Z ,&-]+ ?}?")
        _text(activity.rstrip(" }"))
    if rows.next_is("DISCLAIMER"):
        rest = list(rows.lines)
        at = next((i for i, row in enumerate(rest) if re.fullmatch(_STAMP, row)), 0)
        _require(at and _notes_digest(rest[:at]) in _STAY_NOTES)
        # Office name, sometimes printed twice, then sometimes its street.
        office = rest[at + 1 :]
        _require(office and re.fullmatch(_STAY_OFFICE, office[0]))
        street = office[2 if office[1:2] == office[:1] else 1 :]
        _require(len(street) <= 1 and set(street) <= _OFFICE_ADDRESSES)
        rows.lines = deque([rest[at]])
    if issue is None:
        stamp = rows.optional(_STAMP)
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


def _stay(rows: _Rows, data: bytes) -> dict[str, str]:
    printed = None
    if rows.optional(
        "DIRECTORATE GENERAL OF IMMIGRATION|DIREKTORAT JENDERAL IMIGRASI|"
        "KEMENTERIAN HUKUM DAN HAK ASASI MANUSIA"
    ):
        printed = _CRM_TITLES.get(rows.take("[A-Z -]+")[0])
        _require(printed)
        name = rows.field("FULL NAME|NAME", _WORDS)
    else:
        # On the artwork-only edition the independent reader checks the rendered letterhead.
        name = rows.take(_WORDS)[0]
        if len(name) >= 20 and (surname := rows.optional(_WORDS)):  # a long name wraps
            name = f"{name} {surname[0]}"
    _text(name)
    stay = parse_stay_pdf(data, for_crm=True)
    if not stay:
        raise ValueError("unsupported_stay_layout")
    kind = stay["kind"]
    _require(printed == kind if printed else kind in {"itk", "imk", "itas"})
    label = "RE-ENTRY" if kind == "imk" else "STAY"
    number = rows.field(rf"(?:{label} )?PERMIT NUMBER", _ID)
    multiple = r"MULTIPLE (?:ENTRIES|RE[- ]ENTRY) PERMIT EXPIRY"
    combined = rows.next_is(("STAY/", "STAY /"))
    fused = ""  # one edition runs the index label onto the expiry row
    if combined:
        _require(kind == "itas")
        expiry = rows.field(r"STAY ?/ ?" + multiple, _DATE)
    else:
        expiry, _, fused = rows.field(
            rf"{label} PERMIT EXPIRY|PERMIT EXPIRY|DATE OF EXPIRY",
            rf"{_DATE}(?: STAY PERMIT INDEX)?",
        ).partition(" ")
    reentry = {}
    if kind == "itas" and (combined or rows.next_is("MULTIPLE")):
        until = _date(expiry if combined else rows.field(multiple, _DATE)).isoformat()
        _check(stay, reentry_expiry_date=until)
        reentry["reentry_expiry_date"] = until
    index_label = r"(?:STAY|RE-ENTRY) PERMIT INDEX" if kind == "imk" else "STAY PERMIT INDEX"
    if fused or rows.optional(index_label):
        index = rows.take(_INDEX)[0]
    else:
        index = rows.field(index_label, _INDEX)
    if rows.next_is("PLACE"):
        born = rows.pair(
            r"PLACE ?/ ?DATE OF BIRTH",
            "TEMPAT / TANGGAL LAHIR",
            rf"(?:(?:{_BIRTHPLACE}|-) / )?{_DATE}",  # some print no birthplace
        )
        place, _, birth = born.rpartition(" / ")
        if place:
            _text(place)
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
    _check(stay, name=name, permit_number=number, passport=passport, index=index, **dates)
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
