"""Migration 490 (visa_types, the requirements of eight visas): text contract. The Postgres half is
``test_visa_types_requirement_lists_pg.py``, which imports the sections from here.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from backend.tests.db.test_visa_types_proved_fields_sql import MARKER, parse

PATH = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "490_visa_types_requirement_lists.sql"
)
TEXT = PATH.read_text(encoding="utf-8")
FORWARD_TEXT, ROLLBACK_TEXT = TEXT.split(MARKER)
FORWARD, ROLLBACK = parse(FORWARD_TEXT), parse(ROLLBACK_TEXT)
CODES = ["E29", "E31B", "E31C", "E31D", "E31E", "E31H", "E32C", "E35"]
#: the three lines production served on 2026-12-16 on each of the eight rows
PLACEHOLDER = [
    "Passport valid min 6 months",
    "Passport photo 4x6 red background",
    "Return/onward ticket",
]
#: the law and the official page give different amounts: the owner decides, nothing is written
AMOUNTS_IN_CONFLICT = ("E32A", "E32B", "E32D")


def _new(code: str) -> list[str]:
    return FORWARD[code]["set"]["requirements"]


def test_exactly_the_eight_rows_and_only_the_requirements():
    assert list(FORWARD) == list(ROLLBACK) == CODES
    for section in (FORWARD, ROLLBACK):
        for code, entry in section.items():
            assert set(entry["set"]) == {"requirements", "last_updated"}, code
            assert set(entry["guard"]) == {"requirements"}, code
    body = "\n".join(x for x in TEXT.splitlines() if not x.lstrip().startswith("--"))
    assert body.count("UPDATE visa_types") == 16
    plain = re.sub(r"'(?:[^']|'')*'", "''", body)
    assert not re.search(r"\b(OR|DELETE|DROP|TRUNCATE|INSERT|EXCEPTION)\b", plain)
    assert not any(
        c in plain for c in ("cost_", "processing_", "duration", "extensions", "total_stay")
    )
    assert not any(f"'{c}'" in body for c in AMOUNTS_IN_CONFLICT)


def test_the_guard_is_the_served_list_and_the_rollback_is_the_mirror():
    for code in CODES:
        assert FORWARD[code]["guard"]["requirements"] == PLACEHOLDER, code
        assert ROLLBACK[code]["set"]["requirements"] == PLACEHOLDER, code
        assert ROLLBACK[code]["guard"]["requirements"] == _new(code), code
        for section in (FORWARD, ROLLBACK):
            assert f"row {code} " in section[code]["raise"] and "skipped" in section[code]["raise"]


def test_no_placeholder_line_is_left_and_no_list_repeats_an_element():
    for code in CODES:
        low = [x.lower() for x in _new(code)]
        assert len(set(low)) == len(low) >= 7, code
        assert not any("4x6" in x or "ticket" in x or "tiket" in x for x in low), code
        assert all(x.strip() == x and x for x in _new(code)), code


def test_every_list_asks_passport_means_and_photo_and_what_is_proper_to_the_visa():
    proper = {
        "E29": "penelitian ilmiah",
        "E31B": "Akta perkawinan atau buku nikah",
        "E31C": "Kartu keluarga ayah atau ibu",
        "E31D": "Kartu keluarga ayah atau ibu",
        "E31E": "Akta kelahiran",
        "E31H": "Akta kelahiran anak",
        "E32C": "pernah menjadi warga negara Indonesia",
        "E35": "Sertifikat pendidikan",
    }
    for code, words in proper.items():
        text = "\n".join(_new(code))
        assert words in text, code
        for common in ("Paspor kebangsaan", "biaya hidup", "asfoto berwarna terbaru"):
            assert common in text, (code, common)


def test_a_visa_that_replaces_the_permit_is_one_element_with_it_never_one_more_paper():
    for code, who in (
        ("E31B", "suami atau istri"),
        ("E31E", "ayah dan/atau ibu"),
        ("E31H", "anak"),
    ):
        hits = [x for x in _new(code) if "Visa tinggal terbatas" in x]
        assert len(hits) == 1, code
        assert hits[0].startswith("Izin Tinggal Terbatas atau Izin Tinggal Tetap"), code
        assert f"dapat digantikan dengan Visa tinggal terbatas {who}" in hits[0], code
    former = [x for x in _new("E32C") if "warga negara Indonesia" in x]
    assert len(former) == 1 and "salah satu dari: " in former[0] and "; atau " in former[0]


def test_no_amount_of_a_guarantee_and_no_processing_time_is_written():
    for code in CODES:
        for item in _new(code):
            assert re.findall(r"[$]\s?[0-9.]+", item) in ([], ["$2000"]), (code, item)
            assert not re.search(r"hari kerja|working day|processing", item, re.I), (code, item)


# First 48 bits of the SHA-256 of each list as it was reviewed next to its sources on 2026-12-16.
REVIEWED = {
    "E29": 15146902576103,
    "E31B": 107233159993630,
    "E31C": 234845822795113,
    "E31D": 19703700103302,
    "E31E": 172423415610557,
    "E31H": 273333239643966,
    "E32C": 171210018485536,
    "E35": 130418508916695,
}


def test_every_list_is_the_reviewed_one():
    found = {
        c: int.from_bytes(hashlib.sha256("\n".join(_new(c)).encode()).digest()[:6], "big")
        for c in CODES
    }
    assert found == REVIEWED
