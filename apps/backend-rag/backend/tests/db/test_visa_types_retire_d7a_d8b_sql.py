"""Migration 503 (visa_types, D7A, D7B, D8A and D8B are not current visas): text contract.

The Postgres half is ``test_visa_types_retire_d7a_d8b_pg.py``, which imports the values from here.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

PATH = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "503_visa_types_retire_d7a_d7b_d8a_d8b.sql"
)
TEXT = PATH.read_text(encoding="utf-8")
FORWARD_TEXT, ROLLBACK_TEXT = TEXT.split("\n-- === ROLLBACK ===\n")

IDS = {"D7A": 220, "D7B": 221, "D8A": 223, "D8B": 224}
COLUMNS = (
    "name",
    "requirements",
    "restrictions",
    "allowed_activities",
    "benefits",
    "processing_time_normal",
    "duration",
    "cost_visa",
    "metadata",
)


# fmt: off
#: the stored rows, read from the public route on 2026-12-25: label, purpose, document, two benefits
_ROWS = {
    "D7A": ("Music Performance", "Music Performance", "Impresario contract",
            "Multiple entries for music tours", "Compensation allowed"),
    "D7B": ("Music Performance Crew", "Music Crew", "Crew status proof",
            "Multiple entries for touring crew", "Max 60 days per visit"),
    "D8A": ("Athletes", "Athletes", "Sports federation letter",
            "Multiple entries for competitions", "Prizes allowed"),
    "D8B": ("Sports Officials", "Sports Officials", "Official credentials",
            "Multiple entries for officiating", "Max 60 days per visit"),
}
#: what D7 rows and D8 rows share: the two restrictions and the two activities ({} is the variant)
_SHARED = {
    "D7": (["Officials only", "Official invitation required"],
           ["Multiple official visits (variant {})", "Government duties"]),
    "D8": (["Transit purposes only", "Limited stay per visit"],
           ["Multiple transit visits (variant {})", "Transit through Indonesia"]),
}
# fmt: on
OLD = {
    code: {
        "name": f"{code} - {label} (Multiple Entry)",
        "requirements": ["Passport valid 6 months", document],
        "restrictions": _SHARED[code[:2]][0],
        "allowed_activities": [x.format(code[2]) for x in _SHARED[code[:2]][1]],
        "benefits": [first, second],
        "processing_time_normal": "7-10 days",
        "duration": "60 days per entry (1/2 year validity)",
        "cost_visa": "Contact for quote",
        "metadata": {"series": "D", "purpose": purpose, "entry_type": "Multiple"},
    }
    for code, (label, purpose, document, first, second) in _ROWS.items()
}
NEW = {
    code: {
        "name": f"{code} - Not a current visa (see {code[:2]})",
        "requirements": [
            f"{code} is not a current visa: it is not in the official classification of visas "
            f"(M.IP-08.GR.01.01 of 2 May 2025). See {code[:2]}."
        ],
        "restrictions": [],
        "allowed_activities": [],
        "benefits": [],
        "processing_time_normal": None,
        "duration": "Not applicable",
        "cost_visa": "Not applicable",
        "metadata": {
            **OLD[code]["metadata"],
            "name_id": f"Bukan visa yang berlaku (lihat {code[:2]})",
            "retired": True,
            "replaced_by": [code[:2]],
            "retired_reason": "not in the official classification of visas M.IP-08.GR.01.01 of 2 May 2025",
        },
    }
    for code in IDS
}


def _lit(column, value):
    if value is None:
        return "NULL"
    if column == "metadata":
        return f"'{json.dumps(value)}'::jsonb"
    if isinstance(value, list):
        return "ARRAY[" + ", ".join(f"'{v}'" for v in value) + "]::text[]"
    return f"'{value}'"


def _section(mode, old, new, which):
    out = ["DO $$", "DECLARE", "    n integer;", "    total integer := 0;", "BEGIN"]
    for code, id_ in IDS.items():
        out.append("    UPDATE visa_types SET")
        out += [f"        {c} = {_lit(c, new[code][c])}," for c in COLUMNS]
        out += ["        last_updated = now()", f"    WHERE code = '{code}'"]
        out += [f"      AND {c} IS NOT DISTINCT FROM {_lit(c, old[code][c])}" for c in COLUMNS]
        out[-1] += ";"
        out += [
            "    GET DIAGNOSTICS n = ROW_COUNT;",
            "    IF n = 0 THEN",
            f"        RAISE NOTICE '503 {mode}: row {code} (id {id_} in production) skipped: it is missing "
            f"or does not hold the expected {which} values';",
            "    END IF;",
            "    total := total + n;",
        ]
    out += [f"    RAISE NOTICE '503 {mode}: % of 4 rows changed', total;", "END", "$$;"]
    return out


def _code_of(section):
    return [x for x in section.splitlines() if x.strip() and not x.lstrip().startswith("--")]


def test_number_is_503_and_there_is_one_rollback_section():
    assert PATH.name.startswith("503_")
    assert TEXT.count("-- === ROLLBACK ===") == 1


@pytest.mark.parametrize(
    ("section", "mode", "old", "new", "which"),
    [(FORWARD_TEXT, "forward", OLD, NEW, "old"), (ROLLBACK_TEXT, "rollback", NEW, OLD, "new")],
)
def test_every_statement_is_one_of_the_expected_ones(section, mode, old, new, which):
    """Old and new values written in full, 9 columns, 4 rows, and no other column, row or statement."""
    frame = (
        ["SET lock_timeout = '5s';", "SET statement_timeout = '60s';"] if mode == "forward" else []
    )
    assert _code_of(section) == frame + _section(mode, old, new, which)
    plain = re.sub(r"'(?:[^']|'')*'", "''", "\n".join(_code_of(section)))
    assert not re.search(r"\b(OR|DELETE|DROP|TRUNCATE|INSERT|EXCEPTION)\b", plain)


def test_the_source_and_what_is_left_alone_are_in_the_header():
    head = " ".join(
        x.removeprefix("--").strip() for x in TEXT.split("SET lock_timeout")[0].splitlines()
    )
    assert (
        "SOURCE: Keputusan Menteri Imigrasi dan Pemasyarakatan M.IP-08.GR.01.01 of 2 May 2025 on the "
        "classification of visas: none of the four codes occurs in it, nor in the site map of the "
        "Immigration website." in head
    )
    assert (
        "EMPTIED AS ON E28G: restrictions, allowed_activities, benefits, processing_time_" in head
    )
    assert "NOT HERE: renewable (already false) and category" in head
    assert '"NOT APPLICABLE" AS ON E28G: duration, cost_visa.' in head
    assert "EXPECTED: 4 rows changed on the first run, 0 on the second." in head


def test_the_route_reads_the_new_metadata_as_retired():
    from backend.app.routers import knowledge_visa as route

    for code in IDS:
        assert route._is_retired(NEW[code]["metadata"])
        assert not route._is_retired(OLD[code]["metadata"])
        assert code not in route._SHEET_LIST_FIELDS
        assert code not in route._DECREE_STAY_CODES | route._DECREE_OTHER_CODES


def test_the_comments_stay_within_the_width_of_494():
    assert max(len(x) for x in TEXT.splitlines() if x.lstrip().startswith("--")) <= 140


def test_the_stay_rules_do_not_bring_the_retired_codes_back():
    """scripts/enrich_visa_oracle_stay_rules.py writes the cards the assistant searches: no rule for a retired code."""
    text = (
        Path(__file__).resolve().parents[5] / "scripts/enrich_visa_oracle_stay_rules.py"
    ).read_text(encoding="utf-8")
    codes = set(re.findall(r'^    "([A-F]\d{1,2}[A-Z]?)": ', text, re.M))
    assert {"C7A", "D7", "D12"} <= codes and not codes & set(IDS)
