"""Evidence that vetoes a reading, independent of whether any value can be parsed."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from backend.services.passport_scan.doc_fields import (
    _LATIN,
    _MAX_ROW,
    _MAX_TEXT,
    _TITLES,
    _VISA_CAPTIONS,
    _caption_hits,
    _compile,
)

_PLACES = ["place of birth", "tempat lahir"]
_VISA = _compile(
    {
        **_VISA_CAPTIONS,
        "birth": [label for label in _VISA_CAPTIONS["birth"] if label not in _PLACES],
        "birthplace": _PLACES,
        "visa_class": ["visa type", "tipe visa"],
        "entry_deadline": ["must be used before"],
        "deadline_translation": [
            "harus digunakan paling lambat sebelum",
            "harus digunakan sebelum",
            "harus digunakan",
        ],
        "reference": ["reference no.", *_VISA_CAPTIONS["reference"]],
        "passport_number": [*_VISA_CAPTIONS["passport_number"], "no paspor"],
        "stay_expiry": [*_VISA_CAPTIONS["stay_expiry"], "permit expiry"],
    }
)

# Keep the reader's longest-match ordering for the preflight check.
# Count captions *before* joining columns, rejecting bad values or choosing a
# reader. In particular "Passport Expiry" is not "Expiry" and a second blank
# "No. Paspor :" cannot disappear into an otherwise readable page.
# Recognition for rejection is deliberately broader than the vocabulary
# that supplies values. A damaged or unfamiliar caption may veto a write,
# but it must never make a different field eligible to supply that value.
_PASSPORT = r"(?:passp[o0]rt(?: book)?|paspor|pasport|dokumen perjalanan|travel document)"
_REENTRY = r"(?:(?:multiple |single )?re[- ]?entry(?: permit)?|izin masuk kembali(?: elektronik)?|imk|merp)"
_STAY = r"(?:(?:electronic )?(?:visit |limited |permanent )?stay(?: permit)?|permit|e[- ]?visa|visa|izin(?: tinggal(?: elektronik)?(?: kunjungan| terbatas| tetap)?)?(?: elektronik)?|it(?:k|as|ap)|kita[sp])"
_NUMBER = r"(?:(?:serial )?(?:number|n[o0°]\.?|num\.?)|nomor|nomer|id|#)"
_EXPIRY = (
    r"(?:(?:date of )?(?:expiry|expiration)(?: date)?|expires?(?: on)?|expired date|end date|end(?= ?:)|valid (?:until|till|through|up to)|"
    r"validity(?: date| end| period)?|(?:tanggal|tgl\.?) (?:habis berlaku|berakhir(?:nya)?|akhir|kedaluwarsa|kadaluarsa)|"
    r"masa berlaku|berlaku (?:sampai|hingga|s/d|s\.d\.?)|habis berlaku|kedaluwarsa|kadaluarsa)"
)
_ISSUE = (
    r"(?:date (?:of (?:issue|issuance)|issued)|issu(?:e|ance) date|issued(?: on| date)?|"
    r"(?:(?:tanggal|tgl\.?) )?(?:diterbitkan|dikeluarkan|penerbitan|pembuatan|terbit))"
)


def _subject(subject: str, caption: str) -> str:
    return rf"(?:{subject} {caption}|{caption} (?:(?:of|for) (?:the )?)?{subject})"


# Longest at a common start wins, so a passport or embedded re-entry
# date is distinct from the permission to stay even in the same column.
_SIGNALS = [
    *_VISA,
    ("index", re.compile(r"(?<![a-z])(?:index|indeks|code|kode) (?=[A-F]\d)", re.I)),
] + [
    (field, re.compile(r"(?<![a-z])(?:" + pattern + r")(?![a-z])", re.I))
    for field, pattern in (
        ("passport_number", _subject(_PASSPORT, _NUMBER) + "|" + _PASSPORT + r"(?=[ :/]|$)"),
        ("passport_issue", _subject(_PASSPORT, _ISSUE)),
        ("passport_expiry", _subject(_PASSPORT, _EXPIRY)),
        ("reentry_number", _subject(_REENTRY, _NUMBER)),
        ("reentry_expiry", _subject(_REENTRY, _EXPIRY)),
        ("permit_number", _subject(_STAY, _NUMBER)),
        ("grant_expiry", _subject(r"(?:e[- ]?visa|visa)", _EXPIRY)),
        ("stay_expiry", _subject(_STAY, _EXPIRY)),
        ("issue_date", _subject(rf"(?:{_STAY}|{_REENTRY})", _ISSUE) + "|" + _ISSUE),
        ("index", r"(?:code|kode)(?= ?[:=] ?[A-F]\d)"),
        ("index", _subject(rf"(?:{_STAY}|{_REENTRY})", r"(?:index|indeks|kode|code)")),
        ("index", r"(?:index|indeks) (?:jenis visa|no\.?|number)"),
        (
            "visa_class",
            _subject(_STAY, r"(?:class|classification|category|subclass|jenis|tipe|type)"),
        ),
        ("other_expiry", _EXPIRY),
        (
            "entry_deadline",
            r"(?:(?:must )?(?:be )?used? (?:by|before)|(?:valid for )?entry (?:before|until|deadline)|last date of entry)",
        ),
        (
            "deadline_translation",
            r"(?:harus (?:dipakai|digunakan)(?: paling lambat)? sebelum|batas (?:waktu|akhir) masuk)",
        ),
        ("birth", r"(?:date of birth|birth date|d\.?o\.?b\.?|tgl\.? lahir|tempat tanggal lahir)"),
        (
            "name",
            r"(?:name of (?:the )?(?:permit |visa )?holder|(?:holder|applicant|surname|given|passport) name|nama (?:pemegang|orang asing|sesuai paspor))",
        ),
        ("duration", r"(?:(?:length|duration) of stay|lama(?:nya)? tinggal)"),
        ("postal", r"(?:postal code|post code|zip code|kode pos)"),
        ("index", r"(?:kode|code)"),
        ("receipt", r"(?:payment )?receipt " + _NUMBER),
        ("receipt", _NUMBER + r" (?:nota |kode |resi |tanda |bukti |ntpn )?pembayaran"),
        ("reference", _subject(r"(?:reference|referensi)", _NUMBER)),
    )
]
_INDEX_TOKEN = re.compile(r"(?<![A-Z0-9])[A-F]\d[A-Z0-9]*(?![A-Z0-9])", re.I)

# The marker may follow the subject (e.g. "ITAS Tanggal Terbit")
# or an abbreviation shared by both languages ("No. Referensi").
_ID_LABEL = re.compile(
    r"^(?:no\.? (?:visa|imk|itk|k?ita[sp])\b|.*?\b(?:nomor|nomer|paspor|pasport|dokumen perjalanan|"
    r"izin|diterbitkan|dikeluarkan|penerbitan|pembuatan|terbit|nama|tgl|tanggal|masa|tempat|indeks|kode|"
    r"berlaku|harus|penjamin|batas|jenis|tipe|habis|kedaluwarsa|kadaluarsa|referensi)\b)",
    re.I,
)
_GRANT_TITLES = {"E-VISA", "E VISA", "EVISA", "ELECTRONIC VISA"}
_STAY_TITLES = {
    **_TITLES,
    "SINGLE RE-ENTRY PERMIT": "RE-ENTRY PERMIT",
    "MULTIPLE ENTRIES PERMIT": "RE-ENTRY PERMIT",
    "SINGLE ENTRY PERMIT": "RE-ENTRY PERMIT",
    "ELECTRONIC VISIT STAY PERMIT": "VISIT STAY PERMIT",
    "ELECTRONIC PERMANENT STAY PERMIT": "ITAP",
    "ELECTRONIC RE-ENTRY PERMIT": "RE-ENTRY PERMIT",
    "ITK": "VISIT STAY PERMIT",
    "KITAS": "ITAS",
    "ITAP": "ITAP",
    "KITAP": "ITAP",
    "IMK": "RE-ENTRY PERMIT",
    "MERP": "RE-ENTRY PERMIT",
    "IZIN TINGGAL KUNJUNGAN ELEKTRONIK": "VISIT STAY PERMIT",
    "IZIN TINGGAL TETAP ELEKTRONIK": "ITAP",
    "IZIN MASUK KEMBALI ELEKTRONIK": "RE-ENTRY PERMIT",
}
_CRITICAL = {
    "name",
    "passport_number",
    "passport_issue",
    "passport_expiry",
    "grant_expiry",
    "birth",
    "birthplace",
    "permit_number",
    "reference",
    "reentry_number",
    "stay_expiry",
    "reentry_expiry",
    "other_expiry",
    "issue_date",
    "index",
    "entry_deadline",
    "deadline_translation",
    "visa_class",
    "guarantor",
}


# Vision joins boxes with one space. A sensitive word can open another
# column without a wide gutter. "Sponsor" can be part of the sponsor name.
_BARE = frozenset(_CRITICAL - {"guarantor"})


def _translated_name(rows: list[str], i: int) -> bool:
    # A long grant name continues past a translated label in the next row.
    # The salutation independently contains the whole name. No second colon.
    if not i or ":" in rows[i]:
        return False
    start = re.fullmatch(r"Name\s*:\s*(.+?)(?: Reference No\.?\s*:.*)?", rows[i - 1], re.I)
    end = re.fullmatch(r"Nama (.+?)(?: Nomor Referensi)?", rows[i], re.I)
    if not start or not end:
        return False
    header = " ".join(rows[: i - 1]).casefold()
    return "dear" in header and f"{start[1]} {end[1]}".casefold() in header


def _evidence_rows(text: str) -> list[str] | None:
    """Do not lose a field to a line-length cap or joined continuation."""
    rows: list[str] = []
    for line in text.splitlines():
        # Keep column starts until single-word captions have been identified.
        row = unicodedata.normalize("NFKC", line).translate(_LATIN).strip()
        row = re.sub(r"\s{2,}|\t|\s*\|\s*", "\t", row)
        row = re.sub(r"(?<=[A-Za-z])(?=#)", " ", row)
        row = re.sub(r"(?<=\w) ?= ?", " : ", row)
        row = re.sub(r"\b(n[o0]|tgl)\.(?=[a-z])", r"\1. ", row, flags=re.I)
        if row.upper() not in _GRANT_TITLES and row.upper() not in _STAY_TITLES:
            row = re.sub(r"(?<=[A-Za-z])[-‐‑–—_](?=[A-Za-z])", " ", row)
        if not row:
            continue
        if row.startswith(":") and rows:
            row = rows.pop() + " " + row
        if len(row) > _MAX_ROW:
            return None
        rows.append(row)
    return rows


def _wrapped_signal(left: str, right: str) -> bool:
    """A partial label split at a line break may not disappear from both rows."""
    if not left or not right:
        return False
    split = len(left)
    joined = left + " " + right
    return any(
        m.start() < split < m.end() - 1
        for field, pattern in _SIGNALS
        if field in _CRITICAL
        for m in pattern.finditer(joined)
    )


@dataclass(frozen=True)
class _Caption:
    row: int
    start: int
    end: int
    indonesian: bool
    empty: bool

    def pairs(self, other: _Caption, rows: list[str], field: str) -> bool:
        """Two adjacent translations can govern exactly one value."""
        if self.indonesian == other.indonesian:
            return False
        if self.row == other.row:
            return not rows[self.row][self.end : other.start].strip(" /")
        if self.row + 1 != other.row:
            # A narrow passport-expiry cell can wrap its final word
            # onto the duration row before its Indonesian translation.
            return bool(
                field == "passport_expiry"
                and other.empty
                and other.indonesian
                and other.row == self.row + 2
                and re.fullmatch(
                    r"Date(?: (?:Duration|Length) of Stay *: *\d+ Days?)?", rows[self.row + 1], re.I
                )
            )
        if self.empty or other.empty:
            return True
        return field == "name" and other.indonesian and _translated_name(rows, other.row)


def _head_end(rows: list[str], hits: list[list[tuple[int, int, str]]], grant: int) -> int:
    # A partial reading can lack the name. A captioned document number
    # still starts the body before the address at the foot of the grant.
    first_id = next(
        (
            i
            for i, line in enumerate(hits)
            if any(f in {"permit_number", "passport_number"} for _, _, f in line)
        ),
        len(rows),
    )
    name = next(
        (i for i, line in enumerate(hits) if any(f == "name" for _, _, f in line)), first_id
    )
    body = next((i for i in range(grant + 1, len(rows)) if ":" in rows[i] or hits[i]), len(rows))
    return max(body, name)


_IDS = {"passport_number", "permit_number", "reentry_number", "reference", "receipt"}
_IDENTIFIER = re.compile(r"[A-Z0-9./_-]{5,40}", re.I)
_SPACED = re.compile(r"\b([A-F]\d{1,2}[A-Z]?) (2[A-Z]\d{0,2})\b", re.I)


@dataclass
class _Indexes:
    """Track one candidate for comparison only. Never hand it to a value reader."""

    token: str | None = None
    separate: bool = False
    stacked: tuple[str, ...] = ()

    def _accept(self, value: str, *, explicit: bool) -> bool:
        for match in _INDEX_TOKEN.finditer(_SPACED.sub(r"\1\2", value)):
            if self.token is not None:
                return False
            self.token = match[0].upper()
            self.separate = not explicit
        return True

    def _continuation(self, prefix: str) -> bool:
        """Every stacked value must have its own column on the line above."""
        words = _SPACED.sub(r"\1\2", prefix.strip(" :")).split()
        if not self.stacked or len(words) != len(self.stacked):
            return False
        for field, word in zip(self.stacked, words, strict=True):
            if field == "index":
                if not _INDEX_TOKEN.fullmatch(word):
                    return False
            elif not _IDENTIFIER.fullmatch(word):
                return False
        return True

    def inspect(
        self,
        row: str,
        hits: list[tuple[int, int, str]],
        *,
        address: bool,
        header: bool,
        grant: bool,
        appendix: bool,
    ) -> bool:
        # Each token belongs either to the prefix or to exactly one
        # caption's value. No assumption about the width of the gutter.
        prefix = row[: hits[0][0]] if hits else row
        if _INDEX_TOKEN.search(prefix) and not address:
            if appendix:
                return False
            if self._continuation(prefix):
                if "index" in self.stacked:
                    value = _SPACED.sub(r"\1\2", prefix.strip(" :")).split()[
                        self.stacked.index("index")
                    ]
                    if not self._accept(value, explicit=True):
                        return False
            elif (grant and not header) or not self._accept(prefix, explicit=False):
                return False
        following: list[str] = []
        for j, (_, end, field) in enumerate(hits):
            stop = hits[j + 1][0] if j + 1 < len(hits) else len(row)
            value = row[end:stop].strip(" :/")
            if not value and (field in _IDS or field == "index") and field not in following:
                following.append(field)
            if not _INDEX_TOKEN.search(value):
                continue
            if appendix:
                return False
            if field in _IDS:
                if (
                    not re.fullmatch(r"[A-Z0-9./_-]{2,40}", value, re.I)
                    or len(_INDEX_TOKEN.findall(value)) > 1
                ):
                    return False
            elif field in {"index", "visa_class"}:
                if not self._accept(value, explicit=field == "index"):
                    return False
            elif field == "address" and not header:
                continue
            elif grant or not self._accept(value, explicit=False):
                return False
        self.stacked = tuple(following)
        return True


def _heading(row: str) -> str:
    # Scan titles can share a row with the code and stray separators.
    label = _INDEX_TOKEN.sub("", row.upper())
    label = re.sub(r"\b2[A-Z]\d{0,2}\b", "", label)
    label = re.sub(r"\bRE[ -]?ENTRY\b", "RE-ENTRY", label)
    return " ".join(label.strip(" /|,-.:;()[]").split())


_HEADINGS = frozenset(_STAY_TITLES) | _GRANT_TITLES


def _marks(row: str, hits: list[tuple[int, int, str]]) -> list[str]:
    """Include a title beside a field or a second title after OCR joins the boxes."""
    key = _heading(row)
    if key in _HEADINGS:
        return [key]
    for first in _HEADINGS:
        if key.startswith(first + " ") and key[len(first) + 1 :] in _HEADINGS:
            return [first, key[len(first) + 1 :]]
    if not hits:
        return []
    possible = [_heading(row[: hits[0][0]])]
    for j, (_, end, field) in enumerate(hits):
        if field in {"address", "activity", "occupation", "visa_class", "guarantor", "notes"}:
            continue
        until = hits[j + 1][0] if j + 1 < len(hits) else len(row)
        value = row[end:until].strip(" :/")
        if " " in value:
            possible.append(_heading(value.split(" ", 1)[1]))
    return [label for label in possible if label in _HEADINGS]


def _field_hits(row: str, columns: tuple[int, ...]) -> list[tuple[int, int, str]]:
    """Keep a word inside a free-text value unless it opens a separate field."""
    hits = _caption_hits(row, _SIGNALS, columns=columns, independent=_BARE)
    kept: list[tuple[int, int, str]] = []
    for j, (start, end, field) in enumerate(hits):
        if (
            kept
            and start not in columns
            and kept[-1][2] in {"address", "guarantor"}
            and field in {"name", "passport_number"}
        ):
            until = hits[j + 1][0] if j + 1 < len(hits) else len(row)
            value = row[end:until].strip()
            before = row[kept[-1][1] : start].strip(" :/")
            if before and ":" not in value:
                if field == "name" and (
                    not value or re.match(r"(?:street|road|avenue|lane)\b", value, re.I)
                ):
                    continue
                if (
                    field == "passport_number"
                    and re.search(r"\b(?:jalan|jl|gang|gg)\.?$", before, re.I)
                    and re.fullmatch(r"\d{0,4}", value)
                ):
                    continue
        kept.append((start, end, field))
    return kept


_RESIDENCE = frozenset({"ITAS", "ITAP"})
_REENTRY_KINDS = _RESIDENCE | {"RE-ENTRY PERMIT"}
_STAY_KINDS = _REENTRY_KINDS | {"VISIT STAY PERMIT"}
_GRANT = frozenset({"E-VISA"})
_KINDS = _STAY_KINDS | _GRANT
_STAY_SUBJECT = re.compile(r"\b(?:stay|izin tinggal|itk|k?ita[sp])\b", re.I)
_REENTRY_SUBJECT = re.compile(
    r"\b(?:re[ -]?entry|multiple entries|izin masuk kembali|imk|merp)\b", re.I
)


def _compatible_kinds(field: str, label: str) -> frozenset[str]:
    # Standalone re-entry pages also print "STAY PERMIT EXPIRY".
    # An untitled layer still restricts the companion reading.
    if field in {"entry_deadline", "deadline_translation"}:
        return _GRANT
    if field in {"reentry_number", "reentry_expiry"} or _REENTRY_SUBJECT.search(label):
        return _REENTRY_KINDS
    if field == "stay_expiry" or _STAY_SUBJECT.search(label):
        return _STAY_KINDS
    return _KINDS


class VisaReadings:
    """Intersect constraints for one request, discarding them at agreement."""

    def __init__(self) -> None:
        self._possible = _KINDS
        self._code: str | None = None

    def compatible(self, kinds: frozenset[str], code: str | None) -> bool:
        if code is not None and self._code not in (None, code):
            return False
        self._possible &= kinds
        self._code = code or self._code
        return bool(self._possible)


def single_visa_record(
    text: str,
    *,
    appendix: bool = False,
    legacy_partial: bool = False,
    readings: VisaReadings | None = None,
) -> bool:
    """Veto competing evidence before dropping even a single unreadable value."""
    if len(text) > _MAX_TEXT:
        return False
    layout = _evidence_rows(text)
    if layout is None:
        return False
    rows = [line.replace("\t", " ") for line in layout]
    starts = [tuple(m.end() for m in re.finditer("\t", line)) for line in layout]
    fields = [_field_hits(row, starts[i]) for i, row in enumerate(rows)]
    headings = [(i, label) for i, row in enumerate(rows) for label in _marks(row, fields[i])]
    titles = {_STAY_TITLES[key] for _, key in headings if key in _STAY_TITLES}
    grants = [i for i, key in headings if key in _GRANT_TITLES]
    if (
        len(titles) > 1
        or len(grants) > 1
        or (titles and grants)
        or (appendix and (grants or titles))
    ):
        return False
    stop = _head_end(rows, fields, grants[0]) if grants else 0
    grant_date = bool(grants) or any(
        field in {"entry_deadline", "deadline_translation"}
        for line in fields
        for _, _, field in line
    )
    # None is a consumed translation pair. No third caption can borrow either label.
    seen: dict[str, _Caption | None] = {}
    indexes = _Indexes()
    kinds = _GRANT if grants else frozenset(titles) if titles else _KINDS
    in_address = notes = False
    pending = ""
    for i, row in enumerate(rows):
        notes |= bool(re.match(r"DISCLAIMER\b", row, re.I))
        if row.upper() in _STAY_TITLES or row.upper() in _GRANT_TITLES:
            pending = ""
            indexes.stacked = ()
            in_address = False
            continue
        columns = starts[i]
        hits = fields[i]
        prefix = row[: hits[0][0]] if hits else row
        if not legacy_partial and _wrapped_signal(pending, prefix):
            return False
        # A caption can wrap over several rows ("Date / of / Birth").
        # Never carry text across another caption or a title.
        pending = row[hits[-1][1] :] if hits else (pending + " " + row)[-128:]
        if not indexes.inspect(
            row,
            hits,
            address=in_address and ":" not in row,
            header=i < stop,
            grant=bool(grants),
            appendix=appendix,
        ):
            return False
        if ":" in row:
            in_address = False
        if hits:
            in_address = hits[-1][2] == "address" and bool(pending.strip(" :"))
        for j, (start, end, field) in enumerate(hits):
            until = hits[j + 1][0] if j + 1 < len(hits) else len(row)
            tail = row[end:until].strip()
            if field not in _CRITICAL:
                continue
            if notes and ":" not in row and not _INDEX_TOKEN.search(row) and len(hits) == 1:
                # Inside a sentence a field name can be followed by prose
                # or a line break. Keep caption starts and apparent values.
                if (
                    start
                    and start not in columns
                    and (not tail or re.match(r"[a-z]{2,}(?:\s|[,.;]|$)", tail))
                ):
                    continue
                if re.match(r"(?:must|shall|should|may|wajib|harus)\b", tail, re.I) or (
                    start not in columns
                    and re.match(r"(?:the |you |your |please )", row, re.I)
                    and re.search(r"\b(?:must|shall|should|may)\b", row[:start], re.I)
                ):
                    continue
            if appendix:
                return False
            kinds &= _compatible_kinds(field, row[start:end])
            if field == "deadline_translation":
                field = "entry_deadline"
            elif field in {"other_expiry", "grant_expiry"}:
                field = "entry_deadline" if grant_date else "stay_expiry"
            current = _Caption(
                i, start, end, bool(_ID_LABEL.match(row[start:end])), not tail.strip(" /")
            )
            if field in seen:
                first = seen[field]
                if first is None or not first.pairs(current, rows, field):
                    return False
                seen[field] = None
            else:
                seen[field] = current
    if indexes.separate and "index" in seen:
        return False
    if {"stay_expiry", "reentry_expiry"} <= seen.keys() or {
        "permit_number",
        "reentry_number",
    } <= seen.keys():
        kinds &= _RESIDENCE
    return bool(kinds) and (readings is None or readings.compatible(kinds, indexes.token))
