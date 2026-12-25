"""Migration 502 (visa_types, E35A lists the documents of the official page): text contract.

The Postgres half is ``test_visa_types_e35a_requirements_pg.py``, which imports the sections from here.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from backend.tests.db.test_visa_types_proved_fields_sql import MARKER, parse

PATH = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "502_visa_types_e35a_requirements.sql"
)
TEXT = PATH.read_text(encoding="utf-8")
FORWARD_TEXT, ROLLBACK_TEXT = TEXT.split(MARKER)
FORWARD, ROLLBACK = parse(FORWARD_TEXT), parse(ROLLBACK_TEXT)

#: the stored list, read from the public route on 2026-12-25
OLD = [
    "Passport valid min 6 months",
    "Passport photo 4x6 red background",
    "Return/onward ticket",
]
#: the words of the official page, in its order
NEW = [
    "Surat penjaminan dari Penjamin",
    "Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis",
    "Rekening koran pribadi dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang "
    "setara dalam kurun waktu 3 bulan terakhir (termasuk nama, tanggal periode, dan saldo rekening)",
    "Pasfoto berwarna terbaru (setahun terakhir)",
    "Daftar riwayat hidup",
    "Riwayat perjalanan (itinerary)",
    "Persyaratan khusus: Surat rekomendasi dari Badan Imigrasi di negara yang bekerja sama",
    "Persyaratan khusus: Sertifikat pendidikan dari perguruan tinggi atau lembaga pendidikan sederajat bagi yang "
    "telah lulus, atau surat keterangan sebagai mahasiswa aktif perguruan tinggi sekurang-kurangnya 2 (dua) tahun "
    "yang dilengkapi dengan kartu tanda mahasiswa dari perguruan tinggi di negara yang bersangkutan",
]
SOURCE_WORDS = (
    "https://www.imigrasi.go.id/id/detail-visa/e35-visa-kemudahan-bekerja-saat-berlibur, read on 2026-12-24.",
    'The page carries the name E35, but says "paling lama 6 (enam) bulan sesuai dengan perjanjian antara '
    'Indonesia dengan Australia"',
    "the decree M.IP-08.GR.01.01 (pages 79-80) uses for E35A.",
)


def _update(mode, old, new, which):
    def array(values):
        return "ARRAY[" + ", ".join(f"'{v}'" for v in values) + "]::text[]"

    return (
        "DO $$\nDECLARE\n    n integer;\n    total integer := 0;\nBEGIN\n"
        f"    UPDATE visa_types SET\n        requirements = {array(new)},\n        last_updated = now()\n"
        f"    WHERE code = 'E35A'\n      AND requirements IS NOT DISTINCT FROM {array(old)};\n"
        "    GET DIAGNOSTICS n = ROW_COUNT;\n    IF n = 0 THEN\n"
        f"        RAISE NOTICE '502 {mode}: row E35A (id 283 in production) skipped: it is missing or does not "
        f"hold the expected {which} values';\n    END IF;\n    total := total + n;\n"
        f"    RAISE NOTICE '502 {mode}: % of 1 rows changed', total;\nEND\n$$;\n"
    )


def _code_of(section):
    return "".join(
        x
        for x in section.splitlines(keepends=True)
        if x.strip() and not x.lstrip().startswith("--")
    )


def _words(section):
    return " ".join(x.strip().removeprefix("--").strip() for x in section.splitlines())


def test_number_is_502_and_there_is_one_rollback_section():
    assert PATH.name.startswith("502_")
    assert TEXT.count("-- === ROLLBACK ===") == 1


def test_one_row_one_column_with_the_old_and_the_new_list_and_the_mirror():
    assert list(FORWARD) == list(ROLLBACK) == ["E35A"]
    for section, old, new in ((FORWARD, OLD, NEW), (ROLLBACK, NEW, OLD)):
        entry = section["E35A"]
        assert entry["guard"] == {"requirements": old}
        assert entry["set"] == {"requirements": new, "last_updated": "now()"}


@pytest.mark.parametrize(
    ("section", "mode", "old", "new", "which"),
    [(FORWARD_TEXT, "forward", OLD, NEW, "old"), (ROLLBACK_TEXT, "rollback", NEW, OLD, "new")],
)
def test_every_statement_is_one_of_the_expected_ones(section, mode, old, new, which):
    """No other column, row or statement: no DELETE, DROP, INSERT or RAISE EXCEPTION can hide."""
    frame = (
        "SET lock_timeout = '5s';\nSET statement_timeout = '60s';\n" if mode == "forward" else ""
    )
    assert _code_of(section) == frame + _update(mode, old, new, which)
    assert not re.search(r"\b(DELETE|DROP|TRUNCATE|INSERT|EXCEPTION)\b", _code_of(section))


def test_the_page_stands_above_the_update_and_in_the_header():
    above = _words(FORWARD_TEXT.split("    -- E35A (id 283)")[1].split("    UPDATE")[0])
    for words in SOURCE_WORDS:
        assert words in above, words
    head = _words(TEXT.split("SET lock_timeout")[0])
    assert f"SOURCE: {SOURCE_WORDS[0].split(',')[0]}, read on 2026-12-24." in head
    assert "NOT HERE:" in head and "the row E35;" in head
    assert "EXPECTED: 1 row changed on the first run, 0 on the second." in head


def test_the_public_route_serves_requirements_of_e35a_as_stored():
    from backend.app.routers import knowledge_visa as route

    assert "requirements" not in route._SHEET_LIST_FIELDS.get("E35A", frozenset())


def test_the_comments_stay_within_the_width_of_494():
    assert max(len(x) for x in TEXT.splitlines() if x.lstrip().startswith("--")) <= 140
