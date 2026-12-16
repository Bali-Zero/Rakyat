"""Migration 492 (visa_types, former citizens, the ban on selling, who a worker's KITAP is for): text contract.

The Postgres half is ``test_visa_types_former_citizens_and_bans_pg.py``, which imports the sections from here.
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
    / "492_visa_types_former_citizens_and_bans.sql"
)
TEXT = PATH.read_text(encoding="utf-8")
FORWARD_TEXT, ROLLBACK_TEXT = TEXT.split(MARKER)


FORWARD, ROLLBACK = parse(FORWARD_TEXT), parse(ROLLBACK_TEXT)

# First 48 bits of the SHA-256 of each value, (stored, new), as reviewed next to its sources on 2026-12-16.
REVIEWED = {
    "E32A": {
        "allowed_activities": (221982898893827, 49891441907089),
        "restrictions": (150290402058256, 202580422266461),
        "requirements": (207146743225410, 157213711846507),
    },
    "E32C": {
        "allowed_activities": (29490824236491, 142113045079207),
        "restrictions": (150290402058256, 279697023161012),
    },
    "E32D": {
        "allowed_activities": (260101974609957, 15664684872297),
        "restrictions": (150290402058256, 279697023161012),
        "requirements": (207146743225410, 238994875093421),
    },
    "E32B": {
        "allowed_activities": (221982898893827, 277103007443966),
        "restrictions": (150290402058256, 227774468953066),
        "requirements": (207146743225410, 242294443463375),
    },
    "E32G": {
        "allowed_activities": (221982898893827, 230099509199230),
        "restrictions": (150290402058256, 65079359261714),
    },
    "E32H": {
        "allowed_activities": (221982898893827, 25155983499221),
        "restrictions": (150290402058256, 65079359261714),
    },
    "E32": {
        "allowed_activities": (221982898893827, 194419583865676),
    },
    "E31B": {
        "restrictions": (116356684979891, 45630345930107),
    },
    "E31E": {
        "restrictions": (252559935235889, 255302485506067),
    },
    "E31F": {
        "restrictions": (208177548573301, 123927007242565),
    },
    "E31G": {
        "restrictions": (116356684979891, 45630345930107),
    },
    "E31H": {
        "restrictions": (211105698916303, 111484525949341),
    },
    "E31J": {
        "restrictions": (252559935235889, 255302485506067),
    },
    "E33F": {
        "restrictions": (161913140190656, 176135594382828),
    },
    "E33": {
        "restrictions": (64726141721823, 133559239462976),
    },
    "E31C": {
        "allowed_activities": (48566855643619, 67492053482086),
    },
    "E25E": {
        "benefits": (54061199663039, 111976370782524),
    },
    "E25F": {
        "benefits": (54061199663039, 111976370782524),
    },
    "E23U": {
        "benefits": (54061199663039, 111976370782524),
    },
    "E23X": {
        "benefits": (54061199663039, 111976370782524),
    },
    "E23Y": {
        "benefits": (54061199663039, 111976370782524),
    },
    "C20": {
        "allowed_activities": (82808223266709, 160871011532526),
    },
}
#: the same for the sources quoted above each UPDATE: a quote that is changed without its value turns this red
QUOTED = {
    "E32A": 222244715062809,
    "E32C": 279027519580746,
    "E32D": 21716698212802,
    "E32B": 24593965082582,
    "E32G": 67778725186307,
    "E32H": 113279059228709,
    "E32": 259936522697274,
    "E31B": 264191358890536,
    "E31E": 264191358890536,
    "E31F": 264191358890536,
    "E31G": 264191358890536,
    "E31H": 264191358890536,
    "E31J": 264191358890536,
    "E33F": 271892361313113,
    "E33": 264191358890536,
    "E31C": 118465868980173,
    "E25E": 84533233414605,
    "E25F": 84533233414605,
    "E23U": 84533233414605,
    "E23X": 84533233414605,
    "E23Y": 84533233414605,
    "C20": 118529376036529,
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


def test_22_rows_31_fields_and_no_other_column():
    counted = Counter(c for e in FORWARD.values() for c in e["set"] if c != "last_updated")
    assert len(FORWARD) == 22 and counted == {
        "allowed_activities": 9,
        "benefits": 5,
        "requirements": 3,
        "restrictions": 14,
    }
    body = "\n".join(x for x in TEXT.splitlines() if not x.lstrip().startswith("--"))
    assert body.count("UPDATE visa_types") == 44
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
    "    RAISE NOTICE '492 {mode}: % of 22 rows changed', total;\nEND\n$$;\n"
)


@pytest.mark.parametrize(
    ("section", "mode"), [(FORWARD_TEXT, "forward"), (ROLLBACK_TEXT, "rollback")]
)
def test_the_file_holds_the_22_updates_and_nothing_else(section, mode):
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


FORMER, DESCENDANTS = ("E32A", "E32C", "E32D"), ("E32B", "E32G", "E32H")


def test_former_citizens_and_descendants_are_not_mixed():
    for code in FORMER + DESCENDANTS:
        who, proof = _new(code, "allowed_activities")[0], _new(code, "restrictions")[0]
        assert ("keturunan" in who, "keturunan" in proof) == (code in DESCENDANTS,) * 2, code
        assert who.startswith("Hanya untuk ") and ("derajat kedua" in who) == (
            code in DESCENDANTS
        ), code


def test_work_is_said_with_its_source_and_never_promised():
    for code in ("E32", *FORMER, *DESCENDANTS):
        told = _new(code, "allowed_activities")
        assert not any("izin tambahan" in x for x in told), code
        if code == "E32H":
            assert told[-1].endswith("dalam hubungan kerja dengan pemerintah Pusat")
        else:
            assert told[-1].endswith("kasusnya diperiksa bersama kami"), code
    for code in ("E32A", "E32B", "E32C", "E32D"):
        page, act, decree = _new(code, "allowed_activities")[-3:]
        assert page.startswith("Halaman resmi: ") and "tidak mencantumkan hak bekerja" in decree, (
            code
        )
        assert act == (
            "Permen Imipas 3/2025 pasal 35 tidak menyebut keturunan eks WNI di antara yang boleh bekerja"
            if code in DESCENDANTS
            else "Permen Imipas 3/2025 pasal 35 memberi hak bekerja kepada eks WNI pemegang Izin Tinggal Tetap, "
            "dan tidak menyebut izin tinggal terbatas ini"
        ), code
    for code in ("E32A", "E32B"):
        assert "hanya dengan pelaporan" in _new(code, "allowed_activities")[-3], code
    for code in ("E32C", "E32D"):
        assert any(
            x.startswith("Halaman resmi: dilarang menerima imbalan")
            for x in _new(code, "restrictions")
        ), code


SOLD = (
    "E31B",
    "E31E",
    "E31F",
    "E31G",
    "E31H",
    "E31J",
    "E32A",
    "E32B",
    "E32C",
    "E32D",
    "E33",
    "E33F",
)


def test_the_ban_on_selling_is_on_the_twelve_rows_and_drops_nothing():
    told = {
        c
        for c in FORWARD
        for x in FORWARD[c]["set"].get("restrictions", [])
        if re.search(r"not sell|menjual", x)
    }
    assert told == set(SOLD)
    for code in SOLD:
        last = _new(code, "restrictions")[-1]
        assert re.search(
            r"only after the case is checked with us$|hanya setelah kasusnya diperiksa bersama kami$",
            last,
        ), code
    for code in ("E31B", "E31E", "E31G", "E31J", "E33F"):
        assert "No work permitted" in _new(code, "restrictions"), code


def test_the_child_of_a_mixed_marriage_has_the_right_with_its_article_and_its_limit():
    old, new = FORWARD["E31C"]["guard"]["allowed_activities"], _new("E31C", "allowed_activities")
    assert any("reported to Immigration" in x for x in old) and new[:-1] == old
    assert (
        new[-1]
        == "Working and/or running a business to support oneself and/or family (Permen Imipas 3/2025, art. 35)"
    )


def test_the_guarantee_names_both_sources_and_the_check_before_any_money_moves():
    for code, amount, article in (
        ("E32A", "US$25,000", "art. 7"),
        ("E32B", "US$30,000 for a stay of 5 years, or US$60,000 for 10 years,", "arts. 10 and 11"),
        ("E32D", "US$10,000", "art. 6"),
    ):
        kept, (guarantee, check) = _new(code, "requirements")[:-2], _new(code, "requirements")[-2:]
        assert kept == FORWARD[code]["guard"]["requirements"], code
        assert guarantee == (
            f"Immigration guarantee: a commitment to place at least {amount} in Indonesian government bonds, shares of a listed "
            f"company, mutual funds or a deposit in a state bank (official page read on 16 December 2026; Permen Imipas 3/2025, {article})"
        ), code
        assert check == "The amount is confirmed with us before any money is moved", code
    # the revoked articles of the 2023 regulation asked more: no row, value or source, carries them
    assert not re.search(r"Permenkumham 22/2023|US\$(15|35|50|100)[.,]000", FORWARD_TEXT)


def test_no_guard_holds_what_the_public_route_adds_to_the_stored_row():
    """Found by the final signer: a guard copied from the listing held a sentence that is not in the table."""
    from backend.app.routers import knowledge_visa as route

    for code, entry in FORWARD.items():
        served_from_the_sheet = route._SHEET_LIST_FIELDS.get(code, frozenset())
        assert not served_from_the_sheet & set(entry["set"]), (code, "the change would not be seen")
        if code in route._SHEET_RESTRICTIONS_ADD and "restrictions" in entry["set"]:
            for value in (entry["guard"]["restrictions"], entry["set"]["restrictions"]):
                assert not any(re.match(r"Orang Asing|Visa ini", x) for x in value), code
    assert FORWARD["E31E"]["guard"]["restrictions"] == [
        "No work permitted",
        "Age restrictions apply",
    ]


def test_a_worker_is_told_the_condition_of_the_kitap():
    for code in ("E25E", "E25F", "E23U", "E23X", "E23Y"):
        assert "Path to KITAP" in FORWARD[code]["guard"]["benefits"], code
        assert "Path to KITAP" not in _new(code, "benefits"), code
        assert (
            "only for the highest officer of a company or the head of" in _new(code, "benefits")[-1]
        ), code


def test_no_stay_price_or_time_is_added_outside_the_guarantee():
    number = re.compile(
        r"\b(days?|hari|bulan|months?|years?|tahun|USD|US\$|Rp|working day)\b", re.I
    )
    for code, entry in FORWARD.items():
        for column, value in entry["set"].items():
            added = (
                [x for x in value if x not in entry["guard"][column]]
                if column != "last_updated"
                else []
            )
            found = [x for x in added if number.search(x)]
            if column == "requirements":
                assert code in {"E32A", "E32B", "E32D"}, code
                assert len(found) == 1 and found[0].startswith(
                    "Immigration guarantee: a commitment to place at least US$"
                ), (code, found)
            else:
                assert found == [], (code, column)
