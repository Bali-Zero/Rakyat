"""Q30 (be-crm-h55 F4): Drive file ids and the company tax record follow the Q1 dossier rule.

Synthetic data only (@example.test). GET /api/crm/companies/{id} keeps returning the
company, its associates and its document metadata to every team member, but
``google_drive_file_id`` and ``tax_record`` go only to a CRM admin, an active
tax-department member, or a pool peer assigned to a non-deleted client with an
ACTIVE link to the company. Every document carries ``has_file`` for every caller.
GET /api/crm/companies/{id}/tax answers 403 with a fixed detail outside that rule.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

os.environ.setdefault("JWT_SECRET_KEY", "test_jwt_secret_key_for_testing_only_min_32_chars_long")
os.environ.setdefault("API_KEYS", "test_api_key_1,test_api_key_2")
os.environ.setdefault("DATABASE_URL", "postgresql://localhost:5432/test")

from backend.app.dependencies import get_current_user, get_database_pool  # noqa: E402
from backend.app.modules.crm.company_router import router  # noqa: E402
from backend.app.utils import client_pools  # noqa: E402
from backend.services.crm import evidence_dossier  # noqa: E402
from backend.services.crm.evidence_dossier import _COMPANY_SQL  # noqa: E402
from backend.services.crm.practice_subject_company import ACTIVE_LINK_SQL  # noqa: E402

COMPANY_ID = 41
ADMIN = {"email": "admin@example.test", "role": "admin"}
TAX = {"email": "tax@example.test", "role": "Tax Consultant"}
ASSIGNEE = {"email": " Assignee@Example.test ", "role": "Consultant"}
OUTSIDER = {"email": "reception@example.test", "role": "Reception"}
ENDED_ASSIGNEE = {"email": "ended@example.test", "role": "Consultant"}

_TEAM_MEMBERS = {
    "tax@example.test": {"department": "tax", "active": True},
    "former.tax@example.test": {"department": "tax", "active": False},
    "reception@example.test": {"department": "office", "active": True},
}

_COMPANY = {
    "id": COMPANY_ID,
    "uuid": UUID("00000000-0000-4000-8000-000000000041"),
    "company_name": "PT DETAIL SCOPE SYNTHETIC",
    "company_type": "PT PMA",
    "brand_name": None,
    "kbli_code": "62019",
    "kbli_description": "Synthetic IT services",
    "nib": "9900000000041",
    "npwp_company": "00.000.000.0-000.041",
    "akta_pendirian_no": "41",
    "akta_pendirian_date": date(2024, 1, 15),
    "akta_perubahan_no": None,
    "akta_perubahan_date": None,
    "sk_menhumkam_no": "AHU-SYNTHETIC-41",
    "sk_menhumkam_date": date(2024, 1, 20),
    "registered_address": "Jl. Synthetic No. 41",
    "office_address": None,
    "city": "Denpasar",
    "province": "Bali",
    "postal_code": "80234",
    "company_phone": None,
    "company_email": "synthetic41@example.test",
    "status": "active",
    "setup_progress": 80,
    "google_drive_folder_id": "synthetic_folder_41",
    "custom_fields": {"synthetic": True},
    "created_at": datetime(2024, 1, 15, tzinfo=timezone.utc),
    "updated_at": None,
    "created_by": "creator@example.test",
}

_ASSOCIATES = [
    {
        "id": 501,
        "client_id": 301,
        "client_name": "Synthetic Assignee Person",
        "role": "Director",
        "is_primary": True,
        "ownership_percentage": 60,
        "shares_count": 60,
        "start_date": date(2024, 1, 15),
        "status": "active",
    },
    {
        "id": 502,
        "client_id": 302,
        "client_name": "Synthetic Ended Person",
        "role": "Commissioner",
        "is_primary": False,
        "ownership_percentage": 40,
        "shares_count": 40,
        "start_date": date(2024, 1, 15),
        "status": "inactive",
    },
]

_DOCUMENTS = [
    {
        "id": 601,
        "uuid": UUID("00000000-0000-4000-8000-000000000601"),
        "document_type": "npwp",
        "document_subtype": None,
        "document_number": "NPWP-SYNTH-41",
        "document_title": "Synthetic NPWP",
        "issue_date": date(2024, 2, 1),
        "expiry_date": None,
        "status": "active",
        "google_drive_file_id": "drive-synthetic-npwp-41",
        "google_drive_file_url": None,
        "file_name": "npwp-41.pdf",
        "created_at": datetime(2024, 2, 1, tzinfo=timezone.utc),
    },
    {
        "id": 602,
        "uuid": UUID("00000000-0000-4000-8000-000000000602"),
        "document_type": "akta_pendirian",
        "document_subtype": None,
        "document_number": "41",
        "document_title": "Synthetic Akta (no file)",
        "issue_date": None,
        "expiry_date": None,
        "status": "pending",
        "google_drive_file_id": None,
        "google_drive_file_url": None,
        "file_name": None,
        "created_at": datetime(2024, 1, 15, tzinfo=timezone.utc),
    },
]

_URL_MATRIX = [
    ("npwp", "drive-id-only-41", None),
    ("nib", None, "https://drive.example.test/url-only-41"),
    ("akta_pendirian", "", "https://drive.example.test/empty-id-41"),
    ("sk_decree", None, None),
]


def _url_document(document_type: str, file_id: str | None, file_url: str | None) -> dict[str, Any]:
    return {
        "id": 610 + len(document_type),
        "uuid": UUID("00000000-0000-4000-8000-000000000610"),
        "document_type": document_type,
        "document_subtype": None,
        "document_number": None,
        "document_title": f"Synthetic {document_type}",
        "issue_date": None,
        "expiry_date": None,
        "status": "active",
        "google_drive_file_id": file_id,
        "google_drive_file_url": file_url,
        "file_name": None,
        "created_at": datetime(2024, 1, 15, tzinfo=timezone.utc),
    }


_TAX_ROW = {
    "id": 701,
    "uuid": UUID("00000000-0000-4000-8000-000000000701"),
    "npwp": "00.000.000.0-000.041",
    "npwp_status": "active",
    "tax_center": "KPP Synthetic",
    "is_pph21_registered": True,
    "is_pph23_registered": False,
    "is_pph25_registered": True,
    "is_ppn_registered": True,
    "is_pph29_registered": False,
    "tax_year": 2026,
    "reporting_period": "monthly",
    "last_filing_date": date(2026, 11, 10),
    "next_filing_date": date(2026, 12, 10),
    "compliance_status": "compliant",
    "custom_fields": None,
}

_TAX_DOCUMENTS = [
    {
        "id": 801,
        "document_type": "spt",
        "tax_type": "pph25",
        "tax_year": 2026,
        "tax_period": "11",
        "document_number": "SPT-SYNTH-41",
        "filing_date": date(2026, 11, 10),
        "reported_amount": 1000000,
        "paid_amount": 1000000,
        "status": "paid",
        "file_name": "spt-41.pdf",
    }
]


class _FakeConn:
    def __init__(
        self,
        *,
        active_assignees: set[str] | None = None,
        documents: list[dict[str, Any]] | None = None,
    ) -> None:
        self.active_assignees = active_assignees or set()
        self.documents = documents if documents is not None else _DOCUMENTS
        self.scope_checks: list[tuple[int, list[str]]] = []
        self.tax_queries = 0

    async def fetchrow(self, sql: str, *args: Any) -> dict[str, Any] | None:
        if "FROM companies WHERE id = $1" in sql:
            return dict(_COMPANY) if args[0] == COMPANY_ID else None
        if "FROM team_members WHERE lower(email) = $1" in sql:
            return _TEAM_MEMBERS.get(args[0])
        if "FROM tax_records WHERE entity_type = 'company'" in sql:
            self.tax_queries += 1
            return dict(_TAX_ROW)
        raise AssertionError(f"unexpected fetchrow: {sql}")

    async def fetchval(self, sql: str, *args: Any) -> Any:
        if "FROM client_company_links l" in sql:
            assert ACTIVE_LINK_SQL in sql
            assert "scoped_cl.deleted_at IS NULL" in sql
            company_id, peers = args
            self.scope_checks.append((company_id, list(peers)))
            return company_id == COMPANY_ID and bool(set(peers) & self.active_assignees)
        raise AssertionError(f"unexpected fetchval: {sql}")

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        if "FROM client_company_links ccl" in sql:
            return [dict(a) for a in _ASSOCIATES]
        if "FROM company_documents" in sql:
            return [dict(d) for d in self.documents]
        if "FROM tax_documents" in sql:
            return [dict(d) for d in _TAX_DOCUMENTS]
        raise AssertionError(f"unexpected fetch: {sql}")


class _FakePool:
    def __init__(self, conn: _FakeConn) -> None:
        self._conn = conn

    def acquire(self) -> _FakePool:
        return self

    async def __aenter__(self) -> _FakeConn:
        return self._conn

    async def __aexit__(self, *exc: object) -> bool:
        return False


@pytest.fixture(autouse=True)
def _no_validated_pools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client_pools, "_VALIDATED", ())


def _client_for(user: dict[str, Any], conn: _FakeConn) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_database_pool] = lambda: _FakePool(conn)
    return TestClient(app)


def _get_detail(user: dict[str, Any], conn: _FakeConn | None = None) -> tuple[dict, _FakeConn]:
    conn = conn or _FakeConn(active_assignees={"assignee@example.test"})
    with _client_for(user, conn) as tc:
        resp = tc.get(f"/api/crm/companies/{COMPANY_ID}")
    assert resp.status_code == 200, resp.text
    return resp.json(), conn


def _without_gated_fields(body: dict[str, Any]) -> dict[str, Any]:
    rest = {k: v for k, v in body.items() if k != "tax_record"}
    rest["documents"] = [
        {k: v for k, v in doc.items() if k != "google_drive_file_id"} for doc in body["documents"]
    ]
    return rest


def _assert_full_access(body: dict[str, Any]) -> None:
    assert [d["google_drive_file_id"] for d in body["documents"]] == [
        "drive-synthetic-npwp-41",
        None,
    ]
    assert [d["has_file"] for d in body["documents"]] == [True, False]
    assert body["tax_record"] == {
        "id": 701,
        "npwp": "00.000.000.0-000.041",
        "npwp_status": "active",
        "tax_center": "KPP Synthetic",
        "compliance_status": "compliant",
        "next_filing_date": "2026-12-10",
    }


def test_company_sql_shares_the_single_assignee_scope_predicate() -> None:
    assert evidence_dossier._assignee_scope_exists_sql("co.id", "$4") in _COMPANY_SQL
    assert _COMPANY_SQL.count(ACTIVE_LINK_SQL) == 2


@pytest.mark.parametrize("user", [ADMIN, TAX, ASSIGNEE], ids=["admin", "tax", "assignee"])
def test_q1_callers_get_drive_ids_tax_record_and_has_file(user: dict[str, Any]) -> None:
    body, _ = _get_detail(user)
    _assert_full_access(body)
    assert body["company_name"] == "PT DETAIL SCOPE SYNTHETIC"
    assert [a["client_name"] for a in body["associates"]] == [
        "Synthetic Assignee Person",
        "Synthetic Ended Person",
    ]


def test_pool_peer_of_active_assignee_gets_drive_ids_and_tax_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        client_pools,
        "_VALIDATED",
        (frozenset({"assignee@example.test", "peer@example.test"}),),
    )
    body, conn = _get_detail({"email": "peer@example.test", "role": "Consultant"})
    _assert_full_access(body)
    assert conn.scope_checks == [(COMPANY_ID, ["assignee@example.test", "peer@example.test"])]


@pytest.mark.parametrize(
    "user",
    [
        OUTSIDER,
        ENDED_ASSIGNEE,
        {"email": "former.tax@example.test", "role": "Tax Consultant"},
        {"email": "deleted.person@example.test", "role": "Consultant"},
    ],
    ids=["unrelated", "ended-link", "inactive-tax", "deleted-client-assignee"],
)
def test_callers_outside_q1_get_null_ids_null_tax_and_accurate_has_file(
    user: dict[str, Any],
) -> None:
    insider, _ = _get_detail(ADMIN)
    outsider, conn = _get_detail(user)

    assert [d["google_drive_file_id"] for d in outsider["documents"]] == [None, None]
    assert [d["has_file"] for d in outsider["documents"]] == [True, False]
    assert outsider["tax_record"] is None
    assert _without_gated_fields(outsider) == _without_gated_fields(insider)
    assert conn.tax_queries == 0


@pytest.mark.parametrize("user", [ADMIN, OUTSIDER], ids=["insider", "outsider"])
def test_has_file_counts_a_document_known_by_its_drive_url(user: dict[str, Any]) -> None:
    documents = [
        _url_document(dtype, file_id, file_url) for dtype, file_id, file_url in _URL_MATRIX
    ]
    conn = _FakeConn(
        active_assignees={"assignee@example.test"},
        documents=documents,
    )
    body, _ = _get_detail(user, conn)

    assert [d["has_file"] for d in body["documents"]] == [True, True, True, False]
    expected_ids = (
        ["drive-id-only-41", None, "", None] if user is ADMIN else [None, None, None, None]
    )
    assert [d["google_drive_file_id"] for d in body["documents"]] == expected_ids
    assert all("google_drive_file_url" not in d for d in body["documents"])


@pytest.mark.parametrize("user", [ADMIN, TAX, ASSIGNEE], ids=["admin", "tax", "assignee"])
def test_tax_route_allows_q1_callers(user: dict[str, Any]) -> None:
    conn = _FakeConn(active_assignees={"assignee@example.test"})
    with _client_for(user, conn) as tc:
        resp = tc.get(f"/api/crm/companies/{COMPANY_ID}/tax")
    assert resp.status_code == 200, resp.text
    assert resp.json()["npwp"] == "00.000.000.0-000.041"
    assert resp.json()["tax_documents"][0]["id"] == 801


@pytest.mark.parametrize(
    "user",
    [OUTSIDER, ENDED_ASSIGNEE, {"email": "former.tax@example.test", "role": "Tax Consultant"}],
    ids=["unrelated", "ended-link", "inactive-tax"],
)
def test_tax_route_refuses_callers_outside_q1_with_fixed_403(user: dict[str, Any]) -> None:
    conn = _FakeConn(active_assignees={"assignee@example.test"})
    with _client_for(user, conn) as tc:
        resp = tc.get(f"/api/crm/companies/{COMPANY_ID}/tax")
    assert resp.status_code == 403
    assert resp.json() == {"detail": "Not allowed to view this company's tax record"}
    assert conn.tax_queries == 0
    assert "assignee@example.test" not in resp.text
