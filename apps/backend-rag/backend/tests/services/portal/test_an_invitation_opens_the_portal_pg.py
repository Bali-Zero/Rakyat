"""An invitation link opens the portal, and an old one leads to a fresh link (real PostgreSQL).

`InviteService.enter` redeems an invitation without a PIN under the same rules as
`complete_registration`. `address_on_record` and `MagicLinkService.request_magic_link`
together turn an old invitation, or the client's own address, into a sign-in link.
Invented rows only.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import Response

from backend.app.routers.auth import open_client_session, send_sign_in_link
from backend.app.routers.team_invites_messaging import get_portal_status
from backend.services.portal.invite_service import InviteService, _hash_token
from backend.services.portal.magic_link_service import (
    _INVITED_WITHOUT_LOGIN_SQL,
    _MOVE_LOGIN_SQL,
    MagicLinkService,
)
from backend.services.portal.portal_profile_service import (
    PLACEHOLDER_PIN_HASH,
    PortalProfileService,
)

REAL_PIN = "$2b$12$registeredhashregisteredhashregisteredhashregisteredha"
MAIL = "client@example.test"

pytestmark = pytest.mark.asyncio


async def _invite(pool, client: int, token: str, *, email: str = MAIL, state: str = "live") -> None:
    await pool.execute(
        "INSERT INTO client_invitations (client_id, email, token, expires_at, used_at, created_by)"
        " VALUES ($1, $2, $3,"
        " NOW() + CASE WHEN $4 = 'expired' THEN interval '-1 hour' ELSE interval '1 hour' END,"
        " CASE WHEN $4 = 'used' THEN NOW() END, 'staff')",
        client,
        email,
        _hash_token(token),
        state,
    )


async def _login(
    pool,
    client: int | None,
    email: str = MAIL,
    *,
    pin: str = PLACEHOLDER_PIN_HASH,
    role: str = "client",
    active: bool = True,
    access: bool = True,
) -> str:
    return await pool.fetchval(
        "INSERT INTO team_members (name, full_name, email, pin_hash, role, linked_client_id,"
        " portal_access, active) VALUES ('Login', 'Login', $1, $2, $3, $4, $6, $5) RETURNING id",
        email,
        pin,
        role,
        client,
        active,
        access,
    )


async def _logins(pool) -> list[tuple]:
    rows = await pool.fetch(
        "SELECT email, role, pin_hash, linked_client_id, active, portal_access"
        " FROM team_members ORDER BY email"
    )
    return [tuple(row) for row in rows]


async def _unused(pool) -> int:
    return await pool.fetchval(
        "SELECT count(*) FROM client_invitations WHERE used_at IS NULL AND expires_at > NOW()"
    )


# --- the invitation link signs in ------------------------------------------------------


@pytest.mark.parametrize("has_login", [False, True])
async def test_entering_opens_the_client_login_without_a_pin(
    portal_pg_pool, make_client, has_login
):
    pool = portal_pg_pool
    client = await make_client("Client", MAIL)
    if has_login:
        await _login(pool, client, "earlier@example.test")
    await _invite(pool, client, "first")
    await _invite(pool, client, "second")

    entered = await InviteService(pool).enter("first")

    assert (entered["client_id"], entered["email"]) == (client, MAIL)
    assert await _logins(pool) == [(MAIL, "client", PLACEHOLDER_PIN_HASH, client, True, True)]
    assert entered["user_id"] == await pool.fetchval("SELECT id FROM team_members")
    assert await _unused(pool) == 0, "one entry spends the invitation and retires its siblings"
    with pytest.raises(ValueError, match="already used"):
        await InviteService(pool).enter("first")


async def test_two_presses_at_once_open_one_session(portal_pg_pool, make_client):
    client = await make_client("Client", MAIL)
    await _invite(portal_pg_pool, client, "link")
    service = InviteService(portal_pg_pool)

    outcomes = await asyncio.gather(
        service.enter("link"), service.enter("link"), return_exceptions=True
    )

    assert sorted(type(outcome).__name__ for outcome in outcomes) == ["ValueError", "dict"]
    assert len(await _logins(portal_pg_pool)) == 1


@pytest.mark.parametrize("waits", ["enter", "complete_registration"])
async def test_a_sibling_that_was_waiting_is_not_redeemed_too(portal_pg_pool, make_client, waits):
    pool = portal_pg_pool
    client = await make_client("Client", MAIL)
    await _invite(pool, client, "first")
    await _invite(pool, client, "second")

    async with pool.acquire() as holder, holder.transaction():
        await holder.execute(
            "SELECT 1 FROM client_invitations WHERE token = $1 FOR UPDATE", _hash_token("second")
        )
        pin = ["1234"] if waits == "complete_registration" else []
        waiting = asyncio.create_task(getattr(InviteService(pool), waits)("second", *pin))
        await asyncio.sleep(0.05)
        await InviteService(pool).enter("first")

    with pytest.raises(ValueError, match="already used"):
        await waiting


async def test_a_later_invitation_opens_again(portal_pg_pool, make_client):
    client = await make_client("Client", MAIL)
    service = InviteService(portal_pg_pool)
    await _invite(portal_pg_pool, client, "first")
    await service.enter("first")
    await _invite(portal_pg_pool, client, "later")

    assert (await service.enter("later"))["client_id"] == client


@pytest.mark.parametrize("case", ["expired", "used", "moved", "archived", "registered", "unknown"])
async def test_a_link_that_no_longer_holds_opens_nothing(portal_pg_pool, make_client, case):
    pool = portal_pg_pool
    client = await make_client(
        "Client", "new@example.test" if case == "moved" else MAIL, deleted=case == "archived"
    )
    await _login(pool, client, pin=REAL_PIN if case == "registered" else PLACEHOLDER_PIN_HASH)
    await _invite(pool, client, "link", state=case if case in {"expired", "used"} else "live")
    before = await _logins(pool), await _unused(pool)

    with pytest.raises(ValueError):
        await InviteService(pool).enter("other" if case == "unknown" else "link")

    assert (await _logins(pool), await _unused(pool)) == before


async def test_an_old_pin_does_not_come_back_with_the_account(portal_pg_pool, make_client):
    pool = portal_pg_pool
    client = await make_client("Client", MAIL)
    await _login(pool, client, pin=REAL_PIN, active=False)
    await _invite(pool, client, "link")

    await InviteService(pool).enter("link")

    assert await _logins(pool) == [(MAIL, "client", PLACEHOLDER_PIN_HASH, client, True, True)]


async def test_the_link_never_opens_a_login_that_is_not_a_client(portal_pg_pool, make_client):
    pool = portal_pg_pool
    client = await make_client("Client", MAIL)
    await _login(pool, client, pin=REAL_PIN, role="Tax Lead", active=False)
    await _invite(pool, client, "link")
    before = await _logins(pool)

    with pytest.raises(ValueError):
        await InviteService(pool).enter("link")

    assert await _logins(pool) == before
    assert await _unused(pool) == 1


# --- an old link, or the address alone, leads to a fresh one -----------------------------


@pytest.mark.parametrize("state", ["live", "expired", "used"])
async def test_an_invitation_in_any_state_names_the_address_on_record(
    portal_pg_pool, make_client, state
):
    client = await make_client("Client", " Now@Example.test ")
    await _invite(portal_pg_pool, client, "link", email="then@example.test", state=state)

    assert await InviteService(portal_pg_pool).address_on_record("link") == "now@example.test"


async def test_an_unknown_link_or_an_archived_client_names_no_address(portal_pg_pool, make_client):
    archived = await make_client("Archived", MAIL, deleted=True)
    await _invite(portal_pg_pool, archived, "archived")
    service = InviteService(portal_pg_pool)

    assert await service.address_on_record("archived") is None
    assert await service.address_on_record("unknown") is None


@pytest.mark.parametrize("earlier", [None, "earlier@example.test"])
async def test_an_invited_client_gets_in_with_the_address_alone(
    portal_pg_pool, make_client, earlier
):
    pool = portal_pg_pool
    client = await make_client("Client", MAIL)
    await _invite(pool, client, "old", state="expired")
    if earlier:
        await _login(pool, client, earlier)
    links = MagicLinkService(pool)

    minted = await links.request_magic_link("Client@Example.test ")
    opened = await links.verify_magic_link(minted["token"])

    assert (opened["client_id"], opened["email"], opened["role"]) == (client, MAIL, "client")
    assert await _logins(pool) == [(MAIL, "client", PLACEHOLDER_PIN_HASH, client, True, True)]


@pytest.mark.parametrize(
    "case",
    [
        "never invited",
        "archived",
        "switched off",
        "access withdrawn",
        "linked staff login",
        "registered elsewhere",
        "address held",
        "address held by an unclaimed login",
        "address held, own login elsewhere",
    ],
)
async def test_an_address_that_opens_nothing_changes_nothing(portal_pg_pool, make_client, case):
    pool = portal_pg_pool
    client = await make_client("Client", MAIL, deleted=case == "archived")
    if case != "never invited":
        await _invite(pool, client, "old", state="expired")
    if case == "switched off":
        await _login(pool, client, "earlier@example.test", active=False)
    if case == "registered elsewhere":
        await _login(pool, client, "earlier@example.test", pin=REAL_PIN)
    if case == "access withdrawn":
        await _login(pool, client, "earlier@example.test", access=False)
    if case == "linked staff login":
        await _login(pool, client, "earlier@example.test", role="Tax Lead")
    if case == "address held by an unclaimed login":
        await _login(pool, None, MAIL, active=False)
    elif case.startswith("address held"):
        await _login(pool, None, "Client@Example.test", pin=REAL_PIN, role="Tax Lead")
    if case.endswith("own login elsewhere"):
        await _login(pool, client, "earlier@example.test")
    before = await _logins(pool)

    minted = await MagicLinkService(pool).request_magic_link(MAIL)

    assert minted == {"email": MAIL, "token": None, "is_client": False}
    assert await _logins(pool) == before
    assert await pool.fetchval("SELECT count(*) FROM magic_link_tokens") == 0


@pytest.mark.parametrize("earlier", [None, "earlier@example.test"])
async def test_an_address_edit_waits_for_the_login_being_written(
    portal_pg_pool, make_client, earlier
):
    """The record cannot change between the read of the address and the write of the login."""
    pool = portal_pg_pool
    client = await make_client("Client", MAIL)
    await _invite(pool, client, "old", state="expired")
    if earlier:
        await _login(pool, client, earlier)
    edit = "UPDATE clients SET email = 'replacement@example.test' WHERE id = $1"

    async with pool.acquire() as holder, holder.transaction():
        await holder.execute("LOCK TABLE team_members IN SHARE MODE")
        asked = asyncio.create_task(MagicLinkService(pool).request_magic_link(MAIL))
        await asyncio.sleep(0.05)
        edited = asyncio.create_task(pool.execute(edit, client))
        await asyncio.sleep(0.05)
        assert not edited.done(), "the edit waits: the client row is held"
    await asyncio.gather(asked, edited)

    assert [row[0] for row in await _logins(pool)] == [MAIL]


async def test_an_address_taken_meanwhile_is_not_given_a_second_login(portal_pg_pool, make_client):
    pool = portal_pg_pool
    client = await make_client("Client", MAIL)
    await _invite(pool, client, "old", state="expired")
    own = await _login(pool, client, "earlier@example.test")
    await _login(pool, None, "Client@Example.test", pin=REAL_PIN, role="Tax Lead")
    before = await _logins(pool)

    await pool.execute(_MOVE_LOGIN_SQL, MAIL, own, PLACEHOLDER_PIN_HASH)

    assert await _logins(pool) == before


async def test_a_login_written_elsewhere_does_not_wait_for_the_link(portal_pg_pool, make_client):
    """Waiting here while holding the address is one half of a deadlock."""
    pool = portal_pg_pool
    client = await make_client("Client", MAIL)
    await _invite(pool, client, "old", state="expired")

    async with pool.acquire() as holder, holder.transaction():
        assert await holder.fetchrow(_INVITED_WITHOUT_LOGIN_SQL, MAIL)
        written = PortalProfileService(pool).ensure_portal_profile(client, MAIL, "Client")
        assert await asyncio.wait_for(written, 3)


async def test_a_failed_request_logs_no_address(caplog):
    refused = ValueError(f"Key (email)=({MAIL}) already exists.")
    with patch.object(MagicLinkService, "request_magic_link", AsyncMock(side_effect=refused)):
        await send_sign_in_link(MAIL, MagicMock(), MagicMock())

    assert "ValueError" in caplog.text
    assert MAIL not in caplog.text


# --- the team sees who has been in --------------------------------------------------------


async def test_kita_reads_a_client_as_active_once_a_link_let_them_in(portal_pg_pool, make_client):
    pool = portal_pg_pool
    client = await make_client("Client", MAIL)
    await _login(pool, client)
    links = MagicLinkService(pool)
    request = MagicMock(headers={}, cookies={})

    async def status() -> dict:
        with patch(
            "backend.app.routers.team_invites_messaging.verify_client_access", new=AsyncMock()
        ):
            answer = await get_portal_status(client, {"email": "staff", "role": "Lead"}, pool)
        return answer["data"]

    assert (await status())["has_portal_access"] is False

    user = await links.verify_magic_link((await links.request_magic_link(MAIL))["token"])
    audit = MagicMock(pool=object(), log_auth_event=AsyncMock())
    with patch("backend.services.monitoring.audit_service.get_audit_service", return_value=audit):
        await open_client_session(user, request, Response(), pool)

    seen = await status()
    assert seen["has_portal_access"] is True
    assert seen["last_login"]
