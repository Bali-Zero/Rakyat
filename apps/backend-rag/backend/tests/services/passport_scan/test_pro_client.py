"""The Fly-side client of the Pro document OCR route (no network: httpx is faked)."""

import base64
import json
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from backend.services.passport_scan import pro_client


def _http(monkeypatch, *, status=200, body=None, error=None):
    response = MagicMock(status_code=status)
    if isinstance(body, Exception):
        response.json.side_effect = body
    else:
        response.json.return_value = body
    http = MagicMock()
    http.post = AsyncMock(side_effect=error, return_value=response)
    http.__aenter__ = AsyncMock(return_value=http)
    http.__aexit__ = AsyncMock(return_value=False)
    cls = MagicMock(return_value=http)
    monkeypatch.setattr(pro_client.httpx, "AsyncClient", cls)
    return http, cls


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_URL", "https://ocr.example.test/")
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "tok-synthetic")


async def test_posts_kind_and_image_to_the_document_route(monkeypatch):
    http, cls = _http(
        monkeypatch, body={"ok": True, "engine": "apple_vision_labels", "fields": {"a": 1}}
    )
    out = await pro_client.read_document("visa", b"bytes", "application/pdf")
    assert out == {"a": 1}
    assert cls.call_args.kwargs["timeout"] == 25.0
    args, kwargs = http.post.await_args
    assert args[0] == "https://ocr.example.test/v1/document-ocr"
    assert kwargs["headers"] == {"Authorization": "Bearer tok-synthetic"}
    assert kwargs["json"] == {
        "image_base64": base64.b64encode(b"bytes").decode(),
        "mime_type": "application/pdf",
        "kind": "visa",
    }


@pytest.mark.parametrize("missing", ["PASSPORT_OCR_URL", "PASSPORT_OCR_TOKEN"])
async def test_not_configured_is_unavailable_without_a_request(monkeypatch, missing):
    http, cls = _http(monkeypatch, body={})
    monkeypatch.delenv(missing)
    with pytest.raises(pro_client.ProOcrUnavailable):
        await pro_client.read_document("visa", b"x", "image/png")
    cls.assert_not_called()


async def test_422_is_unreadable(monkeypatch):
    _http(monkeypatch, status=422, body={"ok": False, "error": "unreadable"})
    with pytest.raises(pro_client.ProOcrUnreadable):
        await pro_client.read_document("visa", b"x", "image/png")


@pytest.mark.parametrize("status", [400, 401, 413, 500, 503])
async def test_any_other_status_is_unavailable(monkeypatch, status):
    _http(monkeypatch, status=status, body={"ok": False})
    with pytest.raises(pro_client.ProOcrUnavailable):
        await pro_client.read_document("visa", b"x", "image/png")


@pytest.mark.parametrize(
    "body",
    [
        ValueError("not json"),
        [],
        {"ok": False},
        {"ok": True},
        {"ok": True, "fields": "x"},
        {"fields": {}},
    ],
)
async def test_bad_body_is_unavailable(monkeypatch, body):
    _http(monkeypatch, body=body)
    with pytest.raises(pro_client.ProOcrUnavailable):
        await pro_client.read_document("visa", b"x", "image/png")


async def test_network_error_is_unavailable_and_log_has_only_the_type(monkeypatch, caplog):
    _http(monkeypatch, error=httpx.ConnectError("QQ-secret-host"))
    with caplog.at_level("DEBUG"), pytest.raises(pro_client.ProOcrUnavailable):
        await pro_client.read_document("visa", b"x", "image/png")
    assert "ConnectError" in caplog.text
    assert "QQ-secret-host" not in caplog.text and "tok-synthetic" not in caplog.text


async def test_the_body_is_json_serialisable(monkeypatch):
    http, _ = _http(monkeypatch, body={"ok": True, "fields": {}})
    await pro_client.read_document("visa", b"\x00\xff", "image/png")
    json.dumps(http.post.await_args.kwargs["json"])


async def test_read_passport_posts_the_image_to_the_passport_route(monkeypatch):
    http, cls = _http(
        monkeypatch,
        body={"ok": True, "engine": "apple_vision_mrz", "fields": {"full_name": "Jane Doe"}},
    )
    out = await pro_client.read_passport(b"bytes", "image/png")
    assert out == {"full_name": "Jane Doe"}
    assert cls.call_args.kwargs["timeout"] == 100.0
    args, kwargs = http.post.await_args
    assert args[0] == "https://ocr.example.test/v1/passport-ocr"
    assert kwargs["headers"] == {"Authorization": "Bearer tok-synthetic"}
    assert kwargs["json"] == {
        "image_base64": base64.b64encode(b"bytes").decode(),
        "mime_type": "image/png",
    }


@pytest.mark.parametrize("missing", ["PASSPORT_OCR_URL", "PASSPORT_OCR_TOKEN"])
async def test_read_passport_not_configured_is_unavailable_without_a_request(monkeypatch, missing):
    _, cls = _http(monkeypatch, body={})
    monkeypatch.delenv(missing)
    with pytest.raises(pro_client.ProOcrUnavailable):
        await pro_client.read_passport(b"x", "image/png")
    cls.assert_not_called()


async def test_read_passport_422_is_unreadable(monkeypatch):
    _http(monkeypatch, status=422, body={"ok": False, "error": "unreadable"})
    with pytest.raises(pro_client.ProOcrUnreadable):
        await pro_client.read_passport(b"x", "image/png")


@pytest.mark.parametrize("status", [400, 401, 500, 503])
async def test_read_passport_other_status_is_unavailable(monkeypatch, status):
    _http(monkeypatch, status=status, body={"ok": False})
    with pytest.raises(pro_client.ProOcrUnavailable):
        await pro_client.read_passport(b"x", "image/png")


@pytest.mark.parametrize(
    "body", [ValueError("not json"), [], {"ok": False}, {"ok": True, "fields": "x"}]
)
async def test_read_passport_bad_body_is_unavailable(monkeypatch, body):
    _http(monkeypatch, body=body)
    with pytest.raises(pro_client.ProOcrUnavailable):
        await pro_client.read_passport(b"x", "image/png")


async def test_read_passport_unreachable_logs_only_the_type(monkeypatch, caplog):
    _http(monkeypatch, error=httpx.ConnectError("QQ-secret-host"))
    with caplog.at_level("DEBUG"), pytest.raises(pro_client.ProOcrUnavailable):
        await pro_client.read_passport(b"x", "image/png")
    assert "ConnectError" in caplog.text
    assert "QQ-secret-host" not in caplog.text and "tok-synthetic" not in caplog.text
