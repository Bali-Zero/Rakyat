"""Deterministic label reading of a visa or stay permit page from Apple Vision rows.

Input is `apple_vision_ocr.group_rows` text (one visual row per line). No model. A row is cut at
its printed captions (English and Indonesian, the fields we never return included) and a value is
the text between a caption and the next one, accepted only when the WHOLE segment has the shape of
its field. Captions that touch with only spaces, "/" or ":" between them are one field when they
translate each other, otherwise the row is ambiguous and the value goes to none of them. Two
different values for one field leave that field None. Nothing read here is ever logged.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from typing import Any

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


def _text(value: str) -> str | None:
    ok = 1 <= len(value) <= 200 and ":" not in value and re.search(r"[^\W_]", value)
    return value if ok else None


def _person(value: str) -> str | None:
    return value if re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,80}", value) else None


def _rows(text: str) -> list[str]:
    """Normalised non-empty rows; a row that starts with ':' continues the row above it. A row
    over _MAX_ROW characters is ignored."""
    rows: list[str] = []
    for line in text.splitlines():
        line = " ".join(unicodedata.normalize("NFC", line).translate(_LATIN).split())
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


def _groups(row: str, table: list[tuple[str, re.Pattern[str]]]) -> list[Group]:
    """(fields, value) per caption group of the row; touching captions of different fields
    are one ambiguous group (several fields)."""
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


def _continues(scans: list[list[Group]], i: int) -> bool:
    """True when row i can be the value of a caption printed alone on the row above it. A caption
    row that only translates the field read just before it is not waiting for a value."""
    if not i or not scans[i - 1] or scans[i - 1][-1][1]:
        return False
    waiting = scans[i - 1][-1][0]
    return i < 2 or not any(fields & waiting and v for fields, v in scans[i - 2])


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
        "place of birth",
        "tempat / tanggal lahir",
        "tanggal lahir",
        "tempat lahir",
    ],
    "nationality": ["nationality", "kewarganegaraan"],
    "gender": ["sex", "gender", "jenis kelamin"],
    "address": ["address", "alamat"],
    "occupation": ["occupation", "pekerjaan"],
    "activity": ["activity", "kegiatan"],
    "reference": ["reference number", "reference no", "nomor referensi", "telex number"],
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
    "VISIT STAY PERMIT": "ITK",
    "IZIN TINGGAL KUNJUNGAN": "ITK",
    "RE-ENTRY PERMIT": "IMK",
    "MULTIPLE RE-ENTRY PERMIT": "IMK",
    "IZIN MASUK KEMBALI": "IMK",
    "PERMANENT STAY PERMIT": "ITAP",
    "IZIN TINGGAL TETAP": "ITAP",
}
_NOT_A_NAME = re.compile(
    r"PERMIT|IZIN|REPUBLIC|REPUBLIK|INDONESIA|IMMIGRATION|IMIGRASI|DIRECTORATE|DIREKTORAT"
    r"|KEMENTERIAN|MINISTRY|ITAS|VISA|ELECTRONIC|ELEKTRONIK|LIMITED|VISIT|NAME|NAMA",
    re.I,
)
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


def _holder(rows: list[str], scans: list[list[Group]]) -> str | None:
    """The holder's name: under a name caption, else alone on the row above the permit number.
    Only what is printed before the first guarantor caption counts: any later name may be theirs."""
    names: list[str] = []
    number_row = None
    for i, groups in enumerate(scans):
        for fields, v in groups:
            if "guarantor" in fields:
                break
            if fields == {"name"} and v:
                names.append(v)
            if number_row is None and "permit_number" in fields:
                number_row = i
        else:
            continue
        break
    if names:
        return _one([_person(v) for v in names])
    if not number_row or scans[number_row - 1] or _continues(scans, number_row - 1):
        return None
    above = rows[number_row - 1]
    ok = re.fullmatch(r"[A-Z][A-Z '.,-]{2,80}", above) and not _NOT_A_NAME.search(above)
    return above if ok else None


def parse_visa(text: str) -> dict[str, Any] | None:
    if len(text) > _MAX_TEXT:
        return None
    rows = _rows(text)
    if re.search(
        r"RPTKA|RENCANA PENGGUNAAN TENAGA KERJA|TAHUN PAJAK|\bSPT\b", " ".join(rows), re.I
    ):
        return None
    # The legal notes at the foot of a permit repeat the captions inside sentences.
    notes = next((i for i, r in enumerate(rows) if re.match(r"DISCLAIMER\b", r, re.I)), len(rows))
    scans = _scan(rows[:notes], _VISA)
    number = _one([_ident(v) for v in _values(scans, "permit_number")])
    expiry = _one([_iso(v) for v in _values(scans, "stay_expiry")])
    issued = [_iso(v) for v in _values(scans, "issue_date")]
    if expiry:
        # The issue row "City, 11 December 2026" has no caption: it is printed under the legal
        # notes, where no other date is (a birth place and date is printed above them).
        issued += [_iso(m[1]) for r in rows[notes:] if (m := _PLACE_DATE.fullmatch(r))]
    issue = _one(issued)
    issue, expiry = _plausible(issue, expiry)
    if not number or not (expiry or issue):
        return None
    kinds = {_TITLES[r.upper()] for r in rows if r.upper() in _TITLES}
    index = _one(
        [
            v.upper() if re.fullmatch(r"[A-Za-z0-9]{1,16}( [A-Za-z0-9]{1,8})?", v) else None
            for v in _values(scans, "index")
        ]
    )
    # "Penjamin" closing the value is the Indonesian caption printed under it, read on one row.
    sponsors = [v for v in _values(scans, "guarantor") if not v.endswith("Penjamin")]
    sponsor = _one([_text(v) for v in sponsors])
    return {
        "visa_type": next(iter(kinds)) if len(kinds) == 1 else None if kinds else index,
        "visa_number": number,
        "expiry_date": expiry,
        "issue_date": issue,
        "full_name": _holder(rows, scans),
        "sponsor": None if sponsor in (None, "-") else sponsor,
        "passport_number": _one(
            [
                v.upper() if re.fullmatch(r"(?=.*[0-9])[A-Za-z0-9]{5,12}", v) else None
                for v in _values(scans, "passport_number")
            ]
        ),
    }
