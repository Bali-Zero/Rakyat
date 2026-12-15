"""Q35: outside the Q15 rule the summary/content of a whatsapp_message row is neutral text.

The stored summary of a WhatsApp interaction IS the message text (the writer stores the
same 300 characters in summary and content), so Q15's nulling of full_content leaves the
message one key away. For a caller who is not the client's owner, not an admin and not the
row's author / a pool peer of the author, summary and content become the fixed placeholder
"WhatsApp message" on the timeline, the client card (list / detail / by-email), the
practice history, the omnichannel thread context and the neural-pulse fallback. Nothing
stored changes. All identities and rows are synthetic.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user
from backend.app.utils import client_pools
from backend.app.utils.client_pools import (
    WHATSAPP_SUMMARY_PLACEHOLDER,
    neutral_last_summary,
    redact_interaction_details,
)

OWNER = "owner@example.test"
CREATOR = "creator@example.test"
PEER = "peer@example.test"
OUTSIDER = "outsider@example.test"
TAX_CONSULTANT = "tax.consultant@example.test"
ADMIN = {"email": "director@example.test", "role": "admin"}

WA_TEXT = "Synthetic WhatsApp body: the visa photo is attached"
EMAIL_TEXT = "Synthetic email summary"
DETAIL_FIELDS = ("full_content", "extracted_entities", "action_items")


def _user(email: str, role: str = "team") -> dict[str, str]:
    return {"email": email, "role": role}


def _wa_row(**overrides) -> dict:
    row = {
        "id": 1,
        "client_id": 42,
        "practice_id": None,
        "interaction_type": "whatsapp_message",
        "channel": "whatsapp",
        "subject": "WhatsApp inbound message",
        "summary": WA_TEXT,
        "content": WA_TEXT,
        "full_content": WA_TEXT,
        "extracted_entities": {"case_ref": "synthetic-ref-1"},
        "action_items": [{"task": "synthetic-task-1", "done": False}],
        "team_member": OWNER,
        "direction": "inbound",
        "interaction_date": datetime(2026, 12, 10, 9, 30, tzinfo=timezone.utc),
        "created_at": datetime(2026, 12, 10, 9, 30, tzinfo=timezone.utc),
    }
    row.update(overrides)
    return row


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


# ---------------------------------------------------------------------------
# Unit: redact_interaction_details
# ---------------------------------------------------------------------------


def test_outsider_whatsapp_row_gets_placeholder_in_summary_and_content():
    rows = redact_interaction_details([_wa_row()], _user(OUTSIDER), OWNER, OWNER)

    assert len(rows) == 1
    row = rows[0]
    assert row["summary"] == WHATSAPP_SUMMARY_PLACEHOLDER
    assert row["content"] == WHATSAPP_SUMMARY_PLACEHOLDER
    for key in DETAIL_FIELDS:
        assert row[key] is None, key
    # Everything else stays: the caller keeps the row, not a 403.
    assert row["id"] == 1
    assert row["subject"] == "WhatsApp inbound message"
    assert row["direction"] == "inbound"
    assert row["interaction_type"] == "whatsapp_message"


def test_owner_keeps_whatsapp_text():
    rows = redact_interaction_details([_wa_row()], _user(OWNER), OWNER, OWNER)

    assert rows[0]["summary"] == WA_TEXT
    assert rows[0]["content"] == WA_TEXT
    assert rows[0]["full_content"] == WA_TEXT


def test_admin_keeps_whatsapp_text():
    rows = redact_interaction_details([_wa_row()], dict(ADMIN), OWNER, OWNER)

    assert rows[0]["summary"] == WA_TEXT
    assert rows[0]["content"] == WA_TEXT


def test_created_by_owner_keeps_whatsapp_text():
    rows = redact_interaction_details([_wa_row()], _user(CREATOR), OWNER, CREATOR)

    assert rows[0]["summary"] == WA_TEXT
    assert rows[0]["content"] == WA_TEXT


def test_pool_peer_of_owner_keeps_whatsapp_text(monkeypatch):
    _activate_pools(monkeypatch, [[OWNER, PEER]])

    rows = redact_interaction_details([_wa_row()], _user(PEER), OWNER, OWNER)

    assert rows[0]["summary"] == WA_TEXT
    assert rows[0]["content"] == WA_TEXT


def test_row_author_keeps_whatsapp_text_without_pools():
    rows = redact_interaction_details(
        [_wa_row(team_member=OUTSIDER)], _user(OUTSIDER), OWNER, OWNER
    )

    assert rows[0]["summary"] == WA_TEXT
    assert rows[0]["content"] == WA_TEXT


def test_pool_peer_of_author_keeps_whatsapp_text(monkeypatch):
    _activate_pools(monkeypatch, [[OUTSIDER, PEER]])

    rows = redact_interaction_details([_wa_row(team_member=PEER)], _user(OUTSIDER), OWNER, OWNER)

    assert rows[0]["summary"] == WA_TEXT
    assert rows[0]["content"] == WA_TEXT


@pytest.mark.parametrize("interaction_type", ["email", "call", "note", "chat"])
def test_other_types_keep_summary_for_outsider(interaction_type):
    row = _wa_row(interaction_type=interaction_type, summary=EMAIL_TEXT, content=EMAIL_TEXT)

    rows = redact_interaction_details([row], _user(OUTSIDER), OWNER, OWNER)

    assert rows[0]["summary"] == EMAIL_TEXT
    assert rows[0]["content"] == EMAIL_TEXT
    for key in DETAIL_FIELDS:
        assert rows[0][key] is None, key


def test_row_without_interaction_type_is_untouched():
    row = _wa_row()
    del row["interaction_type"]

    rows = redact_interaction_details([row], _user(OUTSIDER), OWNER, OWNER)

    assert rows[0]["summary"] == WA_TEXT
    assert "content" not in rows[0] or rows[0]["content"] == WA_TEXT


def test_row_without_content_key_gains_no_content_key():
    row = _wa_row()
    del row["content"]

    rows = redact_interaction_details([row], _user(OUTSIDER), OWNER, OWNER)

    assert rows[0]["summary"] == WHATSAPP_SUMMARY_PLACEHOLDER
    assert "content" not in rows[0]


# ---------------------------------------------------------------------------
# Unit: neutral_last_summary truth table
# ---------------------------------------------------------------------------


def test_neutral_last_summary_outsider_gets_placeholder():
    result = neutral_last_summary(_user(OUTSIDER), OWNER, OWNER, "whatsapp_message", OWNER, WA_TEXT)
    assert result == WHATSAPP_SUMMARY_PLACEHOLDER


def test_neutral_last_summary_owner_admin_and_author_keep_text():
    assert (
        neutral_last_summary(_user(OWNER), OWNER, OWNER, "whatsapp_message", OWNER, WA_TEXT)
        == WA_TEXT
    )
    assert (
        neutral_last_summary(dict(ADMIN), OWNER, OWNER, "whatsapp_message", OWNER, WA_TEXT)
        == WA_TEXT
    )
    # The row's author keeps the text even when the author owns no pool.
    assert (
        neutral_last_summary(_user(OUTSIDER), OWNER, OWNER, "whatsapp_message", OUTSIDER, WA_TEXT)
        == WA_TEXT
    )


def test_neutral_last_summary_created_by_owner_keeps_text():
    assert (
        neutral_last_summary(_user(CREATOR), OWNER, CREATOR, "whatsapp_message", OWNER, WA_TEXT)
        == WA_TEXT
    )


def test_neutral_last_summary_pool_peer_of_owner_keeps_text(monkeypatch):
    _activate_pools(monkeypatch, [[OWNER, PEER]])

    assert (
        neutral_last_summary(_user(PEER), OWNER, OWNER, "whatsapp_message", OWNER, WA_TEXT)
        == WA_TEXT
    )


def test_neutral_last_summary_pool_peer_of_author_keeps_text(monkeypatch):
    _activate_pools(monkeypatch, [[OUTSIDER, PEER]])

    assert (
        neutral_last_summary(_user(OUTSIDER), OWNER, OWNER, "whatsapp_message", PEER, WA_TEXT)
        == WA_TEXT
    )


def test_neutral_last_summary_other_types_and_missing_type_unchanged():
    assert (
        neutral_last_summary(_user(OUTSIDER), OWNER, OWNER, "email", OWNER, EMAIL_TEXT)
        == EMAIL_TEXT
    )
    assert (
        neutral_last_summary(_user(OUTSIDER), OWNER, OWNER, None, OWNER, EMAIL_TEXT) == EMAIL_TEXT
    )
    # A NULL summary carries no text to leak; the type still scopes the row, so the
    # placeholder replaces the NULL on the card like it replaces the text.
    assert (
        neutral_last_summary(_user(OUTSIDER), OWNER, OWNER, "whatsapp_message", OWNER, None)
        == WHATSAPP_SUMMARY_PLACEHOLDER
    )


# ---------------------------------------------------------------------------
# Route fixtures
# ---------------------------------------------------------------------------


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


def _as_user(app: FastAPI, user: dict) -> None:
    app.dependency_overrides[get_current_user] = lambda: user


# ---------------------------------------------------------------------------
# Route: GET /api/crm/interactions/client/{client_id}/timeline
# ---------------------------------------------------------------------------


def _timeline_app(mock_db_pool):
    from backend.app.dependencies import get_database_pool
    from backend.app.routers.crm_interactions import router

    test_app = FastAPI()
    test_app.include_router(router)
    test_app.dependency_overrides[get_current_user] = lambda: dict(ADMIN)
    test_app.dependency_overrides[get_database_pool] = lambda: mock_db_pool
    return test_app


def _mock_timeline(mock_db_conn, *, assigned_to=OWNER, created_by=OWNER, rows=None):
    rows = [_wa_row()] if rows is None else rows

    async def _fetchrow(sql: str, *args):
        if "COUNT(*)" in sql:
            return {"total": 1}
        if "FROM clients" in sql:
            return {"assigned_to": assigned_to, "created_by": created_by}
        raise AssertionError(f"Unexpected fetchrow SQL: {sql}")

    mock_db_conn.fetchrow.side_effect = _fetchrow
    mock_db_conn.fetch.return_value = rows
    return rows


def test_timeline_outsider_sees_placeholder_and_metadata_unchanged(mock_db_pool, mock_db_conn):
    app = _timeline_app(mock_db_pool)
    client = TestClient(app)
    _as_user(app, _user(OUTSIDER))
    _mock_timeline(mock_db_conn)

    response = client.get("/api/crm/interactions/client/42/timeline")

    assert response.status_code == 200
    row = response.json()["timeline"][0]
    assert row["summary"] == WHATSAPP_SUMMARY_PLACEHOLDER
    assert row["content"] == WHATSAPP_SUMMARY_PLACEHOLDER
    assert row["id"] == 1
    assert row["subject"] == "WhatsApp inbound message"
    assert row["direction"] == "inbound"
    assert row["interaction_type"] == "whatsapp_message"
    assert datetime.fromisoformat(row["interaction_date"]) == datetime(
        2026, 12, 10, 9, 30, tzinfo=timezone.utc
    )


def test_timeline_owner_sees_whatsapp_text(mock_db_pool, mock_db_conn):
    app = _timeline_app(mock_db_pool)
    client = TestClient(app)
    _as_user(app, _user(OWNER))
    _mock_timeline(mock_db_conn)

    response = client.get("/api/crm/interactions/client/42/timeline")

    assert response.status_code == 200
    row = response.json()["timeline"][0]
    assert row["summary"] == WA_TEXT
    assert row["content"] == WA_TEXT


def test_timeline_admin_sees_whatsapp_text(mock_db_pool, mock_db_conn):
    app = _timeline_app(mock_db_pool)
    client = TestClient(app)
    _mock_timeline(mock_db_conn)  # default user is ADMIN

    response = client.get("/api/crm/interactions/client/42/timeline")

    assert response.status_code == 200
    row = response.json()["timeline"][0]
    assert row["summary"] == WA_TEXT
    assert row["content"] == WA_TEXT


# ---------------------------------------------------------------------------
# Routes: GET /api/crm/clients/ (list), /{id}, /by-email/{email}
# ---------------------------------------------------------------------------


def _client_row(**overrides) -> dict:
    row = {
        "id": 42,
        "uuid": str(uuid4()),
        "full_name": "Synthetic Client",
        "email": "client@example.test",
        "phone": None,
        "whatsapp": None,
        "nationality": None,
        "status": "active",
        "client_type": "individual",
        "assigned_to": OWNER,
        "tax_consultant": None,
        "avatar_url": None,
        "has_avatar": False,
        "first_contact_date": None,
        "last_interaction_date": None,
        "passport_number": None,
        "passport_expiry": None,
        "date_of_birth": None,
        "gender": None,
        "birthplace": None,
        "company_name": None,
        "custom_fields": {},
        "address": None,
        "notes": None,
        "npwp": None,
        "nib": None,
        "tags": [],
        "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
        "created_by": OWNER,
        "last_sentiment": "neutral",
        "last_interaction_summary": WA_TEXT,
        "last_i_type": "whatsapp_message",
        "last_i_team_member": OWNER,
        "last_i_client_created_by": OWNER,
    }
    row.update(overrides)
    return row


def _clients_app(mock_db_pool):
    from backend.app.dependencies import get_database_pool
    from backend.app.routers import crm_clients

    test_app = FastAPI()
    test_app.include_router(crm_clients.router)
    test_app.dependency_overrides[get_current_user] = lambda: dict(ADMIN)
    test_app.dependency_overrides[get_database_pool] = lambda: mock_db_pool
    return test_app, crm_clients


def _list_row(**overrides) -> dict:
    """A row as the list query returns it: no ``created_by`` column, only the alias."""
    row = _client_row(**overrides)
    del row["created_by"]
    return row


def test_client_list_tax_consultant_outside_rule_sees_placeholder(mock_db_pool, mock_db_conn):
    app, _ = _clients_app(mock_db_pool)
    client = TestClient(app)
    _as_user(app, _user(TAX_CONSULTANT))
    mock_db_conn.fetch.return_value = [
        _list_row(tax_consultant=TAX_CONSULTANT),
        _list_row(id=43, last_i_type="email", last_interaction_summary=EMAIL_TEXT),
    ]

    response = client.get("/api/crm/clients/")

    assert response.status_code == 200
    items = response.json()
    assert len(items) == 2
    wa, email = items
    assert wa["id"] == 42
    assert wa["last_interaction_summary"] == WHATSAPP_SUMMARY_PLACEHOLDER
    assert email["last_interaction_summary"] == EMAIL_TEXT
    # Helper keys are popped: no leak of the client's creator on the list surface.
    for item in items:
        assert "last_i_type" not in item
        assert "last_i_team_member" not in item
        assert "last_i_client_created_by" not in item
        assert item.get("created_by") is None


def test_client_list_assignee_and_admin_see_whatsapp_text(mock_db_pool, mock_db_conn):
    app, _ = _clients_app(mock_db_pool)
    client = TestClient(app)
    mock_db_conn.fetch.return_value = [_client_row()]

    _as_user(app, _user(OWNER))
    owner_response = client.get("/api/crm/clients/")
    assert owner_response.status_code == 200
    assert owner_response.json()[0]["last_interaction_summary"] == WA_TEXT

    _as_user(app, dict(ADMIN))
    admin_response = client.get("/api/crm/clients/")
    assert admin_response.status_code == 200
    assert admin_response.json()[0]["last_interaction_summary"] == WA_TEXT


def test_client_list_pool_peer_of_owner_sees_whatsapp_text(monkeypatch, mock_db_pool, mock_db_conn):
    _activate_pools(monkeypatch, [[OWNER, PEER]])
    app, _ = _clients_app(mock_db_pool)
    client = TestClient(app)
    _as_user(app, _user(PEER))
    mock_db_conn.fetch.return_value = [_client_row()]

    response = client.get("/api/crm/clients/")

    assert response.status_code == 200
    assert response.json()[0]["last_interaction_summary"] == WA_TEXT


@pytest.mark.parametrize(
    "route",
    ["/api/crm/clients/42", "/api/crm/clients/by-email/synthetic.client@example.com"],
)
def test_client_detail_and_by_email_outsider_sees_placeholder(mock_db_pool, mock_db_conn, route):
    app, crm_clients = _clients_app(mock_db_pool)
    client = TestClient(app)
    _as_user(app, _user(OUTSIDER))
    with patch.object(crm_clients, "verify_client_access", new=AsyncMock()):
        mock_db_conn.fetchrow.return_value = _client_row()

        response = client.get(route)

    assert response.status_code == 200
    body = response.json()
    assert body["last_interaction_summary"] == WHATSAPP_SUMMARY_PLACEHOLDER
    assert "last_i_type" not in body
    assert "last_i_team_member" not in body


@pytest.mark.parametrize(
    "route",
    ["/api/crm/clients/42", "/api/crm/clients/by-email/synthetic.client@example.com"],
)
def test_client_detail_and_by_email_owner_and_admin_see_text(mock_db_pool, mock_db_conn, route):
    app, crm_clients = _clients_app(mock_db_pool)
    client = TestClient(app)
    with patch.object(crm_clients, "verify_client_access", new=AsyncMock()):
        mock_db_conn.fetchrow.return_value = _client_row()

        _as_user(app, _user(OWNER))
        owner_response = client.get(route)
        assert owner_response.status_code == 200
        assert owner_response.json()["last_interaction_summary"] == WA_TEXT

        _as_user(app, dict(ADMIN))
        admin_response = client.get(route)
        assert admin_response.status_code == 200
        assert admin_response.json()["last_interaction_summary"] == WA_TEXT


# ---------------------------------------------------------------------------
# Route: GET /api/crm/interactions/practice/{practice_id}/history
# ---------------------------------------------------------------------------


def _practice_history_app(mock_db_pool):
    from backend.app.dependencies import get_database_pool
    from backend.app.routers.crm_interactions import router

    test_app = FastAPI()
    test_app.include_router(router)
    test_app.dependency_overrides[get_current_user] = lambda: dict(ADMIN)
    test_app.dependency_overrides[get_database_pool] = lambda: mock_db_pool
    return test_app


def _mock_practice_history(mock_db_conn, *, assigned_to=OWNER, created_by=OWNER, rows=None):
    rows = [_wa_row()] if rows is None else rows
    mock_db_conn.fetchval.return_value = 1  # require_visible_process
    mock_db_conn.fetchrow.return_value = {
        "assigned_to": assigned_to,
        "created_by": created_by,
    }
    mock_db_conn.fetch.return_value = rows
    return rows


def test_practice_history_outsider_sees_placeholder_owner_keeps_text(mock_db_pool, mock_db_conn):
    app = _practice_history_app(mock_db_pool)
    client = TestClient(app)
    _mock_practice_history(mock_db_conn)

    _as_user(app, _user(OUTSIDER))
    outsider = client.get("/api/crm/interactions/practice/10/history")
    assert outsider.status_code == 200
    row = outsider.json()["history"][0]
    assert row["summary"] == WHATSAPP_SUMMARY_PLACEHOLDER
    # the full text is the same message: hiding only the summary would hide nothing
    assert row["full_content"] is None
    assert row["extracted_entities"] is None
    assert row["action_items"] is None
    assert WA_TEXT not in outsider.text
    assert row["subject"] == "WhatsApp inbound message"
    assert row["interaction_type"] == "whatsapp_message"

    _as_user(app, _user(OWNER))
    owner = client.get("/api/crm/interactions/practice/10/history")
    assert owner.status_code == 200
    assert owner.json()["history"][0]["summary"] == WA_TEXT
    assert owner.json()["history"][0]["full_content"] == WA_TEXT


def test_practice_history_email_row_untouched_for_outsider(mock_db_pool, mock_db_conn):
    app = _practice_history_app(mock_db_pool)
    client = TestClient(app)
    _mock_practice_history(
        mock_db_conn,
        rows=[_wa_row(id=2, interaction_type="email", summary=EMAIL_TEXT, content=EMAIL_TEXT)],
    )

    _as_user(app, _user(OUTSIDER))
    reads_before = mock_db_conn.fetchrow.await_count
    response = client.get("/api/crm/interactions/practice/10/history")

    assert response.status_code == 200
    row = response.json()["history"][0]
    assert row["summary"] == EMAIL_TEXT
    assert row["full_content"] == WA_TEXT  # synthetic value of the row, returned as before
    # no WhatsApp row: the client's owners are not even read
    owner_reads = mock_db_conn.fetchrow.await_args_list[reads_before:]
    assert not any("JOIN clients c" in call.args[0] for call in owner_reads)


def test_practice_history_practice_without_client_only_admin_or_author_keep_text(
    mock_db_pool, mock_db_conn
):
    app = _practice_history_app(mock_db_pool)
    client = TestClient(app)
    _mock_practice_history(
        mock_db_conn,
        assigned_to=None,
        created_by=None,
        rows=[_wa_row(team_member=OUTSIDER), _wa_row(id=2, team_member=PEER)],
    )

    _as_user(app, _user(OUTSIDER))  # the author of row 1
    response = client.get("/api/crm/interactions/practice/10/history")
    assert response.status_code == 200
    mine, theirs = response.json()["history"]
    assert mine["summary"] == WA_TEXT
    assert theirs["summary"] == WHATSAPP_SUMMARY_PLACEHOLDER

    _as_user(app, dict(ADMIN))
    admin = client.get("/api/crm/interactions/practice/10/history")
    assert admin.status_code == 200
    assert all(r["summary"] == WA_TEXT for r in admin.json()["history"])


# ---------------------------------------------------------------------------
# Route: GET /api/omnichannel/threads/{thread_id}/context
# ---------------------------------------------------------------------------


def _omnichannel_app(mock_db_pool):
    from backend.app.routers import omnichannel

    test_app = FastAPI()
    test_app.include_router(omnichannel.router)
    test_app.state.db_pool = mock_db_pool
    test_app.dependency_overrides[get_current_user] = lambda: dict(ADMIN)
    return test_app


def _mock_thread_context(mock_db_pool, *, assigned_to=OWNER, created_by=OWNER, interactions=None):
    interactions = [_wa_row()] if interactions is None else interactions

    async def _fetchrow(sql: str, *args):
        if "conversation_threads" in sql:
            return {"client_id": 42}
        if "FROM clients" in sql:
            return {
                "id": 42,
                "full_name": "Synthetic Client",
                "email": "client@example.test",
                "phone": None,
                "whatsapp": None,
                "nationality": None,
                "status": "active",
                "company_name": None,
                "assigned_to": assigned_to,
                "avatar_url": None,
                "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
                "created_by": created_by,
            }
        raise AssertionError(f"Unexpected fetchrow SQL: {sql}")

    # get_thread_context queries the pool directly (no acquire)
    mock_db_pool.fetchrow = AsyncMock(side_effect=_fetchrow)
    mock_db_pool.fetch = AsyncMock(
        side_effect=[[], [], interactions]  # practices, alerts, interactions
    )
    return interactions


def test_thread_context_outsider_sees_placeholder_and_shape_unchanged(mock_db_pool, mock_db_conn):
    app = _omnichannel_app(mock_db_pool)
    client = TestClient(app)
    _as_user(app, _user(OUTSIDER))
    _mock_thread_context(mock_db_pool)

    response = client.get(f"/api/omnichannel/threads/{uuid4()}/context")

    assert response.status_code == 200
    body = response.json()
    assert body["client"]["id"] == 42
    assert "created_by" not in body["client"]
    row = body["interactions"][0]
    assert row["summary"] == WHATSAPP_SUMMARY_PLACEHOLDER
    assert "team_member" not in row
    assert row["interaction_type"] == "whatsapp_message"


def test_thread_context_owner_sees_whatsapp_text(mock_db_pool, mock_db_conn):
    app = _omnichannel_app(mock_db_pool)
    client = TestClient(app)
    _as_user(app, _user(OWNER))
    _mock_thread_context(mock_db_pool)

    response = client.get(f"/api/omnichannel/threads/{uuid4()}/context")

    assert response.status_code == 200
    assert response.json()["interactions"][0]["summary"] == WA_TEXT


def test_thread_context_email_summary_untouched_for_outsider(mock_db_pool, mock_db_conn):
    app = _omnichannel_app(mock_db_pool)
    client = TestClient(app)
    _as_user(app, _user(OUTSIDER))
    _mock_thread_context(
        mock_db_pool,
        interactions=[
            _wa_row(id=2, interaction_type="email", summary=EMAIL_TEXT, content=EMAIL_TEXT)
        ],
    )

    response = client.get(f"/api/omnichannel/threads/{uuid4()}/context")

    assert response.status_code == 200
    assert response.json()["interactions"][0]["summary"] == EMAIL_TEXT


# ---------------------------------------------------------------------------
# Route: GET /api/dashboard/neural-pulse (interactions fallback)
# ---------------------------------------------------------------------------


def _make_pool(conn):
    pool = MagicMock()
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=acquire_cm)
    return pool


async def _call_neural_pulse(mock_db_conn):
    from backend.app.routers.dashboard_summary import get_neural_pulse

    mock_memory_service = AsyncMock()
    mock_memory_service.get_stats = AsyncMock(return_value={"total_facts": 0})
    mock_qdrant = AsyncMock()
    mock_qdrant.get_stats = AsyncMock(return_value={"total_documents": 0})
    mock_qdrant.close = AsyncMock()

    with (
        patch("backend.app.routers.dashboard_summary._cache") as mock_cache,
        patch(
            "backend.app.routers.dashboard_summary.CollectiveMemoryService",
            return_value=mock_memory_service,
        ),
        patch(
            "backend.app.routers.dashboard_summary.QdrantClient",
            return_value=mock_qdrant,
        ),
    ):
        mock_cache.get = AsyncMock(return_value=None)
        mock_cache.set = AsyncMock()
        return await get_neural_pulse(db_pool=_make_pool(mock_db_conn))


@pytest.mark.asyncio
async def test_neural_pulse_fallback_whatsapp_summary_is_neutral():
    mock_db_conn = AsyncMock()
    mock_db_conn.fetchval = AsyncMock(return_value=None)  # no conversations
    mock_db_conn.fetchrow = AsyncMock(
        return_value={"interaction_type": "whatsapp_message", "summary": WA_TEXT}
    )

    result = await _call_neural_pulse(mock_db_conn)

    assert result["last_activity"] == f"Last CRM: {WHATSAPP_SUMMARY_PLACEHOLDER}..."


@pytest.mark.asyncio
async def test_neural_pulse_fallback_email_summary_unchanged():
    mock_db_conn = AsyncMock()
    mock_db_conn.fetchval = AsyncMock(return_value=None)
    mock_db_conn.fetchrow = AsyncMock(
        return_value={"interaction_type": "email", "summary": EMAIL_TEXT}
    )

    result = await _call_neural_pulse(mock_db_conn)

    assert result["last_activity"] == f"Last CRM: {EMAIL_TEXT[:30]}..."


@pytest.mark.asyncio
async def test_neural_pulse_fallback_without_summary_is_not_an_error():
    """A row with a NULL summary keeps the default text; the route swallows errors, so
    the proof is that nothing was logged as a failure."""
    results = []
    for row in ({"interaction_type": "email", "summary": None}, None):
        mock_db_conn = AsyncMock()
        mock_db_conn.fetchval = AsyncMock(return_value=None)
        mock_db_conn.fetchrow = AsyncMock(return_value=row)
        with patch("backend.app.routers.dashboard_summary.logger") as mock_logger:
            result = await _call_neural_pulse(mock_db_conn)
        mock_logger.warning.assert_not_called()
        results.append(result["last_activity"])

    assert results[0] == results[1]
