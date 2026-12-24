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
    calculate_evidence_score,
)

GATE = 0.15
BACKEND = Path(__file__).resolve().parents[6] / "backend"
SHEETS = BACKEND / "services/visa_engine/families/law"
SEED = BACKEND / "migrations/scripts/seed_visa_types_complete_2026.py"


def _codes():
    sheets = {p.stem for p in SHEETS.glob("*/*.json")}
    seed = set(re.findall(r'"code":\s*"([A-F]\d{1,2}[A-Z]?)"', SEED.read_text(encoding="utf-8")))
    assert len(sheets) > 50 and len(seed) > 50, "the visa codes are not where this test looks"
    return sorted(c for c in sheets | seed if len(c) <= 3)


def _score(question, text):
    return calculate_evidence_score([{"score": 0.72}], [text], question)


def test_every_short_visa_code_is_listed():
    assert [c for c in _codes() if c.lower() not in _SHORT_IDENTIFIERS] == []


@pytest.mark.parametrize(
    "question", ["how much is the {}", "quanto costa il {}", "berapa harga {}", "what is a {}?"]
)
def test_a_question_that_names_only_the_code_finds_its_row(question):
    under = [c for c in _codes() if _score(question.format(c), f"{c} visa: 5.000.000 IDR.") < GATE]
    assert under == []


@pytest.mark.parametrize(
    ("question", "text"),
    [
        ("how much is the D12", "C18 visa: 5.000.000 IDR."),
        ("how much is the C10?", "C10A - Religious Speaker."),
        ("how much is the C6", "Order ABC61 was shipped."),
    ],
)
def test_the_row_of_another_code_is_not_evidence(question, text):
    assert _score(question, text) < GATE
