import hashlib
import logging
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from backend.services.portal.invite_service import _SIBLING_REDEEMED_SQL, InviteService
from backend.services.portal.portal_profile_service import PLACEHOLDER_PIN_HASH

# A pin_hash that is NOT the placeholder: a client who really completed
# registration once. The distinction between this and PLACEHOLDER_PIN_HASH is
# the whole point of the guard below.
REAL_PIN_HASH = "$2b$12$abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123"


def _state(linked: dict | None = None, holder: int | None = None) -> dict:
    """The one row the registration-state statement returns: the login linked
    to the client (all NULL when none) and another login holding the address."""
    linked = linked or {}
    return {
        "linked_id": linked.get("id"),
        "linked_active": linked.get("active"),
        "linked_pin_hash": linked.get("pin_hash"),
        "linked_role": linked.get("role"),
        "holder_id": holder,
    }


class AcquireContext:
    def __init__(self, conn: "FakeConnection") -> None:
        self.conn = conn

    async def __aenter__(self) -> "FakeConnection":
        return self.conn

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None


class FakePool:
    def __init__(self, conn: "FakeConnection") -> None:
        self.conn = conn

    def acquire(self) -> AcquireContext:
        return AcquireContext(self.conn)


class FakeConnection:
    def __init__(
        self,
        fetchrow_results: list[dict | None] | None = None,
        fetch_results: list[dict] | None = None,
        fetchval_results: list[object] | None = None,
    ) -> None:
        self.fetchrow_results = list(fetchrow_results or [])
        self.fetch_results = fetch_results or []
        self.fetchval_results = list(fetchval_results or [])
        self.fetchrow_calls: list[tuple[str, tuple]] = []
        self.execute_calls: list[tuple[str, tuple]] = []
        self.fetch_calls: list[tuple[str, tuple]] = []
        self.fetchval_calls: list[tuple[str, tuple]] = []

    async def fetchrow(self, query: str, *args) -> dict | None:
        self.fetchrow_calls.append((query, args))
        return self.fetchrow_results.pop(0)

    async def fetchval(self, query: str, *args) -> object:
        self.fetchval_calls.append((query, args))
        # Default: no row found. Only the email-collision test seeds a value.
        return self.fetchval_results.pop(0) if self.fetchval_results else None

    async def execute(self, query: str, *args) -> str:
        self.execute_calls.append((query, args))
        return "OK"

    async def fetch(self, query: str, *args) -> list[dict]:
        self.fetch_calls.append((query, args))
        return self.fetch_results


@pytest.mark.asyncio
async def test_create_invitation_supersedes_only_other_addresses_and_returns_invite() -> None:
    expires_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    conn = FakeConnectionWithTransaction(
        fetchrow_results=[
            {"id": 7, "full_name": "Client Name", "email": "client@example.com"},
            {"id": 44, "token": "token-abc", "expires_at": expires_at, "created_at": expires_at},
        ],
    )
    service = InviteService(FakePool(conn))

    with (
        patch(
            "backend.services.portal.invite_service.secrets.token_urlsafe",
            return_value="token-abc",
        ),
        patch(
            "backend.services.common.cache._invalidate_cache",
            new=AsyncMock(return_value=1),
        ) as invalidate_cache,
    ):
        result = await service.create_invitation(
            client_id=7,
            email="client@example.com",
            created_by="team@example.com",
        )

    assert result == {
        "invitation_id": 44,
        "client_id": 7,
        "client_name": "Client Name",
        "email": "client@example.com",
        "token": "token-abc",
        "expires_at": expires_at.isoformat(),
        "invite_url": "/portal/register?token=token-abc",
    }
    supersede_query, supersede_args = conn.execute_calls[0]
    assert "SET expires_at = NOW()" in supersede_query
    assert "LOWER(email) <> LOWER($2)" in supersede_query
    assert supersede_args == (7, "client@example.com")
    assert invalidate_cache.await_count == 2


@pytest.mark.asyncio
async def test_create_invitation_rejects_missing_client() -> None:
    service = InviteService(FakePool(FakeConnectionWithTransaction(fetchrow_results=[None])))

    with pytest.raises(ValueError, match="Client with ID 404 not found"):
        await service.create_invitation(
            client_id=404,
            email="missing@example.com",
            created_by="team@example.com",
        )


@pytest.mark.asyncio
async def test_validate_token_returns_valid_invitation_details() -> None:
    expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
    conn = FakeConnection(
        fetchrow_results=[
            {
                "id": 4,
                "client_id": 7,
                "email": "client@example.com",
                "expires_at": expires_at,
                "used_at": None,
                "client_name": "Client Name",
                "client_email": "client@example.com",
            },
            _state(),
        ]
    )
    service = InviteService(FakePool(conn))

    result = await service.validate_token("token")

    assert result == {
        "valid": True,
        "invitation_id": 4,
        "client_id": 7,
        "client_name": "Client Name",
        "email": "client@example.com",
    }
    assert conn.fetchrow_calls[1][1] == (7, "client@example.com")
    assert conn.fetchval_calls == []


@pytest.mark.asyncio
async def test_validate_token_reports_used_and_expired_states() -> None:
    now = datetime.now(timezone.utc)
    service = InviteService(
        FakePool(
            FakeConnection(
                fetchrow_results=[
                    {
                        "id": 4,
                        "client_id": 7,
                        "email": "client@example.com",
                        "expires_at": now + timedelta(hours=1),
                        "used_at": now,
                        "client_name": "Client Name",
                        "client_email": "client@example.com",
                    },
                    _state(),
                    {
                        "id": 5,
                        "client_id": 8,
                        "email": "expired@example.com",
                        "expires_at": now - timedelta(seconds=1),
                        "used_at": None,
                        "client_name": "Expired Client",
                        "client_email": "expired@example.com",
                    },
                    _state(),
                ]
            )
        )
    )

    assert await service.validate_token("used-token") == {
        "error": "already_used",
        "message": "This invitation has already been used",
    }
    assert await service.validate_token("expired-token") == {
        "error": "expired",
        "message": "This invitation has expired",
    }


@pytest.mark.asyncio
async def test_complete_registration_rejects_invalid_pin_before_db_access() -> None:
    conn = FakeConnection()
    service = InviteService(FakePool(conn))

    with pytest.raises(ValueError, match="PIN must be 4-6 digits"):
        await service.complete_registration(token="token", pin="12ab")

    assert conn.fetchrow_calls == []


@pytest.mark.asyncio
async def test_get_client_invitations_maps_statuses() -> None:
    now = datetime.now(timezone.utc)
    conn = FakeConnection(
        fetch_results=[
            {
                "id": 1,
                "email": "used@example.com",
                "expires_at": now + timedelta(hours=1),
                "used_at": now,
                "created_by": "team@example.com",
                "created_at": now,
            },
            {
                "id": 2,
                "email": "expired@example.com",
                "expires_at": now - timedelta(hours=1),
                "used_at": None,
                "created_by": "team@example.com",
                "created_at": now,
            },
            {
                "id": 3,
                "email": "pending@example.com",
                "expires_at": now + timedelta(hours=1),
                "used_at": None,
                "created_by": "team@example.com",
                "created_at": now,
            },
        ]
    )
    service = InviteService(FakePool(conn))

    invitations = await service.get_client_invitations(7)

    assert [invite["status"] for invite in invitations] == ["used", "expired", "pending"]
    assert conn.fetch_calls[0][1] == (7,)


# ---------------------------------------------------------------------------
# P0 account-takeover fix (2026-08-23, SPEC-p0-invite.md "PR A").
#
# A2: complete_registration must never let an invitation function as a
#     password reset on an ALREADY-ACTIVE portal account. Re-onboarding an
#     INACTIVE account (the legitimate re-invite flow) stays allowed.
# A4: an archived client (clients.deleted_at IS NOT NULL) can't be
#     (re-)invited, and an invitation JOIN can't resolve to an archived
#     client's row. FakeConnection doesn't enforce SQL semantics — it
#     returns whatever is queued regardless of query text — so these tests
#     assert on the captured query text itself; a behavioral-only test
#     (e.g. "returns None -> raises") wouldn't discriminate the fix, since
#     the pre-fix query also raises on a genuinely-missing client. Removing
#     "AND deleted_at IS NULL" (or "AND c.deleted_at IS NULL" on the JOIN)
#     makes these fail while leaving every other test in this file green.
# ---------------------------------------------------------------------------


class _NoopTransaction:
    """No-op async context manager standing in for asyncpg's real transaction."""

    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        return False


class FakeConnectionWithTransaction(FakeConnection):
    """FakeConnection + a working `.transaction()` for complete_registration,
    which runs its body inside `async with conn.transaction():`."""

    def transaction(self) -> _NoopTransaction:
        return _NoopTransaction()


@pytest.mark.asyncio
async def test_create_invitation_excludes_archived_clients_by_query() -> None:
    conn = FakeConnectionWithTransaction(fetchrow_results=[None])
    service = InviteService(FakePool(conn))

    with pytest.raises(ValueError, match="Client with ID 501 not found"):
        await service.create_invitation(
            client_id=501,
            email="archived@example.com",
            created_by="team@example.com",
        )

    query, args = conn.fetchrow_calls[0]
    assert "deleted_at IS NULL" in query
    assert args == (501,)


@pytest.mark.asyncio
async def test_resend_invitation_excludes_archived_clients_by_query() -> None:
    conn = FakeConnection(fetchrow_results=[None])
    service = InviteService(FakePool(conn))

    with pytest.raises(ValueError, match="Client not found or has no email"):
        await service.resend_invitation(client_id=501, created_by="team@example.com")

    query, args = conn.fetchrow_calls[0]
    assert "deleted_at IS NULL" in query
    assert args == (501,)


@pytest.mark.asyncio
async def test_complete_registration_join_excludes_archived_clients_by_query() -> None:
    """A4 — the invitation JOIN must not resolve to an archived client's row
    (invite created before the client was archived; token still exists but
    must no longer function)."""
    conn = FakeConnectionWithTransaction(fetchrow_results=[None])
    service = InviteService(FakePool(conn))

    with pytest.raises(ValueError, match="Invalid invitation token"):
        await service.complete_registration(token="tok-archived", pin="1234")

    query, args = conn.fetchrow_calls[0]
    assert "c.deleted_at IS NULL" in query
    # $1 is the digest, $2 the raw token for rows written before hashing
    # landed (authz F1); the archived-client guard is unaffected by either.
    assert args == (
        hashlib.sha256(b"tok-archived").hexdigest(),
        "tok-archived",
    )


@pytest.mark.asyncio
async def test_complete_registration_rejects_active_existing_account() -> None:
    """A2 GUILT — consuming an invitation must never reset the PIN of an
    ACTIVE account. This is the exact chain step (#3 in SPEC-p0-invite.md)
    that turned a leaked invite link into a full account takeover."""
    now = datetime.now(timezone.utc)
    conn = FakeConnectionWithTransaction(
        fetchrow_results=[
            {
                "id": 9,
                "client_id": 7,
                "email": "victim@example.com",
                "expires_at": now + timedelta(hours=1),
                "used_at": None,
                "client_name": "Client Name",
                "client_email": "victim@example.com",
            },
            _state({"id": 55, "active": True, "pin_hash": REAL_PIN_HASH}),
        ]
    )
    service = InviteService(FakePool(conn))

    with pytest.raises(ValueError, match="already has an active portal account"):
        await service.complete_registration(token="tok", pin="1234")

    # The guard must trip BEFORE any mutation — no UPDATE/INSERT at all.
    assert conn.execute_calls == []


@pytest.mark.asyncio
async def test_complete_registration_reactivates_inactive_existing_account() -> None:
    """A2 INNOCENCE — re-onboarding an INACTIVE account (the legitimate
    re-invite flow) must keep working. Same fixture shape as the GUILT test
    above except `active: False` — this is what makes the guilt test a real
    discriminator rather than "any existing_user rejects"."""
    now = datetime.now(timezone.utc)
    conn = FakeConnectionWithTransaction(
        fetchrow_results=[
            {
                "id": 9,
                "client_id": 7,
                "email": "client@example.com",
                "expires_at": now + timedelta(hours=1),
                "used_at": None,
                "client_name": "Client Name",
                "client_email": "client@example.com",
            },
            _state({"id": 55, "active": False, "pin_hash": REAL_PIN_HASH}),
        ]
    )
    service = InviteService(FakePool(conn))

    with patch(
        "backend.services.common.cache._invalidate_cache",
        new=AsyncMock(return_value=1),
    ):
        result = await service.complete_registration(token="tok", pin="1234")

    assert result == {
        "success": True,
        "user_id": 55,
        "client_id": 7,
        "email": "client@example.com",
        "name": "Client Name",
    }
    # 4 mutations: reactivate the team_member row, mark the invitation used,
    # retire its live siblings, seed default client_preferences.
    assert len(conn.execute_calls) == 4
    update_query, update_args = conn.execute_calls[0]
    assert "SET pin_hash = $1," in update_query
    assert "active = true" in update_query
    assert "portal_access = true" in update_query
    assert update_args[1] == 55


@pytest.mark.asyncio
async def test_complete_registration_allows_placeholder_active_account() -> None:
    """A2 REGRESSION — the ordinary first-time registration must succeed.

    `create_client` calls `ensure_portal_profile` (crm_clients.py:736), which
    provisions EVERY CRM client into `team_members` as `active=true` carrying
    PLACEHOLDER_PIN_HASH. An earlier revision of this guard refused on the
    `active` flag alone, which would have rejected essentially every real
    client's first invite completion while still letting a takeover through on
    any inactive row — a self-DoS of the flow the guard exists to protect.

    Found by an adversarial review of the patch, not by the patch's own tests:
    the two tests above BOTH pass under the broken guard, because neither
    fixture carried a placeholder PIN. That is the gap this test closes."""
    now = datetime.now(timezone.utc)
    conn = FakeConnectionWithTransaction(
        fetchrow_results=[
            {
                "id": 9,
                "client_id": 7,
                "email": "client@example.com",
                "expires_at": now + timedelta(hours=1),
                "used_at": None,
                "client_name": "Client Name",
                "client_email": "client@example.com",
            },
            # active=True AND never registered — the provisioned-but-unused row.
            _state({"id": 55, "active": True, "pin_hash": PLACEHOLDER_PIN_HASH}),
        ]
    )
    service = InviteService(FakePool(conn))

    with patch(
        "backend.services.common.cache._invalidate_cache",
        new=AsyncMock(return_value=1),
    ):
        result = await service.complete_registration(token="tok", pin="1234")

    assert result["success"] is True
    assert result["user_id"] == 55
    # The real PIN is written over the placeholder — this IS onboarding.
    update_query, update_args = conn.execute_calls[0]
    assert "SET pin_hash = $1," in update_query
    assert "active = true" in update_query
    assert "portal_access = true" in update_query
    assert update_args[1] == 55


# =============================================================================
# F1 (2026-09-11 portal↔CRM bridge audit) — the login identity is
# `team_members.email`, and this branch never wrote it. A consultant who
# changed `clients.email` and re-invited produced a client who could complete
# registration through the NEW address and then could not sign in with it:
# `auth.py` matches `team_members.email` only, which still held the old one.
# Nothing surfaced the failure to either side.
# =============================================================================


@pytest.mark.asyncio
async def test_complete_registration_moves_the_login_email_to_the_invited_address() -> None:
    """Guilt-proof: drop `email = COALESCE($3, email)` from the UPDATE and
    this fails — which is exactly the state production was in."""
    now = datetime.now(timezone.utc)
    conn = FakeConnectionWithTransaction(
        fetchrow_results=[
            {
                "id": 9,
                "client_id": 7,
                # the invitation went to the NEW address
                "email": "new-address@example.com",
                "expires_at": now + timedelta(hours=1),
                "used_at": None,
                "client_name": "Client Name",
                "client_email": "new-address@example.com",
            },
            # the provisioned row still carries the OLD login email
            _state({"id": 55, "active": True, "pin_hash": PLACEHOLDER_PIN_HASH}),
        ]
    )
    service = InviteService(FakePool(conn))

    with patch(
        "backend.services.common.cache._invalidate_cache",
        new=AsyncMock(return_value=1),
    ):
        result = await service.complete_registration(token="tok", pin="1234")

    assert result["success"] is True
    update_query, update_args = conn.execute_calls[0]
    assert "email = COALESCE($3, email)" in update_query
    assert update_args[2] == "new-address@example.com"
    # and the collision check ran against that same address, every login but
    # the linked one counting as another
    state_query, state_args = conn.fetchrow_calls[1]
    assert "LOWER(email) = LOWER($2)" in state_query
    assert "id IS DISTINCT FROM l.id" in state_query
    assert state_args == (7, "new-address@example.com")


@pytest.mark.asyncio
async def test_complete_registration_refuses_when_another_account_holds_the_email() -> None:
    """`team_members.email` is UNIQUE. A different row already holding the
    invited address is a real identity collision — refuse and say so, rather
    than let the UPDATE blow up as an opaque 500 or, worse, move a login that
    belongs to somebody else."""
    now = datetime.now(timezone.utc)
    conn = FakeConnectionWithTransaction(
        fetchrow_results=[
            {
                "id": 9,
                "client_id": 7,
                "email": "taken@example.com",
                "expires_at": now + timedelta(hours=1),
                "used_at": None,
                "client_name": "Client Name",
                "client_email": "taken@example.com",
            },
            # some OTHER team_members row already uses taken@example.com
            _state({"id": 55, "active": True, "pin_hash": PLACEHOLDER_PIN_HASH}, holder=999),
        ],
    )
    service = InviteService(FakePool(conn))

    with pytest.raises(ValueError, match="Another account already uses this email"):
        await service.complete_registration(token="tok", pin="1234")

    # Nothing was written — not the PIN, not the invitation's used_at.
    assert conn.execute_calls == []


@pytest.mark.asyncio
async def test_existing_account_lookup_is_deterministic_without_role_filter() -> None:
    """`team_members` mixes staff and client-portal logins in one table, so a
    stray row sharing `linked_client_id` could decide whether a client may
    register. The fix is ORDERING, not filtering: `email` is UNIQUE NOT NULL
    (synthetic_gate_schema.sql:62), so a role filter that hides the existing row
    sends the flow into INSERT and straight into a unique violation."""
    now = datetime.now(timezone.utc)
    conn = FakeConnectionWithTransaction(
        fetchrow_results=[
            {
                "id": 9,
                "client_id": 7,
                "email": "client@example.com",
                "expires_at": now + timedelta(hours=1),
                "used_at": None,
                "client_name": "Client Name",
                "client_email": "client@example.com",
            },
            _state(),
            {"id": 77},
        ]
    )
    service = InviteService(FakePool(conn))

    with patch(
        "backend.services.common.cache._invalidate_cache",
        new=AsyncMock(return_value=1),
    ):
        await service.complete_registration(token="tok", pin="1234")

    lookup_query = conn.fetchrow_calls[1][0]
    assert "FROM team_members" in lookup_query
    assert "pin_hash" in lookup_query
    # The lookup must NOT filter by role. `linked_client_id` is what makes a row
    # the client's portal login; filtering on role would miss a row carrying a
    # different one, fall through to the INSERT branch, and hit
    # `team_members.email UNIQUE` — a 500 on a path that works today.
    assert "role = 'client'" not in lookup_query.replace("(role = 'client') DESC", "")
    # ...but it must be deterministic: a client row wins when several share the link.
    assert "ORDER BY (role = 'client') DESC, created_at, id" in lookup_query


@pytest.mark.asyncio
async def test_validate_token_excludes_archived_clients() -> None:
    """A4 completeness — `validate_token` is the PUBLIC read half of the same
    invariant the minting paths enforce. Leaving it unfiltered let an archived
    client's outstanding token still resolve, disclosing full_name/email/
    client_id to whoever held the link before failing confusingly at complete."""
    conn = FakeConnection(fetchrow_results=[None, _state()])
    service = InviteService(FakePool(conn))

    assert await service.validate_token("tok-archived") is None

    query, args = conn.fetchrow_calls[0]
    assert "JOIN clients c ON c.id = i.client_id AND c.deleted_at IS NULL" in query
    assert args == (
        hashlib.sha256(b"tok-archived").hexdigest(),
        "tok-archived",
    )
    # The registration state still runs, with nothing to look up.
    assert conn.fetchrow_calls[1][1] == (None, None)


# ---------------------------------------------------------------------------
# authz F1 — the invitation token is a credential, and is hashed at rest
# ---------------------------------------------------------------------------

_RAW = "token-abc"
_DIGEST = hashlib.sha256(_RAW.encode("utf-8")).hexdigest()


@pytest.mark.asyncio
async def test_create_invitation_stores_the_digest_and_mails_the_raw_token() -> None:
    """GUILT: the row must never hold a redeemable token.

    `client_invitations.token` used to hold `secrets.token_urlsafe(64)` in
    the clear — an unused, unexpired row was a live 72h registration
    credential for anyone who could read the table (portal audit, authz F1).
    The client still receives the RAW token: only the stored copy changes.
    """
    expires_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    conn = FakeConnectionWithTransaction(
        fetchrow_results=[
            {"id": 7, "full_name": "Client Name", "email": "client@example.com"},
            {"id": 44, "expires_at": expires_at, "created_at": expires_at},
        ],
    )
    service = InviteService(FakePool(conn))

    with (
        patch(
            "backend.services.portal.invite_service.secrets.token_urlsafe",
            return_value=_RAW,
        ),
        patch(
            "backend.services.common.cache._invalidate_cache",
            new=AsyncMock(return_value=1),
        ),
    ):
        result = await service.create_invitation(
            client_id=7,
            email="client@example.com",
            created_by="team@example.com",
        )

    insert_query, insert_args = conn.fetchrow_calls[-1]
    assert "INSERT INTO client_invitations" in insert_query
    assert _DIGEST in insert_args, "the stored token must be the sha256 digest"
    assert _RAW not in insert_args, "the raw token must never reach the database"

    # What the client receives is unchanged — otherwise the link would not work.
    assert result["token"] == _RAW
    assert result["invite_url"] == f"/portal/register?token={_RAW}"


@pytest.mark.asyncio
async def test_validate_token_matches_on_the_digest() -> None:
    conn = FakeConnection(fetchrow_results=[None, _state()])
    service = InviteService(FakePool(conn))

    assert await service.validate_token(_RAW) is None

    query, args = conn.fetchrow_calls[0]
    assert args[0] == _DIGEST
    assert "i.token = $1" in query


@pytest.mark.asyncio
async def test_complete_registration_matches_on_the_digest() -> None:
    conn = FakeConnection(fetchrow_results=[None])

    class _Tx:
        async def __aenter__(self) -> None:
            return None

        async def __aexit__(self, *_: object) -> None:
            return None

    conn.transaction = lambda: _Tx()  # type: ignore[attr-defined]
    service = InviteService(FakePool(conn))

    with (
        pytest.raises(ValueError, match="Invalid invitation token"),
        patch(
            "backend.services.common.cache._invalidate_cache",
            new=AsyncMock(return_value=1),
        ),
    ):
        await service.complete_registration(token=_RAW, pin="1234")

    _query, args = conn.fetchrow_calls[0]
    assert args[0] == _DIGEST


def test_a_stored_digest_cannot_be_replayed_as_a_token() -> None:
    """GUILT: the legacy plaintext branch must not re-open the hole.

    Both read paths still accept a plaintext row, because rows written
    before this change hold one. Without the shape guard, an attacker who
    read the table could submit the STORED digest as their token and the
    plaintext branch would match it — the table would be a credential
    store again. The predicate therefore excludes rows whose token already
    looks like a digest; migration 310 rewrites the rest.
    """
    from backend.services.portal.invite_service import (
        _HASHED_TOKEN_RE,
        _LEGACY_PLAINTEXT_PREDICATE,
    )

    assert _HASHED_TOKEN_RE == "^[0-9a-f]{64}$"
    assert f"i.token !~ '{_HASHED_TOKEN_RE}'" in _LEGACY_PLAINTEXT_PREDICATE
    assert "i.token = $2" in _LEGACY_PLAINTEXT_PREDICATE


@pytest.mark.asyncio
async def test_complete_registration_retires_the_live_siblings_of_the_redeemed_invitation() -> None:
    """Same-address re-invites stay live side by side (a resend no longer
    kills the link already in the inbox), so redeeming one must retire the
    rest — otherwise every older mail would stay a registration credential
    after the client is in."""
    now = datetime.now(timezone.utc)
    conn = FakeConnectionWithTransaction(
        fetchrow_results=[
            {
                "id": 9,
                "client_id": 7,
                "email": "client@example.com",
                "expires_at": now + timedelta(hours=1),
                "used_at": None,
                "client_name": "Client Name",
                "client_email": "client@example.com",
            },
            _state({"id": 55, "active": True, "pin_hash": PLACEHOLDER_PIN_HASH}),
        ]
    )
    service = InviteService(FakePool(conn))

    with patch(
        "backend.services.common.cache._invalidate_cache",
        new=AsyncMock(return_value=1),
    ):
        await service.complete_registration(token="tok", pin="1234")

    retire = [
        (query, args)
        for query, args in conn.execute_calls
        if "UPDATE client_invitations" in query and "id <> $2" in query
    ]
    assert len(retire) == 1
    retire_query, retire_args = retire[0]
    assert "SET expires_at = NOW()" in retire_query
    assert "used_at IS NULL" in retire_query
    # A sibling mid-redemption in another transaction must be skipped, not
    # waited on: waiting deadlocks against that transaction's `clients` lock.
    assert "FOR UPDATE SKIP LOCKED" in retire_query
    assert retire_args == (7, 9)
    mark_used = next(i for i, (q, _) in enumerate(conn.execute_calls) if "SET used_at = NOW()" in q)
    assert conn.execute_calls.index(retire[0]) > mark_used


_LIVE_LOGIN = {"id": 55, "active": True, "pin_hash": REAL_PIN_HASH, "role": "client"}
_STAFF_LOGIN = {**_LIVE_LOGIN, "role": "group_staff"}
#: Refusals the link holder must not be able to tell from an unknown link.
_SENSITIVE = ("email_in_use", "not_registrable")
_REGISTRATION_CASES = [
    # (invitation address, login row linked to the client, row already holding
    #  the address, the refusal registration raises or None when it succeeds)
    ("Client@Example.com", None, None, None),
    ("Client@Example.com", None, 77, "email_in_use"),
    (None, None, None, "address_changed"),
    ("   ", None, None, "address_changed"),
    ("Client@Example.com", _STAFF_LOGIN, None, "not_registrable"),
    ("Client@Example.com", _LIVE_LOGIN, None, "already_registered"),
    ("Client@Example.com", _LIVE_LOGIN, 77, "already_registered"),
    ("Client@Example.com", {**_LIVE_LOGIN, "active": False}, None, None),
    ("Client@Example.com", {**_LIVE_LOGIN, "pin_hash": PLACEHOLDER_PIN_HASH}, None, None),
    ("Client@Example.com", {**_LIVE_LOGIN, "pin_hash": PLACEHOLDER_PIN_HASH}, 77, "email_in_use"),
    (None, {**_LIVE_LOGIN, "pin_hash": PLACEHOLDER_PIN_HASH}, None, "address_changed"),
]


def _open_invitation(email: str | None, **changes: object) -> dict:
    row = {
        "id": 9,
        "client_id": 7,
        "email": email,
        "client_email": email,
        "expires_at": datetime.now(timezone.utc) + timedelta(hours=1),
        "used_at": None,
        "client_name": "Client Name",
    }
    row.update(changes)
    return row


async def _validate(invitation: dict | None, state: dict) -> tuple[object, FakeConnection]:
    conn = FakeConnection(fetchrow_results=[invitation, state])
    return await InviteService(FakePool(conn)).validate_token("tok"), conn


@pytest.mark.parametrize(("email", "linked", "holder", "code"), _REGISTRATION_CASES)
@pytest.mark.asyncio
async def test_an_invitation_is_valid_exactly_when_its_registration_would_succeed(
    email: str | None, linked: dict | None, holder: int | None, code: str | None
) -> None:
    validated, validate_conn = await _validate(_open_invitation(email), _state(linked, holder))

    register_conn = FakeConnectionWithTransaction(
        fetchrow_results=[_open_invitation(email), _state(linked, holder), {"id": 56}],
    )
    service = InviteService(FakePool(register_conn))
    with patch(
        "backend.services.common.cache._invalidate_cache",
        new=AsyncMock(return_value=1),
    ):
        if code is None:
            assert (await service.complete_registration(token="tok", pin="1234"))["success"]
            assert validated["valid"] is True
        else:
            with pytest.raises(ValueError) as refused:
                await service.complete_registration(token="tok", pin="1234")
            if code == "address_changed":
                # An address that is not the client's on record (a blank one
                # included) is answered as an expired link at both doors.
                assert validated == {"error": "expired", "message": "This invitation has expired"}
                assert str(refused.value) == "Invitation expired"
            elif code in _SENSITIVE:
                # The token holder is not authenticated: another login holding
                # the address, or a staff login, is not theirs to learn, so the
                # answer is the one an unknown link gets.
                unknown, _ = await _validate(None, _state())
                assert validated is None
                assert validated == unknown
            else:
                assert validated == {"error": code, "message": str(refused.value)}
            assert register_conn.execute_calls == []

    # Both doors read the registration state with one statement and one set of values;
    # registration refuses an address not on record before it reads that state.
    if code != "address_changed":
        assert validate_conn.fetchrow_calls[1] == register_conn.fetchrow_calls[1]
    assert validate_conn.fetchval_calls == []
    # Registration alone asks whether a sibling was redeemed while it waited for its
    # locks: a sibling redeemed earlier is already retired, which both doors read.
    asked = [query for query, _ in register_conn.fetchval_calls]
    assert asked == ([_SIBLING_REDEEMED_SQL] if code is None else [])


@pytest.mark.parametrize(("email", "linked", "holder", "code"), _REGISTRATION_CASES)
@pytest.mark.asyncio
async def test_the_public_invitation_answer_names_no_other_account_or_staff_login(
    email: str | None, linked: dict | None, holder: int | None, code: str | None
) -> None:
    validated, _ = await _validate(_open_invitation(email), _state(linked, holder))

    if code in _SENSITIVE:
        assert validated is None
        return
    assert validated.get("error") not in _SENSITIVE
    words = " ".join(str(value) for value in validated.values()).lower()
    for disclosure in ("another account", "already uses", "cannot be registered", "staff"):
        assert disclosure not in words


def _invitation_for(spec: tuple[str | None, tuple[str, ...]] | None) -> dict | None:
    """The invitation row of one case, built when the test runs: an expiry read
    at collection ages while the suite runs, and the open case would expire."""
    if spec is None:
        return None
    email, flags = spec
    now = datetime.now(timezone.utc)
    changes: dict[str, object] = {}
    if "used" in flags:
        changes["used_at"] = now
    if "expired" in flags:
        changes["expires_at"] = now - timedelta(seconds=1)
    return _open_invitation(email, **changes)


def _every_outcome() -> list:
    cases = [
        pytest.param(None, _state(), "invalid_token", id="unknown"),
        pytest.param(("a@example.test", ("used",)), _state(), "already_used", id="used"),
        pytest.param(("a@example.test", ("expired",)), _state(), "expired", id="expired"),
        pytest.param(
            ("a@example.test", ("used", "expired")),
            _state(),
            "already_used",
            id="used-and-expired",
        ),
        pytest.param(
            ("a@example.test", ("used",)),
            _state(_STAFF_LOGIN),
            "already_used",
            id="staff-and-used",
        ),
        pytest.param(
            ("a@example.test", ("expired",)),
            _state(None, 77),
            "expired",
            id="held-and-expired",
        ),
    ]
    for number, (email, linked, holder, code) in enumerate(_REGISTRATION_CASES):
        cases.append(
            pytest.param((email, ()), _state(linked, holder), code or "valid", id=f"case{number}")
        )
    return cases


@pytest.mark.parametrize(("invitation_spec", "state", "outcome"), _every_outcome())
@pytest.mark.asyncio
async def test_every_token_costs_the_same_two_statements(
    invitation_spec: tuple | None, state: dict, outcome: str
) -> None:
    """Query work must not tell the outcomes apart: an unknown link, a used or
    an expired one, a refusal and a registrable invitation all run the token
    lookup and then the registration state, and nothing else."""
    invitation = _invitation_for(invitation_spec)
    answer, conn = await _validate(invitation, state)

    assert [q.split("FROM", 1)[1].split()[0] for q, _ in conn.fetchrow_calls] == [
        "client_invitations",
        "(SELECT",
    ]
    assert conn.fetchval_calls == conn.fetch_calls == conn.execute_calls == []
    if invitation is None:
        assert conn.fetchrow_calls[1][1] == (None, None)
    if outcome in ("already_used", "expired"):
        assert answer["error"] == outcome


@pytest.mark.parametrize(("invitation_spec", "state", "outcome"), _every_outcome())
@pytest.mark.asyncio
async def test_every_outcome_writes_one_log_line_of_one_shape(
    caplog: pytest.LogCaptureFixture, invitation_spec: tuple | None, state: dict, outcome: str
) -> None:
    caplog.set_level(logging.DEBUG)

    await _validate(_invitation_for(invitation_spec), state)

    lines = [r for r in caplog.records if r.name == "backend.services.portal.invite_service"]
    assert len(lines) == 1
    assert lines[0].levelno == logging.INFO
    assert lines[0].msg == "invitation validate: %s %s..."
    assert lines[0].args[0] == outcome
    assert "tok" not in lines[0].getMessage().split(": ", 1)[1].split()[1]
