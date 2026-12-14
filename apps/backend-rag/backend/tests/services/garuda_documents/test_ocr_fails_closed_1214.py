"""OCR fails closed on malformed or out-of-range model output (FIX-1212 G35)."""

from __future__ import annotations

import json
import math
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.app.core.config import settings
from backend.services.garuda_documents import ocr_client
from backend.services.garuda_documents.confidence import (
    classify_fields,
    to_review_fields,
    to_uncertain_fields,
)
from backend.services.garuda_documents.models import (
    REVIEW_FIELD_VALUE_MAX_LENGTH,
    PassportReviewFieldName,
)
from backend.services.garuda_documents.ocr_client import OcrPassResult, _as_rating, _run_one_pass

_FIELDS = [f.value for f in PassportReviewFieldName]


def _stub_reply(monkeypatch, body: dict) -> None:
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json = MagicMock(return_value=body)
    client = AsyncMock()
    client.post = AsyncMock(return_value=resp)
    monkeypatch.setattr(ocr_client, "_get_client", lambda: client)
    monkeypatch.setattr(settings, "ollama_url", "http://127.0.0.1:11434", raising=False)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"message": "a string"},
        {"message": {"content": None}},
        {"message": {"content": json.dumps(["not", "an", "object"])}},
    ],
)
async def test_malformed_reply_is_unreadable_not_an_exception(monkeypatch, body):
    _stub_reply(monkeypatch, body)
    assert await _run_one_pass("aW1hZ2U=") is None


@pytest.mark.asyncio
async def test_huge_integer_rating_is_bad_not_an_exception(monkeypatch):
    content = f'{{"full_name": "A B", "self_confidence": {{"full_name": {10**400}}}}}'
    _stub_reply(monkeypatch, {"message": {"content": content}})
    result = await _run_one_pass("aW1hZ2U=")
    assert result is not None
    assert result.self_confidence["full_name"] == 0.0


@pytest.mark.parametrize(
    "bad", [85, -1, math.inf, -math.inf, math.nan, 10**400, 1.0000001, 1.5, -0.0001, -0.5]
)
def test_out_of_range_rating_is_a_bad_rating_scored_zero(bad):
    # Fail closed: a bad rating is NOT neutral/unrated, it drags the field under threshold.
    assert _as_rating(bad) == 0.0


@pytest.mark.parametrize("absent", [True, "0.9", None, [0.9], {}])
def test_non_numeric_rating_is_unrated(absent):
    assert _as_rating(absent) is None


@pytest.mark.parametrize("good", [0.0, 0.8, 1.0, 1])
def test_in_range_rating_is_kept(good):
    assert _as_rating(good) == float(good)


def _pass(value: str) -> OcrPassResult:
    return OcrPassResult(
        values=dict.fromkeys(_FIELDS, value),
        self_confidence=dict.fromkeys(_FIELDS, 0.95),
    )


def test_overlong_agreed_value_is_not_confident_and_does_not_raise():
    long_value = "X" * (REVIEW_FIELD_VALUE_MAX_LENGTH + 88)
    assert len(long_value) == 600
    verdicts = classify_fields(_pass(long_value), _pass(long_value))
    assert not any(v.confident for v in verdicts)
    assert len(to_uncertain_fields(verdicts)) == len(_FIELDS)
    with pytest.raises(ValueError, match="requires every field confident"):
        to_review_fields(verdicts)  # the caller's own guard, never a ReviewField 500


def test_value_at_the_limit_stays_confident():
    value = "X" * REVIEW_FIELD_VALUE_MAX_LENGTH
    verdicts = classify_fields(_pass(value), _pass(value))
    assert all(v.confident for v in verdicts)
    assert len(to_review_fields(verdicts)) == len(_FIELDS)


def _rated(value: str, rating) -> OcrPassResult:
    return OcrPassResult(
        values=dict.fromkeys(_FIELDS, value),
        self_confidence=dict.fromkeys(_FIELDS, rating),
    )


@pytest.mark.parametrize("bad", [-1, math.nan, -math.inf, 85, math.inf, 10**400])
@pytest.mark.parametrize("order", [0, 1])
def test_one_bad_rating_vetoes_the_field_whatever_the_other_pass_says(bad, order):
    # main: 0.9 with -1/NaN/-inf/85/inf is LOW_CONFIDENCE (avg under 0.80 or NaN); round 1 of
    # this PR made it READY. 85/inf passed on main; failing them closed is stricter.
    good = _rated("AB", 0.9)
    broken = _rated("AB", _as_rating(bad))
    passes = (good, broken) if order == 0 else (broken, good)
    verdicts = classify_fields(*passes)
    assert not any(v.confident for v in verdicts)
    assert len(to_uncertain_fields(verdicts)) == len(_FIELDS)


def test_a_perfect_rating_does_not_rescue_a_bad_one():
    verdicts = classify_fields(_rated("AB", 1.0), _rated("AB", _as_rating(1.0000001)))
    assert not any(v.confident for v in verdicts)


@pytest.mark.parametrize("edge", [1.0, 0.0])
def test_boundary_ratings_are_accepted_as_ratings(edge):
    assert _as_rating(edge) == edge
    # 1.0 with 0.9 clears 0.80; 0.0 with 0.9 does not: a real rating, scored as given.
    verdicts = classify_fields(_rated("AB", 0.9), _rated("AB", edge))
    assert all(v.confident for v in verdicts) is (edge == 1.0)


def test_absent_rating_keeps_main_behaviour():
    # Differential against origin/main (confidence.py + ocr_client.py): an absent rating on one
    # pass leaves the other pass alone (READY at 0.9); absent on both stays uncertain.
    one = classify_fields(_rated("AB", 0.9), _rated("AB", None))
    assert all(v.confident for v in one)
    none = classify_fields(_rated("AB", None), _rated("AB", None))
    assert not any(v.confident for v in none)
