"""Fly-side client of the Pro Mac OCR service for a passport, a permit, a tax card (NPWP) or a NIB.

Uses the same PASSPORT_OCR_URL / PASSPORT_OCR_TOKEN as the passport scan. A value read from the
page is never logged: only the kind and the exception type.
"""

from __future__ import annotations

import base64
import logging
import os
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 25.0  # the kita request budget is 30 s
# Same as the Scan button: Pro worst case is 20 s Apple Vision + 70 s Qwen. Stays under the
# passport OCR job lease (LEASE_SECONDS - 10 = 290 s).
_PASSPORT_TIMEOUT_SECONDS = 100.0


class ProOcrUnavailable(RuntimeError):
    """The Pro service is not configured, unreachable or answered something unusable."""


class ProOcrUnreadable(RuntimeError):
    """The Pro service read the page and found nothing it could trust."""


async def read_document(kind: str, data: bytes, mime_type: str) -> dict[str, Any]:
    """The fields of a page of this kind ("visa", "npwp", "nib"); raises ProOcrUnreadable / ProOcrUnavailable."""
    return await _post(
        "/v1/document-ocr",
        {"image_base64": base64.b64encode(data).decode(), "mime_type": mime_type, "kind": kind},
        timeout=_TIMEOUT_SECONDS,
        label=f"document_ocr kind={kind}",
    )


async def read_passport(data: bytes, mime_type: str) -> dict[str, Any]:
    """The fields of a passport biodata page; raises ProOcrUnreadable / ProOcrUnavailable."""
    return await _post(
        "/v1/passport-ocr",
        {"image_base64": base64.b64encode(data).decode(), "mime_type": mime_type},
        timeout=_PASSPORT_TIMEOUT_SECONDS,
        label="passport_ocr",
    )


async def _post(
    path: str, payload: dict[str, Any], *, timeout: float, label: str
) -> dict[str, Any]:
    url = os.environ.get("PASSPORT_OCR_URL", "")
    token = os.environ.get("PASSPORT_OCR_TOKEN", "")
    if not (url and token):
        raise ProOcrUnavailable("not_configured")
    try:
        async with httpx.AsyncClient(timeout=timeout) as http:
            response = await http.post(
                f"{url.rstrip('/')}{path}",
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
            )
    except Exception as exc:
        logger.warning("%s via Pro unreachable (%s)", label, type(exc).__name__)
        raise ProOcrUnavailable(type(exc).__name__) from exc
    if response.status_code == 422:
        raise ProOcrUnreadable(label)
    if response.status_code != 200:
        logger.warning("%s via Pro failed: HTTP %s", label, response.status_code)
        raise ProOcrUnavailable(f"http {response.status_code}")
    try:
        body = response.json()
    except Exception as exc:
        raise ProOcrUnavailable("bad_body") from exc
    fields = body.get("fields") if isinstance(body, dict) and body.get("ok") is True else None
    if not isinstance(fields, dict):
        raise ProOcrUnavailable("bad_body")
    return fields
