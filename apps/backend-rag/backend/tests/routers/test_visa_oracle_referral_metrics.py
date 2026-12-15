from unittest.mock import AsyncMock
from uuid import uuid4

import asyncpg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.routers.visa_oracle_evaluate import MAX_EVALUATE_BODY_BYTES
from backend.app.routers.visa_oracle_referral_metrics import router
from backend.middleware.hybrid_auth import HybridAuthMiddleware
from backend.middleware.visa_oracle_privacy import (
    VISA_ORACLE_REFERRAL_PATH,
    is_private_visa_evaluation,
)
from backend.services.visa_engine.idempotency import hash_idempotency_key


@pytest.fixture
def endpoint(monkeypatch):
    monkeypatch.setenv("VISA_ORACLE_REFERRAL_METRICS_ENABLED", "true")
    monkeypatch.setattr(settings, "api_auth_enabled", True)
    app = FastAPI()
    app.add_middleware(HybridAuthMiddleware)
    pool = AsyncMock()
    app.state.db_pool = pool
    app.include_router(router)
    with TestClient(app) as client:
        yield client, pool


def test_wire_shape_and_private_log_path(endpoint):
    client, pool = endpoint
    key, outcome = str(uuid4()), str(uuid4())
    response = client.post(
        VISA_ORACLE_REFERRAL_PATH,
        json={
            "event": "supported",
            "reason": "filing_channel",
            "referral_key": key,
            "outcome_key": outcome,
        },
    )
    assert response.headers["X-Auth-Type"] == "public"
    assert response.status_code == 204 and response.content == b""
    assert is_private_visa_evaluation("POST", VISA_ORACLE_REFERRAL_PATH)
    args = pool.fetchval.await_args.args
    assert args[1:] == (
        hash_idempotency_key(key),
        hash_idempotency_key(outcome),
        "supported",
        "filing_channel",
    )


@pytest.mark.parametrize("error", [TimeoutError(), OSError()])
def test_storage_interruption_requests_retry_without_an_acknowledgment(endpoint, error):
    client, pool = endpoint
    pool.fetchval.side_effect = error
    response = client.post(
        VISA_ORACLE_REFERRAL_PATH,
        json={"event": "displayed", "reason": "human_review", "referral_key": str(uuid4())},
    )
    assert response.status_code == 503 and response.content == b""
    assert response.headers["Retry-After"] == "5"


@pytest.mark.parametrize("flag", ["false", "", "True"])
def test_disabled_never_reaches_db(endpoint, monkeypatch, flag):
    client, pool = endpoint
    monkeypatch.setenv("VISA_ORACLE_REFERRAL_METRICS_ENABLED", flag)
    response = client.post(
        VISA_ORACLE_REFERRAL_PATH,
        json={"event": "displayed", "reason": "human_review", "referral_key": str(uuid4())},
    )
    assert response.status_code == 204 and response.content == b""
    pool.fetchval.assert_not_called()


@pytest.mark.parametrize(
    "extra",
    [
        {"raw_answer": "fixture"},
        {"traffic_source": "real"},
        {"outcome_key": None},
        {"event": "message_sent"},
    ],
)
def test_rejects_unexpected_fields_without_echo(endpoint, extra):
    client, pool = endpoint
    body = {"event": "displayed", "reason": "human_review", "referral_key": str(uuid4())}
    response = client.post(VISA_ORACLE_REFERRAL_PATH, json={**body, **extra})
    assert response.status_code == 204 and response.content == b""
    pool.fetchval.assert_not_called()


@pytest.mark.parametrize("same_key", [False, True])
def test_supported_without_distinct_outcome_never_reaches_db(endpoint, same_key):
    client, pool = endpoint
    key = str(uuid4())
    body = {"event": "supported", "reason": "filing_channel", "referral_key": key}
    if same_key:
        body["outcome_key"] = key
    response = client.post(VISA_ORACLE_REFERRAL_PATH, json=body)
    assert response.status_code == 204 and response.content == b""
    pool.fetchval.assert_not_called()


def test_query_string_never_reaches_db(endpoint):
    client, pool = endpoint
    response = client.post(
        f"{VISA_ORACLE_REFERRAL_PATH}?x=1",
        json={"event": "displayed", "reason": "human_review", "referral_key": str(uuid4())},
    )
    assert response.status_code == 204 and response.content == b""
    pool.fetchval.assert_not_called()


def test_missing_pool_requests_retry(endpoint, monkeypatch):
    client, pool = endpoint
    monkeypatch.setattr(client.app.state, "db_pool", None)
    response = client.post(
        VISA_ORACLE_REFERRAL_PATH,
        json={"event": "displayed", "reason": "human_review", "referral_key": str(uuid4())},
    )
    assert response.status_code == 503 and response.content == b""
    assert response.headers["Retry-After"] == "5"
    assert response.headers["Cache-Control"] == "no-store"
    pool.fetchval.assert_not_called()


@pytest.mark.parametrize("error", [asyncpg.PostgresError("down"), asyncpg.InterfaceError("lost")])
def test_asyncpg_error_requests_retry(endpoint, error):
    client, pool = endpoint
    pool.fetchval.side_effect = error
    response = client.post(
        VISA_ORACLE_REFERRAL_PATH,
        json={"event": "displayed", "reason": "human_review", "referral_key": str(uuid4())},
    )
    assert response.status_code == 503 and response.content == b""
    assert response.headers["Retry-After"] == "5"
    assert response.headers["Cache-Control"] == "no-store"


def test_oversized_body_never_reaches_db(endpoint):
    client, pool = endpoint
    response = client.post(
        VISA_ORACLE_REFERRAL_PATH,
        content=b"x" * (MAX_EVALUATE_BODY_BYTES + 1),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 204 and response.content == b""
    pool.fetchval.assert_not_called()


def test_wrong_content_type_never_reaches_db(endpoint):
    client, pool = endpoint
    response = client.post(
        VISA_ORACLE_REFERRAL_PATH,
        content=b"{}",
        headers={"content-type": "text/plain"},
    )
    assert response.status_code == 204 and response.content == b""
    pool.fetchval.assert_not_called()
