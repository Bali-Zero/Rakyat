"""Decode KBLI enrichment and validation responses."""

from __future__ import annotations

import json
import re


def parse_llm_json(raw: str) -> list[dict]:
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
    if "```" in text:
        fence = "```json" if "```json" in text else "```"
        text = text.split(fence, 1)[1].rsplit("```", 1)[0]
    parsed = json.loads(text.strip())
    if isinstance(parsed, list):
        return parsed
    return parsed.get("results", [])
