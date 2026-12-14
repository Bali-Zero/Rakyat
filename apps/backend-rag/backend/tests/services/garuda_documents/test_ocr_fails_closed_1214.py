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
async def test_huge_integer_rating_is_unrated_not_an_exception(monkeypatch):
    content = f'{{"full_name": "A B", "self_confidence": {{"full_name": {10**400}}}}}'
    _stub_reply(monkeypatch, {"message": {"content": content}})
    result = await _run_one_pass("aW1hZ2U=")
    assert result is not None
    assert result.self_confidence["full_name"] is None


@pytest.mark.parametrize("bad", [85, -1, math.inf, -math.inf, math.nan, 10**400, True, "0.9"])
def test_out_of_range_rating_is_unrated(bad):
    assert _as_rating(bad) is None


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
