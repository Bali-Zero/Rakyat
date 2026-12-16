"""Signed payment-proof door: every refusal writes nothing and calls no store (synthetic data only)."""

import base64
import hashlib
import hmac
import json
import logging
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.dependencies import get_database_pool
from backend.app.routers import payment_proofs_internal as door
from backend.services.accounting import payment_proofs as proofs
from backend.services.crm import issued_visa_delivery as visa

NOW = 1_800_000_000
KEY = "k" * 40
WRITE_KEY = "w" * 24
ROUTE = "/api/crm/internal/payment-proofs/ingest"
PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic proof bytes"
GROUP = "a" * 64
MARK_NAME, MARK_PHONE, MARK_TEXT = "Sender-Marker-A", "+620000000001", "synthetic-caption-marker"


def payload(**over) -> dict:
    body = {
        "group_hash": GROUP,
        "source_sha256": hashlib.sha256(PNG).hexdigest(),
        "source_message_id": 7,
        "posted_at": "2026-12-01T10:00:00+08:00",
        "poster": {"name": MARK_NAME, "phone": MARK_PHONE, "email": None},
        "caption": [{"seconds": 3, "text": MARK_TEXT, "attached": True}],
        "file_mime": "image/png",
        "file_content": base64.b64encode(PNG).decode(),
    }
    body.update(over)
    return body


def sign(raw: bytes, audience: str, stamp: int | None = None, key: str = KEY) -> dict[str, str]:
    stamp_text = str(int(time.time()) if stamp is None else stamp)
    mac = hmac.new(
        key.encode(),
        (audience + stamp_text + "." + hashlib.sha256(raw).hexdigest()).encode(),
        hashlib.sha256,
    )
    return {"X-Issued-Evisa-Time": stamp_text, "X-Issued-Evisa-Signature": mac.hexdigest()}


@pytest.fixture
def fixed_clock(monkeypatch):
    """The server reads NOW: no second passes between the signature and the check."""
    monkeypatch.setattr(visa, "time", SimpleNamespace(time=lambda: float(NOW)))


@pytest.fixture
def rig(monkeypatch):
    monkeypatch.setenv("ISSUED_EVISA_GRANT_KEY", KEY)
    monkeypatch.setattr(settings, "wa_mirror_crm_write_enabled", True, raising=False)
    monkeypatch.setattr(settings, "wa_mirror_crm_write_key", WRITE_KEY, raising=False)
    monkeypatch.setattr(settings, "accounting_proofs_drive_folder_id", "folder-1", raising=False)
    monkeypatch.setitem(proofs.GROUPS, GROUP, "tax")
    pool = MagicMock(name="pool")
    drive = MagicMock(name="drive")
    ingest = AsyncMock(return_value={"outcome": "stored", "proof_id": 1})
    monkeypatch.setattr(proofs, "ingest", ingest)
    monkeypatch.setattr(door, "get_proofs_drive_service", AsyncMock(return_value=drive))
    app = FastAPI()
    app.include_router(door.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    client = TestClient(app, raise_server_exceptions=False)

    def post(
        body=None, *, raw=None, headers=None, write_key=WRITE_KEY, audience=proofs.AUDIENCE, **kw
    ):
        data = raw if raw is not None else json.dumps(payload() if body is None else body).encode()
        h = sign(data, audience, **kw) if headers is None else headers
        if write_key:
            h = {**h, "X-CRM-Write-Key": write_key}
        return client.post(ROUTE, content=data, headers=h)

    post.ingest, post.pool, post.drive = ingest, pool, drive
    return post


def refused(rig, resp, status):
    assert resp.status_code == status
    rig.ingest.assert_not_called()
    assert not rig.pool.mock_calls and not rig.drive.mock_calls


def test_valid_request_reaches_the_store_once(rig):
    resp = rig()
    assert resp.status_code == 200 and resp.json() == {"outcome": "stored", "proof_id": 1}
    assert rig.ingest.await_count == 1
    assert (
        rig.ingest.await_args.args[5] == "tax"
        and rig.ingest.await_args.args[3].capture_section == "proof"
    )


def test_capture_section_and_delivery_mode_are_accepted(rig):
    resp = rig(payload(capture_section="not_a_proof", delivery_mode="backfill"))
    assert resp.status_code == 200
    sent = rig.ingest.await_args.args[3]
    assert (sent.capture_section, sent.delivery_mode) == ("not_a_proof", "backfill")


@pytest.mark.parametrize("field", ["capture_section", "delivery_mode"])
def test_two_valued_columns_refuse_other_values(rig, field):
    refused(rig, rig(payload(**{field: "other"})), 422)


def test_future_or_malformed_stamp_is_403(rig, fixed_clock):
    refused(rig, rig(stamp=NOW + 121), 403)
    refused(rig, rig(headers={"X-Issued-Evisa-Time": "-12", "X-Issued-Evisa-Signature": "00"}), 403)


@pytest.mark.parametrize(
    "over",
    [
        {"caption": [{"seconds": 181, "text": "t", "attached": True}]},
        {"caption": [{"seconds": 0, "text": "t" * 4097, "attached": True}]},
        {"caption": [{"seconds": 0, "text": "t", "attached": True}] * 31},
        {"poster": {"name": "n" * 201, "phone": None, "email": None}},
        {"poster": {"name": None, "phone": "1" * 41, "email": None}},
        {"source_message_id": 0},
    ],
)
def test_field_bounds_are_refused_with_422(rig, over):
    refused(rig, rig(payload(**over)), 422)


def test_missing_write_key_is_401(rig):
    refused(rig, rig(write_key=""), 401)


def test_write_flag_off_is_503(rig, monkeypatch):
    monkeypatch.setattr(settings, "wa_mirror_crm_write_enabled", False, raising=False)
    refused(rig, rig(), 503)


def test_short_or_unset_grant_key_is_503(rig, monkeypatch):
    monkeypatch.setenv("ISSUED_EVISA_GRANT_KEY", "short")
    refused(rig, rig(), 503)


def test_wrong_signature_is_403(rig):
    refused(rig, rig(key="z" * 40), 403)


def test_stale_stamp_is_403(rig, fixed_clock):
    refused(rig, rig(stamp=NOW - 121), 403)


def test_body_over_bound_is_413(rig, monkeypatch):
    monkeypatch.setattr(proofs, "MAX_BODY", 100)
    refused(rig, rig(), 413)


def test_extra_field_is_422(rig):
    refused(rig, rig(payload(amount=1)), 422)


def test_declared_sha_mismatch_is_422(rig):
    refused(rig, rig(payload(source_sha256="b" * 64)), 422)


def test_png_declared_pdf_is_422(rig):
    refused(rig, rig(payload(file_mime="application/pdf")), 422)


def _file(data: bytes, mime: str = "application/pdf") -> dict:
    return payload(
        source_sha256=hashlib.sha256(data).hexdigest(),
        file_content=base64.b64encode(data).decode(),
        file_mime=mime,
    )


@pytest.mark.parametrize("before", [0, 170, 1019])
def test_pdf_header_within_the_first_1024_bytes_is_accepted_unchanged(rig, before):
    data = b"#" * before + b"%PDF-1.4 synthetic"
    assert rig(_file(data)).status_code == 200
    assert rig.ingest.await_args.args[4] == data


@pytest.mark.parametrize(
    "data",
    [
        b"#Report synthetic text, no header at all",
        b"#" * 1020 + b"%PDF-1.4 synthetic",
        PNG + b"%PDF-1.4",
        b"\xff\xd8\xff" + b"%PDF-1.4",
        b"RIFF\x00\x00\x00\x00WEBP" + b"%PDF-1.4",
    ],
)
def test_what_is_not_a_pdf_is_still_refused_as_one(rig, data):
    refused(rig, rig(_file(data)), 422)


@pytest.mark.parametrize(
    "start,mime",
    [
        (PNG, "image/png"),
        (b"\xff\xd8\xff", "image/jpeg"),
        (b"RIFF\x00\x00\x00\x00WEBP", "image/webp"),
    ],
)
def test_an_image_type_gains_no_tolerance(rig, start, mime):
    assert rig(_file(start + b"synthetic", mime)).status_code == 200
    rig.ingest.reset_mock()
    refused(rig, rig(_file(b"#Report " + start, mime)), 422)


def test_unsupported_type_is_422(rig):
    refused(rig, rig(payload(file_mime="image/gif")), 422)


def test_naive_time_is_422(rig):
    refused(rig, rig(payload(posted_at="2026-12-01T10:00:00")), 422)


def test_group_not_allowlisted_is_403(rig):
    refused(rig, rig(payload(group_hash="c" * 64)), 403)


def test_store_unset_is_503_after_every_check(rig, monkeypatch):
    monkeypatch.setattr(settings, "accounting_proofs_drive_folder_id", "  ", raising=False)
    refused(rig, rig(), 503)
    # the door probe works without the store: still 401/403/422 before it
    assert rig(write_key="").status_code == 401
    assert rig(key="z" * 40).status_code == 403
    assert rig(payload(amount=1)).status_code == 422


def test_evisa_signature_without_audience_is_refused_here(rig):
    refused(rig, rig(audience=""), 403)


def test_stay_permit_signature_is_refused_here(rig):
    refused(rig, rig(audience="POST /api/crm/internal/stay-permits/reconcile\n"), 403)


@pytest.mark.parametrize("route_audience", ["", "POST /api/crm/internal/stay-permits/reconcile\n"])
@pytest.mark.asyncio
async def test_proofs_audience_signature_is_refused_on_each_evisa_route(
    monkeypatch, route_audience
):
    monkeypatch.setenv("ISSUED_EVISA_GRANT_KEY", KEY)
    raw = b"{}"
    request = _request(raw, sign(raw, proofs.AUDIENCE))
    with pytest.raises(Exception) as err:
        await visa.signed_body(request, route_audience)
    assert getattr(err.value, "status_code", None) == 403
    ok = await visa.signed_body(_request(raw, sign(raw, route_audience)), route_audience)
    assert ok == raw


def _request(raw: bytes, headers: dict[str, str]):
    from starlette.requests import Request

    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": raw, "more_body": False}

    scope = {
        "type": "http",
        "method": "POST",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
    }
    return Request(scope, receive)


def test_log_hygiene_markers_never_reach_logs_or_responses(rig, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    cases = [
        rig(),
        rig(write_key=""),
        rig(key="z" * 40),
        rig(payload(amount=1)),
        rig(payload(group_hash="c" * 64)),
    ]
    out = capsys.readouterr()
    blob = caplog.text + out.out + out.err + "".join(r.text for r in cases)
    for marker in (MARK_NAME, MARK_PHONE, MARK_TEXT, GROUP):
        assert marker not in blob


def test_the_new_modules_import_no_payment_code_and_write_only_their_tables():
    import re
    from pathlib import Path

    for module in (proofs, door):
        text = Path(module.__file__).read_text()
        for banned in (
            "reconcile_service",
            "matcher",
            "lights",
            "cash_receipts",
            "outgoing_justify",
        ):
            assert not re.search(rf"^\s*(from|import)\s+\S*{banned}", text, re.M)
        tables = set(re.findall(r"(?:INSERT INTO|UPDATE|DELETE FROM)\s+(\w+)", text))
        assert tables <= {"payment_proofs", "payment_proof_link_events"}
