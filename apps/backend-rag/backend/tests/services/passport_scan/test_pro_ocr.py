"""Tests for the Pro passport OCR service (ICAO 9303 specimen only, no real PII)."""

import asyncio
import base64
import io
import json
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.services.passport_scan import pro_ocr
from backend.services.passport_scan.prompt import PASSPORT_BIRTHPLACE_PROMPT, PASSPORT_OCR_PROMPT
from backend.utils.passport_normalize import mrz_check_digit


def _png() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "white").save(buf, "PNG")
    return buf.getvalue()


IMG = _png()

L1 = "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<"
L2 = "L898902C36UTO7408122F1204159ZE184226B<<<<<10"


def test_parse_specimen():
    f = pro_ocr.parse_td3_mrz(f"noise\n{L1}\n{L2}\n")
    assert f["passport_number"] == "L898902C3"
    assert f["date_of_birth"] == "1974-08-12"
    assert f["expiry_date"] == "2012-04-15"
    assert f["surname"] == "Eriksson"
    assert f["given_names"] == "Anna Maria"
    assert f["full_name"] == "Anna Maria Eriksson"
    assert f["gender"] == "F"
    assert f["nationality"] == "UTO"
    assert f["issuing_country"] == "UTO"
    assert f["mrz_line1"] == L1 and f["mrz_line2"] == L2
    assert f["confidence"] == 0.99


def test_parse_bad_check_digit_returns_none():
    bad = L2[:19] + "0" + L2[20:]  # flip the birth check digit (2 other checks still pass)
    assert pro_ocr.parse_td3_mrz(f"{L1}\n{bad}") is None


def test_parse_fixes_ocr_digits_in_letter_fields():
    # Live Apple Vision on Pro read the specimen's UTO as UT0 (zero), 2026-12-08.
    l1 = L1.replace("UTOERIKSSON", "UT0ERIKSS0N")
    l2 = L2.replace("UTO7408", "UT07408")
    fields = pro_ocr.parse_td3_mrz(f"{l1}\n{l2}")
    assert fields is not None
    assert fields["nationality"] == "UTO"
    assert fields["issuing_country"] == "UTO"
    assert fields["surname"] == "Eriksson"
    assert fields["passport_number"] == "L898902C3"


def test_parse_no_mrz_returns_none():
    assert pro_ocr.parse_td3_mrz("hello world") is None


async def test_read_passport_apple_vision(monkeypatch):
    av = pro_ocr.apple_vision_ocr
    monkeypatch.setattr(av, "available", lambda: True)
    monkeypatch.setattr(av, "recognize", AsyncMock(return_value={"observations": []}))
    monkeypatch.setattr(av, "group_rows", lambda obs: f"{L1}\n{L2}")
    client_cls = MagicMock(side_effect=AssertionError("httpx must not be used"))
    monkeypatch.setattr(pro_ocr.httpx, "AsyncClient", client_cls)
    fields, engine = await pro_ocr.read_passport(IMG, "image/jpeg")
    assert engine == "apple_vision_mrz"
    assert fields["passport_number"] == "L898902C3"
    client_cls.assert_not_called()


async def test_read_passport_qwen_fallback(monkeypatch):
    monkeypatch.setattr(pro_ocr.apple_vision_ocr, "available", lambda: False)
    resp = MagicMock(status_code=200)
    resp.json.return_value = {
        "response": '{"passport_number": "X1234567", "full_name": "Anna Maria Eriksson"}'
    }
    http = AsyncMock()
    http.post = AsyncMock(return_value=resp)
    http.__aenter__ = AsyncMock(return_value=http)
    http.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(pro_ocr.httpx, "AsyncClient", MagicMock(return_value=http))
    fields, engine = await pro_ocr.read_passport(IMG, "image/jpeg")
    assert engine == "qwen"
    assert fields["passport_number"] == "X1234567"
    assert http.post.call_args.args[0].endswith("/api/generate")


def _fake_qwen(monkeypatch, post):
    monkeypatch.setattr(pro_ocr.apple_vision_ocr, "available", lambda: False)
    http = AsyncMock()
    http.post = post
    http.__aenter__ = AsyncMock(return_value=http)
    http.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(pro_ocr.httpx, "AsyncClient", MagicMock(return_value=http))


async def test_read_passport_qwen_transport_error_raises(monkeypatch):
    _fake_qwen(monkeypatch, AsyncMock(side_effect=RuntimeError("down")))
    with pytest.raises(pro_ocr.QwenUnavailable):
        await pro_ocr.read_passport(IMG, "image/jpeg")


async def test_read_passport_qwen_http_error_raises(monkeypatch):
    _fake_qwen(monkeypatch, AsyncMock(return_value=MagicMock(status_code=500)))
    with pytest.raises(pro_ocr.QwenUnavailable):
        await pro_ocr.read_passport(IMG, "image/jpeg")


async def test_read_passport_qwen_empty_answer_is_unreadable(monkeypatch):
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"response": "no passport here"}
    _fake_qwen(monkeypatch, AsyncMock(return_value=resp))
    assert await pro_ocr.read_passport(IMG, "image/jpeg") is None


async def test_read_passport_corrupt_image_is_unreadable(monkeypatch):
    av = pro_ocr.apple_vision_ocr
    monkeypatch.setattr(av, "available", lambda: True)
    recognize = AsyncMock()
    monkeypatch.setattr(av, "recognize", recognize)
    qwen = AsyncMock()
    monkeypatch.setattr(pro_ocr, "_qwen", qwen)
    assert await pro_ocr.read_passport(b"\xff\xd8\xff" + b"garbage" * 20, "image/jpeg") is None
    recognize.assert_not_called()
    qwen.assert_not_called()


def _qwen_answers(monkeypatch, answer: str) -> None:
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"response": answer}
    _fake_qwen(monkeypatch, AsyncMock(return_value=resp))


MRZ_SHORT_FIELD = "AB1234<<<" + str(mrz_check_digit("AB1234<<<"))

ALL_NULL = (
    '{"passport_number": null, "expiry_date": null, "full_name": null, "surname": null,'
    ' "given_names": null, "gender": null, "date_of_birth": null, "birthplace": null,'
    ' "nationality": null, "confidence": 0.2}'
)


@pytest.mark.parametrize(
    "answer",
    [
        ALL_NULL,
        '{"full_name": "Anna Maria Eriksson", "date_of_birth": "1974-08-12", "nationality": "UTO"}',
        '{"passport_number": "X1", "full_name": "Anna Maria Eriksson"}',
        '{"passport_number": "AB123", "full_name": "Anna Maria Eriksson"}',
        '{"passport_number": "L898902C37", "full_name": "Anna Maria Eriksson"}',
        '{"passport_number": "L898902C361", "full_name": "Anna Maria Eriksson"}',
        '{"passport_number": "L898902C3X", "full_name": "Anna Maria Eriksson"}',
        '{"passport_number": "L898902C3\u00b2", "full_name": "Anna Maria Eriksson"}',
        '{"passport_number": "L898902C3", "full_name": null, "date_of_birth": null,'
        ' "nationality": null, "confidence": 0.9}',
        '{"passport_number": "L898902C3", "date_of_birth": "not a date"}',
        '{"passport_number": "L8989-02C3", "full_name": "Anna Maria Eriksson"}',
        '{"passport_number": "L8989-02C", "full_name": "Anna Maria Eriksson"}',
        '{"passport_number": "L898902C3", "full_name": 7, "date_of_birth": ["1974-08-12"]}',
        '{"passport_number": true, "full_name": "Anna Maria Eriksson"}',
        '{"passport_number": "XX123456", "full_name": "GIVEN_NAMES SURNAME",'
        ' "date_of_birth": "YYYY-MM-DD", "nationality": "country code"}',
        '{"passport_number": "XX123456", "full_name": "GIVEN_NAMES SURNAME",'
        ' "date_of_birth": "1990-01-01", "nationality": "US"}',
        '{"confidence": 0.95}',
        '{"passport_number": "XX1234567", "full_name": "Anna Maria Eriksson",'
        ' "date_of_birth": "1974-08-12"}',
        '{"passport_number": "L898902C3", "full_name": "GIVEN_NAMES SURNAME", "surname": "SURNAME",'
        ' "given_names": "GIVEN NAMES", "date_of_birth": "YYYY-MM-DD", "nationality": "country code"}',
        '{"passport_number": "L898902C3", "full_name": "null", "nationality": "None"}',
        '{"passport_number": "L898902C3", "nationality": "<<<"}',
        '{"passport_number": "L898902C3", "full_name": "123", "nationality": "456"}',
        '{"passport_number": "L898902C3", "full_name": "Jane Doe"}',
        '{"passport_number": "AB123456", "surname": "SURNAMES"}',
        '{"passport_number": "XX124567", "full_name": "GIVEN NAME SURNAME",'
        ' "given_names": "Given Name", "nationality": "NAME"}',
    ],
    ids=[
        "all_null",
        "no_passport_number",
        "two_chars",
        "five_chars",
        "number_plus_wrong_check_digit",
        "eleven_chars_with_check_digit",
        "ten_chars_letter_tail",
        "ten_chars_superscript_digit_tail",
        "number_only",
        "number_and_bad_date",
        "number_with_punctuation",
        "nine_chars_with_hyphen",
        "non_string_values",
        "bool_number",
        "prompt_template_echo",
        "prompt_template_echo_with_values",
        "confidence_only",
        "template_number_drift",
        "template_identity",
        "null_strings",
        "filler_nationality",
        "digits_as_identity",
        "stock_placeholder_name",
        "template_word_surname",
        "template_words_with_drifted_number",
    ],
)
async def test_read_passport_qwen_below_minimum_is_unreadable(monkeypatch, answer):
    _qwen_answers(monkeypatch, answer)
    assert await pro_ocr.read_passport(IMG, "image/jpeg") is None


@pytest.mark.parametrize(
    ("answer", "number"),
    [
        ('{"passport_number": "L898902C3", "full_name": "ANNA MARIA ERIKSSON"}', "L898902C3"),
        ('{"passport_number": " l898902c3 ", "date_of_birth": "12 AUG 1974"}', "L898902C3"),
        ('{"passport_number": "L898902C3<", "nationality": "UTO"}', "L898902C3"),
        ('{"passport_number": "AB1234", "nationality": "UTO"}', "AB1234"),
        ('{"passport_number": 123456789, "nationality": "UTO"}', "123456789"),
        ('{"passport_number": "L898902C36", "full_name": "Anna Maria Eriksson"}', "L898902C3"),
        (f'{{"passport_number": "{MRZ_SHORT_FIELD}", "nationality": "UTO"}}', "AB1234"),
        (
            '{"passport_number": "L898902C3", "full_name": null, "surname": "ERIKSSON",'
            ' "given_names": "ANNA MARIA", "date_of_birth": "12/08/1974"}',
            "L898902C3",
        ),
        ('{"passport_number": "L898902C3", "given_names": "ANNA MARIA"}', "L898902C3"),
        ('{"passport_number": "L898<902C3", "full_name": "Anna Maria Eriksson"}', "L898902C3"),
    ],
    ids=[
        "number_and_name",
        "number_and_textual_date",
        "mrz_filler",
        "six_chars",
        "numeric_number",
        "number_plus_check_digit",
        "mrz_field_plus_check_digit",
        "surname_and_given_names",
        "given_names_only",
        "inner_filler_is_not_a_check_digit_field",
    ],
)
async def test_read_passport_qwen_minimum_is_read(monkeypatch, answer, number):
    _qwen_answers(monkeypatch, answer)
    fields, engine = await pro_ocr.read_passport(IMG, "image/jpeg")
    assert engine == "qwen"
    assert fields["passport_number"] == number


async def test_read_passport_qwen_clears_template_and_non_text_values(monkeypatch):
    _qwen_answers(
        monkeypatch,
        '{"passport_number": "L898902C3", "full_name": 7, "surname": "ERIKSSON",'
        ' "nationality": "360", "gender": "M or F", "birthplace": "<<<",'
        ' "expiry_date": "YYYY-MM-DD", "given_names": "null", "confidence": 0.9}',
    )
    fields, engine = await pro_ocr.read_passport(IMG, "image/jpeg")
    assert engine == "qwen"
    assert fields == {
        "passport_number": "L898902C3",
        "full_name": None,
        "surname": "ERIKSSON",
        "nationality": None,
        "gender": None,
        "birthplace": None,
        "expiry_date": None,
        "given_names": None,
        "confidence": 0.9,
    }


@pytest.mark.parametrize(
    "value",
    [
        "GIVEN_NAMES SURNAME",
        "Given Names  Surname",
        "SURNAME_GIVEN_NAMES",
        "given names",
        "Surname",
        "YYYY-MM-DD",
        "M or F",
        "City, Country",
        "country code",
        "null",
        "None",
        "n/a",
        "Unknown",
        "JANE DOE",
        "John Doe",
        "<<<",
        " - ",
        "___",
        " null ",
    ],
)
def test_placeholder_or_filler_is_not_a_value(value):
    assert pro_ocr._text(value) is None


@pytest.mark.parametrize(
    "value",
    ["SURNAMES", "Given Name Surname", "GIVEN-NAME", "name", "Surname 1", "SURNAME_GIVEN_NAME"],
)
def test_name_made_of_template_words_is_not_a_name(value):
    assert pro_ocr._words(value) is None


@pytest.mark.parametrize("value", ["ERIKSSON", "Anna Maria", "Names Eriksson", "Namesake", "UTO"])
def test_name_with_a_word_off_the_template_is_kept(value):
    assert pro_ocr._words(value) == value


async def test_read_passport_qwen_clears_a_template_word_name_and_keeps_the_read_one(monkeypatch):
    _qwen_answers(
        monkeypatch,
        '{"passport_number": "L898902C3", "surname": "ERIKSSON", "given_names": "GIVEN NAME"}',
    )
    fields, engine = await pro_ocr.read_passport(IMG, "image/jpeg")
    assert engine == "qwen"
    assert fields == {"passport_number": "L898902C3", "surname": "ERIKSSON", "given_names": None}


async def test_read_passport_qwen_full_answer_passes_through(monkeypatch):
    answer = {
        "passport_number": "L898902C3",
        "expiry_date": "2012-04-15",
        "full_name": "ANNA MARIA ERIKSSON",
        "surname": "ERIKSSON",
        "given_names": "ANNA MARIA",
        "gender": "F",
        "date_of_birth": "1974-08-12",
        "birthplace": "ZENITH",
        "nationality": "UTO",
        "confidence": 0.9,
    }
    _qwen_answers(monkeypatch, json.dumps(answer))
    fields, engine = await pro_ocr.read_passport(IMG, "image/jpeg")
    assert engine == "qwen"
    assert fields == answer


async def test_read_passport_qwen_names_need_a_letter_in_the_answer(monkeypatch):
    _qwen_answers(
        monkeypatch,
        '{"passport_number": "L898902C3", "full_name": "123", "surname": "456",'
        ' "given_names": "789", "nationality": "UTO", "date_of_birth": ["1974-08-12"]}',
    )
    fields, _ = await pro_ocr.read_passport(IMG, "image/jpeg")
    assert fields == {
        "passport_number": "L898902C3",
        "full_name": None,
        "surname": None,
        "given_names": None,
        "nationality": "UTO",
        "date_of_birth": None,
    }


def test_every_prompt_template_value_is_refused():
    from backend.app.utils.crm_utils import extract_json_from_llm_response

    template = extract_json_from_llm_response(PASSPORT_OCR_PROMPT)
    assert template["passport_number"] == "XX123456"
    assert pro_ocr._qwen_passport_number(template) is None
    texts = {k: v for k, v in template.items() if isinstance(v, str) and k != "passport_number"}
    assert len(texts) == 8
    assert {k: pro_ocr._text(v) for k, v in texts.items()} == dict.fromkeys(texts)


async def test_read_passport_qwen_birthplace_label_is_cleared_and_a_place_is_kept(monkeypatch):
    _qwen_answers(
        monkeypatch,
        '{"passport_number": "L898902C3", "surname": "ERIKSSON", "birthplace": "9. Place of birth"}',
    )
    fields, _ = await pro_ocr.read_passport(IMG, "image/jpeg")
    assert fields == {"passport_number": "L898902C3", "surname": "ERIKSSON", "birthplace": None}
    _qwen_answers(
        monkeypatch,
        '{"passport_number": "L898902C3", "surname": "ERIKSSON", "birthplace": "11. ZENITH"}',
    )
    fields, _ = await pro_ocr.read_passport(IMG, "image/jpeg")
    assert fields["birthplace"] == "11. ZENITH" and fields["surname"] == "ERIKSSON"


async def test_read_passport_qwen_keeps_other_fields(monkeypatch):
    _qwen_answers(
        monkeypatch,
        '{"passport_number": "l898902c3", "full_name": "ANNA MARIA ERIKSSON", "gender": "F"}',
    )
    fields, _ = await pro_ocr.read_passport(IMG, "image/jpeg")
    assert fields == {
        "passport_number": "L898902C3",
        "full_name": "ANNA MARIA ERIKSSON",
        "gender": "F",
    }


def test_qwen_all_null_endpoint_422(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    _qwen_answers(monkeypatch, ALL_NULL)
    body = {"image_base64": base64.b64encode(IMG).decode(), "mime_type": "image/png"}
    r = client.post("/v1/passport-ocr", json=body, headers={"Authorization": "Bearer secret"})
    assert r.status_code == 422 and r.json() == {"ok": False, "error": "unreadable"}


def test_qwen_without_passport_number_endpoint_422(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    _qwen_answers(monkeypatch, '{"full_name": "Anna Maria Eriksson", "nationality": "UTO"}')
    body = {"image_base64": base64.b64encode(IMG).decode(), "mime_type": "image/png"}
    r = client.post("/v1/passport-ocr", json=body, headers={"Authorization": "Bearer secret"})
    assert r.status_code == 422 and r.json() == {"ok": False, "error": "unreadable"}


def test_qwen_template_drift_endpoint_422(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    _qwen_answers(
        monkeypatch,
        '{"passport_number": "XX1234567", "full_name": "GIVEN_NAMES SURNAME", "nationality": "null"}',
    )
    body = {"image_base64": base64.b64encode(IMG).decode(), "mime_type": "image/png"}
    r = client.post("/v1/passport-ocr", json=body, headers={"Authorization": "Bearer secret"})
    assert r.status_code == 422 and r.json() == {"ok": False, "error": "unreadable"}


def test_qwen_valid_endpoint_200(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    _qwen_answers(
        monkeypatch, '{"passport_number": "L898902C3", "full_name": "Anna Maria Eriksson"}'
    )
    body = {"image_base64": base64.b64encode(IMG).decode(), "mime_type": "image/png"}
    r = client.post("/v1/passport-ocr", json=body, headers={"Authorization": "Bearer secret"})
    assert r.status_code == 200
    assert r.json()["engine"] == "qwen"
    assert r.json()["fields"]["passport_number"] == "L898902C3"


async def test_read_passport_qwen_400_is_unreadable(monkeypatch):
    _fake_qwen(monkeypatch, AsyncMock(return_value=MagicMock(status_code=400)))
    assert await pro_ocr.read_passport(IMG, "image/jpeg") is None


def test_corrupt_upload_endpoint_422(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    body = {"image_base64": base64.b64encode(b"\xff\xd8\xff garbage").decode()}
    r = client.post("/v1/passport-ocr", json=body, headers={"Authorization": "Bearer secret"})
    assert r.status_code == 422 and r.json() == {"ok": False, "error": "unreadable"}


def test_parse_future_birth_date_is_last_century():
    dob = "480312"
    l2 = f"L898902C36UTO{dob}{mrz_check_digit(dob)}F1204159ZE184226B<<<<<10"
    assert pro_ocr.parse_td3_mrz(f"{L1}\n{l2}")["date_of_birth"] == "1948-03-12"


async def test_pdf_render_is_bounded():
    import fitz

    doc = fitz.open()
    doc.new_page(width=10000, height=10000)
    png = await pro_ocr._pdf_first_page_png(doc.tobytes())
    assert max(fitz.Pixmap(png).width, fitz.Pixmap(png).height) <= 2600


async def test_pdf_absurd_page_box_rejected():
    import fitz

    doc = fitz.open()
    doc.new_page(width=30000, height=100)
    assert await pro_ocr._pdf_first_page_png(doc.tobytes()) is None


async def test_pdf_child_nonzero_exit_is_none(monkeypatch, tmp_path):
    child = tmp_path / "child.py"
    child.write_text("import sys\nsys.exit(5)\n")
    monkeypatch.setattr(pro_ocr, "_PDF_CHILD", child)
    assert await pro_ocr._pdf_first_page_png(b"%PDF-1.4") is None


async def test_pdf_child_timeout_kills_child(monkeypatch, tmp_path):
    import time

    child = tmp_path / "child.py"
    child.write_text("import time\ntime.sleep(30)\n")
    monkeypatch.setattr(pro_ocr, "_PDF_CHILD", child)
    monkeypatch.setenv("PASSPORT_OCR_PDF_TIMEOUT", "1")
    procs = []
    real = asyncio.create_subprocess_exec

    async def spy(*a, **k):
        p = await real(*a, **k)
        procs.append(p)
        return p

    monkeypatch.setattr(pro_ocr.asyncio, "create_subprocess_exec", spy)
    t0 = time.monotonic()
    assert await pro_ocr._pdf_first_page_png(b"%PDF-1.4") is None
    elapsed = time.monotonic() - t0
    print(f"TIMING timeout test: {elapsed:.2f}s")
    assert elapsed <= 2
    assert procs[0].returncode is not None


async def test_pdf_corrupt_jpeg_xobject_yields_png_or_none():
    import fitz

    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Contents 5 0 R"
        b" /Resources << /XObject << /Im0 4 0 R >> >> >>",
        b"<< /Type /XObject /Subtype /Image /Width 8 /Height 8 /ColorSpace /DeviceRGB"
        b" /BitsPerComponent 8 /Filter /DCTDecode /Length 20 >>\nstream\n"
        b"\xff\xd8\xff garbage garbage!\nendstream",
        b"<< /Length 36 >>\nstream\nq 100 0 0 100 0 0 cm /Im0 Do Q !!bad\nendstream",
    ]
    pdf = b"%PDF-1.4\n"
    for i, body in enumerate(objs, 1):
        pdf += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    pdf += b"trailer\n<< /Root 1 0 R /Size 6 >>\n%%EOF\n"
    out = await pro_ocr._pdf_first_page_png(pdf)
    if out is not None:
        assert out.startswith(b"\x89PNG\r\n\x1a\n")
        assert fitz.Pixmap(out).width > 0


async def test_pdf_child_stdout_noise_is_none(monkeypatch, tmp_path):
    child = tmp_path / "child.py"
    child.write_text("print('hello')\n")
    monkeypatch.setattr(pro_ocr, "_PDF_CHILD", child)
    assert await pro_ocr._pdf_first_page_png(b"%PDF-1.4") is None


async def test_pdf_child_env_is_minimal(monkeypatch, tmp_path):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "dummy-token")
    monkeypatch.setenv("OLLAMA_URL", "http://dummy")
    seen = {}
    real = asyncio.create_subprocess_exec

    async def spy(*a, **k):
        seen.update(k["env"])
        return await real(*a, **k)

    monkeypatch.setattr(pro_ocr.asyncio, "create_subprocess_exec", spy)
    await pro_ocr._pdf_first_page_png(b"%PDF-1.4")
    assert "PASSPORT_OCR_TOKEN" not in seen and "OLLAMA_URL" not in seen
    assert set(seen) <= {"PATH", "LANG", "LC_ALL", "TMPDIR"}


def _inline_image_pdf() -> bytes:
    import zlib

    stream = zlib.compress(bytes(4_000_000))
    content = (
        b"q 200 0 0 200 0 0 cm\nBI /W 40000 /H 40000 /BPC 8 /CS /G /F /Fl ID\n"
        + stream
        + b"\nEI Q\n"
    )
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
    ]
    out = b"%PDF-1.4\n"
    for i, body in enumerate(objs, 1):
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    return out + b"trailer\n<< /Root 1 0 R /Size 5 >>\n%%EOF\n"


async def test_pdf_inline_image_bomb_times_out_without_freezing_loop(monkeypatch):
    import time

    monkeypatch.setenv("PASSPORT_OCR_PDF_TIMEOUT", "0.25")
    gaps = []
    stop = False

    async def ticker():
        last = time.monotonic()
        while not stop:
            await asyncio.sleep(0.05)
            now = time.monotonic()
            gaps.append(now - last)
            last = now

    task = asyncio.create_task(ticker())
    t0 = time.monotonic()
    result = await pro_ocr._pdf_first_page_png(_inline_image_pdf())
    elapsed = time.monotonic() - t0
    stop = True
    await task
    print(
        f"TIMING inline-image test: {elapsed:.2f}s max_gap={max(gaps):.3f}s result={result is None}"
    )
    assert result is None
    assert elapsed <= 2
    assert max(gaps) < 0.5


async def test_read_passport_heif_skips_pil_check(monkeypatch):
    av = pro_ocr.apple_vision_ocr
    monkeypatch.setattr(av, "available", lambda: True)
    recognize = AsyncMock(return_value={"observations": []})
    monkeypatch.setattr(av, "recognize", recognize)
    monkeypatch.setattr(av, "group_rows", lambda obs: f"{L1}\n{L2}")
    check = MagicMock(side_effect=AssertionError("PIL check must be skipped"))
    monkeypatch.setattr(pro_ocr, "_is_decodable_image", check)
    heif = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 16
    fields, engine = await pro_ocr.read_passport(heif, "image/heic")
    assert engine == "apple_vision_mrz"
    recognize.assert_called_once()
    check.assert_not_called()


# --- HTTP app ---------------------------------------------------------------

BODY = {"image_base64": base64.b64encode(b"img").decode(), "mime_type": "image/jpeg"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(pro_ocr.apple_vision_ocr, "available", lambda: False)
    with TestClient(pro_ocr.app) as c:
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"ok": True, "apple_vision": False}


def test_no_env_token_503(client, monkeypatch):
    monkeypatch.delenv("PASSPORT_OCR_TOKEN", raising=False)
    r = client.post("/v1/passport-ocr", json=BODY, headers={"Authorization": "Bearer x"})
    assert r.status_code == 503


def test_wrong_or_missing_token_401(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    assert client.post("/v1/passport-ocr", json=BODY).status_code == 401
    r = client.post("/v1/passport-ocr", json=BODY, headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401


def test_success_and_unreadable(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    h = {"Authorization": "Bearer secret"}
    monkeypatch.setattr(
        pro_ocr, "read_passport", AsyncMock(return_value=({"passport_number": "A"}, "qwen"))
    )
    r = client.post("/v1/passport-ocr", json=BODY, headers=h)
    assert r.status_code == 200
    assert r.json() == {"ok": True, "engine": "qwen", "fields": {"passport_number": "A"}}
    monkeypatch.setattr(pro_ocr, "read_passport", AsyncMock(return_value=None))
    r = client.post("/v1/passport-ocr", json=BODY, headers=h)
    assert r.status_code == 422 and r.json() == {"ok": False, "error": "unreadable"}


def test_ocr_unavailable_503(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    monkeypatch.setattr(
        pro_ocr, "read_passport", AsyncMock(side_effect=pro_ocr.QwenUnavailable("x"))
    )
    r = client.post("/v1/passport-ocr", json=BODY, headers={"Authorization": "Bearer secret"})
    assert r.status_code == 503 and r.json() == {"ok": False, "error": "ocr_unavailable"}


def test_oversize_413_before_body(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    r = client.post(
        "/v1/passport-ocr",
        content=b"x",
        headers={"Authorization": "Bearer secret", "Content-Length": "15000001"},
    )
    assert r.status_code == 413


def _chunks(total: int, size: int = 4096):
    sent = 0
    while sent < total:
        n = min(size, total - sent)
        yield b"x" * n
        sent += n


def test_chunked_oversize_413_without_content_length(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    monkeypatch.setattr(pro_ocr, "_MAX_BODY_BYTES", 10_000)
    read = AsyncMock()
    monkeypatch.setattr(pro_ocr, "read_passport", read)
    headers = {"Authorization": "Bearer secret"}
    probe = client.build_request("POST", "/v1/passport-ocr", content=_chunks(1), headers=headers)
    assert "content-length" not in probe.headers
    r = client.post("/v1/passport-ocr", content=_chunks(50_000), headers=headers)
    assert r.status_code == 413 and r.json() == {"ok": False, "error": "too_large"}
    read.assert_not_called()


def test_chunked_body_under_the_cap_is_read(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    fields = {"passport_number": "L898902C3"}
    monkeypatch.setattr(
        pro_ocr, "read_passport", AsyncMock(return_value=(fields, "apple_vision_mrz"))
    )
    payload = json.dumps(BODY).encode()
    monkeypatch.setattr(pro_ocr, "_MAX_BODY_BYTES", len(payload))
    headers = {"Authorization": "Bearer secret", "Content-Type": "application/json"}

    def chunks():
        return (payload[i : i + 7] for i in range(0, len(payload), 7))

    r = client.post("/v1/passport-ocr", content=chunks(), headers=headers)
    assert r.status_code == 200
    assert r.json() == {"ok": True, "engine": "apple_vision_mrz", "fields": fields}
    monkeypatch.setattr(pro_ocr, "_MAX_BODY_BYTES", len(payload) - 1)
    r = client.post("/v1/passport-ocr", content=chunks(), headers=headers)
    assert r.status_code == 413


async def _post_in_messages(chunks, seen):
    """POST through httpx's ASGITransport, which hands the app one message per chunk.

    TestClient merges a generated body into a single message, so only this path
    exercises the count across messages that uvicorn delivers (~64 KB each).
    """

    async def recorded(scope, receive, send):
        async def receive_and_record():
            message = await receive()
            if message["type"] == "http.request":
                seen.append(len(message.get("body", b"")))
            return message

        await pro_ocr.app(scope, receive_and_record, send)

    async def body():
        for chunk in chunks:
            yield chunk

    transport = httpx.ASGITransport(app=recorded)
    async with httpx.AsyncClient(transport=transport, base_url="http://pro-ocr") as c:
        return await c.post(
            "/v1/passport-ocr",
            content=body(),
            headers={"Authorization": "Bearer secret", "Content-Type": "application/json"},
        )


async def test_chunked_oversize_counted_across_messages(monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    monkeypatch.setattr(pro_ocr, "_MAX_BODY_BYTES", 10_000)
    read = AsyncMock()
    monkeypatch.setattr(pro_ocr, "read_passport", read)
    seen = []
    r = await _post_in_messages([b"x" * 4096] * 13, seen)
    assert r.status_code == 413 and r.json() == {"ok": False, "error": "too_large"}
    assert seen == [4096, 4096, 4096]
    read.assert_not_called()


async def test_chunked_body_at_the_cap_across_messages_is_read(monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    fields = {"passport_number": "L898902C3"}
    monkeypatch.setattr(
        pro_ocr, "read_passport", AsyncMock(return_value=(fields, "apple_vision_mrz"))
    )
    payload = json.dumps(BODY).encode()
    chunks = [payload[i : i + 7] for i in range(0, len(payload), 7)]
    assert len(chunks) > 2
    monkeypatch.setattr(pro_ocr, "_MAX_BODY_BYTES", len(payload))
    seen = []
    r = await _post_in_messages(chunks, seen)
    assert r.status_code == 200
    assert r.json() == {"ok": True, "engine": "apple_vision_mrz", "fields": fields}
    assert seen[:-1] == [len(c) for c in chunks] and seen[-1] == 0
    monkeypatch.setattr(pro_ocr, "_MAX_BODY_BYTES", len(payload) - 1)
    seen.clear()
    r = await _post_in_messages(chunks, seen)
    assert r.status_code == 413
    assert seen == [len(c) for c in chunks]


def test_oversize_unauthenticated_is_401_not_413(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    r = client.post("/v1/passport-ocr", content=b"x", headers={"Content-Length": "15000001"})
    assert r.status_code == 401


def test_invalid_base64_400(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    r = client.post(
        "/v1/passport-ocr",
        json={"image_base64": "!!notb64!!"},
        headers={"Authorization": "Bearer secret"},
    )
    assert r.status_code == 400


# --- birthplace-only read -----------------------------------------------------


def test_every_birthplace_template_value_is_refused():
    from backend.app.utils.crm_utils import extract_json_from_llm_response

    template = extract_json_from_llm_response(PASSPORT_BIRTHPLACE_PROMPT)
    assert list(template) == ["birthplace"]
    assert pro_ocr._text(template["birthplace"]) is None


async def test_read_birthplace_keeps_a_printed_value(monkeypatch):
    _qwen_answers(monkeypatch, '{"birthplace": "ZENITH"}')
    assert await pro_ocr.read_birthplace(IMG, "image/jpeg") == "ZENITH"


async def test_read_birthplace_sends_the_birthplace_prompt(monkeypatch):
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"response": '{"birthplace": "ZENITH"}'}
    post = AsyncMock(return_value=resp)
    _fake_qwen(monkeypatch, post)
    await pro_ocr.read_birthplace(IMG, "image/jpeg")
    assert post.call_args.kwargs["json"]["prompt"] == PASSPORT_BIRTHPLACE_PROMPT


@pytest.mark.parametrize(
    "answer",
    [
        '{"birthplace": null}',
        '{"birthplace": "null"}',
        '{"birthplace": "..."}',
        '{"birthplace": "CITY, COUNTRY"}',
        '{"birthplace": "<<<<"}',
        '{"birthplace": "12345"}',
        '{"birthplace": 42}',
        '{"birthplace": ["ZENITH"]}',
        '{"other": "ZENITH"}',
        "no passport here",
    ],
)
async def test_read_birthplace_refuses_non_values(monkeypatch, answer):
    _qwen_answers(monkeypatch, answer)
    assert await pro_ocr.read_birthplace(IMG, "image/jpeg") is None


@pytest.mark.parametrize(
    "value",
    [
        "Place of birth",
        "PLACE OF BIRTH / Lieu de naissance",
        "Birthplace:",
        "Lugar de nacimiento",
        "Luogo di nascita",
        "Geburtsort",
        "Tempat lahir",
        "N.A.",
        "N/A",
        "NA",
        "nil",
        "Not specified",
        "NOT AVAILABLE",
        "unknown",
        "Place of birth: N/A",
        "9. Place of birth",
        "Place of birth: 123",
        "UNSPECIFIED",
        "11 Tempat lahir",
        "Not known",
        "Not recorded",
        "illegible",
        "UNREADABLE",
        "Pl. of birth",
        "Lugar de nac.",
        "Tempat/Place of birth",
        "None given",
        "Ⅸ",
        "Not legible",
        "-",
        "9.",
        "Date of birth",
        "9 / Place of birth - Lieu de naissance",
        "NO DATA",
        "Not provided",
        "Not readable",
        "Unavailable",
        "CITY COUNTRY",
        "Place of birth: NOT PROVIDED",
        "Unknown city",
        "N / A",
        "9Place of birth",
        "МЕСТО РОЖДЕНИЯ",
        "Tempat / Tanggal Lahir",
        "TTL",
    ],
)
async def test_read_birthplace_refuses_labels_and_absence_markers(monkeypatch, value):
    _qwen_answers(monkeypatch, json.dumps({"birthplace": value}))
    assert await pro_ocr.read_birthplace(IMG, "image/jpeg") is None


@pytest.mark.parametrize(
    "value",
    [
        "ZENITH",
        "zenith",
        "Zenith City",
        "Nashville",
        "11. ZENITH",
        "São Paulo",
        "Москва",
        "北京",
        "Santa Na Cruz",
        "SAINT-NIL, UTO",
        "Kuwait City",
        "A Coruña",
        "De Aar",
        "City of London",
    ],
)
async def test_read_birthplace_keeps_places_that_contain_a_marker_word(monkeypatch, value):
    _qwen_answers(monkeypatch, json.dumps({"birthplace": value}))
    assert await pro_ocr.read_birthplace(IMG, "image/jpeg") == value


async def test_read_birthplace_qwen_transport_error_raises(monkeypatch):
    _fake_qwen(monkeypatch, AsyncMock(side_effect=RuntimeError("down")))
    with pytest.raises(pro_ocr.QwenUnavailable):
        await pro_ocr.read_birthplace(IMG, "image/jpeg")


async def test_read_birthplace_corrupt_image_skips_qwen(monkeypatch):
    post = AsyncMock()
    _fake_qwen(monkeypatch, post)
    assert await pro_ocr.read_birthplace(b"not an image", "image/jpeg") is None
    post.assert_not_called()


async def test_read_birthplace_pdf_goes_through_the_render_helper(monkeypatch):
    render = AsyncMock(return_value=IMG)
    monkeypatch.setattr(pro_ocr, "_pdf_first_page_png", render)
    _qwen_answers(monkeypatch, '{"birthplace": "ZENITH"}')
    assert await pro_ocr.read_birthplace(b"%PDF-1.4 x", "application/pdf") == "ZENITH"
    render.assert_awaited_once()


def test_birthplace_endpoint_200_422_503(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    h = {"Authorization": "Bearer secret"}
    monkeypatch.setattr(pro_ocr, "read_birthplace", AsyncMock(return_value="ZENITH"))
    r = client.post("/v1/passport-birthplace", json=BODY, headers=h)
    assert r.status_code == 200 and r.json() == {"ok": True, "birthplace": "ZENITH"}
    monkeypatch.setattr(pro_ocr, "read_birthplace", AsyncMock(return_value=None))
    r = client.post("/v1/passport-birthplace", json=BODY, headers=h)
    assert r.status_code == 422 and r.json() == {"ok": False, "error": "unreadable"}
    monkeypatch.setattr(
        pro_ocr, "read_birthplace", AsyncMock(side_effect=pro_ocr.QwenUnavailable("x"))
    )
    r = client.post("/v1/passport-birthplace", json=BODY, headers=h)
    assert r.status_code == 503 and r.json() == {"ok": False, "error": "ocr_unavailable"}


def test_birthplace_endpoint_invalid_base64_400(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    body = {"image_base64": "***not base64***", "mime_type": "image/jpeg"}
    h = {"Authorization": "Bearer secret"}
    r = client.post("/v1/passport-birthplace", json=body, headers=h)
    assert r.status_code == 400 and r.json() == {"ok": False, "error": "invalid_base64"}


def test_birthplace_endpoint_needs_the_token(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    assert client.post("/v1/passport-birthplace", json=BODY).status_code == 401
    r = client.post("/v1/passport-birthplace", json=BODY, headers={"Authorization": "Bearer no"})
    assert r.status_code == 401


def test_birthplace_endpoint_no_env_token_503(client, monkeypatch):
    monkeypatch.delenv("PASSPORT_OCR_TOKEN", raising=False)
    read = AsyncMock()
    monkeypatch.setattr(pro_ocr, "read_birthplace", read)
    r = client.post("/v1/passport-birthplace", json=BODY, headers={"Authorization": "Bearer x"})
    assert r.status_code == 503
    read.assert_not_called()


def test_birthplace_endpoint_oversize_413(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    monkeypatch.setattr(pro_ocr, "_MAX_BODY_BYTES", 10_000)
    read = AsyncMock()
    monkeypatch.setattr(pro_ocr, "read_birthplace", read)
    headers = {"Authorization": "Bearer secret"}
    r = client.post(
        "/v1/passport-birthplace", content=b"x", headers={**headers, "Content-Length": "15000001"}
    )
    assert r.status_code == 413
    r = client.post("/v1/passport-birthplace", content=_chunks(50_000), headers=headers)
    assert r.status_code == 413 and r.json() == {"ok": False, "error": "too_large"}
    read.assert_not_called()


async def test_read_birthplace_never_logs_the_value(monkeypatch, caplog):
    _qwen_answers(monkeypatch, '{"birthplace": "ZENITH SYNTHETIC PLACE"}')
    with caplog.at_level("DEBUG"):
        assert await pro_ocr.read_birthplace(IMG, "image/jpeg") == "ZENITH SYNTHETIC PLACE"
    assert "passport_ocr birthplace found=True" in caplog.text
    assert "ZENITH" not in caplog.text


# --- /v1/document-ocr: visa, NPWP and NIB read by Apple Vision labels only ---

DOC_BODY = {**BODY, "kind": "visa"}
AUTH = {"Authorization": "Bearer secret"}


def test_document_ocr_requires_the_token(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    read = AsyncMock()
    monkeypatch.setattr(pro_ocr, "read_document", read)
    assert client.post("/v1/document-ocr", json=DOC_BODY).status_code == 401
    r = client.post("/v1/document-ocr", json=DOC_BODY, headers={"Authorization": "Bearer no"})
    assert r.status_code == 401
    monkeypatch.delenv("PASSPORT_OCR_TOKEN")
    assert client.post("/v1/document-ocr", json=DOC_BODY, headers=AUTH).status_code == 503
    read.assert_not_called()


def test_document_ocr_oversize_413_before_the_body(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    monkeypatch.setattr(pro_ocr, "_MAX_BODY_BYTES", 10_000)
    read = AsyncMock()
    monkeypatch.setattr(pro_ocr, "read_document", read)
    r = client.post(
        "/v1/document-ocr", content=b"x", headers={**AUTH, "Content-Length": "15000001"}
    )
    assert r.status_code == 413
    r = client.post("/v1/document-ocr", content=_chunks(50_000), headers=AUTH)
    assert r.status_code == 413 and r.json() == {"ok": False, "error": "too_large"}
    read.assert_not_called()


def test_document_ocr_unknown_kind_is_422_validation(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    read = AsyncMock()
    monkeypatch.setattr(pro_ocr, "read_document", read)
    r = client.post("/v1/document-ocr", json={**BODY, "kind": "passport"}, headers=AUTH)
    assert r.status_code == 422
    read.assert_not_called()


def test_document_ocr_invalid_base64_400(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    r = client.post("/v1/document-ocr", json={**DOC_BODY, "image_base64": "@@@"}, headers=AUTH)
    assert r.status_code == 400


def test_document_ocr_200_422_503(client, monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "secret")
    read = AsyncMock(return_value={"visa_number": "D12ZZ500ZZ260500001"})
    monkeypatch.setattr(pro_ocr, "read_document", read)
    r = client.post("/v1/document-ocr", json=DOC_BODY, headers=AUTH)
    assert r.status_code == 200
    assert r.json() == {
        "ok": True,
        "engine": "apple_vision_labels",
        "fields": {"visa_number": "D12ZZ500ZZ260500001"},
    }
    assert read.await_args.args[2] == "visa"
    read.return_value = None
    r = client.post("/v1/document-ocr", json=DOC_BODY, headers=AUTH)
    assert r.status_code == 422 and r.json() == {"ok": False, "error": "unreadable"}
    read.side_effect = pro_ocr.DocumentOcrUnavailable("x")
    r = client.post("/v1/document-ocr", json=DOC_BODY, headers=AUTH)
    assert r.status_code == 503 and r.json() == {"ok": False, "error": "ocr_unavailable"}


def _vision(monkeypatch, *, available=True, text="", error=None):
    av = pro_ocr.apple_vision_ocr
    monkeypatch.setattr(av, "available", lambda: available)
    recognize = AsyncMock(side_effect=error, return_value={"observations": []})
    monkeypatch.setattr(av, "recognize", recognize)
    monkeypatch.setattr(av, "group_rows", lambda obs: text)
    client_cls = MagicMock(side_effect=AssertionError("no Qwen, no httpx"))
    monkeypatch.setattr(pro_ocr.httpx, "AsyncClient", client_cls)
    return recognize


VISA_TEXT = (
    "PERMIT NUMBER : D12ZZ500ZZ260500001 STAY PERMIT EXPIRY : 08/06/2027\n"
    "Guarantor : PT CONTOH SAMPEL\n"
)


async def test_read_document_uses_apple_vision_labels_only(monkeypatch):
    _vision(monkeypatch, text=VISA_TEXT)
    fields = await pro_ocr.read_document(PHOTO, "image/png", "visa")
    assert fields["visa_number"] == "D12ZZ500ZZ260500001"
    assert fields["expiry_date"] == "2027-06-08"
    assert "PT CONTOH SAMPEL" not in fields.values()


async def test_read_document_text_the_parser_refuses_is_unreadable(monkeypatch):
    _vision(monkeypatch, text="nothing of a permit here")
    assert await pro_ocr.read_document(IMG, "image/png", "visa") is None


async def test_read_document_corrupt_image_is_unreadable(monkeypatch):
    recognize = _vision(monkeypatch, text=VISA_TEXT)
    assert await pro_ocr.read_document(b"not an image", "image/png", "visa") is None
    recognize.assert_not_called()


async def test_read_document_vision_absent_is_unavailable(monkeypatch):
    _vision(monkeypatch, available=False, text=VISA_TEXT)
    with pytest.raises(pro_ocr.DocumentOcrUnavailable):
        await pro_ocr.read_document(IMG, "image/png", "visa")


@pytest.mark.parametrize(
    "error",
    [
        pro_ocr.apple_vision_ocr.AppleVisionUnavailable("warming"),
        pro_ocr.apple_vision_ocr.AppleVisionError("timeout"),
        RuntimeError("boom"),
    ],
)
async def test_read_document_vision_failure_is_unavailable(monkeypatch, error):
    _vision(monkeypatch, error=error)
    with pytest.raises(pro_ocr.DocumentOcrUnavailable):
        await pro_ocr.read_document(IMG, "image/png", "visa")


async def test_read_document_never_logs_a_value(monkeypatch, caplog):
    _vision(monkeypatch, text=VISA_TEXT)
    with caplog.at_level("DEBUG"):
        await pro_ocr.read_document(IMG, "image/png", "visa")
    assert "document_ocr kind=visa" in caplog.text
    assert "CONTOH" not in caplog.text and "D12ZZ500ZZ260500001" not in caplog.text


_PERMIT = [
    (60, 100, "PERMIT NUMBER : D12ZZ500ZZ260500001"),
    (330, 100, "STAY PERMIT EXPIRY : 08/06/2027"),
    (60, 140, "Passport Number : X1234567"),
]


def _photo(width=1200, height=900):
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(out, "PNG")
    return out.getvalue()


PHOTO = _photo()


def _permit_pdf(*, text_layer=True, dpi=200):
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    for x, y, t in _PERMIT:
        page.insert_text((x, y), t, fontsize=9)
    if text_layer:
        return doc.tobytes()
    picture = page.get_pixmap(dpi=dpi).tobytes("png")
    scan = pymupdf.open()
    scan.new_page().insert_image(page.rect, stream=picture)
    return scan.tobytes()


def _seen(*expiries):
    """What Vision answers, reading after reading."""
    return [
        {
            "observations": [
                {"text": t.replace("08/06/2027", e), "x": x, "y": y, "w": 200, "h": 10}
                for x, y, t in _PERMIT
            ]
        }
        for e in expiries
    ]


@pytest.mark.parametrize(
    ("text_layer", "expiries", "expected"),
    [
        (True, ["08/06/2027"], "2027-06-08"),
        (True, ["03/06/2027"], None),  # the printed characters say otherwise
        (False, ["08/06/2027", "08/06/2027"], "2027-06-08"),
        (False, ["03/06/2027", "08/06/2027"], None),
        (False, ["08/06/2027", "03/06/2027"], None),
    ],
)
async def test_a_permit_date_needs_two_readings_that_agree(
    monkeypatch, text_layer, expiries, expected
):
    av = pro_ocr.apple_vision_ocr
    monkeypatch.setattr(av, "available", lambda: True)
    recognize = AsyncMock(side_effect=_seen(*expiries))
    monkeypatch.setattr(av, "recognize", recognize)
    pdf = _permit_pdf(text_layer=text_layer)
    fields = await pro_ocr.read_document(pdf, "application/pdf", "visa")
    assert (fields or {}).get("expiry_date") == expected
    assert recognize.await_count == len(expiries)
    pictures = [c.args[0] for c in recognize.await_args_list]
    assert len(set(pictures)) == len(pictures)  # never the same picture twice


async def test_a_photo_is_read_again_at_another_resolution(monkeypatch):
    recognize = _vision(monkeypatch, text=VISA_TEXT)
    fields = await pro_ocr.read_document(PHOTO, "image/png", "visa")
    assert fields["expiry_date"] == "2027-06-08"
    first, second = (c.args[0] for c in recognize.await_args_list)
    assert first == PHOTO and second != PHOTO and second.startswith(b"\x89PNG")


async def test_a_page_with_no_second_reading_is_unreadable(monkeypatch):
    _vision(monkeypatch, text=VISA_TEXT)
    heif = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 32
    assert await pro_ocr.read_document(heif, "image/heic", "visa") is None


async def test_the_lines_of_a_pdf_come_back_as_observations():
    lines = json.loads(await pro_ocr._pdf_child(_permit_pdf(), "lines"))
    assert {"text", "x", "y", "w", "h"} == set(lines[0])
    assert "PERMIT NUMBER : D12ZZ500ZZ260500001" in pro_ocr.apple_vision_ocr.group_rows(lines)
    assert json.loads(await pro_ocr._pdf_child(_permit_pdf(text_layer=False), "lines")) == []
    plain, fine = [
        await pro_ocr._pdf_first_page_png(_permit_pdf(), *mode) for mode in ((), ("fine",))
    ]
    assert len(fine) > len(plain)


async def test_a_picture_too_small_to_be_read_twice_is_unreadable(monkeypatch):
    recognize = _vision(monkeypatch, text=VISA_TEXT)
    for small in (_photo(1199, 900), _photo(700, 1199)):
        assert await pro_ocr.read_document(small, "image/png", "visa") is None
    assert recognize.await_count == 2  # the second reading never ran


async def test_a_coarse_scan_in_a_pdf_is_unreadable(monkeypatch):
    av = pro_ocr.apple_vision_ocr
    monkeypatch.setattr(av, "available", lambda: True)
    monkeypatch.setattr(av, "recognize", AsyncMock(side_effect=_seen(*["08/06/2027"] * 3)))
    scan, coarse = (_permit_pdf(text_layer=False, dpi=dpi) for dpi in (150, 90))
    assert (await pro_ocr.read_document(scan, "application/pdf", "visa"))["expiry_date"]
    assert await pro_ocr.read_document(coarse, "application/pdf", "visa") is None
    # The passport reading keeps its render: it renders the same coarse scan.
    assert (await pro_ocr._pdf_first_page_png(coarse)).startswith(b"\x89PNG")


def _scan_pdf(dpi, *, strips=1, size=1.0, text=None, over=None, part=0.9):
    """A scanned permit: cut into strips, on a part of the page, with text on it ("hidden" as a
    scanner adds it, "printed", "outlined", or one printed space), or with another layer over a
    part of it."""
    import pymupdf

    source = pymupdf.open(stream=_permit_pdf())[0]
    doc = pymupdf.open()
    page = doc.new_page()
    width, height = page.rect.width, page.rect.height
    for n in range(strips):
        top, bottom = height * n / strips, height * (n + 1) / strips
        clip = pymupdf.Rect(0, top, width, bottom)
        picture = source.get_pixmap(dpi=dpi, clip=clip).tobytes("png")
        box = pymupdf.Rect(0, top * size, width * size, bottom * size)
        page.insert_image(box, stream=picture)
    if over:
        layer = pymupdf.Rect(0, 0, width * part, height * part)
        page.insert_image(layer, stream=source.get_pixmap(dpi=over).tobytes("png"))
    mode = {"hidden": 3, "outlined": 1}.get(text, 0)
    if text == "space":
        page.insert_text((290, 830), " ", fontsize=9)
    elif text:
        for x, y, row in _PERMIT:
            page.insert_text((x, y), row, fontsize=9, render_mode=mode)
    return doc.tobytes(deflate=True)


@pytest.mark.parametrize(
    ("scan", "refused"),
    [
        ({"dpi": 90}, True),
        ({"dpi": 90, "strips": 4}, True),
        ({"dpi": 90, "size": 0.6}, True),  # the same pixels on a third of the page
        ({"dpi": 90, "text": "hidden"}, True),
        ({"dpi": 90, "text": "space"}, True),
        ({"dpi": 90, "text": "space", "size": 0.6}, True),
        ({"dpi": 90, "text": "printed"}, True),
        ({"dpi": 75, "over": 90}, True),
        ({"dpi": 90, "strips": 4, "over": 300, "part": 0.4}, True),  # one sharp piece on strips
        ({"dpi": 150}, False),
        ({"dpi": 120, "strips": 4}, False),
        ({"dpi": 120, "strips": 2}, False),  # neither half is the scan
        ({"dpi": 90, "strips": 2}, True),
        ({"dpi": 150, "size": 0.6}, False),
        ({"dpi": 150, "text": "hidden"}, False),
        ({"dpi": 75, "over": 300}, False),  # a coarse background under a sharp layer of text
        ({"dpi": 300, "over": 75}, False),
        ({"dpi": 90, "size": 0.6, "text": "printed"}, False),  # a logo beside printed text
        ({"dpi": 90, "size": 0.2}, False),
    ],
)
async def test_the_pixels_of_a_scan_are_counted_however_it_lies_on_the_page(scan, refused):
    assert (await pro_ocr._pdf_child(_scan_pdf(**scan), "fine", "1200") is None) is refused


@pytest.mark.parametrize(
    ("text", "rows"), [("printed", 1), ("outlined", 1), ("hidden", 0), ("space", 0)]
)
async def test_only_printed_text_is_the_text_of_a_page(text, rows):
    assert len(
        json.loads(await pro_ocr._pdf_child(_scan_pdf(150, text=text), "lines"))
    ) == rows * len(_PERMIT)


async def test_a_picture_that_fits_the_page_is_measured_by_its_own_pixels():
    import pymupdf

    for side, refused in ((1200, False), (1199, True)):
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=_photo(900, side))
        assert (await pro_ocr._pdf_child(doc.tobytes(), "fine", "1200") is None) is refused


@pytest.mark.parametrize("side", [75, 100, 150, 1000])
async def test_a_logo_does_not_hide_a_coarse_scan(side):
    import pymupdf

    for size, logo in (
        (1.0, (0, 0, 90, 90)),  # on the scan
        (0.8, (0, 678, 90, 842)),  # touching it: the two are one box, taller than the scan
        (0.6, (0, 790, 50, 840)),  # far below
    ):
        for dpi, refused in ((90, True), (150, False)):
            doc = pymupdf.open(stream=_scan_pdf(dpi, size=size))
            doc[0].insert_image(pymupdf.Rect(logo), stream=_photo(side, side))
            assert (await pro_ocr._pdf_child(doc.tobytes(), "fine", "1200") is None) is refused


async def test_stacked_captions_of_a_pdf_stay_whole(monkeypatch):
    """A real permit prints "Passport Number" over "Nomor Paspor", half a line apart, with the
    value between the two: taken word by word they read "Nomor Passport Paspor Number"."""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    for x, y, t in (
        (60, 100, "PERMIT NUMBER : D12ZZ500ZZ260500001"),
        (330, 100, "STAY PERMIT EXPIRY : 08/06/2027"),
        (60, 140, "Passport Number"),
        (60, 144, "Nomor Paspor"),
        (200, 142, ": X1234567"),
    ):
        page.insert_text((x, y), t, fontsize=9)
    words = [
        {"text": w[4], "x": w[0], "y": w[1], "w": w[2] - w[0], "h": w[3] - w[1]}
        for w in page.get_text("words")
    ]
    by_word = pro_ocr.doc_fields.parse_visa(pro_ocr.apple_vision_ocr.group_rows(words))
    assert by_word["passport_number"] is None  # what this test is about
    av = pro_ocr.apple_vision_ocr
    monkeypatch.setattr(av, "available", lambda: True)
    monkeypatch.setattr(av, "recognize", AsyncMock(side_effect=_seen("08/06/2027")))
    fields = await pro_ocr.read_document(doc.tobytes(), "application/pdf", "visa")
    assert fields["passport_number"] == "X1234567"


def _card_pdf(*, side=1000, text=True):
    """A tax card as it is issued: a small page turned by 90 degrees, text over a background."""
    import pymupdf
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (side * 6 // 10, side), "white").save(out, "PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=149, height=244)
    page.insert_image(page.rect, stream=out.getvalue())
    rows = ("KPP PRATAMA CONTOH", "00.000.000.1-234.000", "SYNTHETIC HOLDER", "JALAN CONTOH 1")
    for i, row in enumerate(rows if text else ()):
        page.insert_text((30 + 14 * i, 230), row, fontsize=8, rotate=90)
    page.set_rotation(90)
    return doc.tobytes()


_CARD = "KPP PRATAMA CONTOH\n00.000.000.1-234.000\nSYNTHETIC HOLDER\nJALAN CONTOH 1"


def _rows_seen(text):
    rows = enumerate(text.split("\n"))
    return {"observations": [{"text": t, "x": 10, "y": 20 * i, "w": 90, "h": 10} for i, t in rows]}


@pytest.mark.parametrize(
    ("number", "expected"),
    [("00.000.000.1-234.000", "00.000.000.1-234.000"), ("00.000.000.7-234.000", None)],
)
async def test_a_turned_tax_card_is_read_by_vision_and_by_its_text(monkeypatch, number, expected):
    av = pro_ocr.apple_vision_ocr
    monkeypatch.setattr(av, "available", lambda: True)
    seen = _rows_seen(_CARD.replace("00.000.000.1-234.000", number))
    recognize = AsyncMock(return_value=seen)
    monkeypatch.setattr(av, "recognize", recognize)
    fields = await pro_ocr.read_document(_card_pdf(), "application/pdf", "npwp")
    assert (fields or {}).get("npwp_number") == expected
    if expected:
        assert fields["printed_name"] == "SYNTHETIC HOLDER"
        assert recognize.await_count == 1  # the second reading was the text layer


@pytest.mark.parametrize("scan", [(_card_pdf(text=False), "application/pdf"), (PHOTO, "image/png")])
async def test_a_photo_or_a_scan_gives_the_number_and_never_a_name(monkeypatch, scan):
    av = pro_ocr.apple_vision_ocr
    monkeypatch.setattr(av, "available", lambda: True)
    recognize = AsyncMock(return_value=_rows_seen(_CARD))
    monkeypatch.setattr(av, "recognize", recognize)
    fields = await pro_ocr.read_document(*scan, "npwp")
    assert fields == {"npwp_number": "00.000.000.1-234.000", "printed_name": None}
    assert recognize.await_count == 2


@pytest.mark.parametrize(("degrees", "rows"), [(0, 2), (90, 2), (1, 0), (45, 0)])
async def test_slanted_text_is_not_the_text_of_a_page(degrees, rows):
    assert await _rows_of(morph=degrees) == rows


async def test_transparent_text_is_not_the_text_of_a_page():
    assert await _rows_of(opacity=0) == 0
    assert await _rows_of(opacity=0.5) == 2


async def _rows_of(*, morph=0, opacity=1):
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    pivot = pymupdf.Point(200, 200)
    turn = (pivot, pymupdf.Matrix(morph))
    for y in (200, 240):
        page.insert_text(
            (200, y), "PT SYNTHETIC MAJU", fontsize=9, morph=turn, fill_opacity=opacity
        )
    return len(json.loads(await pro_ocr._pdf_child(doc.tobytes(), "lines")))


async def test_the_size_floor_is_the_one_of_the_kind():
    for side, floor, rendered in ((1000, "1200", False), (1000, "600", True), (590, "600", False)):
        png = await pro_ocr._pdf_first_page_png(_card_pdf(side=side), "fine", floor)
        assert (png is not None) is rendered


async def test_a_photo_of_a_tax_card_may_be_smaller_than_a_permit(monkeypatch):
    av = pro_ocr.apple_vision_ocr
    monkeypatch.setattr(av, "available", lambda: True)
    monkeypatch.setattr(av, "recognize", AsyncMock(return_value=_rows_seen(_CARD)))
    read = pro_ocr.read_document
    assert await read(_photo(600, 400), "image/png", "npwp")
    assert await read(_photo(599, 400), "image/png", "npwp") is None
