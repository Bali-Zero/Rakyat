"""Outbox admin routes: flush answers 503 when mail is not configured; requeue of a DLQ row."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.app.routers.partners as partners_module
from backend.app.dependencies import get_current_user, get_database_pool
from backend.services.crm.partners.emails import MailNotConfiguredError

_OUTBOX_ID = uuid.UUID("aaaaaaaa-0000-0000-0000-0000000000b1")
_ADMIN = {
    "user_id": "u1",
    "email": "admin@balizero.com",
    "role": "admin",
    "permissions": ["finance.mark_paid"],
}
_ADMIN_NO_FINANCE = {**_ADMIN, "permissions": []}
_TEAM = {"user_id": "u2", "email": "team@balizero.com", "role": "team", "permissions": []}


def _client(user: dict[str, Any], mock_db_pool) -> TestClient:
    pool, _conn = mock_db_pool
    app = FastAPI()
    app.include_router(partners_module.router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_database_pool] = lambda: pool
    return TestClient(app, raise_server_exceptions=False)


def test_flush_maps_missing_mail_config_to_503(mock_db_pool) -> None:
    client = _client(_ADMIN, mock_db_pool)
    with patch(
        "backend.services.crm.partners.emails.flush_outbox",
        AsyncMock(side_effect=MailNotConfiguredError("unset")),
    ):
        resp = client.post("/api/partners/outbox/flush")
    assert resp.status_code == 503


def test_requeue_returns_200_for_a_dlq_row(mock_db_pool) -> None:
    client = _client(_ADMIN, mock_db_pool)
    requeue = AsyncMock(return_value=True)
    with patch.object(partners_module.PartnersRepository, "requeue_failed_outbox", requeue):
        resp = client.post(f"/api/partners/outbox/{_OUTBOX_ID}/requeue")
    assert resp.status_code == 200
    assert resp.json() == {"requeued": True}
    requeue.assert_awaited_once_with(_OUTBOX_ID)


def test_requeue_returns_404_when_no_dlq_row(mock_db_pool) -> None:
    client = _client(_ADMIN, mock_db_pool)
    with patch.object(
        partners_module.PartnersRepository, "requeue_failed_outbox", AsyncMock(return_value=False)
    ):
        resp = client.post(f"/api/partners/outbox/{_OUTBOX_ID}/requeue")
    assert resp.status_code == 404


@pytest.mark.parametrize("user", [_TEAM, _ADMIN_NO_FINANCE])
def test_requeue_is_admin_and_finance_only(mock_db_pool, user) -> None:
    client = _client(user, mock_db_pool)
    requeue = AsyncMock(return_value=True)
    with patch.object(partners_module.PartnersRepository, "requeue_failed_outbox", requeue):
        resp = client.post(f"/api/partners/outbox/{_OUTBOX_ID}/requeue")
    assert resp.status_code == 403
    requeue.assert_not_awaited()
