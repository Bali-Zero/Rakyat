"""Migration 497 (visa_types, the pay that the decree allows, with its limit in the same sentence): text contract.

The Postgres half is ``test_visa_types_pay_of_the_decree_pg.py``, which imports the sections from here.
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
    / "497_visa_types_pay_of_the_decree.sql"
)
TEXT = PATH.read_text(encoding="utf-8")
FORWARD_TEXT, ROLLBACK_TEXT = TEXT.split(MARKER)

FORWARD, ROLLBACK = parse(FORWARD_TEXT), parse(ROLLBACK_TEXT)

#: the stored allowed_activities of the eight rows, read in production on 2026-12-16 at 23:57
OLD = {
    "C7B": ["Kru pertunjukan musik", "Teknisi, roadie, crew produksi", "Maksimal 30 hari"],
    "C7C": [
        "Memperlihatkan, menampilkan, atau mempertunjukkan (perform) suatu keterampilan atau keahlian",
        "Berwisata serta mengunjungi teman dan keluarga",
        "Maksimal 30 hari",
    ],
    "C8": ["Sports activities in Indonesia", "Competitions and tournaments", "Training camps"],
    "C8A": [
        "Taking part in non-commercial sports activities as an athlete: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization",
        "Tourism and visiting friends and family",
    ],
    "C8B": [
        "Taking part in non-commercial sports activities as an official: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization",
        "Tourism and visiting friends and family",
    ],
    "D8": [
        "Taking part in sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization",
        "Tourism, purchasing goods and visiting friends and family",
    ],
    "E35": [
        "Bekerja dan berlibur di Indonesia",
        "Program Working Holiday untuk negara tertentu",
        "Usia 18-30 tahun",
    ],
    "E35A": [
        "Melakukan liburan dan dapat melakukan pekerjaan tertentu dalam kurun waktu paling lama 6 (enam) bulan sesuai dengan perjanjian antara Indonesia dengan Australia dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia",
        "Program Working Holiday untuk negara tertentu",
        "Usia 18-30 tahun",
    ],
}

F1 = (
    "Diperkenankan menerima imbalan atau fasilitas atas kegiatan yang dilakukan, tetapi dilarang bekerja "
    "dalam hubungan kerja dengan perorangan atau korporasi di Indonesia"
)
F2 = (
    "May receive payment or facilities for the activity carried out, but must not work in an employment "
    "relationship with a person or company in Indonesia"
)
HAK1 = (
    "Melakukan liburan dan dapat melakukan pekerjaan tertentu selama waktu tertentu sesuai dengan perjanjian "
    "antara Indonesia dengan negara lain dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak "
    "dengan perorangan atau korporasi di Indonesia"
)
HAK2 = (
    "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga "
    "dan teman"
)
HAK3 = (
    "Membawa keluarga untuk tinggal di Indonesia sepanjang memenuhi ketentuan peraturan perundang-undangan di "
    "bidang keimigrasian"
)
HAK5 = (
    "Menerima upah atas pekerjaan tertentu selama waktu tertentu sesuai dengan perjanjian antara Indonesia "
    "dengan negara lain dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan "
    "perorangan atau korporasi di Indonesia"
)
HAK4_E35A = (
    "Menerima upah atas pekerjaan tertentu dalam kurun waktu paling lama 6 (enam) bulan sesuai dengan "
    "perjanjian antara Indonesia dengan Australia dan ketentuan peraturan perundang-undangan yang tidak "
    "terikat kontrak dengan perorangan atau korporasi di Indonesia"
)

NEW = {
    "C7B": [*OLD["C7B"], F1],
    "C7C": [*OLD["C7C"], F1],
    "C8": [*OLD["C8"], F2],
    "C8A": [*OLD["C8A"], F2],
    "C8B": [*OLD["C8B"], F2],
    "D8": [*OLD["D8"], F2],
    "E35": [HAK1, *OLD["E35"][1:], HAK2, HAK3, HAK5],
    "E35A": [*OLD["E35A"], HAK2, HAK3, HAK4_E35A],
}
IDS = {
    "C7B": 204,
    "C7C": 205,
    "C8": 206,
    "C8A": 207,
    "C8B": 208,
    "D8": 222,
    "E35": 282,
    "E35A": 283,
}
PAGES = {
    "C7B": "16-17",
    "C7C": "17",
    "C8": "18",
    "C8A": "18",
    "C8B": "19",
    "D8": "33",
    "E35": "78-79",
    "E35A": "79-80",
}
#: the words of the decree that must stand in the quote above each UPDATE
DECREE_WORDS = {
    "C7B": (
        "Menerima imbalan atau fasilitas atas kegiatan yang dilakukan",
        "Bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia",
    ),
    "E35": (
        "Melakukan liburan dan dapat melakukan pekerjaan tertentu selama waktu tertentu sesuai dengan perjanjian "
        "antara Indonesia dengan negara lain dan ketentuan peraturan perundang-undangan",
        HAK1,
        HAK2,
        HAK3,
        HAK5,
    ),
    "E35A": (HAK2, HAK3, HAK4_E35A),
}
for _code in ("C7C", "C8", "C8A", "C8B", "D8"):
    DECREE_WORDS[_code] = DECREE_WORDS["C7B"]

PAY = re.compile(r"imbalan|upah|payment|facilities|fasilitas|\bpaid\b|\bwages?\b|\bsalary\b", re.I)
WORK = re.compile(r"bekerja|pekerjaan|\bwork\b|\bworking\b", re.I)
#: the limit that must stand in the same entry as the pay (or the work)
BAN_ID = re.compile(
    r"dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia"
)
BAN_EN = re.compile(
    r"must not work in an employment relationship with a person or company in Indonesia"
)
TERIKAT = re.compile(
    r"sesuai dengan perjanjian antara Indonesia dengan .+ dan ketentuan peraturan perundang-undangan "
    r"yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia"
)


def _above(code):
    above = (
        FORWARD_TEXT.split(f"    -- {code} (id ")[1]
        .split("\n", 1)[1]
        .split("    UPDATE visa_types SET")[0]
    )
    return " ".join(x.strip().removeprefix("--").strip() for x in above.splitlines())


def _added(code):
    return [x for x in NEW[code] if x not in OLD[code]]


def test_number_is_497_and_there_is_one_rollback_section():
    assert PATH.name.startswith("497_")
    assert TEXT.count("-- === ROLLBACK ===") == 1


def test_the_stored_and_the_new_values_are_the_reviewed_ones():
    assert list(FORWARD) == list(NEW) == list(OLD)
    for code, entry in FORWARD.items():
        assert entry["guard"] == {"allowed_activities": OLD[code]}, code
        assert {c: v for c, v in entry["set"].items() if c != "last_updated"} == {
            "allowed_activities": NEW[code]
        }, code


def test_8_rows_one_column_and_no_other_one():
    assert len(FORWARD) == 8 == len(ROLLBACK)
    body = "\n".join(x for x in TEXT.splitlines() if not x.lstrip().startswith("--"))
    assert body.count("UPDATE visa_types") == 16
    assert not re.search(r"restrictions|benefits|requirements|\bname\b", body)
    plain = re.sub(r"'(?:[^']|'')*'", "''", body)
    assert not re.search(r"\b(OR|DELETE|DROP|TRUNCATE|INSERT|EXCEPTION)\b", plain)
    assert not any(
        c in plain for c in ("cost_", "processing_", "duration", "extensions", "total_stay")
    )
    head = TEXT.split("SET lock_timeout")[0]
    assert "allowed_activities alone, on 8 rows" in head
    assert "EXPECTED: 8 rows changed on the first run, 0 on the second." in head
    for section in (FORWARD, ROLLBACK):
        for entry in section.values():
            assert set(entry["set"]) == {"allowed_activities", "last_updated"}
            assert set(entry["guard"]) == {"allowed_activities"}


_TEXT = r"'(?:[^']|'')*'"
_VALUE = rf"(?:ARRAY\[{_TEXT}(?:, {_TEXT})*\]::text\[\]|{_TEXT})"
_BLOCK = re.compile(
    rf"    UPDATE visa_types SET\n        allowed_activities = {_VALUE},\n        last_updated = now\(\)\n"
    rf"    WHERE code = '(?P<code>\w+)'\n      AND allowed_activities IS NOT DISTINCT FROM {_VALUE};\n"
    rf"    GET DIAGNOSTICS n = ROW_COUNT;\n    IF n = 0 THEN\n        RAISE NOTICE {_TEXT};\n    END IF;\n"
    r"    total := total \+ n;\n"
)
_FRAME = (
    "DO $$\nDECLARE\n    n integer;\n    total integer := 0;\nBEGIN\n"
    "    RAISE NOTICE '497 {mode}: % of 8 rows changed', total;\nEND\n$$;\n"
)


@pytest.mark.parametrize(
    ("section", "mode"), [(FORWARD_TEXT, "forward"), (ROLLBACK_TEXT, "rollback")]
)
def test_the_file_holds_the_8_updates_and_nothing_else(section, mode):
    """Every character that is not a comment belongs to a block of the one allowed shape, or to the fixed frame."""
    code = "".join(
        x
        for x in section.splitlines(keepends=True)
        if x.strip() and not x.lstrip().startswith("--")
    )
    blocks = list(_BLOCK.finditer(code))
    assert [m["code"] for m in blocks] == list(NEW)
    frame = _FRAME.format(mode=mode)
    if mode == "forward":
        frame = "SET lock_timeout = '5s';\nSET statement_timeout = '60s';\n" + frame
    assert _BLOCK.sub("", code) == frame


def test_the_rollback_is_the_mirror_and_every_row_says_when_it_is_skipped():
    assert list(ROLLBACK) == list(FORWARD)
    for code, entry in FORWARD.items():
        assert ROLLBACK[code]["guard"] == {"allowed_activities": NEW[code]}, code
        assert ROLLBACK[code]["set"]["allowed_activities"] == OLD[code], code
        for section in (entry, ROLLBACK[code]):
            assert f"row {code} " in section["raise"] and "skipped" in section["raise"]


def test_the_old_entries_stay_in_their_order_except_the_first_of_e35():
    for code in NEW:
        new = FORWARD[code]["set"]["allowed_activities"]
        old = FORWARD[code]["guard"]["allowed_activities"]
        assert len(set(new)) == len(new), code
        if code == "E35":
            assert old[0] == "Bekerja dan berlibur di Indonesia" and new[0] == HAK1
            assert new[1 : len(old)] == old[1:] and "Bekerja dan berlibur di Indonesia" not in new
        else:
            assert new[: len(old)] == old and len(new) > len(old), code
    assert [len(_added(c)) for c in NEW] == [1, 1, 1, 1, 1, 1, 4, 3]


def test_pay_is_never_in_an_entry_without_its_limit():
    for code in NEW:
        for text in FORWARD[code]["set"]["allowed_activities"]:
            if not (PAY.search(text) or (text in _added(code) and WORK.search(text))):
                continue
            if code in ("C7B", "C7C"):
                assert BAN_ID.search(text), (code, text)
            elif code in ("C8", "C8A", "C8B", "D8"):
                assert BAN_EN.search(text), (code, text)
            else:
                assert "tidak terikat kontrak" in text and TERIKAT.search(text), (code, text)
                if code == "E35A" and PAY.search(text):
                    assert "paling lama 6 (enam) bulan" in text, (code, text)


def test_the_pay_is_said_once_and_in_the_language_of_the_row():
    for code in ("C7B", "C7C", "C8", "C8A", "C8B", "D8"):
        new = FORWARD[code]["set"]["allowed_activities"]
        said = [x for x in new if PAY.search(x)]
        assert said == [F1 if code in ("C7B", "C7C") else F2], code
        assert not re.search(r"bebas bekerja|may work|can work|boleh bekerja", " ".join(new), re.I)
    for code, last in (("E35", HAK5), ("E35A", HAK4_E35A)):
        new = FORWARD[code]["set"]["allowed_activities"]
        assert [x for x in new if PAY.search(x)] == [last], code
        assert new[-1] == last
    assert "6 (enam) bulan" not in " ".join(FORWARD["E35"]["set"]["allowed_activities"])
    assert "6 (enam) bulan" in HAK4_E35A


def test_the_page_and_the_words_of_the_decree_stand_above_every_update():
    for code in NEW:
        above = _above(code)
        assert re.search(rf"\bpages? {re.escape(PAGES[code])}\b", above), code
        for words in DECREE_WORDS[code]:
            assert f'"{words}"' in above, (code, words)
    e35a = _above("E35A")
    assert "image" in e35a and "no text layer" in e35a and "two separate readers" in e35a
    assert "tidak terikat kontrak" in _above("E35") and "no separate ban" in _above("E35")


def test_the_row_number_of_production_is_the_same_wherever_it_is_written():
    for code, id_ in IDS.items():
        ids = re.findall(rf"\b{code} \(id (\d+)", FORWARD_TEXT + ROLLBACK_TEXT)
        assert ids == [str(id_)] * 4, (code, ids)


def test_the_public_route_serves_allowed_activities_as_stored():
    """Only then does a change of the stored list reach the reader."""
    from backend.app.routers import knowledge_visa as route

    for code in NEW:
        assert "allowed_activities" not in route._SHEET_LIST_FIELDS.get(code, frozenset()), code


def test_the_comments_stay_within_the_width_of_494():
    assert max(len(x) for x in TEXT.splitlines() if x.lstrip().startswith("--")) <= 140
