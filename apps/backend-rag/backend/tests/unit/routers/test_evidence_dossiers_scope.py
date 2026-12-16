"""Scope rule for GET /api/crm/intelligence/evidence-dossiers (be-crm-h55).

Synthetic data only: active tax-department members and CRM admins read every
dossier; any other team member reads only dossiers of companies with at least
one linked client assigned to them, kept whole, with `limit` applied after
the filter.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.deps.auth import get_current_user
from backend.app.deps.database import get_database_pool
from backend.app.routers import crm_intelligence
from backend.services.crm.evidence_dossier import _COMPANY_SQL

_ENDPOINT = "/api/crm/intelligence/evidence-dossiers"

_TAX_USER: dict[str, Any] = {
    "email": "tax.member@example.test",
    "role": "Tax Consultant",
    "auth_method": "jwt_header",
}
_ADMIN_USER: dict[str, Any] = {
    "email": "admin@example.test",
    "role": "admin",
    "auth_method": "jwt_header",
}
_ASSIGNEE_USER: dict[str, Any] = {
    "email": " Assignee@Example.test ",
    "role": "Consultant",
    "auth_method": "jwt_header",
}
_UNASSIGNED_USER: dict[str, Any] = {
    "email": "reception@example.test",
    "role": "Reception",
    "auth_method": "jwt_header",
}
_INACTIVE_TAX_USER: dict[str, Any] = {
    "email": "former.tax@example.test",
    "role": "Tax Consultant",
    "auth_method": "jwt_header",
}

_TEAM_MEMBERS: dict[str, dict[str, Any]] = {
    "tax.member@example.test": {"department": "tax", "active": True},
    "assignee@example.test": {"department": "setup", "active": True},
    "reception@example.test": {"department": "office", "active": True},
    "former.tax@example.test": {"department": "tax", "active": False},
}

_LINKS: list[dict[str, Any]] = [
    {
        "client_id": 1001,
        "client_name": "Person Alpha One",
        "client_folder_id": "synthetic_folder_1001",
        "assigned_to": "other@example.test",
        "tax_consultant": None,
        "company_id": 101,
        "company_name": "ALPHA SYNTHETIC PT",
        "company_type": "PT PMA",
        "nib": None,
        "npwp_company": None,
        "kbli_code": None,
        "company_status": "active",
        "link_role": "Director",
        "is_primary": True,
        "client_deleted": False,
    },
    {
        "client_id": 1002,
        "client_name": "Person Beta One",
        "client_folder_id": "synthetic_folder_1003",
        "assigned_to": " Assignee@Example.test ",
        "tax_consultant": None,
        "company_id": 102,
        "company_name": "BETA SYNTHETIC PT",
        "company_type": "PT PMA",
        "nib": None,
        "npwp_company": None,
        "kbli_code": None,
        "company_status": "active",
        "link_role": "Director",
        "is_primary": True,
        "client_deleted": False,
    },
    {
        "client_id": 1003,
        "client_name": "Person Beta Two",
        "client_folder_id": None,
        "assigned_to": "colleague@example.test",
        "tax_consultant": None,
        "company_id": 102,
        "company_name": "BETA SYNTHETIC PT",
        "company_type": "PT PMA",
        "nib": None,
        "npwp_company": None,
        "kbli_code": None,
        "company_status": "active",
        "link_role": "Commissioner",
        "is_primary": False,
        "client_deleted": False,
    },
    {
        "client_id": 1004,
        "client_name": "Person Gamma One",
        "client_folder_id": None,
        "assigned_to": "assignee@example.test",
        "tax_consultant": None,
        "company_id": 103,
        "company_name": "GAMMA SYNTHETIC PT",
        "company_type": "PT PMA",
        "nib": None,
        "npwp_company": None,
        "kbli_code": None,
        "company_status": "active",
        "link_role": "Director",
        "is_primary": True,
        "client_deleted": False,
    },
    {
        "client_id": 1005,
        "client_name": "Person Deleted Link",
        "client_folder_id": None,
        "assigned_to": "reception@example.test",
        "tax_consultant": None,
        "company_id": 101,
        "company_name": "ALPHA SYNTHETIC PT",
        "company_type": "PT PMA",
        "nib": None,
        "npwp_company": None,
        "kbli_code": None,
        "company_status": "active",
        "link_role": "Shareholder",
        "is_primary": False,
        "client_deleted": True,
    },
]


class _ScopedConn:
    """In-memory stand-in applying the company query's WHERE + LIMIT semantics."""

    def __init__(self) -> None:
        self.company_queries: list[tuple[str, tuple[Any, ...]]] = []
        self.team_member_lookups: list[str] = []

    async def fetchrow(self, sql: str, *args: Any) -> dict[str, Any] | None:
        if "FROM team_members" in sql:
            email = str(args[0]).strip().lower()
            self.team_member_lookups.append(email)
            return _TEAM_MEMBERS.get(email)
        raise AssertionError(f"unexpected fetchrow: {sql}")

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        # The company query is recognised by identity, not by its alias text.
        if sql == _COMPANY_SQL:
            self.company_queries.append((sql, args))
            requested = [str(term).lower() for term in args[0]]
            limit = int(args[1])
            full_access = bool(args[2]) if len(args) > 2 else True
            assignees = (
                {str(email).strip().lower() for email in args[3]} if len(args) > 3 else set()
            )

            visible_company_ids = {
                row["company_id"]
                for row in _LINKS
                if not row["client_deleted"]
                and (full_access or (row["assigned_to"] or "").strip().lower() in assignees)
            }

            def _visible(row: dict[str, Any]) -> bool:
                if row["client_deleted"] or row["company_id"] not in visible_company_ids:
                    return False
                return not requested or any(
                    term in row["company_name"].lower() or term in row["client_name"].lower()
                    for term in requested
                )

            rows = sorted(
                (row for row in _LINKS if _visible(row)),
                key=lambda r: (not r["is_primary"], r["company_name"], r["client_name"]),
            )
            return [dict(row) for row in rows[:limit]]
        if "FROM documents" in sql or "FROM crm_kg_nodes" in sql:
            return []
        if "FROM crm_workspace_ai_snapshots" in sql:
            return []
        raise AssertionError(f"unexpected fetch: {sql}")


class _ScopedPool:
    def __init__(self, conn: _ScopedConn) -> None:
        self._conn = conn

    def acquire(self) -> _ScopedPool:
        return self

    async def __aenter__(self) -> _ScopedConn:
        return self._conn

    async def __aexit__(self, *exc: object) -> bool:
        return False


def _client_for(principal: dict[str, Any]) -> tuple[TestClient, _ScopedConn]:
    app = FastAPI()
    app.include_router(crm_intelligence.router)
    conn = _ScopedConn()
    app.dependency_overrides[get_current_user] = lambda: principal
    app.dependency_overrides[get_database_pool] = lambda: _ScopedPool(conn)
    return TestClient(app), conn


def _company_names(response: Any) -> list[str]:
    assert response.status_code == 200, response.text
    return [item["company"]["name"] for item in response.json()]


def test_tax_team_member_reads_all_dossiers() -> None:
    client, conn = _client_for(_TAX_USER)
    response = client.get(_ENDPOINT)
    assert _company_names(response) == [
        "ALPHA SYNTHETIC PT",
        "BETA SYNTHETIC PT",
        "GAMMA SYNTHETIC PT",
    ]
    assert conn.team_member_lookups == ["tax.member@example.test"]


def test_admin_reads_all_dossiers() -> None:
    client, conn = _client_for(_ADMIN_USER)
    response = client.get(_ENDPOINT)
    assert _company_names(response) == [
        "ALPHA SYNTHETIC PT",
        "BETA SYNTHETIC PT",
        "GAMMA SYNTHETIC PT",
    ]
    assert conn.team_member_lookups == []


def test_assignee_reads_only_their_company_and_keeps_dossier_whole() -> None:
    client, _ = _client_for(_ASSIGNEE_USER)
    response = client.get(_ENDPOINT)
    assert _company_names(response) == ["BETA SYNTHETIC PT", "GAMMA SYNTHETIC PT"]
    beta = response.json()[0]
    assert [person["name"] for person in beta["persons"]] == [
        "Person Beta One",
        "Person Beta Two",
    ]


def test_team_member_without_assigned_client_gets_empty_list_200() -> None:
    client, _ = _client_for(_UNASSIGNED_USER)
    response = client.get(_ENDPOINT)
    assert response.status_code == 200, response.text
    assert response.json() == []


def test_deleted_linked_client_does_not_grant_access() -> None:
    client, _ = _client_for(_UNASSIGNED_USER)
    response = client.get(_ENDPOINT, params={"company": "ALPHA"})
    assert response.status_code == 200, response.text
    assert response.json() == []


def test_inactive_tax_member_is_not_treated_as_tax_team() -> None:
    client, _ = _client_for(_INACTIVE_TAX_USER)
    response = client.get(_ENDPOINT)
    assert response.status_code == 200, response.text
    assert response.json() == []


def test_limit_applies_after_scope_filter() -> None:
    client, _ = _client_for(_ASSIGNEE_USER)
    response = client.get(_ENDPOINT, params={"limit": 1})
    assert _company_names(response) == ["BETA SYNTHETIC PT"]


def test_scope_filter_normalizes_assigned_to_before_limit_in_sql() -> None:
    client, conn = _client_for(_ASSIGNEE_USER)
    response = client.get(_ENDPOINT, params={"limit": 2})
    assert response.status_code == 200, response.text
    sql, args = conn.company_queries[0]
    normalized_sql = " ".join(sql.split())
    assert "LOWER(BTRIM(" in normalized_sql
    assert "assigned_to)) = ANY(" in normalized_sql
    assert normalized_sql.index("assigned_to)) = ANY(") < normalized_sql.index("LIMIT $2")
    assert args[1] == 2
    assert args[2] is False
    assert args[3] == ["assignee@example.test"]


@pytest.mark.parametrize("auth_method", ["api_key", "admin_key"])
def test_admin_machine_key_keeps_existing_full_access(auth_method: str) -> None:
    client, _ = _client_for(
        {"email": "admin@zantara.dev", "role": "admin", "auth_method": auth_method}
    )
    response = client.get(_ENDPOINT)
    assert _company_names(response) == [
        "ALPHA SYNTHETIC PT",
        "BETA SYNTHETIC PT",
        "GAMMA SYNTHETIC PT",
    ]


def test_default_api_key_role_is_still_refused_by_team_gate() -> None:
    client, _ = _client_for({"email": "user@zantara.dev", "role": "user", "auth_method": "api_key"})
    response = client.get(_ENDPOINT)
    assert response.status_code == 403, response.text
