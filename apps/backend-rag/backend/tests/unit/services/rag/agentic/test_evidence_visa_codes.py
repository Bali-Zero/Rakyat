"""A short visa code is the subject of the question for the evidence score.

"How much is the D12" lost its only subject, because words of three characters are dropped unless they are listed, and the
assistant abstained in front of the D12 row (0.08 against a gate of 0.15). 11 of the 63 short codes were listed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from backend.services.rag.agentic.reasoning_utils import (
    _SHORT_IDENTIFIERS,
    _VISAS_WITH_KINDS,
    calculate_evidence_score,
)

GATE = 0.15
BACKEND = Path(__file__).resolve().parents[6] / "backend"
SHEETS = BACKEND / "services/visa_engine/families/law"
SEED = BACKEND / "migrations/scripts/seed_visa_types_complete_2026.py"
ONLY_IN_PRODUCTION = {
    "D7A",
    "D7B",
    "D8A",
    "D8B",
}  # rows of visa_types that no file creates: retired by migration 503, still readable by code
INTERNSHIP = "C22A&B Internship (60 Days): 4.800.000 IDR"  # rows of the official price list
STUDENT = "E30A Education Visa (1 Year): 9.000.000 IDR"
MUSIC = "C7A,B,C — Music/Art: 4.500.000 IDR"
SPORTS = "C8A,B Sports Events: 4.000.000 IDR"


def _codes():
    sheets = {p.stem for p in SHEETS.glob("*/*.json")}
    seed = set(re.findall(r'"code":\s*"([A-F]\d{1,2}[A-Z]?)"', SEED.read_text(encoding="utf-8")))
    assert len(sheets) > 50 and len(seed) > 50, "the visa codes are not where this test looks"
    return sorted(sheets | seed | ONLY_IN_PRODUCTION)


def _short():
    return [c for c in _codes() if len(c) <= 3]


def _score(question, text):
    return calculate_evidence_score([{"score": 0.72}], [text], question)


def test_every_short_visa_code_is_listed():
    assert [c for c in _short() if c.lower() not in _SHORT_IDENTIFIERS] == []


def test_the_visas_with_kinds_are_listed():
    assert {
        c[:-1].lower() for c in _codes() if re.fullmatch(r"[A-F]\d+[A-Z]", c)
    } == _VISAS_WITH_KINDS


@pytest.mark.parametrize(
    "question", ["how much is the {}", "quanto costa il {}", "berapa harga {}", "what is a {}?"]
)
def test_a_question_that_names_only_the_code_finds_its_row(question):
    under = [c for c in _codes() if _score(question.format(c), f"{c} visa: 5.000.000 IDR.") < GATE]
    assert under == []


@pytest.mark.parametrize(
    "form", ["how much is the {}", "how much is the {}?", "Berapa harga {}?", "quanto costa il {}"]
)
@pytest.mark.parametrize(
    ("code", "row"),
    [
        ("C22", INTERNSHIP),
        ("E30", STUDENT),
        ("C8", SPORTS),
        ("D7", "D7B visa"),
        ("E28", "E28A visa"),
        ("E33", "E33G Remote Worker"),
        # The list writes one row for several kinds.
        ("C7B", MUSIC),
        ("C7C", MUSIC),
        ("C8B", SPORTS),
        ("C22B", INTERNSHIP),
    ],
)
def test_the_kinds_of_a_visa_are_evidence_for_it(form, code, row):
    """C22 and E30 are in the price list only as their kinds, and C7B, C7C, C8B and C22B only as a letter of a row."""
    assert _score(form.format(code), row) >= GATE


@pytest.mark.parametrize(
    ("question", "text"),
    [
        ("how much is the D12", "C18 visa: 5.000.000 IDR."),
        ("how much is the C6", "Order ABC61 was shipped."),
        ("how much is the C1", "C10 Speaker Visa: 3.500.000 IDR"),
        ("how much is the C2", INTERNSHIP),
        ("how much is the C8", "Order ABC8A was shipped."),
        ("how much is the C7B", "C7A visa: 4.500.000 IDR."),
        ("how much is the C7A", "C7 visa: 4.500.000 IDR."),
        ("how much is the C7A", "C7AB was shipped."),
        # Words that look like a visa with a letter.
        ("how much is the D2", "Our D2C brand sells soap."),
        ("what is a C2", "A C2C marketplace."),
        ("how much is the C10", "The C100 engine."),
        ("what is the B1?", "The office is in Blok B1A."),
        ("what is a D2B", "D2C,B is a trade model."),
        # Not one letter each, or not in capitals: no row of kinds.
        ("how much is the C7C", "C7A,Club of the city"),
        ("how much is the C7B", "c7a,b of the file"),
        ("how much is the C22C", INTERNSHIP),
        ("how much is the C8B", "XC8A,B was shipped."),
    ],
)
def test_the_row_of_another_code_is_not_evidence(question, text):
    assert _score(question, text) < GATE


def test_only_a_visa_code_loses_its_last_letter():
    assert _score("what is the OSS", "The osso is a bone, ossa are bones.") < GATE
