"""Passport OCR service for the Pro Mac (Apple Vision + MRZ, Qwen fallback).

Fly has no Ollama and cloud OCR is disabled, so kita's passport scan calls this
small HTTP service over HTTPS with a bearer token. Nothing recognised here is
ever logged: only engine, counts and timings.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hmac
import logging
import os
import re
import time
from typing import Any

import httpx
from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.app.utils.crm_utils import extract_json_from_llm_response
from backend.services.intake import apple_vision_ocr
from backend.services.intake.extract import _find_td3_mrz_pair
from backend.services.passport_scan.prompt import PASSPORT_OCR_PROMPT
from backend.utils.passport_normalize import mrz_check_ok, normalize_date, title_case_name

logger = logging.getLogger(__name__)

# MRZ name and country fields are letters only and carry no check digit, so an OCR
# digit there is a misread letter (Apple Vision reads the O of UTO as 0).
_MRZ_ALPHA = str.maketrans("012578", "OIZSTB")


def _alpha(field: str) -> str:
    return field.translate(_MRZ_ALPHA)


def parse_td3_mrz(text: str) -> dict[str, Any] | None:
    """Parse a TD3 passport MRZ from OCR text; None unless all three check digits pass."""
    pair = _find_td3_mrz_pair([text])
    if pair is None:
        return None
    line1, line2, _page = pair
    if not (
        mrz_check_ok(line2, 0, 9, 9)
        and mrz_check_ok(line2, 13, 19, 19)
        and mrz_check_ok(line2, 21, 27, 27)
    ):
        return None

    surname_raw, _, given_raw = _alpha(line1[5:44]).partition("<<")
    surname = title_case_name(re.sub(r" +", " ", surname_raw.replace("<", " ")).strip())
    given = title_case_name(re.sub(r" +", " ", given_raw.replace("<", " ")).strip())
    full_name = " ".join(p for p in (given, surname) if p) or None
    gender = line2[20] if line2[20] in ("M", "F") else None

    return {
        "passport_number": line2[0:9].replace("<", "").strip() or None,
        "expiry_date": normalize_date(line2[21:27]),
        "date_of_birth": normalize_date(line2[13:19]),
        "surname": surname or None,
        "given_names": given or None,
        "full_name": full_name,
        "gender": gender,
        "nationality": _alpha(line2[10:13]).replace("<", "").strip() or None,
        "issuing_country": _alpha(line1[2:5]).replace("<", "").strip() or None,
        "birthplace": None,
        "mrz_line1": line1,
        "mrz_line2": line2,
        "confidence": 0.99,
    }


def _pdf_first_page_png(data: bytes) -> bytes:
    import fitz  # pymupdf

    with fitz.open(stream=data, filetype="pdf") as doc:
        return doc[0].get_pixmap(dpi=200).tobytes("png")


async def _qwen(img: bytes) -> dict[str, Any] | None:
    url = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    model = os.environ.get("PASSPORT_OCR_QWEN_MODEL", "qwen2.5vl:7b")
    payload = {
        "model": model,
        "prompt": PASSPORT_OCR_PROMPT,
        "images": [base64.b64encode(img).decode()],
        "stream": False,
        "options": {"temperature": 0.1, "num_predict": 2000},
    }
    try:
        async with httpx.AsyncClient(timeout=90.0) as http:
            resp = await http.post(f"{url}/api/generate", json=payload)
        if resp.status_code != 200:
            logger.warning("passport_ocr qwen http=%s", resp.status_code)
            return None
        parsed = extract_json_from_llm_response(resp.json().get("response", ""))
    except Exception as exc:
        logger.warning("passport_ocr qwen failed: %s", type(exc).__name__)
        return None
    return parsed if isinstance(parsed, dict) and parsed else None


async def read_passport(image: bytes, mime_type: str) -> tuple[dict[str, Any], str] | None:
    """Return (fields, engine) or None when the page cannot be read."""
    started = time.monotonic()
    img = image
    try:
        if mime_type == "application/pdf" or image[:4] == b"%PDF":
            img = _pdf_first_page_png(image)
    except Exception as exc:
        logger.warning("passport_ocr pdf render failed: %s", type(exc).__name__)
        return None

    if apple_vision_ocr.available():
        try:
            result = await apple_vision_ocr.recognize(img, timeout=60)
            text = apple_vision_ocr.group_rows(result["observations"])
            fields = parse_td3_mrz(text)
            if fields:
                logger.info(
                    "passport_ocr engine=apple_vision_mrz ms=%d",
                    (time.monotonic() - started) * 1000,
                )
                return fields, "apple_vision_mrz"
            logger.info("passport_ocr apple_vision: no valid MRZ, falling back")
        except Exception as exc:  # AppleVisionUnavailable / AppleVisionError / anything
            logger.warning("passport_ocr apple_vision failed: %s", type(exc).__name__)

    fields = await _qwen(img)
    if fields:
        logger.info("passport_ocr engine=qwen ms=%d", (time.monotonic() - started) * 1000)
        return fields, "qwen"
    logger.info("passport_ocr unreadable ms=%d", (time.monotonic() - started) * 1000)
    return None


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class PassportOcrRequest(BaseModel):
    image_base64: str = Field(..., max_length=14_000_000)
    mime_type: str = "image/jpeg"


@app.on_event("startup")
async def _warm_up() -> None:
    if not apple_vision_ocr.available():
        return

    async def _prepare() -> None:
        try:
            await apple_vision_ocr.prepare()
        except Exception as exc:
            logger.warning("passport_ocr warm-up failed: %s", type(exc).__name__)

    app.state.warm_up_task = asyncio.create_task(_prepare())


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "apple_vision": apple_vision_ocr.available()}


@app.post("/v1/passport-ocr")
async def passport_ocr(body: PassportOcrRequest, authorization: str | None = Header(None)):
    expected = os.environ.get("PASSPORT_OCR_TOKEN", "")
    if not expected:
        return JSONResponse({"ok": False, "error": "not_configured"}, status_code=503)
    supplied = ""
    if authorization and authorization.startswith("Bearer "):
        supplied = authorization[len("Bearer ") :]
    if not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
        return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)

    raw = body.image_base64
    if "," in raw:
        raw = raw.split(",", 1)[1]
    try:
        image = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return JSONResponse({"ok": False, "error": "invalid_base64"}, status_code=400)

    result = await read_passport(image, body.mime_type)
    if result is None:
        return JSONResponse({"ok": False, "error": "unreadable"}, status_code=422)
    fields, engine = result
    return {"ok": True, "engine": engine, "fields": fields}
