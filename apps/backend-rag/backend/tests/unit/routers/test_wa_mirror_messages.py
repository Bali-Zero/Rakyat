"""Tests for the read-only wa-mirror CRM timeline API."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers.wa_mirror_messages import router
from backend.app.setup.route_walk import iter_leaf_routes
from backend.app.utils import client_pools

EXPECTED_MESSAGE_KEYS = {
    "id",
    "client_id",
    "practice_id",
    "direction",
    "team_member_phone",
    "counterpart_phone",
    "body",
    "body_truncated",
    "message_date",
    "media_type",
    "media_mime",
    "has_media",
    "has_ocr",
    "source",
    "attention_priority",
    "attention_reason",
    "attention_resolved",
}

#: The one refusal text of Q47 (rows 5, 8, 9, 13, 14, 16): it names no client, caller or phone.
REFUSED = "You do not have access to these WhatsApp messages."

OWNER = "owner@balizero.com"
LEAD = "lead@balizero.com"


@pytest.fixture(autouse=True)
def _no_client_pools(monkeypatch):
    """Deterministic default: no shared pools; the lazy validation may still run."""
    monkeypatch.setattr(client_pools, "_VALIDATED", ())
    monkeypatch.setattr(client_pools, "_LAST_ATTEMPT", None)


@pytest.fixture
def admin_user() -> dict[str, str]:
    return {
        "id": "user-admin",
        "email": "zero@balizero.com",
        "role": "admin",
    }


@pytest.fixture
def member_user() -> dict[str, str]:
    return {
        "id": "user-member",
        "email": "member@balizero.com",
        "role": "member",
    }


@pytest.fixture
def mock_db_pool() -> MagicMock:
    pool = MagicMock()
    conn = AsyncMock()
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=acquire_cm)
    conn.fetchrow = AsyncMock(return_value=None)
    pool._mock_conn = conn
    return pool


@pytest.fixture
def mock_db_conn(mock_db_pool: MagicMock) -> AsyncMock:
    return mock_db_pool._mock_conn


def make_client(user: dict[str, str], db_pool: MagicMock) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_database_pool] = lambda: db_pool
    return TestClient(app)


def message_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "id": 501,
        "client_id": 42,
        "practice_id": 88,
        "direction": "inbound",
        "team_member_phone": "+6284000310000",
        "counterpart_phone": "+6284000220000",
        "body": "Client asked for renewal timing",
        "message_text": "legacy duplicate text",
        "message_date": datetime(2026, 5, 17, 10, 30, tzinfo=timezone.utc),
        "media_type": "text",
        "media_mime": None,
        "ocr_result": None,
        "source": "wa_mirror",
    }
    row.update(overrides)
    return row


def test_filters_by_client_and_practice(
    admin_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """The endpoint must pass both CRM filters into the DB query."""
    mock_db_conn.fetchval.return_value = True
    mock_db_conn.fetch.return_value = [message_row()]
    client = make_client(admin_user, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42&practice_id=88&limit=25")

    assert response.status_code == 200
    data = response.json()
    assert data["limit"] == 25
    assert data["items"][0]["client_id"] == 42
    assert data["items"][0]["practice_id"] == 88
    query, *params = mock_db_conn.fetch.await_args.args
    assert "client_id = $" in query
    assert "practice_id = $" in query
    assert 42 in params
    assert 88 in params


def test_returns_prospect_rows_for_admin(
    admin_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """Unmatched one-to-one rows are queryable as prospects without inventing a client."""
    mock_db_conn.fetch.return_value = [
        message_row(
            id=777,
            client_id=None,
            practice_id=None,
            counterpart_phone="+6284000460000",
            body="Can Bali Zero help me open a PT PMA?",
        )
    ]
    client = make_client(admin_user, mock_db_pool)

    response = client.get("/api/wa/messages?prospect_only=true")

    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["id"] == 777
    assert item["client_id"] is None
    assert item["practice_id"] is None
    assert item["counterpart_phone"] == "+6284000460000"


def test_scrubs_synthetic_raw_baileys_envelope(
    admin_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """Only the response-model allowlist may leave the backend."""
    mock_db_conn.fetchval.return_value = True
    mock_db_conn.fetch.return_value = [
        message_row(
            media_type="image",
            media_mime="image/jpeg",
            ocr_result={"text": "passport number should stay internal"},
            raw_baileys_event={
                "message": {
                    "extendedTextMessage": {
                        "contextInfo": {
                            "quotedMessage": {"conversation": "quoted secret"},
                            "participant": "628111@g.us",
                        }
                    }
                },
                "groupMetadata": {"subject": "Not allowed"},
                "mediaUrl": "https://signed.example/token",
            },
            media_url="https://signed.example/token",
            media_stored_path="/Users/nuzantara/wa-mirror-media/private.jpg",
        )
    ]
    client = make_client(admin_user, mock_db_pool)

    response = client.get("/api/wa/messages?practice_id=88")

    assert response.status_code == 200
    item = response.json()["items"][0]
    assert set(item) == EXPECTED_MESSAGE_KEYS
    assert item["has_media"] is True
    assert item["has_ocr"] is True
    serialized = json.dumps(response.json(), sort_keys=True)
    assert "raw_baileys_event" not in serialized
    assert "quotedMessage" not in serialized
    assert "groupMetadata" not in serialized
    assert "media_url" not in serialized
    assert "media_stored_path" not in serialized
    assert "signed.example" not in serialized
    assert "passport number should stay internal" not in serialized


def test_rejects_unfiltered_timeline(
    admin_user: dict[str, str],
    mock_db_pool: MagicMock,
) -> None:
    client = make_client(admin_user, mock_db_pool)

    response = client.get("/api/wa/messages")

    assert response.status_code == 400


def test_rejects_prospect_queue_for_non_admin(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
) -> None:
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?prospect_only=true")

    assert response.status_code == 403


def test_member_practice_timeline_requires_assigned_practice(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """Non-admin practice timelines must use the CRM practice ownership filter."""
    mock_db_conn.fetchval.return_value = True
    mock_db_conn.fetchrow.return_value = {
        "assigned_to": "member@balizero.com",
        "created_by": None,
        "client_id": 42,
    }
    mock_db_conn.fetch.return_value = [message_row()]
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?practice_id=88")

    assert response.status_code == 200
    visibility_query, *visibility_params = mock_db_conn.fetchval.await_args.args
    assert "LOWER(BTRIM(p.assigned_to)) = ANY($2::text[])" in visibility_query
    assert "p.created_by" not in visibility_query
    assert "c.assigned_to" not in visibility_query
    assert visibility_params == [88, ["member@balizero.com"]]
    assert mock_db_conn.fetchval.await_count == 1  # no author-door probe for a follower


def test_rejects_member_practice_timeline_when_not_assigned(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    mock_db_conn.fetchval.return_value = False
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?practice_id=88")

    assert response.status_code == 404
    mock_db_conn.fetch.assert_not_awaited()


# --------------------------------------------------------------------------- #
# Q47: the list follows the client's rule — owner, pool, author and admins.    #
# --------------------------------------------------------------------------- #


def test_assigned_to_owner_reads_all_rows(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    mock_db_conn.fetchrow.return_value = {
        "assigned_to": "member@balizero.com",
        "created_by": OWNER,
    }
    mock_db_conn.fetch.return_value = [message_row(), message_row(id=502)]
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42&limit=25")

    assert response.status_code == 200
    data = response.json()
    assert [item["id"] for item in data["items"]] == [501, 502]
    assert data["limit"] == 25 and data["offset"] == 0
    assert "total" not in data
    assert set(data["items"][0]) == EXPECTED_MESSAGE_KEYS
    query, *params = mock_db_conn.fetch.await_args.args
    assert "team_member_email" not in query  # a follower's SQL is today's SQL
    assert params == [42, 25, 0]
    mock_db_conn.fetchval.assert_not_awaited()  # no author-door probe for a follower


def test_created_by_owner_reads_all_rows(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    mock_db_conn.fetchrow.return_value = {
        "assigned_to": OWNER,
        "created_by": "member@balizero.com",
    }
    mock_db_conn.fetch.return_value = [message_row()]
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42")

    assert response.status_code == 200
    assert len(response.json()["items"]) == 1
    mock_db_conn.fetchval.assert_not_awaited()


def test_pool_peer_of_owner_reads_with_a_validated_pool(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        client_pools,
        "_VALIDATED",
        (frozenset({"member@balizero.com", LEAD}),),
    )
    mock_db_conn.fetchrow.return_value = {"assigned_to": LEAD, "created_by": None}
    mock_db_conn.fetch.return_value = [message_row()]
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42")

    assert response.status_code == 200
    mock_db_conn.fetchval.assert_not_awaited()


def test_pool_peer_reads_after_the_lazy_validation_succeeds(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
    monkeypatch,
) -> None:
    """Row 17: a missed startup validation retries on the request connection."""
    monkeypatch.setenv(
        "CRM_CLIENT_POOLS_JSON",
        '[["member@balizero.com", "lead@balizero.com"]]',
    )
    monkeypatch.setattr(client_pools, "_VALIDATED", None)
    monkeypatch.setattr(client_pools, "_LAST_ATTEMPT", None)

    def _fetch(sql: str, *params: object) -> list[dict[str, object]]:
        if "team_members" in sql:
            return [
                {"email": "member@balizero.com", "role": "member"},
                {"email": LEAD, "role": "team"},
            ]
        return [message_row()]

    mock_db_conn.fetch.side_effect = _fetch
    mock_db_conn.fetchrow.return_value = {"assigned_to": LEAD, "created_by": None}
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42")

    assert response.status_code == 200
    assert client_pools._VALIDATED is not None


def test_failed_pool_validation_fails_closed_to_the_owner_rule(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
    monkeypatch,
) -> None:
    """Row 17: validation still failing -> the plain owner rule, never a 500."""
    monkeypatch.setenv(
        "CRM_CLIENT_POOLS_JSON",
        '[["member@balizero.com", "lead@balizero.com"]]',
    )
    monkeypatch.setattr(client_pools, "_VALIDATED", None)
    monkeypatch.setattr(client_pools, "_LAST_ATTEMPT", None)

    def _fetch(sql: str, *params: object) -> list[dict[str, object]]:
        if "team_members" in sql:
            raise OSError("db down")
        return [message_row()]

    mock_db_conn.fetch.side_effect = _fetch
    mock_db_conn.fetchrow.return_value = {"assigned_to": LEAD, "created_by": None}
    mock_db_conn.fetchval.return_value = False  # author door: no own row
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42")

    assert response.status_code == 403
    assert response.json() == {"detail": REFUSED}


def test_author_door_returns_only_the_author_rows(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """Row 8: an outsider keeps the rows whose team_member_email is the caller."""
    mock_db_conn.fetchrow.return_value = {"assigned_to": OWNER, "created_by": None}
    mock_db_conn.fetchval.return_value = True  # the author has rows in this scope
    own_row = message_row(id=601, body="My own follow-up")
    mock_db_conn.fetch.return_value = [own_row]
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42")

    assert response.status_code == 200
    data = response.json()
    assert [item["id"] for item in data["items"]] == [601]
    assert "total" not in data
    assert set(data["items"][0]) == EXPECTED_MESSAGE_KEYS
    probe_sql, *probe_params = mock_db_conn.fetchval.await_args.args
    assert "EXISTS" in probe_sql
    assert "LIMIT" not in probe_sql and "OFFSET" not in probe_sql
    assert "lower(team_member_email) = ANY" in probe_sql
    assert probe_params == [42, ["member@balizero.com"]]
    query, *params = mock_db_conn.fetch.await_args.args
    assert "lower(team_member_email) = ANY" in query
    assert params == [42, ["member@balizero.com"], 50, 0]


def test_author_door_decides_on_exists_not_on_the_page(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """A2: a page past the author's last row is an empty 200, not a refusal."""
    mock_db_conn.fetchrow.return_value = {"assigned_to": OWNER, "created_by": None}
    mock_db_conn.fetchval.return_value = True
    mock_db_conn.fetch.return_value = []
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42&offset=500")

    assert response.status_code == 200
    assert response.json()["items"] == []


def test_outside_member_is_refused_for_a_client_at_any_offset(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """Rows 8/9: an outsider with no author rows gets the fixed refusal."""
    mock_db_conn.fetchrow.return_value = {"assigned_to": OWNER, "created_by": None}
    mock_db_conn.fetchval.return_value = False  # author predicate matched nothing
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42&offset=500")

    assert response.status_code == 403
    assert response.json() == {"detail": REFUSED}
    probe_sql, *probe_params = mock_db_conn.fetchval.await_args.args
    assert "lower(team_member_email) = ANY" in probe_sql
    assert probe_params[-1] == ["member@balizero.com"]
    assert "Client asked for renewal timing" not in response.text
    mock_db_conn.fetch.assert_not_awaited()


def test_rows_with_a_phone_as_author_are_refused(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """A1 guilty: on today's rows team_member_email holds a PHONE NUMBER, never an
    e-mail, so lower(team_member_email) = ANY(peers) matches nothing: 403."""
    mock_db_conn.fetchrow.return_value = {"assigned_to": OWNER, "created_by": None}
    mock_db_conn.fetchval.return_value = False  # the double only returns author matches
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42")

    assert response.status_code == 403
    assert response.json() == {"detail": REFUSED}
    probe_sql, *probe_params = mock_db_conn.fetchval.await_args.args
    assert "lower(team_member_email) = ANY" in probe_sql
    assert all("+" not in peer for peer in probe_params[-1])
    mock_db_conn.fetch.assert_not_awaited()


def test_outside_member_practice_timeline_is_refused(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """Row 13: sees the practice but is outside its client and authored no row."""
    mock_db_conn.fetchval.side_effect = [True, False]  # visible; no author row
    mock_db_conn.fetchrow.return_value = {
        "assigned_to": OWNER,
        "created_by": None,
        "client_id": 42,
    }
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?practice_id=88")

    assert response.status_code == 403
    assert response.json() == {"detail": REFUSED}
    mock_db_conn.fetch.assert_not_awaited()


def test_practice_without_client_refuses_a_non_admin(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """Row 14: without a client only an admin or the row's author keeps the text."""
    mock_db_conn.fetchval.side_effect = [True, False]
    mock_db_conn.fetchrow.return_value = {
        "assigned_to": None,
        "created_by": None,
        "client_id": None,
    }
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?practice_id=88")

    assert response.status_code == 403
    assert response.json() == {"detail": REFUSED}
    mock_db_conn.fetch.assert_not_awaited()


def test_client_practice_mismatch_refuses_a_follower_of_one_client(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """Row 16: following only one of the two clients is not enough."""
    mock_db_conn.fetchval.side_effect = [True, False]  # visible; no author row
    mock_db_conn.fetchrow.side_effect = [
        {"assigned_to": "member@balizero.com", "created_by": None},  # client 42: follows
        {"assigned_to": OWNER, "created_by": None, "client_id": 43},  # practice 88 -> 43
    ]
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42&practice_id=88")

    assert response.status_code == 403
    assert response.json() == {"detail": REFUSED}
    mock_db_conn.fetch.assert_not_awaited()


@pytest.mark.parametrize(
    "case",
    ["missing", "soft-deleted"],
    ids=["missing", "soft-deleted"],
)
def test_missing_or_soft_deleted_client_matches_a_forbidden_one(
    case: str,
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """Row 9: no existence oracle — missing, deleted and forbidden answer the same."""
    assert case in ("missing", "soft-deleted")  # one double: the lookup filters deleted_at
    mock_db_conn.fetchval.return_value = False
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42")

    assert response.status_code == 403
    assert response.json() == {"detail": REFUSED}
    owner_sql = mock_db_conn.fetchrow.await_args.args[0]
    assert "deleted_at IS NULL" in owner_sql


@pytest.mark.parametrize(
    "identity",
    [
        {"email": "portal@example.test", "role": "client"},
        {"email": "partner@example.test", "role": "partner"},
        {"email": "wa-mirror-internal@balizero.com", "role": "internal"},
        {"email": "probe@example.test", "role": "monitoring"},
        {"email": "svc-key@example.test", "role": "user"},
        {"email": "", "role": "public"},
    ],
    ids=["client", "partner", "internal-key", "monitoring", "api-key", "public"],
)
def test_machine_and_portal_identities_are_refused(
    identity: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """Row 5: not an admin and not a human team member — no pool, no author door."""
    client = make_client(identity, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42")

    assert response.status_code == 403
    assert response.json() == {"detail": REFUSED}
    mock_db_conn.fetch.assert_not_awaited()
    mock_db_conn.fetchrow.assert_not_awaited()
    mock_db_conn.fetchval.assert_not_awaited()


def test_admin_by_email_skips_owner_lookups(
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """admin@example.test is a CRM_EXTRA_ADMIN_EMAILS entry (see backend conftest)."""
    admin_by_email = {"email": "admin@example.test", "role": "team"}
    mock_db_conn.fetch.return_value = [message_row()]
    client = make_client(admin_by_email, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42")

    assert response.status_code == 200
    mock_db_conn.fetchrow.assert_not_awaited()
    mock_db_conn.fetchval.assert_not_awaited()


def test_admin_with_practice_skips_owner_lookups(
    admin_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    mock_db_conn.fetchval.return_value = True
    mock_db_conn.fetch.return_value = [message_row()]
    client = make_client(admin_user, mock_db_pool)

    response = client.get("/api/wa/messages?practice_id=88")

    assert response.status_code == 200
    mock_db_conn.fetchrow.assert_not_awaited()


def test_operator_admin_key_reads_without_owner_lookups(
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """The operator admin key (role=admin) is the admin door, not a service."""
    operator_key = {"id": "machine-admin", "email": "admin@internal", "role": "admin"}
    mock_db_conn.fetch.return_value = [message_row()]
    client = make_client(operator_key, mock_db_pool)

    response = client.get("/api/wa/messages?client_id=42")

    assert response.status_code == 200
    mock_db_conn.fetchrow.assert_not_awaited()
    mock_db_conn.fetchval.assert_not_awaited()


def test_practice_rows_of_another_client_never_appear(
    member_user: dict[str, str],
    mock_db_pool: MagicMock,
    mock_db_conn: AsyncMock,
) -> None:
    """A3: a follower of the practice's client keeps only that client's rows."""
    mock_db_conn.fetchval.return_value = True
    mock_db_conn.fetchrow.return_value = {
        "assigned_to": "member@balizero.com",
        "created_by": None,
        "client_id": 42,
    }
    rows = [
        message_row(id=1, client_id=42),
        message_row(id=2, client_id=999),
        message_row(id=3, client_id=None),
    ]

    def _fetch(sql: str, *params: object) -> list[dict[str, object]]:
        practice_client = params[1]  # the A3 predicate bound after practice_id
        return [r for r in rows if r["client_id"] is None or r["client_id"] == practice_client]

    mock_db_conn.fetch.side_effect = _fetch
    client = make_client(member_user, mock_db_pool)

    response = client.get("/api/wa/messages?practice_id=88")

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [1, 3]
    query, *params = mock_db_conn.fetch.await_args.args
    assert "(client_id IS NULL OR client_id = $" in query
    assert 42 in params


def test_wa_mirror_router_registered_in_manifest_and_runtime() -> None:
    from backend.app.setup.router_manifest import ROUTER_MANIFEST
    from backend.app.setup.router_registration import include_light_routers, include_routers

    entries = [entry for entry in ROUTER_MANIFEST if entry.name == "wa_mirror_messages"]
    assert len(entries) == 1
    assert entries[0].process_groups == frozenset({"api"})

    full = FastAPI()
    include_routers(full)
    assert any(route.path == "/api/wa/messages" for route in iter_leaf_routes(full))

    light = FastAPI()
    include_light_routers(light)
    assert any(route.path == "/api/wa/messages" for route in iter_leaf_routes(light))
