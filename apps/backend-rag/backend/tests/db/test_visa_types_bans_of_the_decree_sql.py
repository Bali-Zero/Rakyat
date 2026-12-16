"""Migration 494 (visa_types, the bans that the decree sets for a visa): text contract.

The Postgres half is ``test_visa_types_bans_of_the_decree_pg.py``, which imports the sections from here.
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
    / "494_visa_types_bans_of_the_decree.sql"
)
TEXT = PATH.read_text(encoding="utf-8")
FORWARD_TEXT, ROLLBACK_TEXT = TEXT.split(MARKER)


FORWARD, ROLLBACK = parse(FORWARD_TEXT), parse(ROLLBACK_TEXT)

# First 48 bits of the SHA-256 of each value, (stored, new), as reviewed next to its sources on 2026-12-16.
REVIEWED = {
    "A1": {
        "restrictions": (61862418936562, 260063264106161),
    },
    "A36": {
        "restrictions": (40788824474708, 62832265370279),
    },
    "A37": {
        "restrictions": (210249356206686, 104941896981803),
    },
    "F1": {
        "restrictions": (33004213807410, 111931983813100),
    },
    "F4": {
        "restrictions": (33004213807410, 111931983813100),
    },
    "C3": {
        "restrictions": (266222838545781, 71136462521015),
    },
    "C4": {
        "restrictions": (54946662919033, 229944117341582),
    },
    "C5": {
        "restrictions": (141040404387144, 159370037010537),
    },
    "C5A": {
        "restrictions": (36821895597441, 7494161432685),
    },
    "C7": {
        "restrictions": (110578040753292, 233816342536451),
    },
    "C7C": {
        "restrictions": (67074606152602, 193313195463057),
    },
    "C8": {
        "restrictions": (51933767436088, 190078995462173),
    },
    "C8A": {
        "restrictions": (87649393774480, 235102192999905),
    },
    "C8B": {
        "restrictions": (87649393774480, 235102192999905),
    },
    "C9": {
        "restrictions": (212698670380781, 80013698153950),
    },
    "C9A": {
        "restrictions": (212698670380781, 113375155358575),
    },
    "C9B": {
        "restrictions": (212698670380781, 80013698153950),
    },
    "C10A": {
        "restrictions": (139520203859860, 67897835459795),
    },
    "C17": {
        "restrictions": (228350706708804, 155358153496446),
    },
    "C22": {
        "restrictions": (40136022046768, 62303021351957),
    },
    "E23": {
        "restrictions": (247578561320282, 62513662332367),
    },
    "E23A": {
        "restrictions": (63494859639738, 227168910940419),
    },
    "E23U": {
        "restrictions": (56054789830743, 132366451349844),
    },
    "E23V": {
        "restrictions": (169344364188093, 35025463819862),
    },
    "E23X": {
        "restrictions": (127058662668829, 52735611503180),
    },
    "E23Y": {
        "restrictions": (132101004123281, 18902491616940),
    },
    "E25": {
        "restrictions": (71389889436683, 204299591250649),
    },
    "E25A": {
        "restrictions": (71389889436683, 204299591250649),
    },
    "E25B": {
        "restrictions": (71389889436683, 204299591250649),
    },
    "E25C": {
        "restrictions": (71389889436683, 204299591250649),
    },
    "E25D": {
        "restrictions": (71389889436683, 204299591250649),
    },
    "E25E": {
        "restrictions": (71389889436683, 204299591250649),
    },
    "E25F": {
        "restrictions": (71389889436683, 204299591250649),
    },
    "E26": {
        "restrictions": (274304222005497, 182495984517083),
    },
    "E27": {
        "restrictions": (245514487799439, 8366661992469),
    },
    "E28": {
        "restrictions": (20889479802688, 220662691113221),
    },
    "E28E": {
        "restrictions": (186346031884564, 56946988005095),
    },
    "E29": {
        "restrictions": (267363056894904, 191959512855669),
    },
    "E30": {
        "restrictions": (52063602214360, 49957079970257),
    },
    "E30A": {
        "restrictions": (186712247458553, 81228673233472),
    },
    "E30B": {
        "restrictions": (186712247458553, 81228673233472),
    },
    "E30E": {
        "restrictions": (52063602214360, 49957079970257),
    },
    "E30F": {
        "restrictions": (52063602214360, 49957079970257),
    },
    "E31": {
        "restrictions": (261303970644090, 192382532886543),
    },
    "E31B": {
        "restrictions": (45630345930107, 86040472022566),
    },
    "E31D": {
        "restrictions": (68829233795052, 240274885902883),
    },
    "E31E": {
        "restrictions": (255302485506067, 128717360753962),
    },
    "E31H": {
        "restrictions": (111484525949341, 84794250927224),
    },
    "E31J": {
        "restrictions": (255302485506067, 128717360753962),
    },
    "E32": {
        "restrictions": (150290402058256, 161465261195145),
    },
    "E32G": {
        "restrictions": (65079359261714, 51982825619144),
    },
    "E32H": {
        "restrictions": (65079359261714, 51982825619144),
    },
    "E33C": {
        "restrictions": (230120523976050, 175342150414892),
    },
    "E33D": {
        "restrictions": (135368138099215, 31384684680086),
    },
    "E33G": {
        "restrictions": (230279812463789, 121132986804994),
    },
    "E34": {
        "restrictions": (19211392899517, 30564821123590),
    },
    "E35": {
        "restrictions": (170128827581863, 6197472746626),
    },
    "E35A": {
        "restrictions": (170128827581863, 6197472746626),
    },
}
#: the same for the sources quoted above each UPDATE: a quote that is changed without its value turns this red
QUOTED = {
    "A1": 135781378398977,
    "A36": 88690996812137,
    "A37": 175332371445715,
    "F1": 172137895314176,
    "F4": 172137895314176,
    "C3": 88852981026416,
    "C4": 172137895314176,
    "C5": 88852981026416,
    "C5A": 112513311238977,
    "C7": 211619669628820,
    "C7C": 247960661142646,
    "C8": 78274603836021,
    "C8A": 78274603836021,
    "C8B": 78274603836021,
    "C9": 88852981026416,
    "C9A": 137844976323706,
    "C9B": 88852981026416,
    "C10A": 83399777548352,
    "C17": 88852981026416,
    "C22": 88852981026416,
    "E23": 188996592983433,
    "E23A": 68660201900234,
    "E23U": 198405074131441,
    "E23V": 188996592983433,
    "E23X": 188996592983433,
    "E23Y": 188996592983433,
    "E25": 188996592983433,
    "E25A": 188996592983433,
    "E25B": 188996592983433,
    "E25C": 188996592983433,
    "E25D": 188996592983433,
    "E25E": 188996592983433,
    "E25F": 188996592983433,
    "E26": 18653919898712,
    "E27": 25819275683475,
    "E28": 177700678268346,
    "E28E": 177700678268346,
    "E29": 83399777548352,
    "E30": 273454080878800,
    "E30A": 273454080878800,
    "E30B": 273454080878800,
    "E30E": 273454080878800,
    "E30F": 273454080878800,
    "E31": 273454080878800,
    "E31B": 97615679996158,
    "E31D": 273454080878800,
    "E31E": 45706109888950,
    "E31H": 97615679996158,
    "E31J": 45706109888950,
    "E32": 273454080878800,
    "E32G": 273454080878800,
    "E32H": 273454080878800,
    "E33C": 273454080878800,
    "E33D": 273454080878800,
    "E33G": 273454080878800,
    "E34": 273454080878800,
    "E35": 273454080878800,
    "E35A": 273454080878800,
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


def test_58_rows_58_fields_and_no_other_column():
    counted = Counter(c for e in FORWARD.values() for c in e["set"] if c != "last_updated")
    assert len(FORWARD) == 58 and counted == {"restrictions": 58}
    body = "\n".join(x for x in TEXT.splitlines() if not x.lstrip().startswith("--"))
    assert body.count("UPDATE visa_types") == 116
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
    "    RAISE NOTICE '494 {mode}: % of 58 rows changed', total;\nEND\n$$;\n"
)


@pytest.mark.parametrize(
    ("section", "mode"), [(FORWARD_TEXT, "forward"), (ROLLBACK_TEXT, "rollback")]
)
def test_the_file_holds_the_58_updates_and_nothing_else(section, mode):
    """Every character that is not a comment belongs to a block of the one allowed shape, or to the fixed frame."""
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
                rf'\b{column}: (decree|official page|Permenkumham|Permen Imipas|our own)[^"]*"[^"]{{20,}}',
                text,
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


def test_the_quoted_sources_are_the_reviewed_ones():
    found = {}
    for code in FORWARD:
        above = (
            FORWARD_TEXT.split(f"    -- {code} (id ")[1]
            .split("\n", 1)[1]
            .split("    UPDATE visa_types SET")[0]
        )
        found[code] = _digest(
            " ".join(x.strip().removeprefix("--").strip() for x in above.splitlines())
        )
    assert found == QUOTED


INDONESIAN = re.compile(
    r"\b(dilarang|tidak|wajib|hanya|maksimal|harus|untuk|dengan|tanpa|izin|dan|atau|dapat|bekerja|hari|bukan|jika|yang|keahlian|undangan)\b",
    re.I,
)
NOT_OURS = {"E30A", "E30B", "E31D", "E33C", "E33G"}
WORKERS = {
    "E23",
    "E23A",
    "E23V",
    "E23X",
    "E23Y",
    "E25",
    "E25A",
    "E25B",
    "E25C",
    "E25D",
    "E25E",
    "E25F",
    "E26",
}
BANS = 100
#: our words -> the words of the decree that must stand in the quote above the UPDATE
PAIRS = {
    "sell goods|menjual barang": "penjualan barang",
    "receive payment|menerima imbalan": "menerima imbalan",
    "match the stay permit|tidak sesuai dengan izin tinggalnya": "tidak sesuai dengan izin tinggalnya",
    "employment relationship|bekerja dalam hubungan kerja": "bekerja dalam hubungan kerja",
    "machinery|mesin": "memasang mesin",
    "production activity|kegiatan produksi": "pengawasan kegiatan produksi",
    "bring family": "membawa keluarga",
    "prevailing norms|norma yang berlaku": "norma yang berlaku",
    "kawasan ekonomi khusus": "di luar wilayah kawasan ekonomi khusus",
    "itinerary": "selain daripada yang ditentukan dalam itinerary",
    "jurnalistik": "ranah jurnalistik",
    "berada di darat": "berada di darat",
}


def _above(code):
    above = (
        FORWARD_TEXT.split(f"    -- {code} (id ")[1]
        .split("\n", 1)[1]
        .split("    UPDATE visa_types SET")[0]
    )
    return " ".join(x.strip().removeprefix("--").strip() for x in above.splitlines())


def _added(code):
    old, new = FORWARD[code]["guard"]["restrictions"], _new(code, "restrictions")
    return [x for x in new if x not in old]


def test_no_ban_is_dropped_moved_or_said_twice():
    for code, entry in FORWARD.items():
        old, new = entry["guard"]["restrictions"], _new(code, "restrictions")
        assert set(entry["set"]) == {"restrictions", "last_updated"}, code
        assert len(new) == len(set(new)) > 0, code
        if (
            code in NOT_OURS
        ):  # the sentence with the page's exception gives way, where it stood, to the one with the check
            old = [
                x
                for x in old
                if not re.search(
                    r"terkecuali diperlukan|unless the work requires|except as required for work", x
                )
            ]
            assert [x for x in new if x in old] == old, code
        else:
            assert new[: len(old)] == old and len(new) > len(old), code


def test_the_guards_are_the_stored_lists_and_the_change_is_seen_by_the_reader():
    """The public route adds the sheet's prohibitions to some rows and serves them in place of the stored ones on others."""
    from backend.app.routers import knowledge_visa as route

    from_the_sheet = {
        c for c in FORWARD if "restrictions" in route._SHEET_LIST_FIELDS.get(c, frozenset())
    }
    assert not from_the_sheet, "a change of the stored list would not be seen"
    added_to = {
        c: FORWARD[c]["guard"]["restrictions"]
        for c in FORWARD
        if c in route._SHEET_RESTRICTIONS_ADD
    }
    assert added_to == {
        "A1": ["No work permitted", "Max 30 days stay", "Cannot be extended"],
        "A37": ["Maritime crew only", "Must have seafarer documentation"],
        "E31E": [
            "No work permitted",
            "Age restrictions apply",
            "Must not sell goods or services; an exception is possible only after the case is checked with us",
        ],
    }


def test_every_new_sentence_is_a_ban_in_one_language():
    for code in FORWARD:
        for text in _added(code):
            assert re.match(r"(Must not|Dilarang) [a-z]", text) and not text.endswith("."), (
                code,
                text,
            )
        assert len({x.split()[0] for x in _added(code)}) == 1, code
        indonesian = _added(code)[0].startswith("Dilarang")
        for text in _new(
            code, "restrictions"
        ):  # the language of the whole list, the old sentences included
            assert bool(INDONESIAN.search(text)) is indonesian, (code, text)


def test_the_exception_for_the_work_is_only_where_the_decree_writes_it():
    with_exception = {c for c in FORWARD for x in _added(c) if re.search(r"terkecuali|unless", x)}
    assert with_exception == WORKERS
    for code in with_exception:
        assert "terkecuali diperlukan dalam pekerjaannya" in _above(code), code
    checked = {
        c
        for c in FORWARD
        for x in _added(c)
        if re.search(r"diperiksa bersama kami|checked with us", x)
    }
    assert checked == NOT_OURS


def test_each_new_ban_stands_on_its_own_quote():
    assert sum(len(_added(c)) for c in FORWARD) == BANS
    for code in FORWARD:
        assert _above(code).count('decree: "') + _above(code).count('; "') >= 1, code
        assert ("secara langsung" in _above(code)) == any(
            "secara langsung" in x for x in _added(code)
        ), code
        for text in _added(code):
            words = [w for w in PAIRS if re.search(w, text, re.I)]
            assert words and all(re.search(PAIRS[w], _above(code), re.I) for w in words), (
                code,
                text,
            )


def test_the_row_number_of_production_is_the_same_wherever_it_is_written():
    for code in FORWARD:
        ids = re.findall(rf"\b{code} \(id (\d+)", FORWARD_TEXT + ROLLBACK_TEXT)
        assert len(ids) == 4 and len(set(ids)) == 1, (code, ids)


def test_no_stay_price_or_time_is_added():
    number = re.compile(r"[0-9]|\b(hari|bulan|tahun|days?|months?|years?)\b", re.I)
    assert [(c, x) for c in FORWARD for x in _added(c) if number.search(x)] == []
