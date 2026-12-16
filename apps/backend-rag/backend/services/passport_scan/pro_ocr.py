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
import io
import json
import logging
import os
import re
import sys
import time
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException

from backend.app.utils.crm_utils import extract_json_from_llm_response
from backend.services.intake import apple_vision_ocr
from backend.services.intake.extract import _find_td3_mrz_pair
from backend.services.passport_scan import doc_fields
from backend.services.passport_scan.prompt import PASSPORT_BIRTHPLACE_PROMPT, PASSPORT_OCR_PROMPT
from backend.services.passport_scan.visa_evidence import VisaReadings, single_visa_record
from backend.utils.passport_normalize import (
    mrz_check_digit,
    mrz_check_ok,
    normalize_date,
    normalize_nationality,
    title_case_name,
)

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

    dob = normalize_date(line2[13:19])
    if dob:
        try:
            d = date.fromisoformat(dob)
            if d > date.today():  # MRZ has a two-digit year: a future birth date is last century
                dob = d.replace(year=d.year - 100).isoformat()
        except ValueError:  # 29 Feb in a non-leap year after the shift
            dob = None
    return {
        "passport_number": line2[0:9].replace("<", "").strip() or None,
        "expiry_date": normalize_date(line2[21:27]),
        "date_of_birth": dob,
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


_HEIF_BRANDS = {b"heic", b"heix", b"mif1", b"msf1", b"hevc", b"heim", b"heis"}


def _is_decodable_image(data: bytes) -> bool:
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
    except Exception as exc:
        logger.info("passport_ocr not an image: %s", type(exc).__name__)
        return False
    return True


_PDF_CHILD = Path(__file__).with_name("pdf_render_child.py")
_MAX_PNG_BYTES = 50_000_000
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_CHILD_ENV_KEYS = ("PATH", "LANG", "LC_ALL", "TMPDIR")  # no token, no OLLAMA_URL
_render_slots = asyncio.Semaphore(2)


async def _pdf_child(data: bytes, *mode: str) -> bytes | None:
    """What the child process made of page 1 under a wall-clock timeout; None if refused."""
    timeout = float(os.environ.get("PASSPORT_OCR_PDF_TIMEOUT", "10"))
    async with _render_slots:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            str(_PDF_CHILD),
            *mode,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env={k: os.environ[k] for k in _CHILD_ENV_KEYS if k in os.environ},
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(data), timeout=timeout)
        except BaseException as exc:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            if isinstance(exc, asyncio.TimeoutError):
                logger.warning("passport_ocr pdf render timed out")
                return None
            raise
    return out if proc.returncode == 0 and len(out) <= _MAX_PNG_BYTES else None


async def _pdf_first_page_png(data: bytes, *mode: str) -> bytes | None:
    """Render page 1 in a child process; None if refused."""
    out = await _pdf_child(data, *mode)
    return out if out and out.startswith(_PNG_MAGIC) else None


class QwenUnavailable(RuntimeError):
    """Qwen could not be reached or answered with an error (not 'nothing readable')."""


_PASSPORT_NUMBER = re.compile(r"[A-Z0-9]{6,9}")
# On an image with no passport Qwen echoes the prompt's example number, or drifts from it.
_PROMPT_EXAMPLE_STEM = "XX12345"
# The prompt's template values, null spelled as text and stock placeholder names, keyed
# with underscores and runs of spaces folded to one space.
_PLACEHOLDERS = frozenset(
    {
        "GIVEN NAMES SURNAME",
        "SURNAME GIVEN NAMES",
        "GIVEN NAMES",
        "SURNAME",
        "YYYY-MM-DD",
        "M OR F",
        "CITY, COUNTRY",
        "COUNTRY CODE",
        "NULL",
        "NONE",
        "N/A",
        "UNKNOWN",
        "JANE DOE",
        "JOHN DOE",
    }
)
# The words of the prompt's name templates, singular and plural: a name made only of them is
# the template drifting ("GIVEN NAME SURNAME", "SURNAMES"), not a name read on the page.
_TEMPLATE_NAME_WORDS = frozenset({"GIVEN", "NAME", "NAMES", "SURNAME", "SURNAMES"})
_ASCII_DIGITS = frozenset("0123456789")
_MRZ_NUMBER_FIELD = re.compile(r"[A-Z0-9]+<*")  # filler only at the end of the field
# Names and nationality must carry a letter; the other text fields only must not be filler.
_QWEN_WORD_FIELDS = frozenset({"full_name", "surname", "given_names", "nationality"})
_QWEN_TEXT_FIELDS = (
    "expiry_date",
    "full_name",
    "surname",
    "given_names",
    "gender",
    "date_of_birth",
    "birthplace",
    "nationality",
)


def _text(value: Any) -> str | None:
    """A string Qwen read; None for a non-string, bare filler or a placeholder."""
    if not isinstance(value, str) or not re.search(r"[^\W_]", value):
        return None
    key = re.sub(r"[\s_]+", " ", value).strip().upper()
    return None if key in _PLACEHOLDERS else value


def _words(value: Any) -> str | None:
    """A name or a nationality: a read string with a word that is not a template word."""
    text = _text(value)
    words = re.findall(r"[^\W\d_]+", text.upper()) if text else []
    return text if words and not set(words) <= _TEMPLATE_NAME_WORDS else None


# Words of the data page's labels (several languages), of absence markers and of the prompt's
# template: a birthplace made only of them, digits and punctuation is not a place. Best effort:
# no list names every way a model says "absent", so this filter is not a safety gate. The value
# the birthplace call reads is a proposal a person confirms; the main scan writes one only into
# an empty birthplace, and a person corrects a wrong one on the client page.
_NOT_A_PLACE_WORDS = frozenset(
    (
        # labels
        "PLACE BIRTH BIRTHPLACE PL OF DATE ISSUE GIVEN NAME NAMES SURNAME NATIONALITY LIEU DE"
        " NAISSANCE NAISS LUGAR NACIMIENTO NAC LUOGO DI NASCITA NASC GEBURTSORT TEMPAT TANGGAL"
        " TGL TTL LAHIR LOCAL NASCIMENTO GEBOORTEPLAATS МЕСТО РОЖДЕНИЯ"
        # absence markers
        " N A NA NIL NONE NULL NO NOT DATA UNKNOWN UNSPECIFIED ILLEGIBLE UNREADABLE UNAVAILABLE"
        " UNCLEAR KNOWN RECORDED SPECIFIED STATED AVAILABLE SHOWN PRINTED APPLICABLE INDICATED"
        " VISIBLE FOUND LEGIBLE PROVIDED READABLE CLEAR PRESENT ABSENT MISSING BLANK EMPTY"
        # the prompt's template
        " CITY COUNTRY CODE"
    ).split()
)


def _place(value: Any) -> str | None:
    """A birthplace Qwen read: a string, not a placeholder, with a letter word that is not a
    label, absence marker or template word ("9. Place of birth", "Not provided" are not places).
    Best effort, see _NOT_A_PLACE_WORDS."""
    text = _text(value)
    if text is None:
        return None
    words = (w for w in re.findall(r"[^\W\d_]+", text.upper()) if any(c.isalpha() for c in w))
    return text.strip() if any(w not in _NOT_A_PLACE_WORDS for w in words) else None


def _clean_number(raw: Any) -> str | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        raw = str(raw)
    if not isinstance(raw, str):
        return None
    field = re.sub(r"\s", "", raw).upper()
    if (
        len(field) == 10
        and field[9] in _ASCII_DIGITS
        and _MRZ_NUMBER_FIELD.fullmatch(field[:9])
        and mrz_check_digit(field[:9]) == int(field[9])
    ):
        field = field[:9]  # the MRZ document-number field followed by its check digit
    number = field.replace("<", "")
    if not _PASSPORT_NUMBER.fullmatch(number) or number.startswith(_PROMPT_EXAMPLE_STEM):
        return None
    return number


def _qwen_passport_number(fields: dict[str, Any]) -> str | None:
    """The cleaned passport number when the answer carries the passport minimum, else None.

    Minimum: a number plus one identity field that is not filler or a placeholder
    (`_text`, `_words`) and survives the normalizers Fly applies.
    """
    number = _clean_number(fields.get("passport_number"))
    if number is None:
        return None
    identity = (
        title_case_name(_words(fields.get("full_name"))),
        title_case_name(_words(fields.get("surname"))),
        title_case_name(_words(fields.get("given_names"))),
        normalize_date(_text(fields.get("date_of_birth"))),
        normalize_nationality(_words(fields.get("nationality"))),
    )
    return number if any(identity) else None


async def _ask_qwen(img: bytes, prompt: str) -> Any:
    """The parsed JSON Qwen answered to the prompt; None on a rejected image or an
    unparseable answer; raises QwenUnavailable."""
    url = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    model = os.environ.get("PASSPORT_OCR_QWEN_MODEL", "qwen2.5vl:7b")
    payload = {
        "model": model,
        "prompt": prompt,
        "images": [base64.b64encode(img).decode()],
        "stream": False,
        "options": {"temperature": 0.1, "num_predict": 2000},
    }
    try:
        async with httpx.AsyncClient(timeout=70.0) as http:
            resp = await http.post(f"{url}/api/generate", json=payload)
    except Exception as exc:
        logger.warning("passport_ocr qwen failed: %s", type(exc).__name__)
        raise QwenUnavailable(type(exc).__name__) from exc
    if resp.status_code == 400:  # Ollama rejected the image itself
        logger.info("passport_ocr qwen rejected the image")
        return None
    if resp.status_code != 200:
        logger.warning("passport_ocr qwen http=%s", resp.status_code)
        raise QwenUnavailable(f"http {resp.status_code}")
    try:
        return extract_json_from_llm_response(resp.json().get("response", ""))
    except Exception as exc:
        logger.warning("passport_ocr qwen unparseable: %s", type(exc).__name__)
        return None


async def _qwen(img: bytes) -> dict[str, Any] | None:
    """Fields, None when Qwen answered but nothing was readable; raises QwenUnavailable."""
    parsed = await _ask_qwen(img, PASSPORT_OCR_PROMPT)
    number = _qwen_passport_number(parsed) if isinstance(parsed, dict) else None
    if number is None:
        logger.info("passport_ocr qwen answer below the passport minimum")
        return None
    answer = {
        k: (_place(v) if k == "birthplace" else _words(v) if k in _QWEN_WORD_FIELDS else _text(v))
        if k in _QWEN_TEXT_FIELDS
        else v
        for k, v in parsed.items()
    }
    return {**answer, "passport_number": number}


async def _prepare_image(image: bytes, mime_type: str) -> bytes | None:
    """The bytes to read: page 1 rendered for a PDF, a HEIF as is, else a decodable image."""
    img = image
    if mime_type == "application/pdf" or image[:4] == b"%PDF":
        try:
            img = await _pdf_first_page_png(image)
        except Exception as exc:
            logger.warning("passport_ocr pdf render failed: %s", type(exc).__name__)
            return None
        if img is None:
            logger.info("passport_ocr pdf page box rejected")
            return None
    elif image[4:8] == b"ftyp" and image[8:12] in _HEIF_BRANDS:
        pass  # HEIF: Apple Vision reads it natively, PIL cannot verify it
    else:
        try:
            decodable = await asyncio.to_thread(_is_decodable_image, image)
        except Exception as exc:
            logger.warning("passport_ocr image check failed: %s", type(exc).__name__)
            return None
        if not decodable:
            return None
    return img


async def read_passport(image: bytes, mime_type: str) -> tuple[dict[str, Any], str] | None:
    """Return (fields, engine), None when the engines ran and found nothing.

    Raises QwenUnavailable when Apple Vision found no MRZ and Qwen was unreachable.
    """
    started = time.monotonic()
    img = await _prepare_image(image, mime_type)
    if img is None:
        return None

    if apple_vision_ocr.available():
        try:
            result = await apple_vision_ocr.recognize(img, timeout=20)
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


async def read_birthplace(image: bytes, mime_type: str) -> str | None:
    """The birthplace printed on the data page, read by Qwen alone; None when unreadable.

    Raises QwenUnavailable when Qwen is unreachable. Only timing is logged, never the value.
    """
    started = time.monotonic()
    img = await _prepare_image(image, mime_type)
    value = None
    if img is not None:
        parsed = await _ask_qwen(img, PASSPORT_BIRTHPLACE_PROMPT)
        value = _place(parsed.get("birthplace")) if isinstance(parsed, dict) else None
    logger.info(
        "passport_ocr birthplace found=%s ms=%d",
        value is not None,
        (time.monotonic() - started) * 1000,
    )
    return value


class DocumentOcrUnavailable(RuntimeError):
    """Apple Vision is absent, warming, timed out or failed (not 'nothing readable')."""


class _ConflictingVisa(ValueError):
    """A conflict in a PDF text layer must preclude retrying a different raster."""


def _checked_visa(text: str, *, readings: VisaReadings | None = None) -> dict[str, Any] | None:
    if not single_visa_record(text, readings=readings):
        raise _ConflictingVisa
    return doc_fields.parse_visa(text)


# kind -> (parse one reading, keep what two readings agree on, smallest long side in pixels).
# Under about 100 dpi two readings of a photo or scan can repeat the same mistake, so their
# agreement proves nothing. A permit and a NIB are A4 pages, a tax card is a quarter as long;
# WhatsApp sends 1280 or 1600.
_DOC_PARSERS = {
    "visa": (_checked_visa, doc_fields.agree_visa, 1200),
    "npwp": (doc_fields.parse_npwp, doc_fields.agree_named, 600),
    "nib": (doc_fields.parse_nib, doc_fields.agree_named, 1200),
}
_VISION_SECONDS = 10.0  # each of the two readings; Fly waits 25 s for both


def _rescaled_png(data: bytes, floor: int) -> bytes | None:
    """The picture upright and half as large again (three quarters when it is already big); None
    when it is too small to be read twice."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as im:
        if im.width * im.height > 60_000_000 or max(im.size) < floor:
            return None
        upright = ImageOps.exif_transpose(im).convert("RGB")
    scale = 1.5 if max(upright.size) * 1.5 <= 4000 else 0.75
    size = (max(1, round(upright.width * scale)), max(1, round(upright.height * scale)))
    out = io.BytesIO()
    upright.resize(size, Image.Resampling.LANCZOS).save(out, "PNG")
    return out.getvalue()


async def _vision_rows(img: bytes) -> str:
    result = await apple_vision_ocr.recognize(img, timeout=_VISION_SECONDS)
    return apple_vision_ocr.group_rows(result["observations"])


async def _second_reading(
    image: bytes, mime_type: str, parse: Any, floor: int
) -> dict[str, Any] | None:
    """The same page read another way: the text layer of a PDF when it holds the document (the
    printed characters themselves), else Vision at another resolution. None when it cannot be."""
    if mime_type == "application/pdf" or image[:4] == b"%PDF":
        lines = await _pdf_child(image, "lines")
        fields = parse(apple_vision_ocr.group_rows(json.loads(lines))) if lines else None
        if fields is not None:
            return fields
        other = await _pdf_first_page_png(image, "fine", str(floor))
    else:
        try:
            other = await asyncio.to_thread(_rescaled_png, image, floor)
        except Exception as exc:  # HEIF: PIL cannot open it
            logger.info("document_ocr no second reading: %s", type(exc).__name__)
            other = None
    fields = parse(await _vision_rows(other)) if other else None
    if fields and "printed_name" in fields:
        # On a tilted photo the rest of a long name joins the row under it, in both readings alike:
        # only the straight text of a PDF shows that a name is whole.
        fields["printed_name"] = None
    return fields


async def read_document(image: bytes, mime_type: str, kind: str) -> dict[str, Any] | None:
    """Fields of a permit, tax card or NIB on which two readings agree; None when unreadable.

    Raises DocumentOcrUnavailable when Vision could not run. Only kind, counts and timing are
    logged, never a recognised value.
    """
    started = time.monotonic()
    if not apple_vision_ocr.available():
        raise DocumentOcrUnavailable("apple_vision_absent")
    img = await _prepare_image(image, mime_type)
    if img is None:
        return None
    try:
        parse, agree, floor = _DOC_PARSERS[kind]
        if parse is _checked_visa:
            parse = partial(parse, readings=VisaReadings())
        fields = parse(await _vision_rows(img))
        if fields is not None:
            fields = agree(fields, await _second_reading(image, mime_type, parse, floor))
    except _ConflictingVisa:
        return None
    except Exception as exc:  # AppleVisionUnavailable / AppleVisionError / bad output
        logger.warning("document_ocr kind=%s apple_vision failed: %s", kind, type(exc).__name__)
        raise DocumentOcrUnavailable(type(exc).__name__) from exc
    logger.info(
        "document_ocr kind=%s engine=apple_vision_labels found=%s ms=%d",
        kind,
        fields is not None,
        (time.monotonic() - started) * 1000,
    )
    return fields


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class PassportOcrRequest(BaseModel):
    image_base64: str = Field(..., max_length=14_000_000)
    mime_type: str = "image/jpeg"


class DocumentOcrRequest(PassportOcrRequest):
    kind: Literal["visa", "npwp", "nib"]


_MAX_BODY_BYTES = 15_000_000


class _BodyTooLarge(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=413)


class _CountBody:
    """Count the /v1/ request body as it arrives and refuse it past the cap.

    The auth middleware below refuses a declared Content-Length; a chunked upload declares
    none, so without this count it would be read whole into memory before any check. Added
    before that middleware so it runs inside it: the token is checked first, and the refusal
    reaches FastAPI's handler without crossing BaseHTTPMiddleware's task group.
    """

    def __init__(self, inner) -> None:
        self.inner = inner

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/v1/"):
            await self.inner(scope, receive, send)
            return
        received = 0

        async def counted():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > _MAX_BODY_BYTES:
                    raise _BodyTooLarge()
            return message

        await self.inner(scope, counted, send)


app.add_middleware(_CountBody)


@app.exception_handler(_BodyTooLarge)
async def _too_large(_request: Request, _exc: _BodyTooLarge) -> JSONResponse:
    return JSONResponse({"ok": False, "error": "too_large"}, status_code=413)


@app.middleware("http")
async def _auth_before_body(request: Request, call_next):
    """Bearer check and size cap for /v1/ BEFORE the body is read."""
    if request.url.path.startswith("/v1/"):
        expected = os.environ.get("PASSPORT_OCR_TOKEN", "")
        if not expected:
            return JSONResponse({"ok": False, "error": "not_configured"}, status_code=503)
        header = request.headers.get("authorization", "")
        supplied = header[len("Bearer ") :] if header.startswith("Bearer ") else ""
        if not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
            return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
        try:
            length = int(request.headers.get("content-length", "0"))
        except ValueError:
            length = 0
        if length > _MAX_BODY_BYTES:
            return JSONResponse({"ok": False, "error": "too_large"}, status_code=413)
    return await call_next(request)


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


def _decode_image(body: PassportOcrRequest) -> bytes | None:
    raw = body.image_base64
    if "," in raw:
        raw = raw.split(",", 1)[1]
    try:
        return base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return None


@app.post("/v1/passport-birthplace")
async def passport_birthplace(body: PassportOcrRequest):
    image = _decode_image(body)
    if image is None:
        return JSONResponse({"ok": False, "error": "invalid_base64"}, status_code=400)
    try:
        birthplace = await read_birthplace(image, body.mime_type)
    except QwenUnavailable:
        return JSONResponse({"ok": False, "error": "ocr_unavailable"}, status_code=503)
    if birthplace is None:
        return JSONResponse({"ok": False, "error": "unreadable"}, status_code=422)
    return {"ok": True, "birthplace": birthplace}


@app.post("/v1/passport-ocr")
async def passport_ocr(body: PassportOcrRequest):
    image = _decode_image(body)
    if image is None:
        return JSONResponse({"ok": False, "error": "invalid_base64"}, status_code=400)

    try:
        result = await read_passport(image, body.mime_type)
    except QwenUnavailable:
        return JSONResponse({"ok": False, "error": "ocr_unavailable"}, status_code=503)
    if result is None:
        return JSONResponse({"ok": False, "error": "unreadable"}, status_code=422)
    fields, engine = result
    return {"ok": True, "engine": engine, "fields": fields}


@app.post("/v1/document-ocr")
async def document_ocr(body: DocumentOcrRequest):
    image = _decode_image(body)
    if image is None:
        return JSONResponse({"ok": False, "error": "invalid_base64"}, status_code=400)
    try:
        fields = await read_document(image, body.mime_type, body.kind)
    except DocumentOcrUnavailable:
        return JSONResponse({"ok": False, "error": "ocr_unavailable"}, status_code=503)
    if fields is None:
        return JSONResponse({"ok": False, "error": "unreadable"}, status_code=422)
    return {"ok": True, "engine": "apple_vision_labels", "fields": fields}
