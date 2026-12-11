"""JSON written with the standard library, value for value as orjson wrote it here.

orjson 3.10.6-3.13.0 can write past its buffer while serializing (CVE-2026-120506) and can swap one object
key for another while parsing (CVE-2026-111182); no fixed release exists (2026-12-11). Our code does not
call it. It stays installed because langgraph-sdk imports it: see `.pip-audit-ignore.md`.
"""

from __future__ import annotations

import dataclasses
import json
import math
from collections.abc import Callable
from datetime import date, datetime, time
from enum import Enum
from typing import Any
from uuid import UUID

from starlette.responses import JSONResponse


def _native(value: Any) -> Any:
    """What orjson serialized by itself and the standard library refuses."""
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        names = getattr(value, "__dict__", None) or [f.name for f in dataclasses.fields(value)]
        return {name: getattr(value, name) for name in names if not name.startswith("_")}
    raise TypeError(f"Type is not JSON serializable: {type(value).__name__}")


def _native_or_text(value: Any) -> Any:
    try:
        return _native(value)
    except TypeError:
        return str(value)


def _without_non_finite(value: Any, default: Callable[[Any], Any]) -> Any:
    """The same document with NaN and the infinities as null, the way orjson wrote them."""
    if value is None or isinstance(value, (str, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        finite = (
            (_without_non_finite(k, default) if isinstance(k, float) else k, v)
            for k, v in value.items()
        )
        return {k: _without_non_finite(v, default) for k, v in finite}
    if isinstance(value, (list, tuple)):
        return [_without_non_finite(v, default) for v in value]
    return _without_non_finite(default(value), default)


def _write(value: Any, default: Callable[[Any], Any]) -> str:
    def text(document: Any) -> str:
        return json.dumps(
            document, ensure_ascii=False, allow_nan=False, separators=(",", ":"), default=default
        )

    try:
        return text(value)
    except (
        ValueError
    ):  # a NaN or an infinity, so walk the document; a cycle fails again in the walk
        return text(_without_non_finite(value, default))


def dumps(value: Any) -> str:
    """Compact JSON text; a type JSON does not know is written as its `str()`."""
    return _write(value, _native_or_text)


class PlainJSONResponse(JSONResponse):
    """The default response of the apps: compact UTF-8 JSON, NaN and infinities as null."""

    def render(self, content: Any) -> bytes:
        return _write(content, _native).encode("utf-8")
