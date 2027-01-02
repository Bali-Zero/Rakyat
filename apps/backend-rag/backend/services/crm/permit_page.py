"""What an old permit says: name, number and dates, from its printed captions.

``visa_reading`` decides what may change a client's card: one unknown row and it refuses the page.
This reader answers a humbler question, for the archive: what is printed beside the captions that
the editions of a permit in our archive have in common. The layout, the legal notes and the pages
around the permit do not matter. What keeps it honest: a value must have the whole shape of its
field, each field must be printed with one value only, two readings of the page must give the same
page, and a page that looks like a permit and is not read stops the file: it could be the newest.
A page that is only a picture says nothing here, so a newer permit can be there.
Who uses the answer still has to check that the permit is the client's.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from datetime import date, timedelta
from io import BytesIO
from itertools import takewhile

from backend.core.pdfium import RENDER_LOCK
from backend.services.crm.issued_visa_fields import business_today

MAX_PAGES = 60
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
# The index of a visa: C314, 211A, B211A, E33F, C1. Three digits alone are a house number.
_INDEX = r"(?<![A-Z0-9])(?:[A-F][0-9]{1,3}[A-Z]?|[0-9]{3}[A-Z])(?![A-Z0-9])"
# The index of a stay: E33F2C22, 2C12, or the older "III B".
_STAY_INDEX = re.compile(
    r"PERMIT INDEX ?:? ?([IVX]{1,4} [A-E]|(?=[A-Z]*[0-9])[A-Z0-9]{2,6} [0-9]?[BCDEM][0-9]{2}|"
    r"(?=[A-Z]*[0-9])[A-Z0-9]{3,12})(?![A-Z0-9])"
)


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
        r"STAY (?:/ ?MULTIPLE (?:ENTRIES|RE-?ENTRY) )?PERMIT EXPIRY|"
        r"STAY/ ?MULTIPLE (?:ENTRIES|RE-?ENTRY) PERMIT EXPIRY",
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
_TITLES = {"PERMANENT STAY": "itap", "VISIT STAY": "itk", "LIMITED STAY": "itas"}
_TITLE = re.compile(
    r"(?:(?:ELECTRONIC|SINGLE|MULTIPLE) )*(PERMANENT STAY|VISIT STAY|LIMITED STAY|RE-?ENTRY) PERMIT"
)
# The letter at the end of an index, as in E33F2C22, C8A2B14 and B12E21. The re-entry permit has the
# index of a stay, the end of the stay and the notes of a visit: only its number says M, as in
# E33F2M11EB000111, and its title is artwork.
_LETTERS = {"B": "itk", "C": "itas", "D": "itap", "E": "itk", "M": "imk"}
_RE_ENTRY = re.compile(r"(?:[A-F][0-9]{1,3}[A-Z]?|[0-9]{3}[A-Z])?[0-9]M[0-9]{2}")
_RE_ENTRY_TITLE = re.compile(
    r"(?:(?:ELECTRONIC|SINGLE|MULTIPLE) )*RE-?ENTRY PERMIT|IZIN MASUK KEMBALI(?: ELEKTRONIK)?"
)
# The captions that only a permit has.
_LOOKS = re.compile(r"PERMIT (?:EXPIRY|NUMBER)|\bVISA NO\.|NOMOR E-?VISA")
# What is printed above the name of a card and is not the name.
_HEADING = re.compile(
    r"\b(?:MINISTRY|DIRECTORATE|IMMIGRATION|REPUBLIC|PERMIT|IZIN|TINGGAL|ITAS|ITAP|ITK|VISA|"
    r"KEMENTERIAN|DIREKTORAT|KANTOR|KANIM|NIORA)\b|[0-9:]"
)
# A row of only these words is no name either. Below a name it does not prove that the name is over.
_CAPTION = re.compile(r"(?:\b(?:FULL|NAME|NAMA|LENGKAP|GOVERNMENT|OF|REPUBLIK|INDONESIA)\b[ /]*)+")
# The caption of the name of the holder, with its value; and every row that begins as one. "Nama"
# alone can be the guarantor: the cards print the holder in English too.
_NAMED = re.compile(r"(?:FULL )?NAME(?: ?/? ?NAMA(?: LENGKAP)?)? ?:")
_LIKE_NAMED = re.compile(r"(?:FULL )?(?:NAME|NAMA)\b")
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


def _one_day(*found: Iterable[str]) -> date | None:
    """The day that all these dates say; None when there is none or they say two."""
    days = {_day(raw) for raws in found for raw in raws}
    return days.pop() if len(days) == 1 else None


def _name(rows: Iterable[str]) -> str | None:
    name = " ".join(rows)
    return name if 2 <= len(name) <= 120 and _NAME.fullmatch(name) else None


def _card_name(rows: list[str]) -> str | None:
    """The name by its caption, or above the number of the permit: the two designs there are.

    None when it can be longer, and when another row of the page begins as a caption of a name.
    """
    at = next((i for i, row in enumerate(rows) if re.match(r"(?:STAY )?PERMIT NUMBER", row)), 0)
    top = at
    while top and at - top < 5 and not _HEADING.search(rows[top - 1]):
        top -= 1
    known = set()
    while top < at and _CAPTION.fullmatch(rows[top]):
        known.add(top)
        top += 1
    above = rows[top:at]
    # An address is no name, and "Jalan" can be a part of one.
    if any(_CAPTION.fullmatch(row) or row.startswith("JALAN ") for row in above):
        return None
    captions = [i for i, row in enumerate(rows) if _LIKE_NAMED.match(row) and i not in known]
    if captions:
        row, below = (*rows, ":")[captions[0] : captions[0] + 2]
        name = row.partition(":")[2].strip()
        whole = (
            len(captions) == 1 and _NAMED.match(row) and (":" in below or _HEADING.search(below))
        )
        return _name([name]) if whole and above in ([], [name]) else None
    # A name goes on in a second row only when the first one is full: none seen is under 19.
    return _name(above) if len(above) < 2 or (len(above) == 2 and len(above[0]) > 18) else None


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
    if rows[at].startswith("YTH"):
        # The address follows the name, and its numbers are no index. Two rows of bare words can be
        # one name. This letter prints the name once: another one is a design that nobody knows.
        if any(re.search(r"^NAMA\b|\bNAMA(?: LENGKAP)? ?:", row) for row in rows):
            return None, None
        codes = {row for row in rows[at + 1 : to] if re.fullmatch(_INDEX, row)}
        codes |= set(re.findall(_INDEX, rows[at]))
        if _name(names[1:2]) and not re.search(r",|^(?:JL|JLN|JALAN)\b", names[1]):
            return None, None
        names = names[:1]
    elif not _greets(names, " ".join(rows)):
        return None, None
    return _name(names), codes.pop() if len(codes) == 1 else None


def _greets(names: list[str], flat: str) -> bool:
    """The letter greets the person whose name is in its table, and nobody and nothing else."""
    row = re.search(r"\bNAME(?: NAMA)? ?: ?(.+?) REFERENCE NO\b", flat)
    rest = re.search(r"\bNAMA ([^:]+?) NOMOR REFERENSI\b", flat)
    table = " ".join(m[1] for m in (row, rest) if m).split()
    return sorted(table) == sorted(" ".join(names).split())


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
        kinds = {kind for kind, words in _KINDS.items() if re.search(words, flat)}
        kinds |= {_TITLES.get(m[1], "imk") for row in rows if (m := _TITLE.fullmatch(row))}
        name, notes = _card_name(rows), flat.rpartition("DISCLAIMER")
        page["visa_index"] = _one(_STAY_INDEX, flat)
        start = _one_day(
            _PLACE_DAY.findall(notes[2]) if notes[1] else (),
            _ISSUED.findall(flat),
        )
        # The index says the kind too, and has to agree with the words.
        end = re.search(r"[0-9]([BCDEM])[0-9]{2}$", (page["visa_index"] or "").replace(" ", ""))
        if end:
            kinds.add(_LETTERS[end[1]])
        # Only a re-entry permit has the notes of another kind. Its title, index or number tells;
        # with its name only inside a note, the page is not read.
        above_notes = takewhile(lambda row: not re.match(r"DISCLAIMER|[0-9]\.", row), rows)
        if (
            any(map(_RE_ENTRY_TITLE.fullmatch, above_notes))
            or (end and end[1] == "M")
            or _RE_ENTRY.match(page["visa_number"] or "")
        ):
            kinds = {"imk"}
        elif "imk" in kinds:
            kinds = set()
        kind = kinds.pop() if len(kinds) == 1 else None
    else:
        name, page["visa_index"] = _visa_name(rows)
        start = _one_day(_ISSUED.findall(flat) or _PLACE_DAY.findall(flat.partition("YTH")[0]))
        kind = "evisa"
    last = page.get("expiry_date") or page.get("entry_deadline")
    if not (kind and name and passport and page["visa_number"] and last and born):
        return None
    birth, end = _day(born.rpartition("/ ")[2].strip()), _day(last)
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


def latest(pages: list[dict[str, str]]) -> dict[str, str]:
    """The permit that a file shows: of more permits of one passport, the last one issued.

    On the same day the stay comes after its visa; two stays, or two visas, are a doubt. A re-entry
    permit goes with a stay, and speaks only when it is alone. It prints the end of its stay: when
    that stay is not in the file, and is issued or ends after the permit that is (for a visa, after
    its last day to enter), there is a doubt.
    """
    if not pages or len({page["passport_number"] for page in pages}) > 1:
        raise NotAPermit("no_permit" if not pages else "permits_of_two_people")

    def when(page: dict[str, str]) -> tuple[str, bool]:
        return page["issue_date"], "expiry_date" in page

    re_entries = [page for page in pages if page["permit_kind"] == "imk"]
    pages = [page for page in pages if page["permit_kind"] != "imk"] or pages
    last = max(map(when, pages))
    found = [page for page in pages if when(page) == last]
    if any(page != found[0] for page in found):
        raise NotAPermit("two_permits_of_one_day")
    stays = {page.get("expiry_date") for page in pages}
    since = found[0]["issue_date"]
    until = found[0].get("expiry_date") or found[0]["entry_deadline"]
    for page in re_entries:
        end = page["expiry_date"]
        if end not in stays and (page["issue_date"] >= since or end > until):
            raise NotAPermit("re_entry_of_another_stay")
    return found[0]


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

    def scanned(page: pypdfium2.PdfPage) -> bool:
        """The text of a scan, hidden or under the picture, is what a machine guessed."""
        width, height = page.get_size()
        covered = 0.0  # A scan can be cut in strips.
        for obj in page.get_objects():
            if obj.type == api.FPDF_PAGEOBJ_IMAGE:
                # What is outside the sheet covers nothing.
                left, bottom, right, top = obj.get_bounds()
                wide, high = min(right, width) - max(left, 0), min(top, height) - max(bottom, 0)
                covered += max(wide, 0) * max(high, 0)
                if covered > width * height / 2:
                    return True
            elif (
                obj.type == api.FPDF_PAGEOBJ_TEXT
                and api.FPDFTextObj_GetTextRenderMode(obj) == api.FPDF_TEXTRENDERMODE_INVISIBLE
            ):
                return True
        return False

    pages = []
    try:
        with RENDER_LOCK, pypdfium2.PdfDocument(data) as pdf:
            if len(pdf) > MAX_PAGES:
                raise NotAPermit("too_many_pages")
            texts = {}
            for number, page in enumerate(pdf):
                text = page.get_textpage().get_text_bounded()
                if _LOOKS.search(" ".join(text.upper().split())):
                    texts[number] = "" if scanned(page) else text
        for number, text in texts.items():
            first = parse_page(text)
            page = agreed(first, second(number)) if first else None
            if page is None:
                raise NotAPermit("unread_permit")
            pages.append(page)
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
