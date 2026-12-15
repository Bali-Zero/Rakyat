"""Q37 door 1: POST /api/crm/companies/{id}/clients/{id}/link gates the company.

The route still answers client-not-writable 403, company-missing 404 and the
existing "already linked" 400 first; then a non-admin with no tie to an owned
company gets 403 with the fixed role-only text and NO INSERT runs. Synthetic
data only (@example.test).
"""

import os
from unittest.mock import AsyncMock, MagicMock

import pytest

# Set env vars before imports
os.environ.setdefault("JWT_SECRET_KEY", "test_jwt_secret_key_for_testing_only_min_32_chars_long")
os.environ.setdefault("API_KEYS", "test_api_key_1,test_api_key_2")
os.environ.setdefault("OPENAI_API_KEY", "sk-test-key-for-testing-only")
os.environ.setdefault("GOOGLE_API_KEY", "test-google-api-key")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")
os.environ.setdefault("QDRANT_URL", "http://localhost:6333")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("WHATSAPP_VERIFY_TOKEN", "test_whatsapp_verify_token")
os.environ.setdefault("INSTAGRAM_VERIFY_TOKEN", "test_instagram_verify_token")

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.modules.crm.company_router import router
from backend.app.utils import client_pools
from backend.services.crm.company_link_access import LINK_REFUSAL

STAFF = {"email": "staff.one@example.test", "role": "Consultant"}
ADMIN = {"email": "director@example.test", "role": "admin"}
OTHER = "other.owner@example.test"

ROUTE = "/api/crm/companies/7/clients/5/link"


@pytest.fixture
def app_and_conn():
    from fastapi import FastAPI

    test_app = FastAPI()
    test_app.include_router(router)
    conn = AsyncMock()
    transaction_cm = MagicMock()
    transaction_cm.__aenter__ = AsyncMock(return_value=None)
    transaction_cm.__aexit__ = AsyncMock(return_value=False)
    conn.transaction = MagicMock(return_value=transaction_cm)
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire_cm)
    return test_app, pool, conn


@pytest.fixture(autouse=True)
def no_pools_by_default(monkeypatch):
    monkeypatch.setattr(client_pools, "_VALIDATED", ())
    monkeypatch.setattr(client_pools, "_LAST_ATTEMPT", None)


def _client(staff: bool = True) -> dict:
    email = STAFF["email"] if staff else OTHER
    return {"id": 5, "assigned_to": email, "created_by": email}


def _post(app_and_conn, user: dict, fetchrow_side_effect, fetch_rows=None):
    test_app, pool, conn = app_and_conn
    test_app.dependency_overrides[get_database_pool] = lambda: pool
    test_app.dependency_overrides[get_current_user] = lambda: user
    conn.fetchval = AsyncMock(return_value=1)
    conn.fetchrow = AsyncMock(side_effect=fetchrow_side_effect)
    conn.fetch = AsyncMock(return_value=fetch_rows or [])
    from fastapi.testclient import TestClient

    with TestClient(test_app) as tc:
        return tc.post(ROUTE, json={"role": "shareholder"}), conn


def test_refused_non_admin_without_tie_403_exact_text_and_no_insert(app_and_conn):
    owner_rows = [
        {"assigned_to": "third.colleague@example.test", "created_by": None, "tax_consultant": None}
    ]
    resp, conn = _post(
        app_and_conn,
        STAFF,
        fetchrow_side_effect=[
            _client(),  # verify_client_access: client row (caller may write it)
            None,  # no existing link row
            None,  # gate: no existing link row
            {"created_by": OTHER},  # gate: company creator
        ],
        fetch_rows=owner_rows,
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == LINK_REFUSAL["company_link_route"]
    assert isinstance(resp.json()["detail"], str)
    # Only the advisory lock ran on execute; the INSERT never did.
    assert conn.execute.await_count == 1
    assert not any("INSERT" in str(c) for c in conn.fetchrow.await_args_list)


def test_creator_links_their_own_company(app_and_conn):
    resp, conn = _post(
        app_and_conn,
        STAFF,
        fetchrow_side_effect=[
            _client(),
            None,
            None,
            {"created_by": f" {STAFF['email'].upper()} "},
            {"id": 10},  # INSERT RETURNING
        ],
        fetch_rows=[],
    )
    assert resp.status_code == 200
    assert resp.json()["link_id"] == 10


def test_free_company_links_for_a_non_admin(app_and_conn):
    resp, conn = _post(
        app_and_conn,
        STAFF,
        fetchrow_side_effect=[
            _client(),
            None,
            None,
            {"created_by": None},
            {"id": 10},  # INSERT RETURNING
        ],
        fetch_rows=[],
    )
    assert resp.status_code == 200
    assert resp.json()["link_id"] == 10


def test_client_not_writable_403_still_comes_first(app_and_conn):
    resp, conn = _post(
        app_and_conn,
        STAFF,
        fetchrow_side_effect=[_client(staff=False)],
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "You do not have permission to modify this client."
    assert conn.fetchrow.await_count == 1  # stopped at verify_client_access


def test_company_missing_404_still_comes_first(app_and_conn):
    test_app, pool, conn = app_and_conn
    test_app.dependency_overrides[get_database_pool] = lambda: pool
    test_app.dependency_overrides[get_current_user] = lambda: STAFF
    conn.fetchval = AsyncMock(return_value=None)
    conn.fetchrow = AsyncMock()
    from fastapi.testclient import TestClient

    with TestClient(test_app) as tc:
        resp = tc.post(ROUTE, json={"role": "shareholder"})
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Company not found"
    conn.fetchrow.assert_not_awaited()


def test_admin_success_needs_no_extra_fetchrow(app_and_conn):
    # Same side_effect list as the pre-gate success test: the admin path adds
    # no fetchrow call to the gate.
    link_row = MagicMock(__getitem__=lambda s, k: {"id": 10}[k])
    resp, conn = _post(
        app_and_conn,
        ADMIN,
        fetchrow_side_effect=[_client(), None, link_row],
        fetch_rows=[],
    )
    assert resp.status_code == 200
    assert resp.json()["link_id"] == 10
    assert conn.fetchrow.await_count == 3


def test_already_linked_400_still_wins_over_the_gate(app_and_conn):
    resp, conn = _post(
        app_and_conn,
        STAFF,
        fetchrow_side_effect=[
            _client(),
            {"one": 1},  # existing link row
        ],
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "Client is already linked to this company"
    # The gate never ran: nothing was read after the existing-link check.
    assert conn.fetchrow.await_count == 2
