"""Local-first OCR over qwen2.5vl:7b (guardrail G-OCR-LOCAL — never a cloud endpoint).

qwen3.5 Q4_K_M strips vision weights (CLAUDE.md §9): qwen2.5vl:7b is the only model on
this fleet confirmed to do vision OCR, and it must be called with the Ollama chat
`"images": [base64]` shape.

Confidence design (DECISIONS.md Q7 defers the THRESHOLD to L5, but not to an unverifiable
number): qwen2.5vl has no native per-field confidence score, and an LLM's own self-rated
confidence is not, on its own, trustworthy evidence. This client therefore runs the
extraction TWICE per document (independent chat turns) and treats per-field agreement
between the two passes as the primary confidence signal — a field only both passes read
identically is far more likely correct than one either pass alone reports high self-rated
confidence for. `confidence.py` combines this with the self-rating; it does not use the
self-rating alone.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import math
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from backend.app.core.config import settings
from backend.services.garuda_documents.models import PassportReviewFieldName

logger = logging.getLogger(__name__)

OLLAMA_MODEL = "qwen2.5vl:7b"


class OcrEgressBlocked(RuntimeError):
    """OLLAMA_URL does not resolve to a loopback destination (guardrail G-OCR-LOCAL)."""


def _assert_loopback_ollama_url(url: str) -> None:
    """Refuses to send an identity-document image anywhere but the local Ollama host.

    Binds the *destination string*, not the network path — a loopback-bound reverse
    proxy would still defeat it. Accepted: the realistic failure this guards against is
    a misconfigured OLLAMA_URL env var, not an adversary already on the box.
    """
    host = urlsplit(url).hostname
    if host == "localhost":
        return
    try:
        if host is not None and ipaddress.ip_address(host).is_loopback:
            return
    except ValueError:
        pass  # host is a non-IP hostname (not "localhost") -- falls through to refuse below
    raise OcrEgressBlocked(
        f"garuda_documents: OLLAMA_URL host {host!r} is not loopback — refusing to send "
        "passport OCR image (guardrail G-OCR-LOCAL)"
    )

_PROMPT = """You are reading a passport biodata page photo. Extract exactly these fields:
full_name, passport_number, nationality, passport_expiry_date (ISO YYYY-MM-DD if legible).
If a field is not legible or not present, set its value to null.
Respond with ONLY a JSON object, no prose, no markdown fences:
{"full_name": "...", "passport_number": "...", "nationality": "...", \
"passport_expiry_date": "...", "self_confidence": {"full_name": 0.0-1.0, ...}}
"""

_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=120.0,
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
        )
    return _client


async def close_ocr_client() -> None:
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()


@dataclass(frozen=True)
class OcrPassResult:
    values: dict[str, str | None]
    # `None` means THE MODEL DID NOT RATE THIS FIELD — deliberately distinct from
    # `0.0`, which means "rated, and rated as worthless". Collapsing the two was the
    # 2026-08-26 calibration's largest single finding: qwen2.5vl emits
    # `self_confidence` per PASS, wholesale, and omits it for everything except
    # `full_name` on roughly half the passes.
    self_confidence: dict[str, float | None]


async def is_ocr_available() -> bool:
    try:
        client = _get_client()
        resp = await client.get(f"{settings.ollama_url}/api/tags", timeout=3.0)
        if resp.status_code != 200:
            return False
        names = {m.get("name") for m in resp.json().get("models", [])}
        return OLLAMA_MODEL in names
    except (httpx.HTTPError, ValueError, KeyError):
        logger.debug("garuda_documents: Ollama not reachable at %s", settings.ollama_url)
        return False


async def _run_one_pass(image_base64: str) -> OcrPassResult | None:
    client = _get_client()
    payload = {
        "model": OLLAMA_MODEL,
        "messages": [{"role": "user", "content": _PROMPT, "images": [image_base64]}],
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.2},
    }
    try:
        _assert_loopback_ollama_url(settings.ollama_url)
        resp = await client.post(f"{settings.ollama_url}/api/chat", json=payload)
        resp.raise_for_status()
        content = resp.json()["message"]["content"]
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("model reply is not a JSON object")
    except OcrEgressBlocked:
        logger.error("garuda_documents: OCR pass refused — non-loopback OLLAMA_URL (G-OCR-LOCAL)")
        return None
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError) as exc:
        logger.warning("garuda_documents: OCR pass failed (%s)", type(exc).__name__)
        return None

    values = {f.value: parsed.get(f.value) for f in PassportReviewFieldName}
    raw_conf = parsed.get("self_confidence")
    if not isinstance(raw_conf, dict):
        # A list, a string, or absent: no per-field ratings exist. NOT zeros —
        # see the field comment on OcrPassResult.
        raw_conf = {}
    self_confidence = {f.value: _as_rating(raw_conf.get(f.value)) for f in PassportReviewFieldName}
    return OcrPassResult(values=values, self_confidence=self_confidence)


def _is_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _as_rating(v: object) -> float | None:
    """Absent / non-numeric -> None (unrated, as on main). A number outside [0, 1]
    (NaN, inf, negative, >1) is a BAD rating, not an absent one: it maps to 0.0 so the
    existing average drags the field under CONFIDENCE_THRESHOLD (fail closed)."""
    if not _is_number(v):
        return None
    try:
        r = float(v)  # type: ignore[arg-type]  # huge ints raise OverflowError
    except OverflowError:
        return 0.0
    return r if math.isfinite(r) and 0.0 <= r <= 1.0 else 0.0


async def extract_passport_biodata_dual_pass(
    image_base64: str,
) -> tuple[OcrPassResult, OcrPassResult] | None:
    """Runs the extraction twice, concurrently (the two passes are independent — running
    them serially only doubled request latency for no correctness benefit). Returns None
    if either pass fails outright (service.py treats that as
    DOCUMENT_PROCESSING_UNAVAILABLE, never as a silent zero-confidence result).
    """
    pass_a, pass_b = await asyncio.gather(_run_one_pass(image_base64), _run_one_pass(image_base64))
    if pass_a is None or pass_b is None:
        return None
    return pass_a, pass_b
