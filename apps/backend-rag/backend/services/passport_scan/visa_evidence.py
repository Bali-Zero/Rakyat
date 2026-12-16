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
_NUMBER = r"(?:(?:serial )?(?:number|no\.?|num\.?)|nomor|nomer|id|#)"
_EXPIRY = (
    r"(?:(?:date of )?(?:expiry|expiration)(?: date)?|expires?(?: on)?|expired date|end date|end(?= ?:)|valid (?:until|till|through|up to)|"
    r"validity(?: date| end| period)?|(?:tanggal|tgl\.?) (?:habis berlaku|berakhir(?:nya)?|akhir|kedaluwarsa|kadaluarsa)|"
    r"masa berlaku|berlaku (?:sampai|hingga|s/d|s\.d\.?)|habis berlaku|kedaluwarsa)"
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
        ("passport_number", _subject(_PASSPORT, _NUMBER) + "|" + _PASSPORT + r"(?= ?(?::|/|$))"),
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

_ID_LABEL = re.compile(
    r"^(?:no\.? (?:paspor|izin|visa|imk|dokumen|ita[sp]|itk|kita[sp])|"
    r"(?:nomor|nomer|paspor|pasport|dokumen perjalanan|izin|diterbitkan|dikeluarkan|penerbitan|pembuatan|terbit|"
    r"nama|tgl|tanggal|masa|tempat|indeks|kode|berlaku|harus|penjamin|batas|jenis|tipe|"
    r"habis|kedaluwarsa|kadaluarsa|referensi)\b)",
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
        row = re.sub(r"\b(no|tgl)\.(?=[a-z])", r"\1. ", row, flags=re.I)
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


def _head_end(rows: list[str], grant: int) -> int:
    # The salutation and index can come before or after the title.
    name = next(
        (
            i
            for i, r in enumerate(rows)
            if any(f == "name" for _, _, f in _caption_hits(r, _SIGNALS))
        ),
        len(rows),
    )
    body = next(
        (i for i in range(grant + 1, len(rows)) if ":" in rows[i] or _caption_hits(rows[i], _VISA)),
        len(rows),
    )
    return max(body, name)


def _only_codes(row: str) -> bool:
    # This also catches spaced suffixes, repeated codes and punctuation.
    rest = _INDEX_TOKEN.sub(" ", row)
    return not re.sub(r"\b2[A-Z]\d{0,2}\b", "", rest, flags=re.I).strip(" /|,-.:;()[]")


def _isolated(row: str, hits: list[tuple[int, int, str]], columns: tuple[int, ...]) -> bool:
    # A bare code can occupy a column of its own. "Passport No. :    E123456"
    # is still a single governed value even when the gutter is that wide.
    for start, end in zip((0, *columns), (*columns, len(row)), strict=True):
        cell = row[start:end]
        if _INDEX_TOKEN.search(cell) and _only_codes(cell):
            if not any(stop <= start and not row[stop:start].strip(" :/") for _, stop, _ in hits):
                return True
    return False


def _heading(row: str) -> str:
    # Scan titles can share a row with the code and stray separators.
    label = _INDEX_TOKEN.sub("", row.upper())
    label = re.sub(r"\b2[A-Z]\d{0,2}\b", "", label)
    label = re.sub(r"\bRE[ -]?ENTRY\b", "RE-ENTRY", label)
    return " ".join(label.strip(" /|,-.:;()[]").split())


_KINDS = set(_STAY_TITLES.values()) | {"E-VISA"}


class VisaReadings:
    """Intersect compatible page kinds for one request; never supply a title."""

    def __init__(self) -> None:
        self._possible = _KINDS.copy()

    def compatible(self, kinds: set[str]) -> bool:
        self._possible.intersection_update(kinds)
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
    headings = [_heading(row) for row in rows]
    titles = {_STAY_TITLES[key] for key in headings if key in _STAY_TITLES}
    grants = [i for i, key in enumerate(headings) if key in _GRANT_TITLES]
    if (
        len(titles) > 1
        or len(grants) > 1
        or (titles and grants)
        or (appendix and (grants or titles))
    ):
        return False
    stop = _head_end(rows, grants[0]) if grants else 0
    # None is a consumed translation pair. No third caption can borrow either label.
    seen: dict[str, _Caption | None] = {}
    bare = class_codes = 0
    in_address = notes = False
    pending = ""
    for i, row in enumerate(rows):
        notes |= bool(re.match(r"DISCLAIMER\b", row, re.I))
        if row.upper() in _STAY_TITLES or row.upper() in _GRANT_TITLES:
            pending = ""
            in_address = False
            continue
        columns = tuple(m.end() for m in re.finditer("\t", layout[i]))
        hits = _caption_hits(row, _SIGNALS, columns=columns)
        prefix = row[: hits[0][0]] if hits else row
        if not legacy_partial and _wrapped_signal(pending, prefix):
            return False
        # A caption can wrap over several rows ("Date / of / Birth").
        # Never carry text across another caption or a title.
        pending = row[hits[-1][1] :] if hits else (pending + " " + row)[-128:]
        if ":" in row:
            in_address = False
        if hits:
            in_address = hits[-1][2] == "address" and bool(pending.strip(" :"))
        codes = list(_INDEX_TOKEN.finditer(row))
        if codes and (
            appendix or (grants and i >= stop and not in_address and _isolated(row, hits, columns))
        ):
            return False
        unclaimed = len(codes)
        for j, (start, end, field) in enumerate(hits):
            until = hits[j + 1][0] if j + 1 < len(hits) else len(row)
            tail = row[end:until].strip()
            count = sum(end <= code.start() < until for code in codes)
            if field in {"index", "visa_class"}:
                if count > 1:
                    return False
                if field == "visa_class":
                    class_codes += count
                unclaimed -= count
            elif count and field in {
                "permit_number",
                "passport_number",
                "reference",
                "receipt",
                "reentry_number",
            }:
                # An identifier can itself begin with D12. It must be the
                # complete value of its own field to leave the index count.
                if count > 1:
                    return False
                if re.fullmatch(r"[A-Z0-9./_-]{5,40}", tail.strip(" :"), re.I):
                    unclaimed -= count
            if field not in _CRITICAL:
                continue
            if notes and ":" not in row and not codes and len(hits) == 1:
                # A sentence in the printed conditions can cite a field.
                # Retain empty captions, columns and any apparent values.
                if re.match(r"(?:must|shall|should|may|wajib|harus)\b", tail, re.I) or (
                    start not in columns
                    and re.match(r"(?:the |you |your |please )", row, re.I)
                    and re.search(r"\b(?:must|shall|should|may)\b", row[:start], re.I)
                ):
                    continue
            if appendix:
                return False
            if field == "deadline_translation":
                field = "entry_deadline"
            elif field in {"other_expiry", "grant_expiry"}:
                field = "entry_deadline" if grants else "stay_expiry"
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
        if i < stop:
            if hits and unclaimed:
                return False  # A number inside another field cannot supply a grant index.
            bare += unclaimed
    if class_codes + bare + int("index" in seen) > 1:
        return False
    if grants and seen.keys() & {"stay_expiry", "reentry_expiry", "reentry_number"}:
        return False
    # The image may carry the only visible title. If a layer shows a
    # combined stay/re-entry block, neither pass can call it an ITK or IMK.
    kinds = {"E-VISA"} if grants else titles or _KINDS.copy()
    if {"stay_expiry", "reentry_expiry"} <= seen.keys() or {
        "permit_number",
        "reentry_number",
    } <= seen.keys():
        kinds &= {"ITAS", "ITAP"}
    return bool(kinds) and (readings is None or readings.compatible(kinds))
