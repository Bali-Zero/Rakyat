"""The AI summary of an unassigned client is admin-only, like the client list.

Guard for be-crm-h74b (owner decision Q17, 2026-12-15). Before this fix the
non-admin access SELECT in ``get_client_ai_summary`` ended with
``OR assigned_to IS NULL``, so any team member could read the AI summary of
any unassigned client by id, while the client LIST keeps unassigned clients
admin-only (Decision 2026-06-19). The fix drops the OR-NULL clause; a
non-admin now gets the same 404 as for any client outside their scope.

The fake connection below stands in for Postgres by applying the ownership
clauses the router actually writes into its SQL (``col = ANY($n::text[])`` /
``col IS NULL``, OR-ed inside parentheses, AND-ed at the top, plus the
``id = $1`` / ``deleted_at IS NULL`` guards) to a small in-memory book. So the
assertions are about WHO SEES WHICH CLIENT, not about a hand-coded rule: on
the broken query the OR-NULL term makes the unassigned client visible and
these tests fail.

All emails and client ids are fictitious.
"""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool

STAFF = "staff@example.test"
OTHER = "other@example.test"
OTHER_TAX = "other.tax@example.test"
ADMIN = {"email": "director@example.test", "role": "admin"}
NON_ADMIN = {"email": STAFF, "role": "agent"}

_NOW = datetime.now(tz=timezone.utc)


def _client(cid: int, assigned_to: str | None, tax_consultant: str | None) -> dict[str, Any]:
    return {
        "id": cid,
        "assigned_to": assigned_to,
        "tax_consultant": tax_consultant,
        "deleted_at": None,
    }


BOOK = [
    _client(201, STAFF, None),  # caller is assignee → visible
    _client(202, OTHER, STAFF),  # caller is tax consultant only → visible
    _client(203, None, None),  # unassigned → admin-only, like the client list
    _client(204, OTHER, OTHER_TAX),  # someone else's on both columns → hidden
    _client(205, OTHER, None),  # deleted → hidden from everyone
]
BOOK[-1]["deleted_at"] = _NOW

_COL = r"(?:c\.)?(assigned_to|tax_consultant)"
_BIND = r"(?:ANY\(\$(\d+)::text\[\]\)|\$(\d+))"
_TERM = re.compile(_COL + r"\s*(?:=\s*" + _BIND + r"|(IS NULL))")
_GROUP = re.compile(
    r"(?:AND|WHERE)\s*\(((?:\s*"
    + _COL
    + r"\s*(?:=\s*(?:ANY\(\$\d+::text\[\]\)|\$\d+)|IS NULL)\s*(?:OR)?)+)\)"
)
_ID_EQ = re.compile(r"\bid\s*=\s*\$(\d+)")
_DELETED_GUARD = re.compile(r"\bdeleted_at\s+IS\s+NULL", re.IGNORECASE)


def _owns(owner: Any, bound: Any) -> bool:
    """``col = $n`` for a scalar, ``col = ANY($n::text[])`` for a list."""
    return owner in bound if isinstance(bound, list) else owner == bound


def _access_visible(row: dict[str, Any], sql: str, params: tuple[Any, ...]) -> bool:
    """Apply the WHERE clauses of the access SELECT to one book row."""
    m = _ID_EQ.search(sql)
    if m and row["id"] != params[int(m.group(1)) - 1]:
        return False
    if _DELETED_GUARD.search(sql) and row["deleted_at"] is not None:
        return False
    for g in _GROUP.finditer(sql):
        terms = []
        for col, any_idx, plain_idx, is_null in _TERM.findall(g.group(1)):
            terms.append((col, None if is_null else params[int(any_idx or plain_idx) - 1]))
        if not any(row[c] is None if v is None else _owns(row[c], v) for c, v in terms):
            return False
    return True


class _FakeConn:
    def __init__(self) -> None:
        self.sqls: list[str] = []

    async def fetchrow(self, sql: str, *params: Any) -> dict[str, Any] | None:
        self.sqls.append(sql)
        if "crm_guardian_summary_queue" in sql:
            return None
        rows = [r for r in BOOK if _access_visible(r, sql, params)]
        if not rows:
            return None
        return {
            "id": rows[0]["id"],
            "ai_summary": None,
            "ai_summary_generated_at": None,
            "ai_summary_schema_version": None,
            "ai_summary_file_hash": None,
        }


def _app(user: dict[str, Any]) -> tuple[TestClient, _FakeConn]:
    from backend.app.routers import crm_clients
    from backend.core.cache import get_cache_service

    get_cache_service()._memory_cache.clear()
    conn = _FakeConn()

    class _Pool:
        @asynccontextmanager
        async def acquire(self):
            yield conn

    app = FastAPI()
    app.include_router(crm_clients.router)
    app.dependency_overrides[get_database_pool] = lambda: _Pool()
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app), conn


def _get(user: dict[str, Any], cid: int) -> tuple[int, str]:
    client, _ = _app(user)
    resp = client.get(f"/api/crm/clients/{cid}/ai-summary")
    return resp.status_code, resp.text


def test_non_admin_reads_summary_of_own_assigned_client() -> None:
    status, _ = _get(NON_ADMIN, 201)
    assert status == 200


def test_non_admin_reads_summary_where_tax_consultant() -> None:
    status, _ = _get(NON_ADMIN, 202)
    assert status == 200


def test_non_admin_unassigned_client_is_admin_only() -> None:
    """The regression guard: before the fix this returned 200."""
    status, _ = _get(NON_ADMIN, 203)
    assert status == 404


def test_non_admin_other_owned_client_denied() -> None:
    status, _ = _get(NON_ADMIN, 204)
    assert status == 404


def test_non_admin_deleted_client_denied() -> None:
    status, _ = _get(NON_ADMIN, 205)
    assert status == 404


def test_admin_reads_summary_of_unassigned_client() -> None:
    status, _ = _get(ADMIN, 203)
    assert status == 200


def test_non_admin_access_query_drops_the_or_null_clause() -> None:
    """On the wire the non-admin SELECT must not carry ``assigned_to IS NULL``."""
    client, conn = _app(NON_ADMIN)
    resp = client.get("/api/crm/clients/201/ai-summary")
    assert resp.status_code == 200, resp.text
    access_sqls = [s for s in conn.sqls if "FROM clients" in s]
    assert access_sqls, "expected an access SELECT against clients"
    for sql in access_sqls:
        assert "assigned_to IS NULL" not in sql
        assert "tax_consultant = ANY" in sql
