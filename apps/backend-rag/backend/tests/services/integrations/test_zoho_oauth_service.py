from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlparse

import pytest

from backend.services.integrations.zoho_oauth_service import WrongMailboxError, ZohoOAuthService


class FakeAcquire:
    def __init__(self, connection: FakeConnection) -> None:
        self.connection = connection

    async def __aenter__(self) -> FakeConnection:
        return self.connection

    async def __aexit__(self, *_args: object) -> None:
        return None


class FakePool:
    def __init__(self, connection: FakeConnection) -> None:
        self.connection = connection

    def acquire(self) -> FakeAcquire:
        return FakeAcquire(self.connection)


class FakeConnection:
    def __init__(self, rows: list[dict[str, Any] | None] | None = None) -> None:
        self.rows = rows or []
        self.fetchrow_calls: list[tuple[str, tuple[Any, ...]]] = []
        self.execute_calls: list[tuple[str, tuple[Any, ...]]] = []
        self.value: Any = None

    async def fetchval(self, _sql: str, *_args: Any) -> Any:
        return self.value

    def transaction(self) -> FakeAcquire:
        return FakeAcquire(self)

    async def fetchrow(self, sql: str, *args: Any) -> dict[str, Any] | None:
        self.fetchrow_calls.append((sql, args))
        if self.rows:
            return self.rows.pop(0)
        return None

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        """Every matching row — `disconnect` revokes all of a user's tokens.

        A user can own several rows (reconnecting inserts rather than replaces),
        and the DELETE has always been unconditional across them; revoking only
        the first one an unordered query returned left the rest live at Zoho and
        unrevocable, because the only copy of each token was then deleted.
        """
        self.fetchrow_calls.append((sql, args))
        rows, self.rows = [r for r in self.rows if r is not None], []
        return rows

    async def execute(self, sql: str, *args: Any) -> str:
        self.execute_calls.append((sql, args))
        return "OK"


class FakeResponse:
    def __init__(
        self,
        payload: dict[str, Any],
        *,
        status_code: int = 200,
        content: bytes = b"payload",
    ) -> None:
        self._payload = payload
        self.status_code = status_code
        self.content = content

    def json(self) -> dict[str, Any]:
        return self._payload


class FakeClient:
    def __init__(
        self,
        *,
        post_responses: list[FakeResponse] | None = None,
        get_responses: list[FakeResponse] | None = None,
    ) -> None:
        self.post_responses = post_responses or []
        self.get_responses = get_responses or []
        self.posts: list[dict[str, Any]] = []
        self.gets: list[dict[str, Any]] = []
        self.is_closed = False

    async def post(self, url: str, **kwargs: Any) -> FakeResponse:
        self.posts.append({"url": url, **kwargs})
        if self.post_responses:
            return self.post_responses.pop(0)
        return FakeResponse({"access_token": "new-token"})

    async def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.gets.append({"url": url, **kwargs})
        if self.get_responses:
            return self.get_responses.pop(0)
        return FakeResponse({"data": []})

    async def aclose(self) -> None:
        self.is_closed = True


def make_service(
    connection: FakeConnection | None = None,
    client: FakeClient | None = None,
) -> ZohoOAuthService:
    service = ZohoOAuthService.__new__(ZohoOAuthService)
    service.db_pool = FakePool(connection or FakeConnection())
    service.client_id = "client-id"
    service.client_secret = "client-secret"
    service.redirect_uri = "https://kita.balizero.com/oauth"
    service.accounts_url = "https://accounts.zoho.com"
    service.api_domain = "https://mail.zoho.com"
    service._client = client

    def fake_get_client() -> FakeClient:
        if service._client is None:
            service._client = FakeClient()
        return service._client

    service._get_client = fake_get_client  # type: ignore[method-assign]
    return service


def test_get_authorization_url_includes_scopes_and_state() -> None:
    service = make_service()

    url = service.get_authorization_url("state-123")
    parsed = urlparse(url)
    params = parse_qs(parsed.query)

    assert parsed.scheme == "https"
    assert parsed.path == "/oauth/v2/auth"
    assert params["client_id"] == ["client-id"]
    assert params["response_type"] == ["code"]
    assert params["access_type"] == ["offline"]
    assert params["prompt"] == ["consent"]
    assert params["state"] == ["state-123"]
    for scope in ZohoOAuthService.SCOPES:
        assert scope in params["scope"][0]


def test_get_authorization_url_requires_client_id() -> None:
    service = make_service()
    service.client_id = ""

    with pytest.raises(ValueError, match="ZOHO_CLIENT_ID missing"):
        service.get_authorization_url("state-123")


@pytest.mark.asyncio
async def test_exchange_code_posts_token_form_and_stores_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = FakeClient(
        post_responses=[
            FakeResponse(
                {
                    "access_token": "access-1",
                    "refresh_token": "refresh-1",
                    "expires_in": 1800,
                },
            ),
        ],
    )
    service = make_service(client=client)
    stored: dict[str, Any] = {}

    async def fake_get_account_info(access_token: str) -> dict[str, str]:
        assert access_token == "access-1"
        return {"account_id": "account-1", "email": "zero@example.com"}

    async def fake_store_tokens(**kwargs: Any) -> None:
        stored.update(kwargs)

    monkeypatch.setattr(service, "_get_account_info", fake_get_account_info)
    monkeypatch.setattr(service, "_store_tokens", fake_store_tokens)

    token_data = await service.exchange_code("code-1", "user-1")

    assert token_data["access_token"] == "access-1"
    assert client.posts[0]["url"] == "https://accounts.zoho.com/oauth/v2/token"
    assert client.posts[0]["data"] == {
        "grant_type": "authorization_code",
        "client_id": "client-id",
        "client_secret": "client-secret",
        "redirect_uri": "https://kita.balizero.com/oauth",
        "code": "code-1",
    }
    assert stored == {
        "user_id": "user-1",
        "account_id": "account-1",
        "email_address": "zero@example.com",
        "access_token": "access-1",
        "refresh_token": "refresh-1",
        "expires_in": 1800,
        "scopes": ZohoOAuthService.SCOPES,
    }


@pytest.mark.asyncio
async def test_exchange_code_rejects_oauth_error_payload() -> None:
    client = FakeClient(post_responses=[FakeResponse({"error": "invalid_grant"})])
    service = make_service(client=client)

    with pytest.raises(ValueError, match="OAuth error: invalid_grant"):
        await service.exchange_code("bad-code", "user-1")


@pytest.mark.asyncio
async def test_get_account_info_extracts_primary_email() -> None:
    client = FakeClient(
        get_responses=[
            FakeResponse(
                {
                    "data": [
                        {
                            "accountId": "account-1",
                            "email": [
                                {"isPrimary": False, "mailId": "alias@example.com"},
                                {"isPrimary": True, "mailId": "zero@example.com"},
                            ],
                        },
                    ],
                },
            ),
        ],
    )
    service = make_service(client=client)

    account = await service._get_account_info("access-1")

    assert account == {"account_id": "account-1", "email": "zero@example.com"}
    assert client.gets[0]["headers"] == {"Authorization": "Zoho-oauthtoken access-1"}


@pytest.mark.asyncio
async def test_store_tokens_upserts_expiry_and_scopes() -> None:
    connection = FakeConnection()
    service = make_service(connection=connection)

    await service._store_tokens(
        user_id="user-1",
        account_id="account-1",
        email_address="zero@example.com",
        access_token="access-1",
        refresh_token="refresh-1",
        expires_in=1800,
    )

    sql, args = connection.execute_calls[-1]
    assert "INSERT INTO zoho_email_tokens" in sql
    assert args[:5] == (
        "user-1",
        "account-1",
        "zero@example.com",
        "access-1",
        "refresh-1",
    )
    assert isinstance(args[5], datetime)
    assert args[6] == ZohoOAuthService.SCOPES
    assert args[7] == "https://mail.zoho.com"


@pytest.mark.asyncio
async def test_get_valid_token_returns_current_token_without_refresh() -> None:
    connection = FakeConnection(
        [
            {
                "access_token": "access-1",
                "refresh_token": "refresh-1",
                "token_expires_at": datetime.now(timezone.utc) + timedelta(hours=1),
                "account_id": "account-1",
            },
        ],
    )
    service = make_service(connection=connection)

    assert await service.get_valid_token("user-1") == "access-1"


@pytest.mark.asyncio
async def test_get_valid_token_refreshes_when_expiring(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = FakeConnection(
        [
            {
                "access_token": "old-access",
                "refresh_token": "refresh-1",
                "token_expires_at": datetime.now(timezone.utc) + timedelta(minutes=1),
                "account_id": "account-1",
                "scopes": ["one"],
            },
        ],
    )
    service = make_service(connection=connection)
    refreshed: dict[str, str] = {}

    async def fake_refresh_token(**kwargs: str) -> str:
        refreshed.update(kwargs)
        return "fresh-access"

    monkeypatch.setattr(service, "_refresh_token", fake_refresh_token)

    assert await service.get_valid_token("user-1") == "fresh-access"
    assert refreshed == {
        "user_id": "user-1",
        "account_id": "account-1",
        "refresh_token": "refresh-1",
        "scopes": ["one"],
    }


@pytest.mark.asyncio
async def test_get_valid_token_rejects_permanently_invalidated_token() -> None:
    connection = FakeConnection(
        [
            {
                "access_token": "old-access",
                "refresh_token": "refresh-1",
                "token_expires_at": datetime.now(timezone.utc) - timedelta(days=181),
                "account_id": "account-1",
            },
        ],
    )
    service = make_service(connection=connection)

    with pytest.raises(ValueError, match="reconnect required"):
        await service.get_valid_token("user-1")


@pytest.mark.asyncio
async def test_refresh_token_updates_database() -> None:
    connection = FakeConnection()
    client = FakeClient(post_responses=[FakeResponse({"access_token": "fresh", "expires_in": 900})])
    service = make_service(connection=connection, client=client)

    assert await service._refresh_token("user-1", "account-1", "refresh-1") == "fresh"
    assert client.posts[0]["data"] == {
        "grant_type": "refresh_token",
        "client_id": "client-id",
        "client_secret": "client-secret",
        "refresh_token": "refresh-1",
    }
    sql, args = connection.execute_calls[0]
    assert "UPDATE zoho_email_tokens" in sql
    assert args[0] == "fresh"
    # Only the grant that was refreshed: a connection made meanwhile is another one.
    assert "AND refresh_token = $5" in sql
    assert args[2:] == ("user-1", "account-1", "refresh-1")


@pytest.mark.asyncio
async def test_refresh_token_invalidates_stored_token_on_oauth_error() -> None:
    connection = FakeConnection()
    client = FakeClient(post_responses=[FakeResponse({"error": "invalid_code"})])
    service = make_service(connection=connection, client=client)

    # The wording changed (it now names the consent endpoint, which is how
    # mail_loop.cli tells "a human must re-authorise" from "retry tomorrow"),
    # but the behaviour asserted below — invalidate on a genuine refusal — did
    # not.
    with pytest.raises(ValueError, match="Zoho refused the refresh \\(invalid_code\\)"):
        await service._refresh_token("user-1", "account-1", "refresh-1")

    assert "SET token_expires_at" in connection.execute_calls[0][0]
    assert "AND refresh_token = $3" in connection.execute_calls[0][0]
    # And only while it is still to refresh: another worker may have refreshed it meanwhile.
    assert "AND token_expires_at <= $4" in connection.execute_calls[0][0]
    assert connection.execute_calls[0][1][:3] == ("user-1", "account-1", "refresh-1")
    assert connection.execute_calls[0][1][3] <= datetime.now(timezone.utc) + timedelta(minutes=5)


@pytest.mark.asyncio
async def test_get_account_id_returns_row_or_raises() -> None:
    service = make_service(FakeConnection([{"account_id": "account-1"}]))

    assert await service.get_account_id("user-1") == "account-1"

    missing = make_service(FakeConnection([None]))
    with pytest.raises(ValueError, match="No Zoho account connected"):
        await missing.get_account_id("user-1")


@pytest.mark.asyncio
async def test_get_connection_status_reports_connected_and_disconnected() -> None:
    expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
    connected = make_service(
        FakeConnection(
            [
                {
                    "account_id": "account-1",
                    "email_address": "zero@example.com",
                    "token_expires_at": expires_at,
                    "api_domain": "https://mail.zoho.com",
                },
            ],
        ),
    )
    disconnected = make_service(FakeConnection([None]))

    assert await connected.get_connection_status("user-1") == {
        "connected": True,
        "email": "zero@example.com",
        "account_id": "account-1",
        "expires_at": expires_at.isoformat(),
        "api_domain": "https://mail.zoho.com",
    }
    assert await disconnected.get_connection_status("user-1") == {
        "connected": False,
        "email": None,
        "account_id": None,
        "expires_at": None,
    }


@pytest.mark.asyncio
async def test_disconnect_revokes_refresh_token_and_clears_storage() -> None:
    connection = FakeConnection([{"refresh_token": "refresh-1"}])
    client = FakeClient()
    service = make_service(connection=connection, client=client)

    assert await service.disconnect("user-1") is True
    assert client.posts[0]["url"] == "https://accounts.zoho.com/oauth/v2/token/revoke"
    assert client.posts[0]["params"] == {"token": "refresh-1"}
    assert "DELETE FROM zoho_email_tokens" in connection.execute_calls[0][0]
    assert "DELETE FROM zoho_email_cache" in connection.execute_calls[1][0]


@pytest.mark.asyncio
async def test_close_closes_http_client() -> None:
    client = FakeClient()
    service = make_service(client=client)

    await service.close()

    assert client.is_closed is True


# ---------------------------------------------------------------------------
# A caller-side fault must never be written onto the user's row.
#
# `invalid_client` means OUR client id/secret are wrong or absent — it says
# nothing about this user's grant. The refresh path used to record ANY error as
# a dead user token, so on 2026-08-04 a machine that merely lacked
# ZOHO_CLIENT_ID stamped three live production rows
# `token_expires_at = NOW() - INTERVAL '1 year'` in a few minutes, breaking them
# for every correctly-configured consumer. They were restored by hand.
#
# Zoho answers HTTP 200 with the error in the BODY, so nothing upstream sees a
# failure status — which is why these fakes return 200.
# ---------------------------------------------------------------------------

INVALIDATING_UPDATE = "SET token_expires_at = NOW() - INTERVAL '1 year'"


def _executed_invalidation(connection: FakeConnection) -> bool:
    return any(INVALIDATING_UPDATE in sql for sql, _ in connection.execute_calls)


@pytest.mark.asyncio
async def test_invalid_client_does_not_invalidate_the_users_token() -> None:
    """GUILT: the row must be untouched, and the message must blame the caller."""
    connection = FakeConnection()
    client = FakeClient(post_responses=[FakeResponse({"error": "invalid_client"})])
    service = make_service(connection=connection, client=client)

    with pytest.raises(ValueError) as excinfo:
        await service._refresh_token("user-1", "account-1", "refresh-1")

    assert not _executed_invalidation(connection), (
        "a caller-side fault was written onto the user's row — this is the "
        "2026-08-04 production damage, reproduced"
    )
    assert "invalid_client" in str(excinfo.value)
    # It must NOT read as a consent problem: mail_loop.cli escalates to a dead
    # run naming the consent endpoint, and re-consenting cannot fix our secrets.
    assert "/admin/zoho/auth" not in str(excinfo.value)


@pytest.mark.asyncio
async def test_a_genuinely_refused_grant_still_invalidates() -> None:
    """INNOCENCE: without this, the guard above would be indistinguishable from
    having removed the invalidation altogether."""
    connection = FakeConnection()
    client = FakeClient(post_responses=[FakeResponse({"error": "invalid_grant"})])
    service = make_service(connection=connection, client=client)

    with pytest.raises(ValueError) as excinfo:
        await service._refresh_token("user-1", "account-1", "refresh-1")

    assert _executed_invalidation(connection)
    assert "/admin/zoho/auth" in str(excinfo.value)


@pytest.mark.asyncio
async def test_a_transient_non_200_is_not_reported_as_a_consent_problem() -> None:
    """A 502 is retryable. Naming the consent endpoint here would send a human to
    re-run the OAuth flow — the exact act that produced the duplicate rows the
    row-ordering above has to work around."""
    connection = FakeConnection()
    client = FakeClient(post_responses=[FakeResponse({}, status_code=502)])
    service = make_service(connection=connection, client=client)

    with pytest.raises(ValueError) as excinfo:
        await service._refresh_token("user-1", "account-1", "refresh-1")

    assert not _executed_invalidation(connection)
    assert "/admin/zoho/auth" not in str(excinfo.value)
    assert "502" in str(excinfo.value)


@pytest.mark.asyncio
async def test_no_stored_refresh_token_is_a_consent_problem() -> None:
    """GUILT: this one genuinely needs a human, so it must name the endpoint."""
    service = make_service()
    with pytest.raises(ValueError) as excinfo:
        await service._refresh_token("user-1", "account-1", "")
    assert "/admin/zoho/auth" in str(excinfo.value)


# ---------------------------------------------------------------------------
# The CONTRACT between this service's wording and the loop's exit code.
#
# `mail_loop.cli` decides between "retry tomorrow" (exit 1) and "only a human
# can fix this" (exit 2) by reading the message this service raises. That makes
# the wording an interface, not a nicety — and an interface with no test is one
# refactor away from silently inverting.
#
# The messages below are NOT copied here as literals. An earlier version of this
# corpus did exactly that, and a mutation run caught it being decorative: with
# the guard reverted to its old, over-matching form the hand-written strings
# still passed, because they had been written against the NEW guard. A test that
# quotes both sides of a contract tests neither. So each case drives the real
# code path and classifies the exception it actually produced.
# ---------------------------------------------------------------------------


async def _message_from(situation: str) -> str:
    """The message this service really raises for `situation`."""
    connection = FakeConnection()
    if situation == "transient":
        client = FakeClient(post_responses=[FakeResponse({}, status_code=502)])
    elif situation == "caller_credentials":
        client = FakeClient(post_responses=[FakeResponse({"error": "invalid_client"})])
    elif situation == "grant_refused":
        client = FakeClient(post_responses=[FakeResponse({"error": "invalid_grant"})])
    elif situation == "no_refresh_token":
        client = FakeClient()
    else:  # pragma: no cover - a typo in a parametrisation must be loud
        raise AssertionError(f"unknown situation {situation!r}")

    service = make_service(connection=connection, client=client)
    token = "" if situation == "no_refresh_token" else "refresh-1"
    with pytest.raises(ValueError) as excinfo:
        await service._refresh_token("user-1", "account-1", token)
    return str(excinfo.value)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("situation", "needs_a_human"),
    [
        # Retryable: a 502 today says nothing about tomorrow.
        ("transient", False),
        # Our secrets are wrong. A human is needed, but re-consenting is the
        # WRONG remedy, so this must not be advertised as one.
        ("caller_credentials", False),
        # The grant itself is gone: only a re-consent brings it back.
        ("grant_refused", True),
        ("no_refresh_token", True),
    ],
)
async def test_exit_code_contract_with_the_mail_loop(situation: str, needs_a_human: bool) -> None:
    from backend.services.mail_loop.cli import _consent_blocker

    message = await _message_from(situation)
    classified = _consent_blocker([f"list_folders failed: {message}"]) is not None
    assert classified is needs_a_human, (
        f"{situation}: the loop would "
        f"{'demand a re-consent' if classified else 'retry tomorrow'}, "
        f"which is wrong for this failure.\nmessage was: {message}"
    )


# ── Colleagues' own mailboxes, through the second app ────────────────────────


def _team_service(connection: Any = None, client: FakeClient | None = None) -> ZohoOAuthService:
    service = make_service(connection=connection, client=client)
    service.team_client_id = "team-id"
    service.team_client_secret = "team-secret"  # pragma: allowlist secret
    return service


def test_the_team_link_asks_only_to_send() -> None:
    params = parse_qs(urlparse(_team_service().get_team_authorization_url("st")).query)
    assert params["client_id"] == ["team-id"]
    assert params["scope"] == ["ZohoMail.accounts.READ,ZohoMail.messages.CREATE"]
    assert params["redirect_uri"] == ["https://kita.balizero.com/oauth"]
    assert params["state"] == ["st"]


def test_nothing_to_connect_without_the_team_app_or_for_the_system_mailbox() -> None:
    assert not make_service().can_connect("lead@example.com")
    assert _team_service().can_connect("lead@example.com")
    assert not _team_service().can_connect(" Zero@balizero.com ")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("scopes", "app"),
    [
        (ZohoOAuthService.TEAM_SCOPES, ("team-id", "team-secret")),
        # A colleague connected before the second app existed: still the first one's grant.
        (ZohoOAuthService.SCOPES, ("client-id", "client-secret")),
        (None, ("client-id", "client-secret")),
    ],
)
async def test_a_grant_is_refreshed_by_the_app_that_issued_it(
    scopes: list[str] | None, app: tuple[str, str]
) -> None:
    client = FakeClient(post_responses=[FakeResponse({"access_token": "fresh"})])
    service = _team_service(client=client)
    await service._refresh_token("user-1", "account-1", "refresh-1", scopes=scopes)
    sent = client.posts[0]["data"]
    assert (sent["client_id"], sent["client_secret"]) == app


@pytest.mark.asyncio
@pytest.mark.parametrize("signed_in", ["Lead@Example.com", "zero@balizero.com"])
async def test_only_the_persons_own_mailbox_is_stored(
    signed_in: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = FakeClient(post_responses=[FakeResponse({"access_token": "a", "refresh_token": "r"})])
    service = _team_service(client=client)
    stored: list[dict[str, Any]] = []

    async def fake_info(_token: str) -> dict[str, str]:
        return {"account_id": "77", "email": signed_in}

    async def fake_store(**kwargs: Any) -> None:
        stored.append(kwargs)

    monkeypatch.setattr(service, "_get_account_info", fake_info)
    monkeypatch.setattr(service, "_store_tokens", fake_store)

    if signed_in == "zero@balizero.com":
        with pytest.raises(WrongMailboxError):
            await service.exchange_code("code", "user-1", own_email="lead@example.com")
        assert stored == []
    else:
        await service.exchange_code("code", "user-1", own_email="lead@example.com")
        assert stored[0]["scopes"] == ZohoOAuthService.TEAM_SCOPES
    assert client.posts[0]["data"]["client_id"] == "team-id"


@pytest.mark.asyncio
@pytest.mark.parametrize("owner", [None, "zero@balizero.com"])
async def test_a_stranger_or_the_system_mailbox_never_reaches_the_exchange(
    owner: str | None,
) -> None:
    connection = FakeConnection()
    connection.value = owner
    client = FakeClient()
    with pytest.raises(ValueError, match="cannot be connected"):
        await _team_service(connection, client).connect_own_mailbox("code", "user-1")
    assert client.posts == []


@pytest.mark.asyncio
async def test_a_connection_without_a_refresh_token_is_not_stored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stored, it would sit beside the refresh token of the app that had this row before."""
    service = _team_service(client=FakeClient(post_responses=[FakeResponse({"access_token": "a"})]))
    monkeypatch.setattr(
        service,
        "_get_account_info",
        AsyncMock(return_value={"account_id": "77", "email": "lead@example.com"}),
    )
    store = AsyncMock()
    monkeypatch.setattr(service, "_store_tokens", store)
    with pytest.raises(ValueError, match="no refresh token"):
        await service.exchange_code("code", "user-1", own_email="lead@example.com")
    store.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("replaced", "answer", "told"),
    [
        ("old-grant", FakeResponse({"status": "success"}), False),
        # Not confirmed: the person is connected all the same, and the log says whose it was.
        ("old-grant", FakeResponse({"error": "invalid_token"}, status_code=400), True),
        ("old-grant", FakeResponse({"error": "Access Denied"}), True),
        (None, None, False),
        # Zoho can hand back the grant it had given: that one stays.
        ("r", None, False),
    ],
)
async def test_the_grant_a_connection_replaces_is_given_back(
    replaced: str | None,
    answer: FakeResponse | None,
    told: bool,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The first app's grant reads the whole mailbox, and its only copy is about to be lost."""
    connection = FakeConnection()
    connection.value = replaced
    tokens = FakeResponse({"access_token": "a", "refresh_token": "r"})
    client = FakeClient(post_responses=[tokens, *([answer] if answer else [])])
    service = _team_service(connection, client)
    monkeypatch.setattr(
        service,
        "_get_account_info",
        AsyncMock(return_value={"account_id": "77", "email": "lead@example.com"}),
    )
    with caplog.at_level("INFO"):
        await service.exchange_code("code", "user-1", own_email="lead@example.com")
    # Read and written under one lock: of two connections together, each gives back what it replaced.
    lock, stored = connection.execute_calls
    assert "pg_advisory_xact_lock" in lock[0]
    assert "INSERT INTO zoho_email_tokens" in stored[0]
    given_back = [post["params"]["token"] for post in client.posts[1:]]
    assert given_back == (["old-grant"] if answer else [])
    assert ("did not confirm the revoke of a grant of user user-1" in caplog.text) is told
    assert "lead@example.com" not in caplog.text
    assert "old-grant" not in caplog.text


def _mailbox_row(email: str, *, days_old: int = 0, **over: Any) -> dict[str, Any]:
    return {
        "email": email,
        "email_address": email,
        "account_id": "77",
        "access_token": f"token-of-{email}",
        "refresh_token": "r",
        "scopes": ZohoOAuthService.TEAM_SCOPES,
        "token_expires_at": datetime.now(timezone.utc) + timedelta(hours=1, days=-days_old),
        **over,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rows", "state"),
    [
        ([], "missing"),
        ([("lead@example.com", 0)], "ready"),
        ([("lead@example.com", 200)], "missing"),
        ([("lead@example.com", 200), ("lead@example.com", 0)], "ready"),
        # Expired since yesterday: renewed when a message leaves.
        ([("lead@example.com", 1)], "ready"),
        ([("zero@balizero.com", 0)], "other"),
        # Somebody else's mailbox beside their own changes nothing.
        ([("zero@balizero.com", 0), ("lead@example.com", 0)], "ready"),
    ],
)
async def test_the_state_of_the_own_mailbox(rows: list[tuple[str, int]], state: str) -> None:
    stored = [_mailbox_row(email, days_old=days_old) for email, days_old in rows]
    service = make_service(connection=FakeConnection(rows=stored))
    assert await service.own_mailbox_state("user-1", " Lead@example.com") == state


@pytest.mark.asyncio
async def test_the_own_mailbox_is_one_row_asked_by_its_address() -> None:
    rows = [
        # Newer rows that must not be taken: somebody else's, one dead, one that cannot be renewed.
        _mailbox_row("zero@balizero.com"),
        _mailbox_row("lead@example.com", days_old=200, account_id="dead"),
        _mailbox_row("lead@example.com", refresh_token="", account_id="stuck"),
        _mailbox_row("Lead@example.com"),
    ]
    connection = FakeConnection(rows=list(rows))
    own = await make_service(connection=connection).own_mailbox("user-1", "Lead@example.com")
    assert (own.email, own.account_id, own.access_token) == (
        "Lead@example.com",
        "77",
        "token-of-Lead@example.com",
    )
    assert "token-of" not in repr(own)
    sql, args = connection.fetchrow_calls[0]
    assert "{_TOKEN_ROWS_ORDER}" not in sql and "ORDER BY" in sql and "LIMIT" not in sql
    assert args == ("user-1",)
    # The state and the choice read the same rows: never ready with nothing to send from.
    unusable = make_service(connection=FakeConnection(rows=rows[:3]))
    assert await unusable.own_mailbox_state("user-1", "lead@example.com") == "other"
    unusable = make_service(connection=FakeConnection(rows=rows[:3]))
    with pytest.raises(ValueError, match="No Zoho account"):
        await unusable.own_mailbox("user-1", "lead@example.com")
    with pytest.raises(ValueError, match="No Zoho account"):
        await make_service().own_mailbox("user-1", "lead@example.com")
