"""Migration 491 (visa_types, rows with the text of another visa and rows on permission to work): text contract.

The Postgres half is ``test_visa_types_texts_of_another_visa_pg.py``, which imports the sections from here.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from pathlib import Path

import pytest

from backend.tests.db.test_visa_types_proved_fields_sql import MARKER, parse

PATH = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "491_visa_types_texts_of_another_visa.sql"
)
TEXT = PATH.read_text(encoding="utf-8")
FORWARD_TEXT, ROLLBACK_TEXT = TEXT.split(MARKER)


def _purpose(new: str, old: str) -> tuple[str, str]:
    """The SET line and the guard line of the one key of metadata that changes (C21)."""
    return (
        f"        metadata = jsonb_set(metadata, '{{purpose}}', '\"{new}\"'::jsonb),\n",
        f"\n      AND metadata->>'purpose' IS NOT DISTINCT FROM '{old}'",
    )


def _parse_without_purpose(section: str, new: str, old: str) -> dict[str, dict]:
    block = section.split("WHERE code = 'C21'")
    assert len(block) == 2 and section.count("metadata = ") == section.count("metadata->>") == 1
    line, guard = _purpose(new, old)
    assert block[0].split("UPDATE visa_types SET")[-1].count(line) == 1
    assert block[1].split(";")[0].count(guard) == 1
    return parse(section.replace(line, "").replace(guard, ""))


FORWARD = _parse_without_purpose(FORWARD_TEXT, "Court Summons", "Training Instructor")
ROLLBACK = _parse_without_purpose(ROLLBACK_TEXT, "Training Instructor", "Court Summons")

# First 48 bits of the SHA-256 of each value, (stored, new), as reviewed next to its sources on 2026-12-16.
REVIEWED = {
    "C9A": {
        "allowed_activities": (181937920516735, 128766175153315),
    },
    "C9B": {
        "allowed_activities": (181937920516735, 171454069418750),
    },
    "C10": {
        "allowed_activities": (235293922252622, 64343752233234),
    },
    "C10A": {
        "allowed_activities": (235293922252622, 262653201947920),
        "restrictions": (225352230441366, 139520203859860),
    },
    "C11A": {
        "allowed_activities": (213892718019247, 223958196964382),
        "restrictions": (39128576005696, 243553016730896),
    },
    "C13": {
        "allowed_activities": (136171258175079, 29751774963994),
        "restrictions": (49316423042182, 257196996028771),
    },
    "C14": {
        "allowed_activities": (227291935532141, 238389093914316),
        "restrictions": (27572914164462, 257196996028771),
    },
    "C15": {
        "allowed_activities": (82447129384725, 24568202803070),
        "restrictions": (172502962701441, 106457602096905),
        "benefits": (131132723424546, 203565864058875),
    },
    "C16": {
        "allowed_activities": (184567498619131, 261443623352525),
        "restrictions": (71067158638143, 47908584202301),
    },
    "C17": {
        "allowed_activities": (36212959411634, 125948380942225),
    },
    "C19": {
        "allowed_activities": (155794062638324, 76000885045992),
        "restrictions": (180773140164236, 127615538847810),
    },
    "C20": {
        "allowed_activities": (67156254056217, 82808223266709),
        "restrictions": (194410156296839, 127615538847810),
    },
    "C21": {
        "name": (209952234724315, 252476982192632),
        "allowed_activities": (185755785529017, 98870433589530),
        "restrictions": (176608023313314, 127615538847810),
        "benefits": (133750318104448, 127615348453117),
        "requirements": (133013219463993, 151861581473759),
    },
    "D4": {
        "allowed_activities": (53311549029407, 177255947792460),
        "restrictions": (232277317936787, 119327607686677),
    },
    "D8": {
        "allowed_activities": (3627457487007, 89775744084586),
        "restrictions": (257701183219062, 170791546074701),
    },
    "E23V": {
        "name": (180487745731765, 150096972011596),
        "allowed_activities": (108159010071902, 98649472544315),
        "restrictions": (221710562540289, 169344364188093),
    },
    "C22A": {
        "allowed_activities": (230043473170647, 239253602644556),
        "benefits": (115097377537093, 93998349138792),
    },
    "E31A": {
        "allowed_activities": (249450478259607, 217206241475113),
    },
    "E32E": {
        "allowed_activities": (221982898893827, 75603341718453),
        "restrictions": (150290402058256, 30761494344449),
    },
    "E32F": {
        "allowed_activities": (221982898893827, 80451404324596),
        "restrictions": (150290402058256, 30761494344449),
    },
    "E30": {
        "restrictions": (117611128192459, 52063602214360),
    },
    "E30E": {
        "restrictions": (117611128192459, 52063602214360),
    },
    "E30F": {
        "restrictions": (117611128192459, 52063602214360),
    },
    "E35A": {
        "allowed_activities": (166016352169252, 159322126754982),
    },
    "E31D": {
        "allowed_activities": (48566855643619, 117476037975202),
    },
    "E33E": {
        "restrictions": (71044421460108, 147468400477269),
    },
}


def _digest(value) -> int:
    text = value if isinstance(value, str) else "\n".join(value)
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:6], "big")


def _new(code: str, column: str):
    return FORWARD[code]["set"][column]


def test_every_stored_and_new_value_is_the_reviewed_one():
    found = {
        code: {
            c: (_digest(entry["guard"][c]), _digest(v))
            for c, v in entry["set"].items()
            if c != "last_updated"
        }
        for code, entry in FORWARD.items()
    }
    assert found == REVIEWED


def test_26_rows_46_fields_and_no_other_column():
    counted = Counter(c for e in FORWARD.values() for c in e["set"] if c != "last_updated")
    assert len(FORWARD) == 26 and counted == {
        "allowed_activities": 22,
        "benefits": 3,
        "name": 2,
        "requirements": 1,
        "restrictions": 18,
    }
    body = "\n".join(x for x in TEXT.splitlines() if not x.lstrip().startswith("--"))
    assert body.count("UPDATE visa_types") == 52
    plain = re.sub(r"'(?:[^']|'')*'", "''", body)
    assert not re.search(r"\b(OR|DELETE|DROP|TRUNCATE|INSERT|EXCEPTION)\b", plain)
    assert not any(
        c in plain for c in ("cost_", "processing_", "duration", "extensions", "total_stay")
    )


_TEXT = r"'(?:[^']|'')*'"
_VALUE = rf"(?:ARRAY\[{_TEXT}(?:, {_TEXT})*\]::text\[\]|{_TEXT})"
_BLOCK = re.compile(
    rf"    UPDATE visa_types SET\n(?P<sets>(?:        \w+ = {_VALUE},\n)+)        last_updated = now\(\)\n"
    rf"    WHERE code = '(?P<code>\w+)'\n(?P<guards>(?:      AND \w+ IS NOT DISTINCT FROM {_VALUE}(?:\n|;\n))+)"
    rf"    GET DIAGNOSTICS n = ROW_COUNT;\n    IF n = 0 THEN\n        RAISE NOTICE {_TEXT};\n    END IF;\n"
    r"    total := total \+ n;\n"
)
_FRAME = (
    "DO $$\nDECLARE\n    n integer;\n    total integer := 0;\nBEGIN\n"
    "    RAISE NOTICE '491 {mode}: % of 26 rows changed', total;\nEND\n$$;\n"
)


@pytest.mark.parametrize(
    ("section", "mode", "names"),
    [
        (FORWARD_TEXT, "forward", ("Court Summons", "Training Instructor")),
        (ROLLBACK_TEXT, "rollback", ("Training Instructor", "Court Summons")),
    ],
)
def test_the_file_holds_the_26_updates_and_nothing_else(section, mode, names):
    """Every character that is not a comment belongs to a block of the one allowed shape, or to the fixed frame."""
    for piece in _purpose(*names):
        section = section.replace(piece, "")
    code = "".join(
        x
        for x in section.splitlines(keepends=True)
        if x.strip() and not x.lstrip().startswith("--")
    )
    blocks = list(_BLOCK.finditer(code))
    assert [m["code"] for m in blocks] == list(FORWARD)
    for m in blocks:
        written = re.findall(r"^        (\w+) = ", m["sets"], re.M)
        guarded = re.findall(r"^      AND (\w+) IS", m["guards"], re.M)
        assert written == guarded == list(FORWARD[m["code"]]["guard"]), m["code"]
    frame = _FRAME.format(mode=mode)
    if mode == "forward":
        frame = "SET lock_timeout = '5s';\nSET statement_timeout = '60s';\n" + frame
    assert _BLOCK.sub("", code) == frame


def test_the_source_of_every_written_column_stands_above_its_update():
    for code, entry in FORWARD.items():
        above = FORWARD_TEXT.split(f"    -- {code} (id ")[1].split("    UPDATE visa_types SET")[0]
        text = " ".join(x.strip().removeprefix("--").strip() for x in above.splitlines())
        for column in entry["guard"]:
            assert re.search(
                rf'\b{column}: (decree|official page|Permenkumham|our own)[^"]*"[^"]{{20,}}', text
            ), (
                code,
                column,
            )


def test_every_written_column_is_guarded_and_the_rollback_is_the_mirror():
    assert list(ROLLBACK) == list(FORWARD)
    for code, entry in FORWARD.items():
        new = {c: v for c, v in entry["set"].items() if c != "last_updated"}
        assert set(new) == set(entry["guard"]), code
        assert ROLLBACK[code]["guard"] == new, code
        assert {c: v for c, v in ROLLBACK[code]["set"].items() if c != "last_updated"} == entry[
            "guard"
        ], code
        for section in (entry, ROLLBACK[code]):
            assert f"row {code} " in section["raise"] and "skipped" in section["raise"]


def test_where_the_decree_says_outside_employment_the_row_says_it_too():
    for code in ("E31D", "E32E"):
        hits = [
            x
            for x in _new(code, "allowed_activities")
            if re.search(r"pekerjaan dan/atau usaha|Working and/or", x)
        ]
        assert len(hits) == 1, code
        assert re.search(r"di luar hubungan kerja|outside an employment relationship", hits[0]), (
            code
        )
    assert "Dilarang bekerja dalam hubungan kerja" in _new("C10A", "restrictions")[0]
    assert "tidak terikat kontrak" in _new("E35A", "allowed_activities")[0]
    assert "pemerintah Pusat" in "".join(_new("E32F", "allowed_activities"))


def test_where_the_decree_is_silent_the_row_neither_grants_nor_forbids():
    for code in ("E30", "E30E", "E30F"):
        first = _new(code, "restrictions")[0]
        assert first.startswith("Bekerja, termasuk paruh waktu: hak ini tidak tercantum"), code
        assert first.endswith("kasusnya diperiksa bersama kami"), code
        assert not any("part-time dengan izin" in x for x in _new(code, "restrictions")), code
    assert _new("E33E", "restrictions")[:3] == [
        "Official page: additional activities such as work or study are possible only after reporting them to the"
        " immigration office that issued the permit",
        "Decree: investment, business and the purchase of goods are allowed; selling goods or services directly is not",
        "Before any paid activity the case is checked with us",
    ]


def test_a_stored_ban_on_work_is_never_dropped_in_silence():
    for code, entry in FORWARD.items():
        if "No work permitted" in entry["guard"].get("restrictions", []):
            assert "No work permitted" in _new(code, "restrictions"), code
    assert (
        sum("No work permitted" in e["guard"].get("restrictions", []) for e in FORWARD.values())
        == 4
    )


def test_no_stay_price_or_time_is_added():
    number = re.compile(r"\b(days?|hari|bulan|months?|years?|tahun|USD|Rp|working day)\b", re.I)
    for code, entry in FORWARD.items():
        for column, value in entry["set"].items():
            if column in ("last_updated", "name"):
                continue
            added = [x for x in value if x not in entry["guard"][column] and number.search(x)]
            # the six months of E35A are the limit on work, in the words of the decree
            assert added == (
                [value[0]] if (code, column) == ("E35A", "allowed_activities") else []
            ), (code, column)


def test_e35_is_left_alone_because_page_and_decree_disagree():
    assert "E35" not in FORWARD and "E31C" not in FORWARD
