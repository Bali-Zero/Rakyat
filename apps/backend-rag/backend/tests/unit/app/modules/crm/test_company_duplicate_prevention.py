"""A company like an existing one, on every route that creates or renames one.

Same NIB (digits compared): refused. Same name (case, spaces, punctuation, PT prefix ignored):
a warning the caller answers before anything is written; a rename is saved and warned about.
Synthetic values only.
"""

import os
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest

os.environ.setdefault("JWT_SECRET_KEY", "test_jwt_secret_key_for_testing_only_min_32_chars_long")
os.environ.setdefault("API_KEYS", "test_api_key_1,test_api_key_2")
os.environ.setdefault("OPENAI_API_KEY", "sk-test-key-for-testing-only")
os.environ.setdefault("GOOGLE_API_KEY", "test-google-api-key")
os.environ.setdefault("DATABASE_URL", "postgresql://localhost:5432/test")
os.environ.setdefault("QDRANT_URL", "http://localhost:6333")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("WHATSAPP_VERIFY_TOKEN", "test_whatsapp_verify_token")
os.environ.setdefault("INSTAGRAM_VERIFY_TOKEN", "test_instagram_verify_token")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.modules.crm.company_router import router
from backend.company_names import company_name_key
from backend.services.crm.company_duplicates import find_nib_owner

USER = {"id": "user-synthetic", "email": "synthetic.staff@example.test", "role": "admin"}
STORED = [{"id": 8, "company_name": "PT. Synthetic-Contoh", "nib": "0000 0000 00008"}]
WRITTEN = {"id": 55, "uuid": "u", "company_name": "x", "company_type": "PT", "status": "active"}


class Conn:
    """Answers the two duplicate lookups from STORED; records the writes."""

    def __init__(self, write=WRITTEN):
        self.fetchrow = AsyncMock(
            side_effect=write if isinstance(write, Exception) else None, return_value=write
        )
        self.fetchval = AsyncMock(return_value=8)

    async def fetch(self, sql, *args):
        if "regexp_replace(nib" in sql:
            return [r for r in STORED if "".join(ch for ch in r["nib"] if ch.isdigit()) == args[0]]
        if "SELECT id, company_name FROM companies" in sql:
            return STORED
        return []


def _client(conn):
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    app.dependency_overrides[get_current_user] = lambda: USER
    return TestClient(app, raise_server_exceptions=False)


def _create(conn, **body):
    return _client(conn).post("/api/crm/companies", json={"company_name": "PT Other", **body})


@pytest.mark.parametrize("nib", ["0000000000008", "0000-0000-00008", " 0000 0000 00008 "])
def test_creating_with_an_nib_in_use_is_rejected_however_it_is_written(nib):
    conn = Conn()
    resp = _create(conn, nib=nib, confirm_duplicate_name=True)
    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"]
    assert (detail["error"], detail["existing_company_id"]) == ("duplicate_nib", 8)
    conn.fetchrow.assert_not_awaited()


@pytest.mark.parametrize(
    "name",
    ["PT Synthetic Contoh", "synthetic contoh", "P.T. SYNTHETIC  CONTOH", "PT. Synthetic, Contoh."],
)
def test_creating_with_a_near_match_of_a_name_warns_before_writing(name):
    conn = Conn()
    resp = _create(conn, company_name=name)
    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"]
    assert detail["error"] == "possible_duplicate_name"
    assert detail["existing_company_ids"] == [8]
    assert "#8" in detail["message"] and "Contoh" not in detail["message"]
    conn.fetchrow.assert_not_awaited()


def test_a_confirmed_name_is_created():
    conn = Conn()
    resp = _create(conn, company_name="PT Synthetic Contoh", confirm_duplicate_name=True)
    assert resp.status_code == 200, resp.text
    conn.fetchrow.assert_awaited_once()
    assert True not in conn.fetchrow.await_args.args  # the flag is not a column


def test_a_new_name_and_nib_are_created_without_a_question():
    resp = _create(Conn(), company_name="PT Synthetic Contohan", nib="0000000000009")
    assert resp.status_code == 200, resp.text


def test_a_blank_nib_is_stored_as_no_nib():
    conn = Conn()
    assert _create(conn, nib="  ", npwp_company="").status_code == 200
    assert conn.fetchrow.await_args.args[4:6] == (None, None)


def test_updating_to_an_nib_in_use_is_rejected():
    conn = Conn()
    resp = _client(conn).patch("/api/crm/companies/9", json={"nib": "0000000000008"})
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"]["existing_company_id"] == 8
    conn.fetchrow.assert_not_awaited()


def test_a_company_may_keep_its_own_nib_and_name():
    resp = _client(Conn()).patch(
        "/api/crm/companies/8", json={"nib": "0000000000008", "company_name": "Synthetic Contoh"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["warnings"] == []


def test_renaming_to_a_near_match_is_saved_with_a_warning():
    conn = Conn()
    resp = _client(conn).patch("/api/crm/companies/9", json={"company_name": "synthetic contoh"})
    assert resp.status_code == 200, resp.text
    conn.fetchrow.assert_awaited_once()
    (warning,) = resp.json()["warnings"]
    assert warning["code"] == "possible_duplicate_name"
    assert warning["existing_company_ids"] == [8]


def test_a_unique_key_hit_on_update_answers_409_not_500():
    err = asyncpg.UniqueViolationError("duplicate key")
    err.constraint_name = "companies_npwp_company_key"
    resp = _client(Conn(write=err)).patch("/api/crm/companies/9", json={"npwp_company": "00.0"})
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"]["error"] == "duplicate_npwp_company"


def test_another_unique_key_hit_on_update_stays_an_error():
    err = asyncpg.UniqueViolationError("duplicate key")
    err.constraint_name = "companies_uuid_key"
    resp = _client(Conn(write=err)).patch("/api/crm/companies/9", json={"city": "Ubud"})
    assert resp.status_code == 500


@pytest.mark.parametrize("name", ["", "PT", "  ", None, "Индо"])
def test_a_name_with_nothing_to_compare_matches_nothing(name):
    assert company_name_key(name) == ""


async def test_an_nib_without_digits_matches_nothing():
    assert await find_nib_owner(Conn(), "n/a") is None


# ---- POST /api/crm/clients inserts a company from company_name ---------------------------------


@pytest.fixture
def clients_app():
    from backend.app.routers import crm_clients

    service = MagicMock()
    service.create_client = AsyncMock(side_effect=RuntimeError("reached the insert"))
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=Conn())
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    app = FastAPI()
    app.include_router(crm_clients.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    app.dependency_overrides[get_current_user] = lambda: USER
    app.dependency_overrides[crm_clients.get_client_service] = lambda: service
    return TestClient(app, raise_server_exceptions=False), service


def test_a_client_with_the_name_of_an_existing_company_warns_first(clients_app):
    tc, service = clients_app
    body = {"full_name": "Synthetic Person", "company_name": "synthetic contoh"}
    resp = tc.post("/api/crm/clients/", json=body)
    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"]
    assert detail["error"] == "possible_duplicate_company_name"
    assert detail["existing_company_ids"] == [8]
    service.create_client.assert_not_awaited()


@pytest.mark.parametrize(
    "extra",
    [
        {"company_name": "synthetic contoh", "allow_duplicate_company_name": True},
        {"company_name": "PT Another"},
        {},
    ],
    ids=["confirmed", "new name", "no company"],
)
def test_a_client_is_created_when_there_is_nothing_to_confirm(clients_app, extra):
    tc, service = clients_app
    tc.post("/api/crm/clients/", json={"full_name": "Synthetic Person", **extra})
    service.create_client.assert_awaited_once()
    sent = service.create_client.await_args.kwargs["client_data"]
    assert "allow_duplicate_company_name" not in sent
