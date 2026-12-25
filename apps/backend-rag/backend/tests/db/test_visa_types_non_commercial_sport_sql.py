"""Migration 501 (visa_types, C8 and D8 say the non-commercial sport of the decree): text contract.

The Postgres half is ``test_visa_types_non_commercial_sport_pg.py``, which imports the sections from here.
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
    / "501_visa_types_non_commercial_sport.sql"
)
TEXT = PATH.read_text(encoding="utf-8")
FORWARD_TEXT, ROLLBACK_TEXT = TEXT.split(MARKER)

FORWARD, ROLLBACK = parse(FORWARD_TEXT), parse(ROLLBACK_TEXT)

F2 = (
    "May receive payment or facilities for the activity carried out, but must not work in an employment "
    "relationship with a person or company in Indonesia"
)
TOURISM = "Tourism, purchasing goods and visiting friends and family"
S_OLD = (
    "Taking part in sports activities on the invitation of the Indonesian government, in international-level "
    "sports championships, or in sports activities organized by an international sports organization"
)
S = (
    "Taking part in non-commercial sports activities on the invitation of the Indonesian government, in "
    "international-level sports championships, or in sports activities organized by an international sports "
    "organization"
)

#: code -> (column, stored value, new value); the stored value was read from the public route on 2026-12-24 at 23:46 WITA
OLD = {
    "C8": {
        "allowed_activities": [
            "Sports activities in Indonesia",
            "Competitions and tournaments",
            "Training camps",
            F2,
        ]
    },
    "D8": {"allowed_activities": [S_OLD, TOURISM, F2]},
}
NEW = {
    "C8": {"allowed_activities": [S, TOURISM, F2]},
    "D8": {"allowed_activities": [S, TOURISM, F2]},
}
IDS = {"C8": 206, "D8": 222}
PAGES = {"C8": "18", "D8": "33"}

JENIS = "Olahraga yang tidak bersifat komersial"
URAIAN = (
    "Mengikuti kegiatan olahraga atas undangan pemerintah Indonesia, kejuaraan olahraga tingkat internasional, "
    "atau kegiatan olahraga yang diselenggarakan oleh organisasi keolahragaan internasional"
)
HAK1 = "Melakukan kegiatan yang berhubungan dengan keolahragaan"
HAK2 = (
    "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga "
    "dan teman"
)
#: the words of the decree that must stand in the quote above each UPDATE
DECREE_WORDS = {
    "C8": (JENIS, URAIAN, HAK1, HAK2),
    "D8": (JENIS, URAIAN),
}

PAY = re.compile(r"imbalan|upah|payment|facilities|fasilitas|\bpaid\b|\bwages?\b|\bsalary\b", re.I)
GONE = ("Training camps", "Competitions and tournaments", "Sports activities in Indonesia")


def _col(code):
    (column,) = OLD[code]
    return column


def _above(code):
    above = (
        FORWARD_TEXT.split(f"    -- {code} (id ")[1]
        .split("\n", 1)[1]
        .split("    UPDATE visa_types SET")[0]
    )
    return " ".join(x.strip().removeprefix("--").strip() for x in above.splitlines())


def test_number_is_501_and_there_is_one_rollback_section():
    assert PATH.name.startswith("501_")
    assert TEXT.count("-- === ROLLBACK ===") == 1


def test_the_stored_and_the_new_values_are_the_reviewed_ones():
    assert list(FORWARD) == list(NEW) == list(OLD) == ["C8", "D8"]
    for code, entry in FORWARD.items():
        assert entry["guard"] == OLD[code], code
        assert {c: v for c, v in entry["set"].items() if c != "last_updated"} == NEW[code], code
        assert entry["set"]["last_updated"] == "now()", code


def test_2_rows_one_column_each_and_no_other_one():
    assert len(FORWARD) == 2 == len(ROLLBACK)
    body = "\n".join(x for x in TEXT.splitlines() if not x.lstrip().startswith("--"))
    assert body.count("UPDATE visa_types") == 4
    assert not re.search(r"restrictions|requirements|benefits|\bname\b", body)
    plain = re.sub(r"'(?:[^']|'')*'", "''", body)
    assert not re.search(r"\b(OR|DELETE|DROP|TRUNCATE|INSERT|EXCEPTION)\b", plain)
    assert not any(
        c in plain for c in ("cost_", "processing_", "duration", "extensions", "total_stay")
    )
    assert plain.count("allowed_activities") == 8
    head = TEXT.split("SET lock_timeout")[0]
    assert "EXPECTED: 2 rows changed on the first run, 0 on the second." in head
    for section in (FORWARD, ROLLBACK):
        for code, entry in section.items():
            assert set(entry["set"]) == {_col(code), "last_updated"}, code
            assert set(entry["guard"]) == {_col(code)}, code


_TEXT = r"'(?:[^']|'')*'"
_VALUE = rf"(?:ARRAY\[{_TEXT}(?:, {_TEXT})*\]::text\[\]|{_TEXT})"
_BLOCK = re.compile(
    rf"    UPDATE visa_types SET\n        (?P<col>allowed_activities) = {_VALUE},\n        last_updated = now\(\)\n"
    rf"    WHERE code = '(?P<code>\w+)'\n      AND (?P=col) IS NOT DISTINCT FROM {_VALUE};\n"
    rf"    GET DIAGNOSTICS n = ROW_COUNT;\n    IF n = 0 THEN\n        RAISE NOTICE {_TEXT};\n    END IF;\n"
    r"    total := total \+ n;\n"
)
_FRAME = (
    "DO $$\nDECLARE\n    n integer;\n    total integer := 0;\nBEGIN\n"
    "    RAISE NOTICE '501 {mode}: % of 2 rows changed', total;\nEND\n$$;\n"
)


def _code_of(section):
    return "".join(
        x
        for x in section.splitlines(keepends=True)
        if x.strip() and not x.lstrip().startswith("--")
    )


@pytest.mark.parametrize(
    ("section", "mode"), [(FORWARD_TEXT, "forward"), (ROLLBACK_TEXT, "rollback")]
)
def test_the_file_holds_the_2_updates_and_nothing_else(section, mode):
    """Every character that is not a comment belongs to a block of the one allowed shape, or to the fixed frame."""
    code = _code_of(section)
    blocks = list(_BLOCK.finditer(code))
    assert [m["code"] for m in blocks] == list(NEW)
    assert [m["col"] for m in blocks] == ["allowed_activities"] * 2
    frame = _FRAME.format(mode=mode)
    if mode == "forward":
        frame = "SET lock_timeout = '5s';\nSET statement_timeout = '60s';\n" + frame
    assert _BLOCK.sub("", code) == frame


def test_the_rollback_is_the_mirror_and_every_row_says_when_it_is_skipped():
    assert list(ROLLBACK) == list(FORWARD)
    for code, entry in FORWARD.items():
        assert ROLLBACK[code]["guard"] == NEW[code], code
        assert {c: v for c, v in ROLLBACK[code]["set"].items() if c != "last_updated"} == OLD[code]
        for section, mode in ((entry, "forward"), (ROLLBACK[code], "rollback")):
            assert (
                f"501 {mode}: row {code} (id {IDS[code]} in production) skipped" in section["raise"]
            )


def test_c8_and_d8_say_the_non_commercial_sport_and_keep_the_pay_sentence_last():
    for code in ("C8", "D8"):
        new = FORWARD[code]["set"]["allowed_activities"]
        assert new == [S, TOURISM, F2], code
        assert (
            "non-commercial" in new[0]
            and "non-commercial" not in OLD[code]["allowed_activities"][0]
        )
        assert new.count(F2) == 1 and new[-1] == F2, code
        assert [x for x in new if PAY.search(x)] == [F2], code
        assert not re.search(r"may work|can work|bebas bekerja|boleh bekerja", " ".join(new), re.I)
        joined = " ".join(new)
        assert not any(g in joined for g in GONE), code
    assert FORWARD["D8"]["set"]["allowed_activities"][1:] == OLD["D8"]["allowed_activities"][1:]
    assert S_OLD.replace("sports activities on", "non-commercial sports activities on", 1) == S


def test_the_page_and_the_words_of_the_decree_stand_above_every_update():
    for code in NEW:
        above = _above(code)
        assert re.search(rf"\bpages? {re.escape(PAGES[code])}\b", above), code
        for words in DECREE_WORDS[code]:
            assert f'"{words}"' in above, (code, words)


def test_the_row_number_of_production_is_the_same_wherever_it_is_written():
    for code, id_ in IDS.items():
        ids = re.findall(rf"\b{code} \(id (\d+)", FORWARD_TEXT + ROLLBACK_TEXT)
        assert ids == [str(id_)] * 4, (code, ids)
        assert len(re.findall(rf"row {code} \(id {id_} in production\)", TEXT)) == 2, code


def test_the_public_route_serves_allowed_activities_as_stored():
    """Only then does a change of the stored list reach the reader."""
    from backend.app.routers import knowledge_visa as route

    for code in NEW:
        fields = route._SHEET_LIST_FIELDS.get(code, frozenset())
        assert "allowed_activities" not in fields, code


def test_the_comments_stay_within_the_width_of_494():
    assert max(len(x) for x in TEXT.splitlines() if x.lstrip().startswith("--")) <= 140
