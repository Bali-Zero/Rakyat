"""GET /api/crm/clients/{client_id}/summary interaction detail scope (be-crm-h47b / Q15).

Every team member who can open the client keeps the interaction metadata in the summary
(date, type, channel, subject, summary and the other interaction columns). Only the client's
owner (assigned_to / created_by), the owner's pool group, a CRM admin, and the author of a row
(team_member in caller_pool_peers) keep full_content, extracted_entities and action_items.
All identities and rows are synthetic.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers.crm_clients import router
from backend.app.utils import client_pools

OWNER = "owner@example.test"
CREATOR = "creator@example.test"
PEER = "peer@example.test"
AUTHOR_PEER = "author.peer@example.test"
OUTSIDER = "outsider@example.test"
ADMIN = {"email": "director@example.test", "role": "admin"}

ENVELOPE_KEYS = {"client", "practices", "interactions", "renewals"}
CLIENT_KEYS = {
    "id",
    "uuid",
    "full_name",
    "email",
    "phone",
    "whatsapp",
    "nationality",
    "status",
    "client_type",
    "assigned_to",
    "avatar_url",
    "first_contact_date",
    "last_interaction_date",
    "tags",
    "created_at",
    "updated_at",
}
DETAIL_FIELDS = ("full_content", "extracted_entities", "action_items")
METADATA_FIELDS = (
    "id",
    "client_id",
    "practice_id",
    "conversation_id",
    "interaction_type",
    "channel",
    "subject",
    "summary",
    "sentiment",
    "team_member",
    "direction",
    "duration_minutes",
    "interaction_date",
    "created_at",
)
ROW_KEYS = set(METADATA_FIELDS) | set(DETAIL_FIELDS)


def _user(email: str, role: str = "team") -> dict[str, str]:
    return {"email": email, "role": role}


def _client_row(assigned_to: str | None) -> dict:
    return {
        "id": 42,
        "uuid": "11111111-2222-3333-4444-555555555555",
        "full_name": "Synthetic Client",
        "email": "client@example.test",
        "phone": None,
        "whatsapp": None,
        "nationality": "IT",
        "status": "active",
        "client_type": "individual",
        "assigned_to": assigned_to,
        "avatar_url": None,
        "first_contact_date": datetime(2026, 11, 1, 8, 0, tzinfo=timezone.utc),
        "last_interaction_date": datetime(2026, 12, 11, 9, 30, tzinfo=timezone.utc),
        "tags": ["synthetic"],
        "created_at": datetime(2026, 11, 1, 8, 0, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 12, 11, 9, 30, tzinfo=timezone.utc),
    }


def _practice_row() -> dict:
    return {
        "id": 7,
        "client_id": 42,
        "practice_type_id": 3,
        "assigned_to": OWNER,
        "status": "on_process",
        "created_at": datetime(2026, 11, 5, 10, 0, tzinfo=timezone.utc),
        "practice_type_name": "Synthetic Permit",
        "category": "immigration",
    }


def _renewal_row() -> dict:
    return {
        "id": 5,
        "client_id": 42,
        "practice_id": None,
        "status": "pending",
        "alert_date": date(2027, 1, 15),
    }


def _interaction_row(
    row_id: int, *, team_member: str, day: int, practice_id: int | None = None
) -> dict:
    return {
        "id": row_id,
        "client_id": 42,
        "practice_id": practice_id,
        "conversation_id": None,
        "interaction_type": "whatsapp" if row_id == 2 else "email",
        "channel": "whatsapp" if row_id == 2 else "gmail",
        "subject": f"Synthetic subject {row_id}",
        "summary": f"Synthetic summary {row_id}",
        "full_content": f"Synthetic full transcript {row_id}",
        "sentiment": "neutral",
        "team_member": team_member,
        "direction": "inbound",
        "duration_minutes": None,
        "extracted_entities": {"case_ref": f"synthetic-ref-{row_id}"},
        "action_items": [{"task": f"synthetic-task-{row_id}", "done": False}],
        "interaction_date": datetime(2026, 12, day, 9, 30, tzinfo=timezone.utc),
        "created_at": datetime(2026, 12, day, 9, 35, tzinfo=timezone.utc),
    }


def _default_rows() -> list[dict]:
    return [
        _interaction_row(2, team_member=PEER, day=11, practice_id=7),
        _interaction_row(1, team_member=OWNER, day=10),
    ]


class _TeamMembers:
    """team_members double matching test_client_pools.py's entity validation."""

    def __init__(self, rows: dict[str, str]):
        self.rows = rows

    async def fetch(self, sql: str, entries: list[str]) -> list[dict[str, str]]:
        assert "active" in sql and "ANY($1::text[])" in sql
        return [{"email": e, "role": self.rows[e]} for e in entries if e in self.rows]


def _run_immediate(coro) -> None:
    try:
        coro.send(None)
    except StopIteration:
        return
    raise AssertionError("coroutine suspended")


def _activate_pools(monkeypatch, pools: list[list[str]]) -> None:
    monkeypatch.setenv("CRM_CLIENT_POOLS_JSON", json.dumps(pools))
    monkeypatch.setattr(client_pools, "_VALIDATED", None)
    monkeypatch.setattr(client_pools, "_LAST_ATTEMPT", None)
    entries = sorted({email.strip().lower() for pool in pools for email in pool})
    _run_immediate(client_pools.validate_client_pools(_TeamMembers(dict.fromkeys(entries, "team"))))


@pytest.fixture(autouse=True)
def _isolated_rbac_env(monkeypatch):
    monkeypatch.delenv("CRM_CLIENT_POOLS_JSON", raising=False)
    monkeypatch.delenv("CRM_EXTRA_ADMIN_EMAILS_JSON", raising=False)
    monkeypatch.delenv("PROCESS_VIEW_GRANTS_JSON", raising=False)
    monkeypatch.setattr(client_pools, "_VALIDATED", ())
    monkeypatch.setattr(client_pools, "_LAST_ATTEMPT", None)


@pytest.fixture
def mock_current_user():
    return dict(ADMIN)


@pytest.fixture
def mock_db_pool():
    pool = MagicMock()
    conn = AsyncMock()
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=acquire_cm)
    pool._mock_conn = conn
    return pool


@pytest.fixture
def mock_db_conn(mock_db_pool):
    return mock_db_pool._mock_conn


@pytest.fixture
def app(mock_current_user, mock_db_pool):
    test_app = FastAPI()
    test_app.include_router(router)
    test_app.dependency_overrides[get_current_user] = lambda: mock_current_user
    test_app.dependency_overrides[get_database_pool] = lambda: mock_db_pool
    return test_app


@pytest.fixture
def client(app):
    return TestClient(app)


def _as_user(app: FastAPI, user: dict) -> None:
    app.dependency_overrides[get_current_user] = lambda: user


def _mock_summary(
    mock_db_conn, *, assigned_to: str | None, created_by: str | None = None, rows=None
):
    rows = _default_rows() if rows is None else rows

    async def _fetchrow(sql: str, *args):
        if "SELECT created_by FROM clients" in sql:
            return {"created_by": created_by}
        if "full_name" in sql and "FROM clients" in sql:
            return _client_row(assigned_to)
        if "FROM clients" in sql:
            return {"id": 42, "assigned_to": assigned_to, "created_by": created_by}
        raise AssertionError(f"Unexpected fetchrow SQL: {sql}")

    async def _fetch(sql: str, *args):
        if "FROM practices" in sql:
            return [_practice_row()]
        if "FROM interactions" in sql:
            return rows
        if "FROM renewal_alerts" in sql:
            return [_renewal_row()]
        raise AssertionError(f"Unexpected fetch SQL: {sql}")

    mock_db_conn.fetchrow.side_effect = _fetchrow
    mock_db_conn.fetch.side_effect = _fetch
    return rows


def _assert_metadata_intact(actual: dict, expected: dict) -> None:
    for key in METADATA_FIELDS:
        value = expected[key]
        actual_value = actual[key]
        if isinstance(value, datetime):
            actual_value = datetime.fromisoformat(actual_value)
        assert actual_value == value, key


def _assert_detail_nulled(actual: dict) -> None:
    for key in DETAIL_FIELDS:
        assert key in actual
        assert actual[key] is None, key


def _assert_full_detail(actual: dict, expected: dict) -> None:
    for key in DETAIL_FIELDS:
        assert actual[key] == expected[key], key


def test_outsider_sees_interaction_metadata_with_detail_fields_nulled(app, client, mock_db_conn):
    _as_user(app, _user(OUTSIDER))
    rows = _mock_summary(mock_db_conn, assigned_to=OWNER, created_by=CREATOR)

    response = client.get("/api/crm/clients/42/summary")

    assert response.status_code == 200
    data = response.json()
    assert set(data) == ENVELOPE_KEYS
    assert "created_by" not in data["client"]
    interactions = data["interactions"]
    assert interactions["total"] == len(rows)
    assert len(interactions["recent"]) == len(rows)
    for actual, expected in zip(interactions["recent"], rows, strict=True):
        assert set(actual) == ROW_KEYS
        _assert_metadata_intact(actual, expected)
        _assert_detail_nulled(actual)


def test_assigned_owner_sees_full_detail(app, client, mock_db_conn):
    _as_user(app, _user(OWNER))
    rows = _mock_summary(mock_db_conn, assigned_to=OWNER, created_by=None)

    response = client.get("/api/crm/clients/42/summary")

    assert response.status_code == 200
    for actual, expected in zip(response.json()["interactions"]["recent"], rows, strict=True):
        _assert_full_detail(actual, expected)


def test_created_by_owner_sees_full_detail(app, client, mock_db_conn):
    _as_user(app, _user(CREATOR))
    rows = _mock_summary(mock_db_conn, assigned_to=OWNER, created_by=CREATOR)

    response = client.get("/api/crm/clients/42/summary")

    assert response.status_code == 200
    for actual, expected in zip(response.json()["interactions"]["recent"], rows, strict=True):
        _assert_full_detail(actual, expected)


def test_pool_peer_of_owner_sees_full_detail(monkeypatch, app, client, mock_db_conn):
    _activate_pools(monkeypatch, [[OWNER, PEER.upper()]])
    _as_user(app, _user(PEER))
    rows = _mock_summary(mock_db_conn, assigned_to=OWNER, created_by=None)

    response = client.get("/api/crm/clients/42/summary")

    assert response.status_code == 200
    for actual, expected in zip(response.json()["interactions"]["recent"], rows, strict=True):
        _assert_full_detail(actual, expected)


def test_admin_sees_full_detail(client, mock_db_conn):
    rows = _mock_summary(mock_db_conn, assigned_to=OWNER, created_by=OWNER)

    response = client.get("/api/crm/clients/42/summary")

    assert response.status_code == 200
    for actual, expected in zip(response.json()["interactions"]["recent"], rows, strict=True):
        _assert_full_detail(actual, expected)


def test_own_authored_row_stays_full_without_pools(app, client, mock_db_conn):
    _as_user(app, _user(PEER))
    rows = [
        _interaction_row(2, team_member=PEER.upper(), day=11, practice_id=7),
        _interaction_row(1, team_member=OWNER, day=10),
    ]
    _mock_summary(mock_db_conn, assigned_to=OWNER, created_by=OWNER, rows=rows)

    response = client.get("/api/crm/clients/42/summary")

    assert response.status_code == 200
    recent = response.json()["interactions"]["recent"]
    _assert_metadata_intact(recent[0], rows[0])
    _assert_full_detail(recent[0], rows[0])
    _assert_metadata_intact(recent[1], rows[1])
    _assert_detail_nulled(recent[1])


def test_peer_authored_row_stays_full_on_someone_elses_client(
    monkeypatch, app, client, mock_db_conn
):
    _activate_pools(monkeypatch, [[PEER, AUTHOR_PEER]])
    _as_user(app, _user(PEER))
    rows = [
        _interaction_row(2, team_member=AUTHOR_PEER.upper(), day=11),
        _interaction_row(1, team_member=OWNER, day=10),
    ]
    _mock_summary(mock_db_conn, assigned_to=OWNER, created_by=OWNER, rows=rows)

    response = client.get("/api/crm/clients/42/summary")

    assert response.status_code == 200
    recent = response.json()["interactions"]["recent"]
    _assert_metadata_intact(recent[0], rows[0])
    _assert_full_detail(recent[0], rows[0])
    _assert_metadata_intact(recent[1], rows[1])
    _assert_detail_nulled(recent[1])


def test_unassigned_client_hides_detail_from_member_but_not_admin(app, client, mock_db_conn):
    rows = _mock_summary(mock_db_conn, assigned_to=None, created_by=None)
    _as_user(app, _user(OUTSIDER))

    member_response = client.get("/api/crm/clients/42/summary")

    assert member_response.status_code == 200
    for actual, expected in zip(
        member_response.json()["interactions"]["recent"], rows, strict=True
    ):
        _assert_metadata_intact(actual, expected)
        _assert_detail_nulled(actual)

    _as_user(app, dict(ADMIN))
    admin_response = client.get("/api/crm/clients/42/summary")

    assert admin_response.status_code == 200
    for actual, expected in zip(admin_response.json()["interactions"]["recent"], rows, strict=True):
        _assert_full_detail(actual, expected)


def test_machine_role_in_owner_pool_does_not_see_full_detail(
    monkeypatch, app, client, mock_db_conn
):
    _activate_pools(monkeypatch, [[OWNER, PEER]])
    _as_user(app, _user(PEER, role="internal"))
    rows = [
        _interaction_row(2, team_member=OWNER, day=11),
        _interaction_row(1, team_member=OWNER, day=10),
    ]
    _mock_summary(mock_db_conn, assigned_to=OWNER, created_by=OWNER, rows=rows)

    response = client.get("/api/crm/clients/42/summary")

    assert response.status_code == 200
    for actual, expected in zip(response.json()["interactions"]["recent"], rows, strict=True):
        _assert_metadata_intact(actual, expected)
        _assert_detail_nulled(actual)


@pytest.mark.parametrize("caller", ["outsider", "owner", "pool_peer", "admin", "author"])
def test_envelope_and_other_sections_unchanged(monkeypatch, app, client, mock_db_conn, caller):
    if caller == "pool_peer":
        _activate_pools(monkeypatch, [[OWNER, PEER]])
    user = {
        "outsider": _user(OUTSIDER),
        "owner": _user(OWNER),
        "pool_peer": _user(PEER),
        "admin": dict(ADMIN),
        "author": _user(PEER),
    }[caller]
    _as_user(app, user)
    rows = (
        [
            _interaction_row(2, team_member=PEER, day=11, practice_id=7),
            _interaction_row(1, team_member=OWNER, day=10),
        ]
        if caller == "author"
        else _default_rows()
    )
    _mock_summary(mock_db_conn, assigned_to=OWNER, created_by=CREATOR, rows=rows)

    response = client.get("/api/crm/clients/42/summary")

    assert response.status_code == 200
    data = response.json()
    assert set(data) == ENVELOPE_KEYS
    assert set(data["client"]) == CLIENT_KEYS
    assert data["client"]["full_name"] == "Synthetic Client"
    assert data["client"]["assigned_to"] == OWNER
    assert data["practices"]["total"] == 1
    assert data["practices"]["active"] == 1
    assert data["practices"]["completed"] == 0
    assert data["practices"]["list"][0]["practice_type_name"] == "Synthetic Permit"
    assert data["renewals"]["upcoming"][0]["alert_date"] == "2027-01-15"
    assert data["interactions"]["total"] == 2
    for item in data["interactions"]["recent"]:
        assert set(item) == ROW_KEYS

    interaction_calls = [
        call for call in mock_db_conn.fetch.await_args_list if "FROM interactions" in call.args[0]
    ]
    assert len(interaction_calls) == 1
    interaction_call = interaction_calls[0]
    assert interaction_call.args[1:] == (42, [7])
    assert "ORDER BY interaction_date DESC" in interaction_call.args[0]
    assert "LIMIT 10" in interaction_call.args[0]
