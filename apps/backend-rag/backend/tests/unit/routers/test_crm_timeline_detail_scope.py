"""GET /api/crm/interactions/client/{client_id}/timeline full-detail scope (be-crm-h47 / Q15).

Every team member keeps the timeline metadata (date, type, channel, subject, summary).
Only the client's owner (assigned_to / created_by), the owner's pool group, a CRM admin,
and the author of a row (team_member in caller_pool_peers) keep full_content,
extracted_entities and action_items. All identities and rows are synthetic.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers.crm_interactions import get_client_timeline, router
from backend.app.utils import client_pools
from backend.core.pg_json_codec import init_asyncpg_connection

OWNER = "owner@example.test"
CREATOR = "creator@example.test"
PEER = "peer@example.test"
AUTHOR_PEER = "author.peer@example.test"
OUTSIDER = "outsider@example.test"
ADMIN = {"email": "director@example.test", "role": "admin"}

ENVELOPE_KEYS = {"client_id", "total_interactions", "timeline"}
DETAIL_FIELDS = ("full_content", "extracted_entities", "action_items")
METADATA_FIELDS = (
    "id",
    "client_id",
    "practice_id",
    "interaction_type",
    "channel",
    "subject",
    "summary",
    "team_member",
    "interaction_date",
    "practice_type_name",
    "practice_type_code",
)
ROW_KEYS = set(METADATA_FIELDS) | set(DETAIL_FIELDS)


def _user(email: str, role: str = "team") -> dict[str, str]:
    return {"email": email, "role": role}


def _timeline_row(row_id: int, *, team_member: str, day: int) -> dict:
    return {
        "id": row_id,
        "client_id": 42,
        "practice_id": None,
        "interaction_type": "whatsapp" if row_id == 2 else "email",
        "channel": "whatsapp" if row_id == 2 else "gmail",
        "subject": f"Synthetic subject {row_id}",
        "summary": f"Synthetic summary {row_id}",
        "full_content": f"Synthetic full transcript {row_id}",
        "extracted_entities": {"case_ref": f"synthetic-ref-{row_id}"},
        "action_items": [{"task": f"synthetic-task-{row_id}", "done": False}],
        "team_member": team_member,
        "interaction_date": datetime(2026, 12, day, 9, 30, tzinfo=timezone.utc),
        "practice_type_name": None,
        "practice_type_code": None,
    }


def _default_rows() -> list[dict]:
    return [
        _timeline_row(2, team_member=PEER, day=11),
        _timeline_row(1, team_member=OWNER, day=10),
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
    """Configure and validate pools the way backend/tests/unit/app/utils/test_client_pools.py does."""
    monkeypatch.setenv("CRM_CLIENT_POOLS_JSON", json.dumps(pools))
    monkeypatch.setattr(client_pools, "_VALIDATED", None)
    monkeypatch.setattr(client_pools, "_LAST_ATTEMPT", None)
    entries = sorted({email.strip().lower() for pool in pools for email in pool})
    _run_immediate(client_pools.validate_client_pools(_TeamMembers(dict.fromkeys(entries, "team"))))


@pytest.fixture(autouse=True)
def _isolated_rbac_env(monkeypatch):
    monkeypatch.delenv("CRM_CLIENT_POOLS_JSON", raising=False)
    monkeypatch.delenv("CRM_EXTRA_ADMIN_EMAILS_JSON", raising=False)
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


def _mock_timeline(
    mock_db_conn, *, assigned_to: str | None, created_by: str | None = None, rows=None
):
    rows = _default_rows() if rows is None else rows

    async def _fetchrow(sql: str, *args):
        if "COUNT(*)" in sql:
            return {"total": 7}
        if "FROM clients" in sql:
            return {"assigned_to": assigned_to, "created_by": created_by}
        raise AssertionError(f"Unexpected fetchrow SQL: {sql}")

    mock_db_conn.fetchrow.side_effect = _fetchrow
    mock_db_conn.fetch.return_value = rows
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


def test_outsider_sees_metadata_with_detail_fields_nulled(app, client, mock_db_conn):
    _as_user(app, _user(OUTSIDER))
    rows = _mock_timeline(mock_db_conn, assigned_to=OWNER, created_by=OWNER)

    response = client.get("/api/crm/interactions/client/42/timeline")

    assert response.status_code == 200
    timeline = response.json()["timeline"]
    assert len(timeline) == len(rows)
    for actual, expected in zip(timeline, rows, strict=True):
        _assert_metadata_intact(actual, expected)
        _assert_detail_nulled(actual)


def test_assigned_owner_sees_full_detail(app, client, mock_db_conn):
    _as_user(app, _user(OWNER))
    rows = _mock_timeline(mock_db_conn, assigned_to=OWNER, created_by=None)

    response = client.get("/api/crm/interactions/client/42/timeline")

    assert response.status_code == 200
    for actual, expected in zip(response.json()["timeline"], rows, strict=True):
        _assert_full_detail(actual, expected)


def test_created_by_owner_sees_full_detail(app, client, mock_db_conn):
    _as_user(app, _user(CREATOR))
    rows = _mock_timeline(mock_db_conn, assigned_to=OWNER, created_by=CREATOR)

    response = client.get("/api/crm/interactions/client/42/timeline")

    assert response.status_code == 200
    for actual, expected in zip(response.json()["timeline"], rows, strict=True):
        _assert_full_detail(actual, expected)


def test_pool_peer_of_owner_sees_full_detail(monkeypatch, app, client, mock_db_conn):
    _activate_pools(monkeypatch, [[OWNER, PEER.upper()]])
    _as_user(app, _user(PEER))
    rows = _mock_timeline(mock_db_conn, assigned_to=OWNER, created_by=None)

    response = client.get("/api/crm/interactions/client/42/timeline")

    assert response.status_code == 200
    for actual, expected in zip(response.json()["timeline"], rows, strict=True):
        _assert_full_detail(actual, expected)


def test_admin_sees_full_detail(client, mock_db_conn):
    rows = _mock_timeline(mock_db_conn, assigned_to=OWNER, created_by=OWNER)

    response = client.get("/api/crm/interactions/client/42/timeline")

    assert response.status_code == 200
    for actual, expected in zip(response.json()["timeline"], rows, strict=True):
        _assert_full_detail(actual, expected)


def test_peer_authored_row_stays_full_on_someone_elses_client(
    monkeypatch, app, client, mock_db_conn
):
    _activate_pools(monkeypatch, [[PEER, AUTHOR_PEER]])
    _as_user(app, _user(PEER))
    rows = [
        _timeline_row(2, team_member=AUTHOR_PEER.upper(), day=11),
        _timeline_row(1, team_member=OWNER, day=10),
    ]
    _mock_timeline(mock_db_conn, assigned_to=OWNER, created_by=OWNER, rows=rows)

    response = client.get("/api/crm/interactions/client/42/timeline")

    assert response.status_code == 200
    timeline = response.json()["timeline"]
    _assert_metadata_intact(timeline[0], rows[0])
    _assert_full_detail(timeline[0], rows[0])
    _assert_metadata_intact(timeline[1], rows[1])
    _assert_detail_nulled(timeline[1])


def test_own_authored_row_stays_full_without_pools(app, client, mock_db_conn):
    _as_user(app, _user(PEER))
    rows = [
        _timeline_row(2, team_member=PEER.upper(), day=11),
        _timeline_row(1, team_member=OWNER, day=10),
    ]
    _mock_timeline(mock_db_conn, assigned_to=OWNER, created_by=OWNER, rows=rows)

    response = client.get("/api/crm/interactions/client/42/timeline")

    assert response.status_code == 200
    timeline = response.json()["timeline"]
    _assert_full_detail(timeline[0], rows[0])
    _assert_detail_nulled(timeline[1])


def test_unassigned_client_hides_detail_from_member_but_not_admin(app, client, mock_db_conn):
    rows = _mock_timeline(mock_db_conn, assigned_to=None, created_by=None)
    _as_user(app, _user(OUTSIDER))

    member_response = client.get("/api/crm/interactions/client/42/timeline")

    assert member_response.status_code == 200
    for actual, expected in zip(member_response.json()["timeline"], rows, strict=True):
        _assert_metadata_intact(actual, expected)
        _assert_detail_nulled(actual)

    _as_user(app, dict(ADMIN))
    admin_response = client.get("/api/crm/interactions/client/42/timeline")

    assert admin_response.status_code == 200
    for actual, expected in zip(admin_response.json()["timeline"], rows, strict=True):
        _assert_full_detail(actual, expected)


def test_machine_role_in_owner_pool_does_not_see_full_detail(
    monkeypatch, app, client, mock_db_conn
):
    _activate_pools(monkeypatch, [[OWNER, PEER]])
    _as_user(app, _user(PEER, role="internal"))
    rows = [
        _timeline_row(2, team_member=OWNER, day=11),
        _timeline_row(1, team_member=OWNER, day=10),
    ]
    _mock_timeline(mock_db_conn, assigned_to=OWNER, created_by=OWNER, rows=rows)

    response = client.get("/api/crm/interactions/client/42/timeline")

    assert response.status_code == 200
    for actual, expected in zip(response.json()["timeline"], rows, strict=True):
        _assert_metadata_intact(actual, expected)
        _assert_detail_nulled(actual)


@pytest.mark.parametrize("caller", ["outsider", "owner", "pool_peer", "admin", "author"])
def test_envelope_total_and_keys_unchanged(monkeypatch, app, client, mock_db_conn, caller):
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
        [_timeline_row(2, team_member=PEER, day=11), _timeline_row(1, team_member=OWNER, day=10)]
        if caller == "author"
        else _default_rows()
    )
    _mock_timeline(mock_db_conn, assigned_to=OWNER, created_by=OWNER, rows=rows)

    response = client.get("/api/crm/interactions/client/42/timeline?limit=50")

    assert response.status_code == 200
    data = response.json()
    assert set(data) == ENVELOPE_KEYS
    assert data["client_id"] == 42
    assert data["total_interactions"] == 7
    assert len(data["timeline"]) == 2
    for item in data["timeline"]:
        assert set(item) == ROW_KEYS

    assert mock_db_conn.fetch.await_count == 1
    timeline_call = mock_db_conn.fetch.await_args
    assert timeline_call.args[1:] == (42, 50)
    assert "ORDER BY i.interaction_date DESC" in timeline_call.args[0]
    assert "LIMIT $2" in timeline_call.args[0]


_PG_SCHEMA_SQL = """
CREATE TABLE clients (
    id SERIAL PRIMARY KEY,
    assigned_to TEXT,
    created_by TEXT,
    deleted_at TIMESTAMPTZ
);
CREATE TABLE team_members (
    email TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE practice_types (
    id SERIAL PRIMARY KEY,
    name TEXT,
    code TEXT
);
CREATE TABLE practices (
    id SERIAL PRIMARY KEY,
    practice_type_id INTEGER REFERENCES practice_types(id)
);
CREATE TABLE interactions (
    id SERIAL PRIMARY KEY,
    client_id INTEGER REFERENCES clients(id),
    practice_id INTEGER REFERENCES practices(id),
    interaction_type TEXT,
    channel TEXT,
    subject TEXT,
    summary TEXT,
    full_content TEXT,
    extracted_entities JSONB,
    action_items JSONB,
    team_member TEXT,
    interaction_date TIMESTAMPTZ
);
"""


@pytest_asyncio.fixture
async def pg_pool():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL required for the real PostgreSQL timeline proof")
    target = urlsplit(dsn)
    if target.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in target.path:
        pytest.skip("requires a local test database")
    schema = "crm_timeline_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    pool = None
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        pool = await asyncpg.create_pool(
            dsn,
            min_size=1,
            max_size=2,
            server_settings={"search_path": schema},
            init=init_asyncpg_connection,
        )
        async with pool.acquire() as conn:
            await conn.execute(_PG_SCHEMA_SQL)
        yield pool
    finally:
        if pool is not None:
            await pool.close()
        await admin.execute(f'DROP SCHEMA "{schema}" CASCADE')
        await admin.close()


async def _pg_insert_client(pool, assigned_to: str | None, created_by: str | None = None) -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "INSERT INTO clients (assigned_to, created_by) VALUES ($1, $2) RETURNING id",
            assigned_to,
            created_by,
        )


async def _pg_insert_interaction(
    pool, client_id: int, *, team_member: str, day: int, tag: str
) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO interactions (
                client_id, interaction_type, channel, subject, summary,
                full_content, extracted_entities, action_items, team_member, interaction_date
            ) VALUES ($1, 'email', 'gmail', $2, $3, $4, $5, $6, $7, $8)
            """,
            client_id,
            f"Subject {tag}",
            f"Summary {tag}",
            f"Full content {tag}",
            {"tag": tag},
            [{"task": f"follow-up-{tag}"}],
            team_member,
            datetime(2026, 12, day, 12, 0, tzinfo=timezone.utc),
        )


@pytest.mark.asyncio
async def test_pg_outsider_gets_metadata_and_count_without_full_detail(pg_pool):
    cid = await _pg_insert_client(pg_pool, OWNER, OWNER)
    await _pg_insert_interaction(pg_pool, cid, team_member=OWNER, day=10, tag="older")
    await _pg_insert_interaction(pg_pool, cid, team_member=PEER, day=11, tag="newer")

    result = await get_client_timeline(
        client_id=cid, limit=50, current_user=_user(OUTSIDER), db_pool=pg_pool
    )

    assert set(result) == ENVELOPE_KEYS
    assert result["client_id"] == cid
    assert result["total_interactions"] == 2
    assert [r["subject"] for r in result["timeline"]] == ["Subject newer", "Subject older"]
    for row, tag in zip(result["timeline"], ("newer", "older"), strict=True):
        assert row["interaction_type"] == "email"
        assert row["channel"] == "gmail"
        assert row["summary"] == f"Summary {tag}"
        assert isinstance(row["interaction_date"], datetime)
        _assert_detail_nulled(row)


@pytest.mark.asyncio
async def test_pg_limit_and_total_count_unchanged(pg_pool):
    cid = await _pg_insert_client(pg_pool, OWNER, OWNER)
    await _pg_insert_interaction(pg_pool, cid, team_member=OWNER, day=10, tag="older")
    await _pg_insert_interaction(pg_pool, cid, team_member=OWNER, day=11, tag="newer")

    result = await get_client_timeline(
        client_id=cid, limit=1, current_user=_user(OWNER), db_pool=pg_pool
    )

    assert result["total_interactions"] == 2
    assert len(result["timeline"]) == 1
    assert result["timeline"][0]["subject"] == "Subject newer"
    assert result["timeline"][0]["full_content"] == "Full content newer"
    assert result["timeline"][0]["extracted_entities"] == {"tag": "newer"}
    assert result["timeline"][0]["action_items"] == [{"task": "follow-up-newer"}]


@pytest.mark.asyncio
async def test_pg_owner_pool_peer_admin_and_row_author_get_full_detail(monkeypatch, pg_pool):
    async with pg_pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO team_members (email, role, active) VALUES ($1, 'team', TRUE), ($2, 'team', TRUE)",
            OWNER,
            PEER,
        )
    _activate_pools(monkeypatch, [[OWNER, PEER]])

    owned_cid = await _pg_insert_client(pg_pool, OWNER, None)
    await _pg_insert_interaction(pg_pool, owned_cid, team_member=OWNER, day=10, tag="owned")

    for caller in (_user(OWNER), _user(PEER), dict(ADMIN)):
        result = await get_client_timeline(
            client_id=owned_cid, limit=50, current_user=caller, db_pool=pg_pool
        )
        assert result["total_interactions"] == 1
        row = result["timeline"][0]
        assert row["full_content"] == "Full content owned"
        assert row["extracted_entities"] == {"tag": "owned"}
        assert row["action_items"] == [{"task": "follow-up-owned"}]

    foreign_cid = await _pg_insert_client(pg_pool, OUTSIDER, OUTSIDER)
    await _pg_insert_interaction(pg_pool, foreign_cid, team_member=PEER, day=11, tag="mine")
    await _pg_insert_interaction(pg_pool, foreign_cid, team_member=OUTSIDER, day=10, tag="theirs")

    result = await get_client_timeline(
        client_id=foreign_cid, limit=50, current_user=_user(PEER), db_pool=pg_pool
    )

    assert result["total_interactions"] == 2
    mine, theirs = result["timeline"]
    assert mine["full_content"] == "Full content mine"
    assert mine["extracted_entities"] == {"tag": "mine"}
    assert mine["action_items"] == [{"task": "follow-up-mine"}]
    assert theirs["summary"] == "Summary theirs"
    _assert_detail_nulled(theirs)
