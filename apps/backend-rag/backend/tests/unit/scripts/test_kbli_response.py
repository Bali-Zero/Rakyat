"""Contract shared by KBLI enrichment, generation and validation."""

import json

import pytest

from scripts.kbli_response import parse_llm_json


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (' <think>ignore\nthis</think> [{"code": 1}] ', [{"code": 1}]),
        ('before ```\n{"results": [2]}\n``` after', [2]),
        ("```notes``` then ```json\n[3]\n```", [3]),
        ("{}", []),
    ],
)
def test_parse_llm_json(raw, expected):
    assert parse_llm_json(raw) == expected


def test_invalid_json_raises_for_the_caller():
    with pytest.raises(json.JSONDecodeError):
        parse_llm_json("```json\n[broken]\n```")
