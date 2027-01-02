"""What an old permit says: name, number and dates, from its printed captions.

``visa_reading`` decides what may change a client's card: one unknown row and it refuses the page.
This reader answers a humbler question, for the archive: what is printed beside the captions that
every edition of a permit has in common. The layout, the legal notes and the pages around the
permit do not matter. What keeps it honest: a value must have the whole shape of its field, each
field must be printed with one value only, and two readings of the page must give the same page.
Who uses the answer still has to check that the permit is the client's.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from datetime import date, timedelta
from io import BytesIO

from backend.core.pdfium import RENDER_LOCK
from backend.services.crm.issued_visa_fields import business_today

MAX_PAGES = 12
_MAX_TEXT = 30_000

_MONTHS = {
    name: number
    for number, names in enumerate(
        "JANUARY JANUARI|FEBRUARY FEBRUARI PEBRUARI|MARCH MARET|APRIL|MAY MEI|JUNE JUNI|JULY JULI|"
        "AUGUST AGUSTUS|SEPTEMBER|OCTOBER OKTOBER|NOVEMBER NOPEMBER|DECEMBER DESEMBER".split("|"),
        1,
    )
    for name in names.split()
}
_ID = r"(?=[A-Z/.-]*[0-9])[A-Z0-9][A-Z0-9./-]{4,39}"
_DAY = r"[0-9]{2}[/-][0-9]{2}[/-][0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{1,2} [A-Z]{3,9} [0-9]{4}"
_IS = r" ?: ?"
_END = r"(?![A-Z0-9/.-])"
# The index of a visa: C314, 211A, B211A, E33F, C1.
_INDEX = r"(?<![A-Z0-9])(?:[A-F]?[0-9]{3}[A-Z]?|[A-F][0-9]{1,2}[A-Z]?)(?![A-Z0-9])"


def _caption(english: str, indonesian: str, value: str) -> re.Pattern[str]:
    """A caption, its translation when it is printed before the value, and the value."""
    return re.compile(rf"(?:{english})(?: (?:{indonesian}))?{_IS}({value}){_END}")


_PASSPORT = _caption(r"PASSPORT (?:NUMBER|NO\.?)|NOMOR PASPOR", r"NOMOR PASPOR|NO\. PASPOR", _ID)
_BIRTH = _caption(
    r"DATE OF BIRTH|TANGGAL, BULAN & TAHUN LAHIR",
    r"(?:TEMPAT ?/ ?)?TANGGAL LAHIR",
    rf"(?:[^:]{{0,80}}/ ?)?(?:{_DAY})",
)
_STAY = {
    "visa_number": _caption("PERMIT NUMBER", "NOMOR IZIN(?: TINGGAL)?", _ID),
    "expiry_date": _caption(
        r"(?:(?:STAY|RE-?ENTRY) |STAY ?/ ?MULTIPLE (?:ENTRIES|RE-?ENTRY) )PERMIT EXPIRY",
        "TANGGAL HABIS BERLAKU IZIN TINGGAL",
        _DAY,
    ),
}
_VISA = {
    "visa_number": _caption(r"VISA NO\.|NOMOR E-?VISA", "NOMOR VISA", _ID),
    "entry_deadline": _caption(
        "MUST BE USED (?:BEFORE|BY)|TANGGAL TERAKHIR VISA DAPAT DIGUNAKAN",
        "HARUS DIGUNAKAN(?: PALING LAMBAT)?(?: SEBELUM| PADA)?",
        _DAY,
    ),
}
_ISSUED = re.compile(rf"(?<!PASSPORT )DATE OF ISSUE(?: TANGGAL PENERBITAN)?{_IS}({_DAY}){_END}")
_PLACE_DAY = re.compile(rf"[A-Z.)], ?({_DAY}){_END}")
# The title of the newer cards is artwork, not text: their legal notes say which permit it is.
_KINDS = {
    "itap": r"IZIN TINGGAL TETAP|THIS ELECTRONIC PERMANENT STAY PERMIT",
    "itk": r"IZIN TINGGAL KUNJUNGAN|A VISIT STAY PERMIT ORIGINATING|CONVERSION TO LIMITED STAY|"
    r"CONVERTED (?:IT )?INTO LIMITED STAY",
    "itas": r"IZIN TINGGAL TERBATAS|THIS (?:ELECTRONIC )?LIMITED STAY PERMIT|"
    r"CONVERTED (?:IT )?INTO PERMANENT STAY",
    "imk": r"IZIN MASUK KEMBALI",
}
# What is printed above the name of a card and is not the name.
_HEADING = re.compile(
    r"\b(?:MINISTRY|DIRECTORATE|IMMIGRATION|REPUBLIC|PERMIT|IZIN|TINGGAL|ITAS|ITAP|ITK|VISA|"
    r"KEMENTERIAN|DIREKTORAT|KANTOR|KANIM|JALAN|NIORA)\b|[0-9:]"
)
_NAME = re.compile(r"[^\W\d_]+(?:[ ,.'’`-]+[^\W\d_]+)*\.?")


class NotAPermit(ValueError):
    """No page says what a permit says, or two readings of it do not agree."""


def _day(raw: str) -> date | None:
    try:
        if m := re.fullmatch(r"([0-9]{2})[/-]([0-9]{2})[/-]([0-9]{4})", raw):
            return date(int(m[3]), int(m[2]), int(m[1]))
        if m := re.fullmatch(r"([0-9]{1,2}) ([A-Z]+) ([0-9]{4})", raw):
            return date(int(m[3]), _MONTHS[m[2]], int(m[1])) if m[2] in _MONTHS else None
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _one(pattern: re.Pattern[str], text: str) -> str | None:
    """The value of a caption; None when it is missing or printed with two values."""
    found = {m[1] for m in pattern.finditer(text)}
    return found.pop() if len(found) == 1 else None


def _name(rows: Iterable[str]) -> str | None:
    name = " ".join(rows)
    return name if 2 <= len(name) <= 120 and _NAME.fullmatch(name) else None


def _card_name(rows: list[str]) -> str | None:
    if full := next((m for r in rows if (m := re.match(r"(?:FULL )?NAME ?: ?(.+)", r))), None):
        return _name([full[1]])
    at = next((i for i, row in enumerate(rows) if re.match(r"(?:STAY )?PERMIT NUMBER", row)), 0)
    above: list[str] = []
    while at and len(above) < 2 and not _HEADING.search(rows[at - 1]):
        at -= 1
        above.insert(0, rows[at])
    return _name(above)


def _visa_name(rows: list[str]) -> tuple[str | None, str | None]:
    """Whom the letter greets, and the index printed large beside the greeting."""
    at = next(
        (i for i, r in enumerate(rows) if re.match(r"DEAR\b|YTH\b", r)),
        None,
    )
    if at is None:
        return None, None
    to = next(
        (i for i, r in enumerate(rows[at:], at) if re.match(r"(?:NAME|BERSAMA)\b", r)), len(rows)
    )
    greeting = rows[at:to]
    codes = {code for row in greeting for code in re.findall(_INDEX, row)}
    greeting = [
        re.sub(
            rf"^(?:DEAR(?: (?:MRS?|MS)\b\.?)?|YTH,?\.?)|{_INDEX}|\bE-?V(?:ISA|OA)\b", "", row
        ).strip()
        for row in greeting
    ]
    names = [row for row in greeting if row]
    if rows[at].startswith("YTH"):  # The address follows the name.
        names, codes = names[:1], set(re.findall(_INDEX, " ".join(rows[at : at + 2])) or codes)
    return _name(names), codes.pop() if len(codes) == 1 else None


def parse_page(text: str) -> dict[str, str] | None:
    """The permit that a page shows, from its rows of text; None when it is not one."""
    if len(text) > _MAX_TEXT:
        return None
    upper = unicodedata.normalize("NFC", text).upper()
    rows = [row for line in upper.splitlines() if (row := " ".join(line.split()))]
    flat = " ".join(rows)
    stay = "PERMIT EXPIRY" in flat
    page = {key: _one(rx, flat) for key, rx in (_STAY if stay else _VISA).items()}
    passport, born = _one(_PASSPORT, flat), _one(_BIRTH, flat)
    if stay:
        kinds = [kind for kind, words in _KINDS.items() if re.search(words, flat)]
        name, notes = _card_name(rows), flat.rpartition("DISCLAIMER")
        index = re.search(r"PERMIT INDEX ?:? ?([A-Z0-9]{2,12}|[IVX]{1,4} ?[A-Z])(?![A-Z0-9])", flat)
        page["visa_index"] = index[1] if index else None
        issued = (_one(_PLACE_DAY, notes[2]) if notes[1] else None) or _one(_ISSUED, flat)
        # Without notes, the end of the index tells: E33F2C22 is a limited stay, C8A2B14 a visit.
        if not kinds and (end := re.search(r"[0-9]([BC])[0-9]{2}$", page["visa_index"] or "")):
            kinds = ["itk" if end[1] == "B" else "itas"]
        kind = kinds[0] if len(kinds) == 1 else None
    else:
        name, page["visa_index"] = _visa_name(rows)
        issued = _one(_ISSUED, flat) or _one(_PLACE_DAY, flat.partition("YTH")[0])
        kind = "evisa"
    last = page.get("expiry_date") or page.get("entry_deadline")
    if not (kind and name and passport and page["visa_number"] and last and issued and born):
        return None
    birth, start, end = (_day(v) for v in (born.rpartition("/ ")[2].strip(), issued, last))
    if not (birth and start and end and birth < start <= min(end, business_today())):
        return None
    # Ten years is the longest visa; a stay can count the days around it.
    if end > start + timedelta(days=366 * 11) or passport == page["visa_number"]:
        return None
    return {
        "permit_kind": kind,
        "holder_name": name,
        "passport_number": passport,
        "visa_number": page["visa_number"],
        "visa_index": page["visa_index"] or "",
        "birth_date": birth.isoformat(),
        "issue_date": start.isoformat(),
        "expiry_date" if stay else "entry_deadline": end.isoformat(),
    }


def agreed(first: dict[str, str] | None, second: dict[str, str] | None) -> dict[str, str] | None:
    """One page out of two readings of it: the index may be missing, all the rest is the same."""
    if not first or not second:
        return None
    index = first["visa_index"] if first["visa_index"] == second["visa_index"] else ""
    first, second = {**first, "visa_index": index}, {**second, "visa_index": index}
    return first if first == second else None


def latest(pages: Iterable[dict[str, str] | None]) -> dict[str, str]:
    """The permit that a file shows: of more permits of one passport, the last one issued."""
    found = [page for page in pages if page]
    if not found or len({page["passport_number"] for page in found}) > 1:
        raise NotAPermit("no_permit" if not found else "permits_of_two_people")
    return max(found, key=lambda page: page["issue_date"])


def read_archive_pdf(data: bytes) -> dict[str, str]:
    """The permit printed in a digital PDF, read by two engines. NotAPermit when there is none."""
    import pypdfium2
    import pypdfium2.raw as api
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    def second(number: int) -> dict[str, str] | None:
        page = PdfReader(BytesIO(data)).pages[number]
        # Some editions print captions and values so close that the layout melts them.
        return parse_page(page.extract_text(extraction_mode="layout")) or parse_page(
            page.extract_text()
        )

    pages = []
    try:
        with RENDER_LOCK, pypdfium2.PdfDocument(data) as pdf:
            texts = []
            for page in list(pdf)[:MAX_PAGES]:
                # The text behind a scan is what a machine guessed, not what is printed.
                hidden = any(
                    obj.type == api.FPDF_PAGEOBJ_TEXT
                    and api.FPDFTextObj_GetTextRenderMode(obj) == api.FPDF_TEXTRENDERMODE_INVISIBLE
                    for obj in page.get_objects()
                )
                texts.append("" if hidden else page.get_textpage().get_text_bounded())
        for number, text in enumerate(texts):
            if first := parse_page(text):
                pages.append(agreed(first, second(number)))
    except (
        PyPdfError,
        pypdfium2.PdfiumError,
        AttributeError,
        IndexError,
        KeyError,
        OSError,
        OverflowError,
        RuntimeError,
        TypeError,
    ) as exc:
        raise NotAPermit("unreadable_pdf") from exc
    return latest(pages)
