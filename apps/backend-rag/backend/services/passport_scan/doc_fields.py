"""Deterministic label reading of a permit, a tax card (NPWP) or a NIB from Apple Vision rows.

Input is `apple_vision_ocr.group_rows` text (one visual row per line). No model. A row is cut at
its printed captions (English and Indonesian, the fields we never return included) and a value is
the text between a caption and the next one, accepted only when the WHOLE segment has the shape of
its field. Captions that touch with only spaces, "/" or ":" between them are one field when they
translate each other, otherwise the row is ambiguous and the value goes to none of them. A
second protected caption invalidates a permit reading. The paired scan reader compares ephemeral
fingerprints of the holder caption. It never returns a name to the caller. What may be the name on a tax card or
a NIB is returned to be compared with the CRM card, never stored or shown. Nothing read here is ever logged.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, timedelta
from itertools import pairwise
from typing import Any

from backend.company_names import fold_dotted_pt

_MAX_TEXT = 20_000
_MAX_ROW = 400

_MONTHS = {
    m: i
    for i, names in enumerate(
        (
            "january januari jan",
            "february februari pebruari feb",
            "march maret mar",
            "april apr",
            "may mei",
            "june juni jun",
            "july juli jul",
            "august agustus agu aug",
            "september sep sept",
            "october oktober okt oct",
            "november nopember nov",
            "december desember des dec",
        ),
        1,
    )
    for m in names.split()
}
# Vision sometimes answers a Latin capital with its Cyrillic twin (seen on "PRATAMA"); these pages
# are printed in Latin script. Letters only: a digit is never produced or changed here.
_LATIN = {
    ord(twin): latin
    for latin, twin in zip(
        "A B E K M H O P C T Y X I J S a e o p c y x i j s".split(),
        "\u0410 \u0412 \u0415 \u041a \u041c \u041d \u041e \u0420 \u0421 \u0422 \u0423 \u0425 \u0406 \u0408 \u0405 "
        "\u0430 \u0435 \u043e \u0440 \u0441 \u0443 \u0445 \u0456 \u0458 \u0455".split(),
        strict=True,
    )
}

# ... and sometimes glues accented letters nobody printed to the end of a number ("04/03/2028\u015a").
# Only letters go: a digit of another script or a superscript stays, and the value fails as a whole.
_STRAY = re.compile(r"(?<=[0-9])[^\x00-\x7f\W\d_]+(?=\s|$)")


def _iso(raw: str) -> str | None:
    """An ISO date when the WHOLE value is a date, else None."""
    raw = raw.strip()
    try:
        if m := re.fullmatch(r"([0-9]{1,2})[/.-]([0-9]{1,2})[/.-]([0-9]{4})", raw):
            return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
        if m := re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", raw):
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        m = re.fullmatch(r"([0-9]{1,2}) ([A-Za-z]{3,9})\.? ([0-9]{4})", raw)
        if m and m[2].lower() in _MONTHS:
            return date(int(m[3]), _MONTHS[m[2].lower()], int(m[1])).isoformat()
    except ValueError:
        return None
    return None


def _ident(value: str) -> str | None:
    ok = re.fullmatch(r"(?=.*[0-9])[A-Za-z0-9][A-Za-z0-9./-]{4,39}", value)
    return value.upper() if ok else None


def _rows(text: str, *, stray: bool = False) -> list[str]:
    """Normalised non-empty rows; a row that starts with ':' continues the row above it. A row
    over _MAX_ROW characters is ignored. With stray, an accented letter glued to a number goes:
    noise on a permit, but a letter of the name on a company paper."""
    rows: list[str] = []
    for line in text.splitlines():
        line = " ".join(unicodedata.normalize("NFC", line).translate(_LATIN).split())
        if stray:
            line = _STRAY.sub(lambda m: "" if m[0].isalpha() else m[0], line)
        if not line or len(line) > _MAX_ROW:
            continue
        if line.startswith(":") and rows:
            rows[-1] = (rows[-1] + " " + line)[: _MAX_ROW + 1]
        else:
            rows.append(line)
    return [r for r in rows if len(r) <= _MAX_ROW]


def _one(values: list[str | None]) -> str | None:
    """The single distinct value, else None (nothing read, or two different readings)."""
    found = {v.upper(): v for v in values if v}
    return next(iter(found.values())) if len(found) == 1 else None


def _compile(table: dict[str, list[str]]) -> list[tuple[str, re.Pattern[str]]]:
    out = []
    for field, captions in table.items():
        alts = [
            " ?/ ?".join(re.escape(part.strip()) for part in c.split("/")).replace(
                r"re\-entry", "re[- ]?entry"
            )
            for c in sorted(captions, key=len, reverse=True)
        ]
        out.append(
            (field, re.compile(r"(?<![A-Za-z])(?:" + "|".join(alts) + r")(?![A-Za-z])", re.I))
        )
    return out


Group = tuple[frozenset[str], str]


def _caption_hits(row: str, table: list[tuple[str, re.Pattern[str]]]) -> list[tuple[int, int, str]]:
    """Keep the longest non-overlapping captions, before grouping any translations."""
    hits = [(m.start(), m.end(), f, m[0]) for f, rx in table for m in rx.finditer(row)]
    hits.sort(key=lambda h: (h[0], h[0] - h[1]))
    kept: list[tuple[int, int, str]] = []
    for s, e, f, m in hits:
        if kept and s < kept[-1][1]:
            continue  # inside the caption before it
        # A caption of two words or more is one wherever it is printed. A single word is one only
        # at the start of the row, touching the caption before it, or followed by its colon: inside
        # a value ("PT NAME", "SYNTHETIC SPONSOR") or a sentence ("Guarantor, or ...") it is not.
        touching = bool(kept) and not row[kept[-1][1] : s].strip(" /:")
        opens = (s == 0 or touching) and re.match(r"[ :/]|$", row[e:])
        if " " in m or opens or re.match(r" ?:", row[e:]):
            kept.append((s, e, f))
    return kept


def _groups(row: str, table: list[tuple[str, re.Pattern[str]]]) -> list[Group]:
    """Touching captions of different fields are one ambiguous group."""
    kept = _caption_hits(row, table)
    merged: list[list[Any]] = []  # [fields, first_start, last_end]
    for s, e, f in kept:
        if merged and not row[merged[-1][2] : s].strip(" /:"):
            merged[-1][0].add(f)
            merged[-1][2] = e
        else:
            merged.append([{f}, s, e])
    if merged and re.search(r"[^\W\d_]", row[: merged[0][1]]):
        merged[0][0].add("unknown")  # words before the first caption: part of one we do not know
    return [
        (
            frozenset(g[0]),
            row[g[2] : merged[i + 1][1] if i + 1 < len(merged) else len(row)].strip(" :/"),
        )
        for i, g in enumerate(merged)
    ]


def _scan(rows: list[str], table: list[tuple[str, re.Pattern[str]]]) -> list[list[Group]]:
    """The caption groups of every row. When the end of the row above and the start of this one
    read together as the caption of another field (a wrapped caption), the first group is
    ambiguous."""
    scans = [_groups(r, table) for r in rows]
    for i in range(1, len(rows)):
        if not scans[i]:
            continue
        edge = len(rows[i - 1])
        joined = f"{rows[i - 1]} {rows[i]}"
        wrapped = {
            f for f, rx in table for m in rx.finditer(joined) if m.start() < edge < m.end() - 1
        }
        fields, value = scans[i][0]
        scans[i][0] = (fields | wrapped, value)
    return scans


def _values(scans: list[list[Group]], field: str) -> list[str]:
    """Values of clean (single-field) groups."""
    return [v for groups in scans for fields, v in groups if fields == {field} and v]


_VISA_CAPTIONS = {
    "permit_number": [
        "permit number",
        "stay permit number",
        "nomor izin tinggal",
        "nomor izin",
        "visa no",
        "visa no.",
        "visa number",
        "nomor visa",
    ],
    "stay_expiry": [
        "stay permit expiry",
        "permit expiry",
        "stay / multiple entries permit expiry",
        "stay / multiple re-entry permit expiry",
        "tanggal habis berlaku izin tinggal",
        "masa berlaku izin tinggal",
    ],
    "reentry_expiry": [
        "re-entry permit expiry",
        "multiple re-entry permit expiry",
        "multiple entries permit expiry",
        "single entry permit expiry",
        "single re-entry permit expiry",
        "tanggal habis berlaku izin masuk kembali",
    ],
    "reentry_number": ["re-entry permit number", "nomor izin masuk kembali"],
    "passport_issue": [
        "passport date of issue",
        "passport issue date",
        "date of issue of passport",
        "tanggal penerbitan paspor",
        "tanggal dikeluarkan paspor",
    ],
    "issue_date": ["date of issue", "issue date", "tanggal penerbitan", "tanggal dikeluarkan"],
    "passport_number": [
        "passport number",
        "passport no",
        "passport no.",
        "nomor paspor",
        "no. paspor",
        "no paspor",
    ],
    "passport_expiry": [
        "passport expiry",
        "passport expiry date",
        "passport date of expiry",
        "tanggal habis berlaku paspor",
        "masa berlaku paspor",
    ],
    "other_expiry": ["date of expiry", "expiry date", "valid until", "berlaku sampai"],
    "birth": [
        "place / date of birth",
        "date of birth",
        "tempat / tanggal lahir",
        "tanggal lahir",
    ],
    "birthplace": ["place of birth", "tempat lahir"],
    "visa_class": ["visa type", "tipe visa"],
    "entry_deadline": ["must be used before"],
    "deadline_translation": [
        "harus digunakan paling lambat sebelum",
        "harus digunakan sebelum",
        "harus digunakan",
    ],
    "nationality": ["nationality", "kewarganegaraan"],
    "gender": ["sex", "gender", "jenis kelamin"],
    "address": ["address", "alamat"],
    "occupation": ["occupation", "pekerjaan"],
    "activity": ["activity", "kegiatan"],
    "reference": [
        "reference number",
        "reference no.",
        "reference no",
        "nomor referensi",
        "telex number",
    ],
    "index": ["stay permit index", "re-entry permit index", "permit index", "index", "indeks"],
    "guarantor": [
        "guarantor",
        "guarantor name",
        "guarantor / sponsor",
        "sponsor",
        "sponsor name",
        "penjamin",
        "nama penjamin",
    ],
    "name": ["name", "full name", "nama", "nama lengkap"],
    "notes": ["disclaimer"],
}
_VISA = _compile(_VISA_CAPTIONS)
_TITLES = {
    "ITAS": "ITAS",
    "LIMITED STAY PERMIT": "ITAS",
    "ELECTRONIC LIMITED STAY PERMIT": "ITAS",
    "RESIDENCE PERMIT": "ITAS",
    "IZIN TINGGAL TERBATAS": "ITAS",
    "IZIN TINGGAL TERBATAS ELEKTRONIK": "ITAS",
    "VISIT STAY PERMIT": "VISIT STAY PERMIT",
    "IZIN TINGGAL KUNJUNGAN": "VISIT STAY PERMIT",
    "RE-ENTRY PERMIT": "RE-ENTRY PERMIT",
    "MULTIPLE RE-ENTRY PERMIT": "RE-ENTRY PERMIT",
    "IZIN MASUK KEMBALI": "RE-ENTRY PERMIT",
    "PERMANENT STAY PERMIT": "ITAP",
    "IZIN TINGGAL TETAP": "ITAP",
}
_PLACE_DATE = re.compile(
    r"[^:,0-9]{2,40}, ?([0-9]{1,2} [A-Za-z]{3,9} [0-9]{4})(?: KANTOR IMIGRASI\b.*)?"
)


def _plausible(issue: str | None, expiry: str | None) -> tuple[str | None, str | None]:
    """Issue not in the future; a pair must read issue < expiry <= issue + 11 years, else neither."""
    i = date.fromisoformat(issue) if issue else None
    e = date.fromisoformat(expiry) if expiry else None
    if i and i > date.today():
        i = None
    if i and e and not (i < e <= i + timedelta(days=366 * 11)):
        return None, None
    return (i.isoformat() if i else None), (e.isoformat() if e else None)


# Keep the reader's longest-match ordering for the preflight check.
# Count captions *before* joining columns, rejecting bad values or choosing a
# reader. In particular "Passport Expiry" is not "Expiry" and a second blank
# "No. Paspor :" cannot disappear into an otherwise readable page.
# Recognition for rejection is deliberately broader than the vocabulary
# that supplies values. A damaged or unfamiliar caption may veto a write,
# but it must never make a different field eligible to supply that value.
_PASSPORT = r"(?:passp[o0]rt(?: book)?|paspor|pasport|dokumen perjalanan|travel document)"
_REENTRY = r"(?:(?:multiple |single )?re[- ]?entry(?: permit)?|izin masuk kembali|imk|merp)"
_STAY = r"(?:(?:visit |limited |permanent )?stay(?: permit)?|permit|e[- ]?visa|visa|izin(?: tinggal)?|it(?:k|as|ap)|kita[sp])"
_NUMBER = r"(?:(?:serial )?(?:number|no\.?|num\.?)|nomor|nomer|id|#)"
_EXPIRY = (
    r"(?:(?:date of )?(?:expiry|expiration)(?: date)?|expires?(?: on)?|expired date|end date|valid (?:until|till|through|up to)|"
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
_SIGNALS = _VISA + [
    (field, re.compile(r"(?<![a-z])(?:" + pattern + r")(?![a-z])", re.I))
    for field, pattern in (
        ("passport_number", _subject(_PASSPORT, _NUMBER) + "|" + _PASSPORT + r"(?= ?:)"),
        ("passport_issue", _subject(_PASSPORT, _ISSUE)),
        ("passport_expiry", _subject(_PASSPORT, _EXPIRY)),
        ("reentry_number", _subject(_REENTRY, _NUMBER)),
        ("reentry_expiry", _subject(_REENTRY, _EXPIRY)),
        ("permit_number", _subject(_STAY, _NUMBER)),
        ("stay_expiry", _subject(_STAY, _EXPIRY)),
        ("issue_date", _subject(rf"(?:{_STAY}|{_REENTRY})", _ISSUE) + "|" + _ISSUE),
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
            r"(?:harus (?:dipakai|digunakan)(?: paling lambat)? sebelum|batas waktu masuk)",
        ),
        ("birth", r"(?:date of birth|birth date|d\.?o\.?b\.?|tgl\.? lahir|tempat tanggal lahir)"),
        (
            "name",
            r"(?:name of (?:the )?(?:permit |visa )?holder|(?:holder|applicant|surname|given|passport) name|nama (?:pemegang|orang asing|sesuai paspor))",
        ),
        ("receipt", r"(?:payment )?receipt " + _NUMBER),
        ("reference", _subject(r"(?:reference|referensi)", _NUMBER)),
    )
]
_INDEX_TOKEN = re.compile(r"(?<![A-Z0-9])[A-E]\d[A-Z0-9]{0,5}(?![A-Z0-9])", re.I)

_ID_LABEL = re.compile(
    r"^(?:no\.? (?:paspor|izin|visa|imk)|nomor |nama\b|tgl\.? |tanggal |masa |tempat |indeks\b|berlaku |harus |penjamin\b)",
    re.I,
)
_GRANT_TITLES = {"E-VISA", "EVISA", "ELECTRONIC VISA"}
_CRITICAL = {
    "name",
    "passport_number",
    "birth",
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
        row = " ".join(unicodedata.normalize("NFKC", line).translate(_LATIN).split())
        row = re.sub(r"\b(no|tgl)\.(?=[a-z])", r"\1. ", row, flags=re.I)
        if row.upper() not in _GRANT_TITLES and row.upper() not in _TITLES:
            row = re.sub(r"(?<=[A-Za-z])[-‐‑–—_](?=[A-Za-z])", " ", row)
        if not row:
            continue
        if row.startswith(":") and rows:
            row = rows.pop() + " " + row
        if len(row) > _MAX_ROW:
            if _INDEX_TOKEN.search(row) or any(rx.search(row) for _, rx in _SIGNALS):
                return None
            continue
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


def single_visa_record(text: str, *, appendix: bool = False, legacy_partial: bool = False) -> bool:
    """Reject conflicting evidence on a page, including before OCR fallback."""
    if len(text) > _MAX_TEXT:
        return False
    rows = _evidence_rows(text)
    if rows is None:
        return False
    seen: set[str] = set()
    above: dict[str, tuple[bool, bool]] = {}
    titles = {_TITLES[r.upper()] for r in rows if r.upper() in _TITLES}
    grants = [i for i, row in enumerate(rows) if row.upper() in _GRANT_TITLES]
    if len(titles) > 1 or len(grants) > 1 or (appendix and (grants or titles)):
        return False
    # Native grants read the entire pre-Name letterhead, including cells
    # to the right of the salutation. Optical reads may see the title first
    # or last. Inspect their union, without using address rows as evidence.
    stop = next((i for i, r in enumerate(rows) if re.match(r"Name\s*:", r, re.I)), len(rows))
    if grants:
        optical = next(
            (
                i
                for i in range(grants[0] + 1, len(rows))
                if ":" in rows[i] or _caption_hits(rows[i], _VISA)
            ),
            len(rows),
        )
        stop = max(stop, optical)
    bare = 0
    in_address = False
    notes = False
    pending = ""
    for i, row in enumerate(rows):
        notes |= bool(re.match(r"DISCLAIMER\b", row, re.I))
        hits = _caption_hits(row, _SIGNALS)
        if row.upper() in _TITLES or row.upper() in _GRANT_TITLES:
            pending = ""
            continue
        prefix = row[: hits[0][0]] if hits else row
        if not legacy_partial and _wrapped_signal(pending, prefix):
            return False
        pending = row[hits[-1][1] :] if hits else row
        # Count each labelled index once, including when its value also
        # lies inside the heading. Keep other tokens on the same row.
        if hits:
            in_address = hits[-1][2] == "address"
        if _INDEX_TOKEN.fullmatch(row) and (appendix or (grants and i >= stop and not in_address)):
            return False
        tokens = list(_INDEX_TOKEN.finditer(row))
        if grants and i < stop:
            # A trailing address block or document number in an earlier
            # column cannot serve as the letterhead index.
            if (
                tokens
                and hits
                and not any(field in {"index", "visa_class"} for _, _, field in hits)
            ):
                return False
            bare += len(tokens)
        here: dict[str, tuple[bool, bool]] = {}
        for j, (start, end, field) in enumerate(hits):
            until = hits[j + 1][0] if j + 1 < len(hits) else len(row)
            if field in {"index", "visa_class"}:
                values = [m for m in tokens if end <= m.start() < until]
                if len(values) > 1:
                    return False
                if field == "visa_class" and values:
                    field = "index"
                if values and grants and i < stop:
                    bare -= 1
            if field not in _CRITICAL:
                continue
            if notes and field == "guarantor" and not row[end:].lstrip().startswith(":"):
                continue  # "Sponsor must report ..." is part of the conditions.
            if appendix:
                return False
            if field == "deadline_translation":
                field = "entry_deadline"
            label = row[start:end]
            translated = bool(_ID_LABEL.match(label))
            if j:
                prev, previous_end, key = hits[j - 1]
                if (
                    key == field
                    and not row[previous_end:start].strip(" /")
                    and translated != bool(_ID_LABEL.match(row[prev:previous_end]))
                ):
                    continue  # two labels for the same value on one row
            tail = row[end:until].strip()
            if (
                translated
                and field in above
                and not above[field][0]
                and ":" not in row
                and (not tail or (field == "name" and _translated_name(rows, i)))
            ):
                continue
            if field in above and above[field] == (True, True) and not translated:
                continue  # Indonesian captions above the English value row.
            here[field] = (translated, not tail and ":" not in row)
            key = "stay_expiry" if field == "other_expiry" else field
            if key in seen:
                return False
            seen.add(key)
        above = here
    if grants:
        if titles or seen & {"stay_expiry", "reentry_expiry", "reentry_number"}:
            return False
        if bare + int("index" in seen) > 1:
            return False
    # Unlabelled artwork may carry the only title of an ITK or IMK.
    # Only a positively titled residence permit has embedded re-entry.
    if not titles & {"ITAS", "ITAP"} and (
        {"stay_expiry", "reentry_expiry"} <= seen or {"permit_number", "reentry_number"} <= seen
    ):
        return False
    return True


def permit_details(page: str) -> dict[str, str | None]:
    """Optional fields end at their next printed caption, including another column."""
    sponsor = []
    address = []
    for line in page.splitlines():
        row = " ".join(line.split())
        if re.match(r"^DISCLAIMER\b", row, re.I):
            break
        hits = _caption_hits(row, _SIGNALS)
        for j, (_, stop, field) in enumerate(hits):
            if field not in {"guarantor", "address"}:
                continue
            end = hits[j + 1][0] if j + 1 < len(hits) else len(row)
            tail = row[stop:end].strip()
            if not tail:
                continue
            if tail.startswith(":"):
                value = tail[1:].strip()
                if field == "guarantor":
                    sponsor.append(value)
                else:
                    address.append(value)
            elif field == "address" and address and not j:
                address[-1] += " " + tail

    def complete(values: list[str], minimum: int, maximum: int) -> str | None:
        if len(values) == 1 and minimum <= len(values[0]) <= maximum and ":" not in values[0]:
            return values[0]
        return None

    return {"sponsor": complete(sponsor, 2, 255), "permit_address": complete(address, 6, 500)}


def _printed_index(value: str) -> str | None:
    value = re.sub(r"^([A-E]\d{1,2}[A-Z]?) (2[A-Z]\d{0,2})$", r"\1\2", value.upper())
    return value if re.fullmatch(r"[A-E][0-9][A-Z0-9]{0,14}", value) else None


def parse_visa(text: str, *, legacy_partial: bool = True) -> dict[str, Any] | None:
    # A legacy preview may still return partial fields from a wrapped
    # heading. Only scan_visa can corroborate a holder for a CRM write.
    if not single_visa_record(text, legacy_partial=legacy_partial):
        return None
    rows = _rows(text, stray=True)
    if re.search(
        r"RPTKA|RENCANA PENGGUNAAN TENAGA KERJA|TAHUN PAJAK|\bSPT\b", " ".join(rows), re.I
    ):
        return None
    # The legal notes at the foot of a permit repeat the captions inside sentences.
    notes = next((i for i, r in enumerate(rows) if re.match(r"DISCLAIMER\b", r, re.I)), len(rows))
    captions = rows[:notes]
    for i in range(len(captions) - 1):
        if re.fullmatch(
            r"(?:STAY|RE-ENTRY) PERMIT INDEX\s*:?", captions[i], re.I
        ) and _printed_index(captions[i + 1]):
            captions[i] += " " + captions[i + 1]
    scans = _scan(captions, _VISA)

    def slots(key: str) -> list[str]:
        # Count before validating. A second malformed or blank value must
        # never leave a single apparently valid identifier or date. A bare
        # translation below the English field has no delimiter or value.
        return [
            value
            for row, groups in zip(captions, scans, strict=True)
            for fields, value in groups
            if fields == {key} and (value or ":" in row or not _ID_LABEL.match(row))
        ]

    kinds = {_TITLES[r.upper()] for r in rows if r.upper() in _TITLES}
    entry = any(r.upper() in _GRANT_TITLES for r in captions)
    numbers = slots("permit_number")
    expires = slots("stay_expiry")
    if kinds == {"RE-ENTRY PERMIT"}:
        numbers += slots("reentry_number")
        expires += slots("reentry_expiry")
    if entry and (kinds or expires or slots("reentry_expiry")):
        return None
    number = _ident(numbers[0]) if len(numbers) == 1 else None
    expiry = _iso(expires[0]) if len(expires) == 1 else None
    issued = [_iso(v) for v in slots("issue_date")]
    if expiry:
        # The issue row "City, 11 December 2026" has no caption: it is printed under the legal
        # notes, where no other date is (a birth place and date is printed above them).
        issued += [_iso(m[1]) for r in rows[notes:] if (m := _PLACE_DATE.fullmatch(r))]
    issue = issued[0] if len(issued) == 1 else None
    issue, expiry = _plausible(issue, expiry)
    if not number or not (expiry or issue):
        return None  # the minimum, also asked of two readings by agree_visa
    indexes = slots("index")
    extra = {}
    if entry:
        # A printed entry deadline is never a grant of permission to stay.
        extra["permit_kind"] = "evisa"
        deadlines = [_iso(v) for v in slots("entry_deadline")]
        deadline = _one(deadlines)
        if deadlines:
            if len(deadlines) != 1 or not deadline or not issue or deadline < issue:
                return None
            extra["entry_deadline"] = deadline
        # A bare index belongs to the letterhead. Body rows (including
        # wrapped street and unit numbers) cannot supply the visa type.
        start = next(i for i, r in enumerate(captions) if r.upper() in _GRANT_TITLES)
        # Some grants print the code in the salutation immediately above
        # E-VISA. Vision may read the two columns in either order. Require
        # the independently captioned holder on that same line.
        names = slots("name")
        if len(names) == 2 and any(_translated_name(captions, i) for i in range(len(captions))):
            names = [" ".join(names)]
        if start and len(names) == 1 and names[0]:
            header = captions[start - 1]
            printed = re.search(r"\s([A-E]\d\d?[A-Z]?)$", header, re.I)
            if (
                printed
                and re.search(r"\bDear\b", header, re.I)
                and names[0].casefold() in header[: printed.start()].casefold()
                and any("DIREKTORAT JENDERAL IMIGRASI" in row.upper() for row in captions[:start])
            ):
                indexes.append(printed[1])
        for i in range(start + 1, len(captions)):
            if scans[i] or ":" in captions[i]:
                break
            if re.fullmatch(r"[A-E]\d\d?[A-Z]?", captions[i], re.I):
                indexes.append(captions[i])
    index = _printed_index(indexes[0]) if len(indexes) == 1 else None
    births = slots("birth")
    if births:
        birth = _iso(re.split(r" / |, ", births[0])[-1])
        if len(births) > 1 or (birth and issue and birth >= issue):
            return None
        if birth:
            extra["birth_date"] = birth
    passports = slots("passport_number")
    passport = (
        passports[0].upper()
        if len(passports) == 1 and re.fullmatch(r"(?=.*[0-9])[A-Za-z0-9]{5,12}", passports[0])
        else None
    )
    return {
        "visa_type": next(iter(kinds)) if len(kinds) == 1 else "" if kinds else index,
        **extra,
        "visa_index": index,
        "visa_number": number,
        "expiry_date": expiry,
        "issue_date": issue,
        "passport_number": passport,
    }


def scan_visa(text: str) -> dict[str, Any] | None:
    """Keep holder evidence internal until the two independent readings agree."""
    fields = parse_visa(text, legacy_partial=False)
    if fields is None:
        return None
    rows = _rows(text, stray=True)
    rows = rows[
        : next((i for i, r in enumerate(rows) if re.match(r"DISCLAIMER\b", r, re.I)), len(rows))
    ]
    scans = _scan(rows, _VISA)
    names = _values(scans, "name")
    if len(names) == 2 and any(_translated_name(rows, i) for i in range(len(rows))):
        names = [" ".join(names)]
    if not names and not any("name" in fs for groups in scans for fs, _ in groups):
        # Some permits print the holder between the title and the serial without
        # a caption. Never pick an arbitrary body row or a name from the address.
        for i in range(1, len(rows) - 1):
            if (
                rows[i - 1].upper() in _TITLES
                and not scans[i]
                and any(fs in ({"permit_number"}, {"reentry_number"}) for fs, _ in scans[i + 1])
            ):
                names.append(rows[i])
    if (
        len(names) == 1
        and 2 <= len(names[0]) <= 180
        and any(c.isalpha() for c in names[0])
        and all(c.isalpha() or c in " .,'-" for c in names[0])
    ):
        if any("birth" in keys for groups in scans for keys, _ in groups) and not fields.get(
            "birth_date"
        ):
            return None
        fields["_holder"] = hashlib.sha256(names[0].casefold().encode()).digest()
        details = permit_details(text)
        fields["_sponsor"] = details["sponsor"]
        if fields.get("permit_kind") != "evisa":
            fields["_address"] = details["permit_address"]
    return fields


def agree_visa(first: dict[str, Any], second: dict[str, Any] | None) -> dict[str, Any] | None:
    """The fields that two readings of the same page agree on, the others None; None when the
    number or both dates are not among them. One misread digit is a valid date, so a single
    reading is never trusted.

    The type alone may come from one reading: it is a title out of a closed list, not characters
    read one by one, and the text layer of a permit has no title. Two different titles give none.
    """
    second = second or {}
    both = {k: v if second.get(k) == v else None for k, v in first.items()}
    sponsor, address = both.pop("_sponsor", None), both.pop("_address", None)
    if both.pop("_holder", None):
        both["holder_corroborated"] = True
        if sponsor:
            both["sponsor"] = sponsor
        if address:
            both["permit_address"] = address
    if not both["visa_number"] or not (both["expiry_date"] or both["issue_date"]):
        return None
    if any(first.get(k) != second.get(k) for k in ("permit_kind", "entry_deadline", "birth_date")):
        return None
    types = {first["visa_type"], second["visa_type"]}
    titles = types & set(_TITLES.values())
    if titles or "" in types:  # "": one reading saw two titles
        both["visa_type"] = titles.pop() if len(titles) == 1 and "" not in types else None
        if both["visa_type"] is None:
            both["visa_index"] = None
    return both


# ---- Tax card (NPWP) and NIB ------------------------------------------------------------
# Only the two documents themselves. A receipt, a tax return or a letter that quotes the same
# number is not read: one of them can be the request to cancel it.
_DOTTED = r"[0-9]{2}\.[0-9]{3}\.[0-9]{3}\.[0-9]-[0-9]{3}\.[0-9]{3}"
_TAX_OFFICE = re.compile(r"\b(?:KANTOR PELAYANAN PAJAK|KPP)\b", re.I)
_CARD_NUMBER = re.compile(rf"((?:[0-9]{{4}} ){{3}}[0-9]{{4}}|{_DOTTED})(?: npwp\.?)?", re.I)
_TAX_HEAD = re.compile(r"DIREKTORAT JENDERAL PAJAK", re.I)  # the older card, number captioned
_OLD_NUMBER = re.compile(rf"NPWP ?: ?({_DOTTED})", re.I)
_NIB_NUMBER = re.compile(r"NOMOR INDUK BERUSAHA(?: \(NIB\))? ?: ?([0-9]{13})", re.I)
_NIB_NAME = re.compile(r"1 ?\. ?Nama Pelaku Usaha ?: ?(.+)", re.I)
# The caption whole up to its colon: on a tilted photo the second row of a long name lands inside.
_NIB_NEXT = re.compile(
    r"2 ?\. ?(?:Nomor Pokok Wajib Pajak(?: ?\(NPWP\))?|Alamat Kantor(?: Pusat)?) ?:", re.I
)


# What ends the holder's name on a tax card: a row that is only the next caption with its number,
# or one that starts as a street and has a number. On a tilted photo the last row of a long name
# joins the row under it, so any other row may hold a piece of the name and ends nothing.
_NAME_END = re.compile(r"NPWP16 ?: ?[0-9 ]{15,}|NIK ?: ?[A-Z0-9]+|(?:JALAN|JLN?)\b.*[0-9].*", re.I)
_LEGAL_FORMS = {"PT", "CV", "UD", "FIRMA", "YAYASAN", "KOPERASI", "PERKUMPULAN"}


def _name_parts(value: Any) -> tuple[str, list[str]]:
    """The legal form ("" when there is none) and the words of a name; accents, case and
    punctuation do not count. No words when it has letters of another script: dropping them would
    leave a different, shorter name."""
    folded = unicodedata.normalize("NFKD", fold_dotted_pt(str(value or "")))
    plain = "".join(c for c in folded if not unicodedata.combining(c)).upper()
    words = re.findall(r"[A-Z0-9]+", plain)
    if any(c.isalpha() and not c.isascii() for c in plain):
        return "", []
    for n in (0, -1):  # "PT. NAME" or "NAME, PT"
        if words and words[n] in _LEGAL_FORMS:
            return words.pop(n), words
    return "", words


def names_company(printed: Any, company: Any) -> bool:
    """The printed name is this company's: the same legal form and the same words in the same
    order. A name printed without its form may be a person's, so it is no company's."""
    form, words = _name_parts(printed)
    return bool(form and words) and (form, words) == _name_parts(company)


def parse_npwp(text: str) -> dict[str, Any] | None:
    """The number as printed under the tax office, and the whole name under it: up to three rows
    (a long name wraps), None when what ends it is not recognised, since its beginning alone can
    be the name of another company."""
    rows = _rows(text) if len(text) <= _MAX_TEXT else []
    hits = [
        (i, m[1])
        for i, (above, row) in enumerate(pairwise(rows), 1)
        for head, number in ((_TAX_OFFICE, _CARD_NUMBER), (_TAX_HEAD, _OLD_NUMBER))
        if head.search(above) and (m := number.fullmatch(row))
    ]
    if len(hits) != 1:
        return None
    i, number = hits[0]
    under = rows[i + 1 : i + 5]
    ends = [n for n, row in enumerate(under) if n and _NAME_END.fullmatch(row)]
    return {"npwp_number": number, "printed_name": " ".join(under[: ends[0]]) if ends else None}


def parse_nib(text: str) -> dict[str, Any] | None:
    """The 13 digits of the title row and the name of field 1, when field 2 is right under it."""
    rows = _rows(text) if len(text) <= _MAX_TEXT else []
    numbers = [m[1] for r in rows if (m := _NIB_NUMBER.fullmatch(r))]
    if len(numbers) != 1:
        return None
    names = [
        m[1]
        for r, under in pairwise(rows)
        if (m := _NIB_NAME.fullmatch(r)) and _NIB_NEXT.match(under)
    ]
    return {"nib_number": numbers[0], "printed_name": names[0] if len(names) == 1 else None}


def agree_named(first: dict[str, Any], second: dict[str, Any] | None) -> dict[str, Any] | None:
    """The number when two readings give the same one, with the name when they agree on it too (a
    photo or a scan has none: see _second_reading in pro_ocr)."""
    number = next(k for k in first if k != "printed_name")
    if not second or first[number] != second[number]:
        return None
    name = _name_parts(first["printed_name"])
    same = name[1] and name == _name_parts(second["printed_name"])
    return {**first, "printed_name": first["printed_name"] if same else None}
