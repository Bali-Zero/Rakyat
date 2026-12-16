"""Migration 488 (visa_types, rows that name the wrong person, requirement or activity): text contract.

No database: the SQL text is parsed into per-row UPDATEs and checked. The Postgres half of the
contract (apply, second apply, a row changed by someone else, rollback) is
``test_visa_types_wrong_rows_pg.py``, which imports ``parse`` from here.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

PATH = (
    Path(__file__).resolve().parents[2] / "db" / "migrations_v2" / "488_visa_types_wrong_rows.sql"
)
MARKER = "\n-- === ROLLBACK ===\n"
ALLOWED_SET = {"name", "allowed_activities", "restrictions", "requirements", "last_updated"}
ALLOWED_DATA = ALLOWED_SET - {"last_updated"}
EXPECTED_ROWS = 21
EXPECTED_FIELDS = {"name": 7, "allowed_activities": 18, "restrictions": 17, "requirements": 2}

_UPDATE = re.compile(
    r"    UPDATE visa_types SET\n(?P<sets>.*?)\n    WHERE code = '(?P<code>[A-Z0-9]+)'\n(?P<guards>.*?);\n",
    re.DOTALL,
)
_SET = re.compile(r"^ {8}(\w+) = (.*?),?$", re.MULTILINE)
_GUARD = re.compile(r"^ {6}AND (\w+) IS NOT DISTINCT FROM (.*)$", re.MULTILINE)
_STR = re.compile(r"'((?:[^']|'')*)'")


def literal(text: str):
    """NULL::text[] -> None, ARRAY[...]::text[] -> list, '...' -> str."""
    text = text.strip()
    if text == "NULL::text[]":
        return None
    if text.startswith("ARRAY["):
        assert text.endswith("]::text[]"), text[:60]
        return [m.replace("''", "'") for m in _STR.findall(text)]
    match = _STR.fullmatch(text)
    assert match, text[:60]
    return match.group(1).replace("''", "'")


def parse(section: str) -> dict[str, dict]:
    """code -> {"set": {col: value}, "guard": {col: value}} for every UPDATE of a section."""
    out: dict[str, dict] = {}
    for m in _UPDATE.finditer(section):
        code = m.group("code")
        assert code not in out, f"two UPDATEs for {code}"
        out[code] = {
            "set": {
                c: literal(v) if c != "last_updated" else v
                for c, v in _SET.findall(m.group("sets"))
            },
            "guard": {c: literal(v) for c, v in _GUARD.findall(m.group("guards"))},
        }
    return out


TEXT = PATH.read_text(encoding="utf-8")
FORWARD_TEXT, ROLLBACK_TEXT = TEXT.split(MARKER)
FORWARD = parse(FORWARD_TEXT)
ROLLBACK = parse(ROLLBACK_TEXT)


def _data(entry: dict) -> dict:
    return {c: v for c, v in entry["set"].items() if c != "last_updated"}


def _items(value) -> list[str]:
    return [value] if isinstance(value, str) else list(value or [])


def test_number_is_488_and_there_is_one_rollback_section():
    assert PATH.name.startswith("488_")
    assert TEXT.count("-- === ROLLBACK ===") == 1


def test_exactly_21_rows_and_44_fields_by_column():
    assert len(FORWARD) == EXPECTED_ROWS == len(ROLLBACK)
    counts = dict.fromkeys(EXPECTED_FIELDS, 0)
    for entry in FORWARD.values():
        for col in _data(entry):
            counts[col] += 1
    assert counts == EXPECTED_FIELDS
    assert sum(counts.values()) == 44
    assert "21 rows" in TEXT.split("SET lock_timeout")[0]
    assert FORWARD_TEXT.count("UPDATE visa_types") == EXPECTED_ROWS


def test_only_the_four_text_columns_and_last_updated_are_written():
    for text in (FORWARD, ROLLBACK):
        for code, entry in text.items():
            assert set(entry["set"]) <= ALLOWED_SET, code
            assert set(entry["guard"]) <= ALLOWED_DATA, code
            assert entry["set"]["last_updated"] == "now()"
    code_lines = (line for line in TEXT.splitlines() if not line.lstrip().startswith("--"))
    # Quoted values are data (old texts say "Event duration only"); only the SQL itself is checked.
    body = re.sub(r"'(?:[^']|'')*'", "''", "\n".join(code_lines))
    for banned in (
        "house_activities",
        "law_card",
        "card_sha256",
        "processing_",
        "duration",
        "extensions",
        "cost_",
        "metadata",
        "process_steps",
        "total_stay",
        "DELETE",
        "DROP",
        "TRUNCATE",
        "INSERT",
    ):
        assert banned not in body, banned


def test_every_update_is_guarded_on_each_field_it_changes_and_nothing_else():
    for code, entry in FORWARD.items():
        assert set(entry["guard"]) == set(_data(entry)), code
    for code, entry in ROLLBACK.items():
        assert set(entry["guard"]) == set(_data(entry)), code


def test_rollback_is_the_exact_mirror():
    assert set(FORWARD) == set(ROLLBACK)
    for code, fwd in FORWARD.items():
        back = ROLLBACK[code]
        assert set(_data(back)) == set(_data(fwd)), code
        assert back["guard"] == _data(fwd), f"{code}: rollback must be guarded on the new values"
        assert _data(back) == fwd["guard"], f"{code}: rollback must restore the guarded old values"
        assert any(_data(back)[c] != _data(fwd)[c] for c in _data(fwd)), code


def test_every_change_is_a_change_and_names_keep_the_code_prefix():
    for code, fwd in FORWARD.items():
        for col, new in _data(fwd).items():
            assert new != fwd["guard"][col], (code, col)
        if "name" in fwd["set"]:
            assert fwd["set"]["name"].startswith(f"{code} - "), code
            assert fwd["set"]["name"] != fwd["guard"]["name"]


def test_count_notice_is_not_an_error_and_there_is_no_raise_exception():
    assert TEXT.count("RAISE NOTICE") == 2
    assert "RAISE EXCEPTION" not in TEXT
    assert "SET lock_timeout = '5s';" in TEXT and "SET statement_timeout = '60s';" in TEXT


#: Stored wordings that name the wrong person, requirement or activity: none may be written back.
RETIRED = (
    "Dependent KITAS (Child)",
    "Dependent KITAS (Parent)",
    "Spouse KITAS (KITAS Holder Spouse)",
    "Spouse KITAS (Variant)",
    "Second Home KITAS (Property)",
    "Second Home KITAS (Deposit)",
    "Second Home KITAS (Business)",
    "USD 130k deposit/properti",
    "via properti",
    "via deposito",
    "via pendirian usaha",
    "Living with KITAS holder",
    "Spouse of KITAS holder",
    "Spouse dependent",
    "Marriage-based",
    "Produksi film",
    "Syuting film",
    "Sports activities (variant",
    "Educational visits",
    "Visiting educational institutions",
    "Academic observation",
    "Educational seminars",
    "Multiple social/cultural",
    "Cultural events",
    "Multiple official visits",
    "Government duties",
    "Diplomatic activities",
    "Belajar di institusi",
    "Untuk pelajar",
    "Sponsor dari institusi",
    "IMTA",
    "part-time",
    "Transit purposes",
    "Age restrictions apply",
    "Marriage certificate required",
    "Tied to parent status",
    "Tied to child status",
    "Properti atas nama sendiri",
    "Deposito tidak boleh ditarik",
    "Perusahaan harus aktif",
    "Federation invitation required",
    "Officials only",
    "Official invitation required",
    "Wajib izin produksi",
    "Retirement living",
    "Cannot enroll in formal study programs",
)


def test_no_retired_wording_is_written_in_a_new_value():
    for code, fwd in FORWARD.items():
        for col, new in _data(fwd).items():
            for item in _items(new):
                for bad in RETIRED:
                    assert bad not in item, f"{code}.{col}: {bad!r} in {item!r}"
                if col == "name":
                    assert "Variant" not in item, code


def test_e31d_still_asks_for_the_marriage_of_the_parents():
    """The sheet of E31D asks for it and no other served field of the row says it."""
    assert "Proof of the marriage of the parents is required" in _items(
        _data(FORWARD["E31D"])["restrictions"]
    )


def test_e33_keeps_both_ways_with_their_conditions():
    """A deposit OR a property, each "or equivalent", the property in Indonesia."""
    way = _items(_data(FORWARD["E33"])["allowed_activities"])[0]
    deposit, house = way.split(", atau ")
    assert "US$130.000 atau setara" in deposit and "bank milik negara" in deposit
    assert "di Indonesia" in house and "US$1.000.000 atau setara" in house


#: Processing time is the owner's: no wording of it in any new or restored value.
PROCESSING = re.compile(
    r"processing|pemrosesan|proses penerbitan|turnaround|express|hari kerja|working days?|business days?",
    re.IGNORECASE,
)


def test_no_processing_time_wording_anywhere():
    for section in (FORWARD, ROLLBACK):
        for code, entry in section.items():
            for col, value in _data(entry).items():
                for item in _items(value):
                    assert not PROCESSING.search(item), (code, col, item)
    assert "processing_" not in "\n".join(
        line for line in TEXT.splitlines() if not line.lstrip().startswith("--")
    )


_EXCEPTION = re.compile(r"\bunless\b|terkecuali|kecuali", re.IGNORECASE)
_PLAIN_WORK_BAN = re.compile(
    r"^(no work\b|no working\b|dilarang bekerja|tidak boleh bekerja|must not work\b)", re.IGNORECASE
)


def test_no_plain_work_ban_next_to_an_official_sentence_with_its_own_exception():
    seen_exception_rows = set()
    for code, fwd in FORWARD.items():
        items = _items(fwd["set"].get("restrictions"))
        if any(_EXCEPTION.search(i) for i in items):
            seen_exception_rows.add(code)
            plain = [i for i in items if _PLAIN_WORK_BAN.search(i)]
            assert not plain, f"{code}: plain work ban {plain} next to an exception sentence"
        for item in items:
            assert not re.search(r"kecuali part-time", item, re.IGNORECASE), code
    # The rule is armed on real rows: the test would pass vacuously if the sentences vanished.
    assert {"E31C", "E31D", "E30A", "E30B", "E33A", "E33B", "E33C"} <= seen_exception_rows


def test_the_ruled_wordings_of_the_lane_owner():
    f = FORWARD
    assert f["E31B"]["set"]["restrictions"] == ["No work permitted"]
    assert f["E33F"]["set"]["restrictions"][0] == "No work permitted"
    assert "allowed_activities" not in f["E33F"]["set"]
    assert not any("studying" in i for i in f["E31H"]["set"]["allowed_activities"])
    assert f["C7C"]["set"]["allowed_activities"][0].startswith(
        "Memperlihatkan, menampilkan, atau mempertunjukkan"
    )
    assert f["C7C"]["set"]["allowed_activities"][-1] == "Maksimal 30 hari"
    e23 = f["E23"]["set"]["allowed_activities"]
    assert "Wajib memiliki izin bekerja dari Kementerian Tenaga Kerja" in e23
    assert any("RPTKA" in i for i in e23) and not any("IMTA" in i for i in e23)
    assert "restrictions" not in f["E23"]["set"] and "requirements" not in f["E23"]["set"]
    for code in ("E30A", "E30B"):
        assert f[code]["set"]["restrictions"][-1] == "Harus aktif mengikuti program pendidikan"
        assert len(f[code]["set"]["restrictions"]) == 4
    assert "Transit purposes" not in f["A36"]["set"]["restrictions"]
    assert len(f["A36"]["set"]["restrictions"]) == 2
    assert set(_data(f["A37"])) == {"requirements"}
    assert f["A37"]["set"]["requirements"][2] == f["A37"]["guard"]["requirements"][2]
    assert f["BRIDGING"]["guard"]["allowed_activities"] is None
    assert "name" not in f["E33"]["set"] and "name" not in f["E33F"]["set"]


@pytest.mark.parametrize("code", sorted(FORWARD))
def test_each_row_keeps_the_stored_name_prefix_or_leaves_name_alone(code):
    if "name" in FORWARD[code]["set"]:
        assert FORWARD[code]["guard"]["name"].split(" - ")[0] == code
