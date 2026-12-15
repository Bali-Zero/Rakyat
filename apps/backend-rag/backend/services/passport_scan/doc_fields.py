"""Deterministic label reading of a visa, NPWP or NIB page from Apple Vision rows.

Input is `apple_vision_ocr.group_rows` text (one visual row per line). No model: a field is read
only next to its printed label, and two different values for one field leave that field None.
Nothing read here is ever logged.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from typing import Any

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
_DATE = r"(\d{1,2}[/.-]\d{1,2}[/.-]\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]+\.?\s+\d{4})"
_TOKEN = r"([A-Z0-9][A-Z0-9./-]{4,39})"
_GAP = r"[^:\d]{0,50}?:\s*"  # an optional translated caption between the label and its colon


def _iso(raw: str) -> str | None:
    raw = raw.strip()
    try:
        if m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", raw):
            return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
        if m := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", raw):
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        m = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]+)\.?\s+(\d{4})", raw)
        if m and m[2].lower() in _MONTHS:
            return date(int(m[3]), _MONTHS[m[2].lower()], int(m[1])).isoformat()
    except ValueError:
        return None
    return None


def _rows(text: str) -> list[str]:
    """Normalised non-empty rows; a row that starts with ':' continues the row above it."""
    rows: list[str] = []
    for line in text.splitlines():
        line = " ".join(unicodedata.normalize("NFC", line).split())
        if not line:
            continue
        if line.startswith(":") and rows:
            rows[-1] += " " + line
        else:
            rows.append(line)
    return rows


def _find(rows: list[str], pattern: str, flags: int = re.I) -> list[str]:
    return [m[1].strip() for row in rows for m in re.finditer(pattern, row, flags)]


def _one(values: list[str | None]) -> str | None:
    """The single distinct value, else None (nothing read, or two different readings)."""
    found = {v.upper(): v for v in values if v}
    return next(iter(found.values())) if len(found) == 1 else None


def _isos(rows: list[str], pattern: str) -> str | None:
    return _one([_iso(v) for v in _find(rows, pattern)])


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
_NEXT_LABEL = r"\s+(?:PASSPORT|PERMIT|STAY|GUARANTOR|DATE|PLACE|NATIONALITY|SEX|VISA|NOMOR)\b"
_EXPIRY = (
    r"(?:STAY\s*/\s*MULTIPLE\s+(?:ENTRIES|RE-?ENTRY)\s+PERMIT\s+EXPIRY"
    r"|(?<!ENTRY )(?<!ENTRIES )PERMIT\s+EXPIRY)"
)


def _holder(rows: list[str]) -> str | None:
    labelled = [
        re.split(_NEXT_LABEL, m, maxsplit=1, flags=re.I)[0].strip()
        for m in _find(
            rows,
            r"(?<![A-Z] )(?<!GUARANTOR )(?<!SPONSOR )\b(?:FULL\s+)?NAME\b[^:\d]{0,30}?:\s*([A-Za-z][A-Za-z .'-]{1,80})",
        )
    ]
    if labelled:
        return _one(labelled)
    first = next((i for i, r in enumerate(rows) if re.search(r"PERMIT\s+NUMBER", r, re.I)), 0)
    above = rows[first - 1] if first else ""
    ok = re.fullmatch(r"[A-Z][A-Z '.,-]{2,80}", above) and not _NOT_A_NAME.search(above)
    return above if ok else None


def _plausible(issue: str | None, expiry: str | None) -> tuple[str | None, str | None]:
    """Issue not in the future; a pair must read issue < expiry <= issue + 11 years, else neither."""
    i = date.fromisoformat(issue) if issue else None
    e = date.fromisoformat(expiry) if expiry else None
    if i and i > date.today():
        i = None
    if i and e and not (i < e <= i + timedelta(days=366 * 11)):
        return None, None
    return (i.isoformat() if i else None), (e.isoformat() if e else None)


def parse_visa(text: str) -> dict[str, Any] | None:
    rows = _rows(text)
    blob = " ".join(rows).upper()
    if re.search(r"RPTKA|RENCANA PENGGUNAAN TENAGA KERJA|TAHUN PAJAK|\bSPT\b", blob):
        return None
    number = _one(
        _find(rows, r"(?:(?:STAY|RE-ENTRY)\s+)?PERMIT\s+NUMBER" + _GAP + _TOKEN)
        + _find(rows, r"VISA\s+(?:NO\.?|NUMBER)" + _GAP + _TOKEN)
    )
    expiry = _isos(rows, _EXPIRY + _GAP + _DATE)
    issue = _one(
        [
            _iso(v)
            for v in _find(rows, r"^[^:,\d]{2,40},\s*(\d{1,2}\s+[A-Za-z]+\s+\d{4})$")
            + _find(rows, r"(?:DATE\s+OF\s+ISSUE|ISSUE\s+DATE)" + _GAP + _DATE)
        ]
    )
    issue, expiry = _plausible(issue, expiry)
    if not number or not (expiry or issue):
        return None
    kinds = {_TITLES[r.upper()] for r in rows if r.upper() in _TITLES}
    index = _one(_find(rows, r"\bINDEX\b(?:\s*:)?\s*([A-Z0-9]{1,16}(?: [A-Z0-9]{1,8})?)$"))
    sponsor = _one(_find(rows, r"GUARANTOR(?:\s+PENJAMIN)?\s*:\s*(.+)$"))
    return {
        "visa_type": next(iter(kinds)) if len(kinds) == 1 else None if kinds else index,
        "visa_number": number.upper(),
        "expiry_date": expiry,
        "issue_date": issue,
        "full_name": _holder(rows),
        "sponsor": None if sponsor in (None, "-") else sponsor,
        "passport_number": _one(
            [
                v.upper()
                for v in _find(rows, r"PASSPORT\s+(?:NUMBER|NO\.?)" + _GAP + r"([A-Z0-9]{5,12})\b")
            ]
        ),
    }


_NPWP_NUMBER = re.compile(r"(?<!\d)\d(?:[ .\-]?\d){14,15}(?![ .\-]?\d)")
_STOP = re.compile(r"KPP|KANTOR PELAYANAN|TANGGAL|TERDAFTAR|NPWP|^[\d .\-]+$", re.I)


def parse_npwp(text: str) -> dict[str, Any] | None:
    rows = _rows(text)
    blob = " ".join(rows).upper()
    if re.search(r"TAHUN PAJAK|\bSPT\b|PERIODE PEMBUKUAN", blob):
        return None
    if not re.search(r"KANTOR PELAYANAN PAJAK|\bKPP\b|\bNPWP\b", blob):
        return None
    numbers = {re.sub(r"\D", "", m[0]) for r in rows for m in _NPWP_NUMBER.finditer(r)}
    if len(numbers) != 1 or len(next(iter(numbers))) not in (15, 16):
        return None
    start = next(i for i, r in enumerate(rows) if _NPWP_NUMBER.search(r))
    name = _one(_find(rows, r"^NAMA(?:\s+WAJIB\s+PAJAK)?\s*:\s*(.+)$"))
    nxt = rows[start + 1] if start + 1 < len(rows) else ""
    if name is None and not any(re.match(r"NAMA\b", r, re.I) for r in rows):
        name = (
            nxt
            if re.fullmatch(r"[A-Za-z][A-Za-z .'-]{2,80}", nxt) and not _STOP.search(nxt)
            else None
        )
    label = next((i for i, r in enumerate(rows) if re.match(r"ALAMAT\s*:", r, re.I)), None)
    first = (label, 1) if label is not None else (start + 2, 0)
    parts = (
        [re.sub(r"^ALAMAT\s*:\s*", "", rows[first[0]], flags=re.I)] if first[0] < len(rows) else []
    )
    for r in rows[first[0] + 1 : first[0] + 3]:
        if _STOP.search(r) or ":" in r:
            break
        parts.append(r)
    if label is None and parts and _STOP.search(parts[0]):
        parts = []
    address = " ".join(p for p in parts if p) or None
    kpp = _one(_find(rows, r"^(KPP\s+.+)$") + _find(rows, r"KANTOR PELAYANAN PAJAK\s*:\s*(.+)$"))
    cities = [
        m[1]
        for seg in (address or "").split(",")
        if (m := re.fullmatch(r"\s*(?:KOTA|KAB\.?|KABUPATEN)\s+(.+?)\s*", seg, re.I))
    ]
    return {
        "npwp_number": next(iter(numbers)),
        "full_name": name,
        "address": address,
        "kpp_name": kpp,
        "registration_date": _isos(rows, r"TANGGAL\s+TERDAFTAR\s*:?\s*" + _DATE),
        "city": cities[0].title() if len(cities) == 1 else None,
    }


def parse_nib(text: str) -> dict[str, Any] | None:
    rows = _rows(text)
    number = _one(_find(rows, r"NOMOR\s+INDUK\s+BERUSAHA[^:\d]{0,15}:?\s*(\d{13})(?!\d)"))
    if number is None:
        return None
    codes = list(
        dict.fromkeys(
            c
            for r in rows
            if re.search(r"KBLI", r, re.I)
            for c in re.findall(r"(?<!\d)\d{5}(?!\d)", r)
        )
    )
    return {
        "nib_number": number,
        "company_name": _one(_find(rows, r"(?:\d+\.\s*)?NAMA\s+PELAKU\s+USAHA\s*:\s*(.+)$")),
        "kbli_codes": codes,
        "address": _one(_find(rows, r"ALAMAT\s+KANTOR\s*:\s*(.+)$")),
        "issue_date": _isos(rows, r"DITERBITKAN\s+DI\s+[A-Za-z .]+,?\s*TANGGAL\s*:?\s*" + _DATE),
    }
