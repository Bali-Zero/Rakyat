"""Signed suggested-amount door: every answer of the contract, and every refusal writes nothing (synthetic data)."""

import json
import logging
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from backend.app.core.config import settings
from backend.app.dependencies import get_database_pool
from backend.app.routers import payment_proofs_internal as door
from backend.services.accounting import payment_proofs as proofs
from backend.services.crm import issued_visa_delivery as visa

NOW = 1_800_000_000
KEY = "k" * 40
WRITE_KEY = "w" * 24
ROUTE = "/api/crm/internal/payment-proofs/suggest-amount"
INGEST_ROUTE = "/api/crm/internal/payment-proofs/ingest"
# Spelled out on purpose: the sender signs these exact words.
AUDIENCE = "POST /api/crm/internal/payment-proofs/suggest-amount\n"
INGEST_AUDIENCE = "POST /api/crm/internal/payment-proofs/ingest\n"
STAY_AUDIENCE = "POST /api/crm/internal/stay-permits/reconcile\n"
SHA = "d" * 64
AMOUNT = 7654321
READER = "synthetic-reader-9"


def payload(**over) -> dict:
    return {
        "source_sha256": SHA,
        "source_message_id": 7,
        "amount_idr": AMOUNT,
        "reader": READER,
    } | over


def stored_row(**over) -> dict:
    base = {
        "id": 41,
        "source_message_id": 7,
        "capture_section": "proof",
        "drive_file_id": "drive-id-1",
        "suggested_amount_idr": None,
    }
    return base | over


def sign(raw: bytes, audience: str, stamp: int | None = None, key: str = KEY) -> dict[str, str]:
    import hashlib
    import hmac

    stamp_text = str(int(time.time()) if stamp is None else stamp)
    message = (audience + stamp_text + "." + hashlib.sha256(raw).hexdigest()).encode()
    mac = hmac.new(key.encode(), message, hashlib.sha256).hexdigest()
    return {"X-Issued-Evisa-Time": stamp_text, "X-Issued-Evisa-Signature": mac}


@pytest.fixture
def rig(monkeypatch):
    monkeypatch.setenv("ISSUED_EVISA_GRANT_KEY", KEY)
    monkeypatch.setattr(settings, "wa_mirror_crm_write_enabled", True, raising=False)
    monkeypatch.setattr(settings, "wa_mirror_crm_write_key", WRITE_KEY, raising=False)

    @asynccontextmanager
    async def transaction():
        yield

    conn = MagicMock(name="conn")
    conn.transaction = transaction
    conn.fetchrow = AsyncMock(return_value=stored_row())
    conn.execute = AsyncMock()
    pool = MagicMock(name="pool")
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    service = AsyncMock(wraps=proofs.suggest_amount)
    monkeypatch.setattr(proofs, "suggest_amount", service)
    app = FastAPI()
    app.include_router(door.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    client = TestClient(app, raise_server_exceptions=False)

    def post(
        body=None,
        *,
        raw=None,
        headers=None,
        write_key=WRITE_KEY,
        audience=AUDIENCE,
        route=ROUTE,
        **kw,
    ):
        data = raw if raw is not None else json.dumps(payload() if body is None else body).encode()
        h = sign(data, audience, **kw) if headers is None else headers
        if write_key:
            h = {**h, "X-CRM-Write-Key": write_key}
        return client.post(route, content=data, headers=h)

    post.conn, post.pool, post.service = conn, pool, service
    return post


@pytest.fixture
def fixed_clock(monkeypatch):
    """The server reads NOW: no second passes between the signature and the check."""
    monkeypatch.setattr(visa, "time", SimpleNamespace(time=lambda: float(NOW)))


def refused(rig, resp, status):
    assert resp.status_code == status
    rig.service.assert_not_called()
    assert not rig.pool.mock_calls


@pytest.mark.parametrize(
    "amount,existing,outcome,writes",
    [
        (AMOUNT, None, "stored", 1),
        (AMOUNT, AMOUNT, "already_stored", 0),
        (None, AMOUNT, "withdrawn", 1),
        (None, None, "nothing_to_withdraw", 0),
    ],
)
def test_the_four_answers_of_a_stored_proof(rig, amount, existing, outcome, writes):
    rig.conn.fetchrow.return_value = stored_row(suggested_amount_idr=existing)
    resp = rig(payload(amount_idr=amount))
    assert resp.status_code == 200 and resp.json() == {"outcome": outcome, "proof_id": 41}
    assert rig.conn.execute.await_count == writes


@pytest.mark.parametrize(
    "row,status,code",
    [
        (None, 404, "proof_not_stored"),
        (stored_row(drive_file_id=None), 404, "proof_not_stored"),
        (stored_row(drive_file_id=None, source_message_id=8), 404, "proof_not_stored"),
        (stored_row(source_message_id=8), 409, "proof_mismatch"),
        (stored_row(source_message_id=8, capture_section="not_a_proof"), 409, "proof_mismatch"),
        (stored_row(capture_section="not_a_proof"), 409, "not_a_proof"),
        (stored_row(capture_section="not_a_proof", suggested_amount_idr=1), 409, "not_a_proof"),
        (stored_row(suggested_amount_idr=AMOUNT + 1), 409, "suggestion_conflict"),
    ],
)
def test_the_proof_and_value_refusals_write_nothing(rig, row, status, code):
    rig.conn.fetchrow.return_value = row
    resp = rig()
    assert resp.status_code == status and resp.json() == {"detail": {"code": code}}
    rig.conn.execute.assert_not_called()


@pytest.mark.parametrize("amount", [1, 10_000_000_000])
def test_the_bounds_of_the_amount_are_accepted(rig, amount):
    assert rig(payload(amount_idr=amount)).status_code == 200


@pytest.mark.parametrize(
    "over",
    [
        {"amount_idr": "1500000"},
        {"amount_idr": 1500000.0},
        {"amount_idr": True},
        {"amount_idr": 0},
        {"amount_idr": -1},
        {"amount_idr": 10_000_000_001},
        {"source_message_id": "7"},
        {"source_message_id": 0},
        {"source_message_id": 2**63},
        {"source_sha256": "D" * 64},
        {"source_sha256": "d" * 63},
        {"reader": ""},
        {"reader": "Reader"},
        {"reader": "-reader"},
        {"reader": "r" * 65},
        {"reader": 1},
        {"reader": None},
        {"text": "synthetic"},
    ],
)
def test_a_body_outside_the_contract_is_422(rig, over):
    refused(rig, rig(payload(**over)), 422)


@pytest.mark.parametrize("field", ["source_sha256", "source_message_id", "amount_idr", "reader"])
def test_every_field_is_required(rig, field):
    body = payload()
    del body[field]
    refused(rig, rig(body), 422)


def test_not_json_is_422(rig):
    refused(rig, rig(raw=b"not json"), 422)


def test_missing_or_wrong_write_key_is_401_before_the_signature(rig):
    refused(rig, rig(write_key=""), 401)
    refused(rig, rig(write_key="x" * 24, key="z" * 40), 401)


def test_write_flag_off_is_503(rig, monkeypatch):
    monkeypatch.setattr(settings, "wa_mirror_crm_write_enabled", False, raising=False)
    refused(rig, rig(), 503)


def test_short_grant_key_is_503_before_the_stamp(rig, monkeypatch):
    monkeypatch.setenv("ISSUED_EVISA_GRANT_KEY", "short")
    refused(rig, rig(stamp=1), 503)


@pytest.mark.parametrize("skew", [-121, 121])
def test_a_stamp_outside_120_seconds_is_403(rig, fixed_clock, skew):
    refused(rig, rig(stamp=NOW + skew), 403)


@pytest.mark.parametrize("skew", [-120, 120])
def test_a_stamp_120_seconds_away_is_read(rig, fixed_clock, skew):
    assert rig(stamp=NOW + skew).status_code == 200


def test_a_wrong_signature_is_403(rig):
    refused(rig, rig(key="z" * 40), 403)


def test_4097_bytes_are_413_before_the_signature_and_4096_are_read(rig):
    body = json.dumps(payload()).encode()
    assert rig(raw=body.ljust(4096)).status_code == 200
    rig.service.reset_mock()
    rig.pool.reset_mock()
    refused(rig, rig(raw=body.ljust(4097), key="z" * 40), 413)


@pytest.mark.parametrize("audience", [INGEST_AUDIENCE, STAY_AUDIENCE, "", AUDIENCE.rstrip("\n")])
def test_a_signature_for_another_audience_is_refused_here(rig, audience):
    refused(rig, rig(audience=audience), 403)


def test_a_suggestion_signature_is_refused_on_the_ingest_route(rig):
    refused(rig, rig(route=INGEST_ROUTE), 403)


@pytest.mark.parametrize("route_audience", ["", STAY_AUDIENCE])
@pytest.mark.asyncio
async def test_a_suggestion_signature_is_refused_on_each_evisa_route(monkeypatch, route_audience):
    monkeypatch.setenv("ISSUED_EVISA_GRANT_KEY", KEY)
    raw = b"{}"
    headers = [(k.lower().encode(), v.encode()) for k, v in sign(raw, AUDIENCE).items()]

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    request = Request({"type": "http", "method": "POST", "headers": headers}, receive)
    with pytest.raises(Exception) as err:
        await visa.signed_body(request, route_audience)
    assert getattr(err.value, "status_code", None) == 403


def test_logs_carry_the_outcome_and_the_id_and_nothing_else(rig, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    responses = [rig()]
    for existing in (AMOUNT, AMOUNT + 1):
        rig.conn.fetchrow.return_value = stored_row(suggested_amount_idr=existing)
        responses.append(rig())
    responses.append(rig(payload(amount_idr=None)))
    rig.conn.fetchrow.return_value = None
    responses.append(rig())
    responses.append(rig(payload(amount_idr=str(AMOUNT))))
    responses.append(rig(key="z" * 40))
    lines = [r.getMessage() for r in caplog.records if r.name == proofs.logger.name]
    assert lines == [
        f"payment_proof_suggestion outcome={outcome} proof_id={pid}"
        for outcome, pid in (
            ("stored", 41),
            ("already_stored", 41),
            ("suggestion_conflict", 41),
            ("withdrawn", 41),
            ("proof_not_stored", None),
        )
    ]
    out = capsys.readouterr()
    blob = caplog.text + out.out + out.err + "".join(r.text for r in responses)
    for marker in (str(AMOUNT), str(AMOUNT + 1), SHA, READER):
        assert marker not in blob
