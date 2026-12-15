"""The same NPWP in another format is refused, as the NIB already is.

``companies.npwp_company`` is a plain unique key: it only catches an identical
spelling. Like the NIB, the NPWP is now compared by its digits, so
``01.234...`` and ``012345...`` name the same taxpayer and the second write
answers 409 naming the first company. The stored value is not rewritten: it
stays as the staff typed it. Synthetic values only.
"""

import os
from unittest.mock import AsyncMock, MagicMock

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
from backend.services.crm.company_duplicates import find_npwp_owner

USER = {"id": "user-synthetic", "email": "synthetic.staff@example.test", "role": "admin"}
STORED = [
    {
        "id": 8,
        "company_name": "PT. Synthetic-Contoh",
        "nib": "0000 0000 00008",
        "npwp_company": "00.000.000.0-000.001",
    }
]
DOTTED = "00.000.000.0-000.001"
PLAIN = "000000000000001"
OTHER = "00.000.000.0-000.002"
WRITTEN = {"id": 55, "uuid": "u", "company_name": "x", "company_type": "PT", "status": "active"}


def _digits(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


class Conn:
    """Answers the duplicate lookups from STORED; records every query and write."""

    def __init__(self, write=WRITTEN):
        self.fetchrow = AsyncMock(
            side_effect=write if isinstance(write, Exception) else None, return_value=write
        )
        self.fetchval = AsyncMock(return_value=8)
        self.queries: list[str] = []

    async def fetch(self, sql, *args):
        self.queries.append(sql)
        if "regexp_replace(npwp_company" in sql:
            return [r for r in STORED if _digits(r["npwp_company"] or "") == args[0]]
        if "regexp_replace(nib" in sql:
            return [r for r in STORED if _digits(r["nib"] or "") == args[0]]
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


def _npwp_queries(conn: Conn) -> list[str]:
    return [q for q in conn.queries if "regexp_replace(npwp_company" in q]


async def test_find_npwp_owner_matches_another_format_of_the_same_number():
    assert await find_npwp_owner(Conn(), PLAIN) == 8
    assert await find_npwp_owner(Conn(), DOTTED) == 8
    assert await find_npwp_owner(Conn(), f" {DOTTED} ") == 8


async def test_find_npwp_owner_ignores_the_excluded_company():
    assert await find_npwp_owner(Conn(), PLAIN, exclude_id=8) is None


@pytest.mark.parametrize("npwp", [None, "", "-", "n/a"])
async def test_find_npwp_owner_without_digits_matches_nothing_and_queries_nothing(npwp):
    conn = Conn()
    assert await find_npwp_owner(conn, npwp) is None
    assert _npwp_queries(conn) == []


def test_creating_with_an_npwp_in_use_is_rejected_however_it_is_written():
    conn = Conn()
    resp = _client(conn).post(
        "/api/crm/companies",
        json={"company_name": "PT Other", "npwp_company": PLAIN, "confirm_duplicate_name": True},
    )
    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"]
    assert detail["error"] == "duplicate_npwp_company"
    assert detail["field"] == "npwp_company"
    assert detail["existing_company_id"] == 8
    conn.fetchrow.assert_not_awaited()


def test_updating_to_an_npwp_in_use_in_another_format_is_rejected():
    conn = Conn()
    resp = _client(conn).patch("/api/crm/companies/9", json={"npwp_company": PLAIN})
    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"]
    assert detail["error"] == "duplicate_npwp_company"
    assert detail["existing_company_id"] == 8
    conn.fetchrow.assert_not_awaited()


def test_a_company_may_keep_its_own_npwp_in_another_format():
    conn = Conn()
    resp = _client(conn).patch("/api/crm/companies/8", json={"npwp_company": PLAIN})
    assert resp.status_code == 200, resp.text
    conn.fetchrow.assert_awaited_once()


def test_a_patch_without_an_npwp_runs_no_npwp_query():
    conn = Conn()
    resp = _client(conn).patch("/api/crm/companies/9", json={"city": "Ubud"})
    assert resp.status_code == 200, resp.text
    assert _npwp_queries(conn) == []


def test_a_different_npwp_creates_normally():
    conn = Conn()
    resp = _client(conn).post(
        "/api/crm/companies",
        json={"company_name": "PT Other", "npwp_company": OTHER, "confirm_duplicate_name": True},
    )
    assert resp.status_code == 200, resp.text
    conn.fetchrow.assert_awaited_once()


def test_the_nib_refusal_still_wins_when_both_identifiers_clash():
    conn = Conn()
    resp = _client(conn).post(
        "/api/crm/companies",
        json={
            "company_name": "PT Other",
            "nib": "0000 0000 00008",
            "npwp_company": PLAIN,
            "confirm_duplicate_name": True,
        },
    )
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"]["error"] == "duplicate_nib"
    conn.fetchrow.assert_not_awaited()
