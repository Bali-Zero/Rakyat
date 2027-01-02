"""Tests for the client portal invitation router."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from backend.app.routers.portal_invite import (
    SendInviteRequest,
    get_client_invitations,
    resend_invitation,
    send_invitation,
    send_portal_invite_email,
)
from backend.services.portal.invite_service import INVITE_PATH_TEMPLATE


class FakeInviteService:
    """Small async fake for the portal invite service."""

    def __init__(self) -> None:
        self.created: dict[str, object] | None = None

    async def create_invitation(
        self,
        *,
        client_id: int,
        email: str,
        created_by: str,
    ) -> dict[str, object]:
        self.created = {
            "client_id": client_id,
            "email": email,
            "created_by": created_by,
        }
        return {
            "client_id": client_id,
            "client_name": "Test Client",
            "email": email,
            "invite_url": INVITE_PATH_TEMPLATE.format(token="tok-123"),
            "token": "tok-123",
        }


@pytest.mark.asyncio
async def test_send_portal_invite_email_uses_internal_brevo_adapter() -> None:
    db_pool = MagicMock()

    with patch(
        "backend.app.routers.portal_invite.send_internal_email",
        new=AsyncMock(),
    ) as mock_sender:
        await send_portal_invite_email(
            to="client@example.com",
            client_name='Test Client & "Demo"',
            invite_url="https://my.balizero.com/portal/register?token=abc&x=1",
            db_pool=db_pool,
            client_id=11898,
        )

    assert mock_sender.await_count == 1
    kwargs = mock_sender.await_args.kwargs
    assert kwargs["to"] == "client@example.com"
    assert kwargs["subject"] == "Your Bali Zero portal is ready"
    assert kwargs["raise_on_failure"] is True
    assert kwargs["email_type"] == "portal_invitation"
    assert kwargs["pool"] is db_pool
    assert kwargs["client_id"] == 11898
    assert "Test Client &amp; &quot;Demo&quot;" in kwargs["body"]
    assert "token=abc&amp;x=1" in kwargs["body"]


@pytest.mark.asyncio
async def test_invite_email_body_is_brand_compliant() -> None:
    """The brand-compliant rewrite (spec-portal-launch-kit.md §11): CTA text,
    the 72-hour line, the public logo URL, no `<style>` block (Kuxas strips
    it — the email-template surface mandates inline CSS only) and no
    character above U+FFFF (the brand voice bans emoji everywhere, Article
    6.7)."""
    db_pool = MagicMock()

    with patch(
        "backend.app.routers.portal_invite.send_internal_email",
        new=AsyncMock(),
    ) as mock_sender:
        await send_portal_invite_email(
            to="client@example.com",
            client_name="Sample Client",
            invite_url="https://my.balizero.com/portal/register?token=SAMPLE",
            db_pool=db_pool,
            client_id=1,
        )

    body = mock_sender.await_args.kwargs["body"]
    assert "Open my portal" in body
    assert "Choose a" not in body, "the invitation asks for no PIN"
    assert body.count("<a href=") == 1
    assert "72 hours" in body
    assert "https://balizero.com/assets/logo/balizero-logo-circle.png" in body
    assert "<style" not in body
    assert all(ord(ch) <= 0xFFFF for ch in body)


@pytest.mark.asyncio
async def test_send_invitation_sends_email_through_internal_adapter(
    monkeypatch: pytest.MonkeyPatch,
    mock_db_pool: MagicMock,
) -> None:
    fake_service = FakeInviteService()
    db_pool = mock_db_pool
    # role="Founder" is admin via is_crm_admin's role check, so the A3
    # verify_client_access(write=True) gate passes regardless of assigned_to —
    # a row must still exist or verify_client_access 404s before we get here.
    db_pool._mock_conn.fetchrow.return_value = {
        "id": 11898,
        "assigned_to": None,
        "created_by": None,
        "email": "client@example.com",
    }
    monkeypatch.setattr(
        "backend.app.routers.portal_invite.settings.frontend_portal_url",
        "https://my.balizero.com",
    )

    with patch(
        "backend.app.routers.portal_invite.send_portal_invite_email",
        new=AsyncMock(),
    ) as mock_sender:
        response = await send_invitation(
            SendInviteRequest(
                client_id=11898,
                email="client@example.com",
            ),
            current_user={"email": "zero@balizero.com", "role": "Founder"},
            invite_service=fake_service,  # type: ignore[arg-type]
            db_pool=db_pool,
        )

    assert response["success"] is True
    assert response["email_sent"] is True
    assert response["email_error"] is None
    assert "email sent" in response["message"]
    assert fake_service.created == {
        "client_id": 11898,
        "email": "client@example.com",
        "created_by": "zero@balizero.com",
    }
    mock_sender.assert_awaited_once_with(
        to="client@example.com",
        client_name="Test Client",
        invite_url="https://my.balizero.com/portal/register?token=tok-123",
        db_pool=db_pool,
        client_id=11898,
    )
    # A1 regression guard: the raw credential never reaches the response body.
    assert "token" not in response["data"]
    assert "invite_url" not in response["data"]
    assert "full_invite_url" not in response["data"]


@pytest.mark.asyncio
async def test_send_invitation_reports_email_failure(
    monkeypatch: pytest.MonkeyPatch,
    mock_db_pool: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    fake_service = FakeInviteService()
    mock_db_pool._mock_conn.fetchrow.return_value = {
        "id": 11898,
        "assigned_to": None,
        "created_by": None,
        "email": "client@example.com",
    }
    monkeypatch.setattr(
        "backend.app.routers.portal_invite.settings.frontend_portal_url",
        "https://my.balizero.com",
    )

    with patch(
        "backend.app.routers.portal_invite.send_portal_invite_email",
        new=AsyncMock(side_effect=RuntimeError("brevo unavailable")),
    ):
        response = await send_invitation(
            SendInviteRequest(
                client_id=11898,
                email="client@example.com",
            ),
            current_user={"email": "zero@balizero.com", "role": "Founder"},
            invite_service=fake_service,  # type: ignore[arg-type]
            db_pool=mock_db_pool,
        )

    assert response["success"] is True
    assert response["email_sent"] is False
    assert response["email_error"] == "delivery_failed"
    assert "brevo unavailable" not in str(response)
    assert "brevo unavailable" not in caplog.text
    assert "RuntimeError" in caplog.text
    assert "check email service" in response["message"]


@pytest.mark.asyncio
async def test_send_invitation_rejects_client_role() -> None:
    with pytest.raises(HTTPException) as exc:
        await send_invitation(
            SendInviteRequest(client_id=1, email="client@example.com"),
            current_user={"email": "client@example.com", "role": "client"},
            invite_service=FakeInviteService(),  # type: ignore[arg-type]
            db_pool=MagicMock(),
        )

    assert exc.value.status_code == 403


# ---------------------------------------------------------------------------
# Defect 2 (2026-08-19 audit): these three endpoints tested `role == "client"`
# instead of routing through service_accounts.is_human_team_member. A service
# account (e.g. the "monitoring" login-healthcheck probe) is not a client, but
# it is also not a colleague — it must not mint invite emails, view invitation
# history, or resend invitations either.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_send_invitation_rejects_monitoring_service_account() -> None:
    """Guilt: the probe must not be able to mint a live Brevo invitation email."""
    with pytest.raises(HTTPException) as exc:
        await send_invitation(
            SendInviteRequest(client_id=1, email="client@example.com"),
            current_user={"email": "probe@balizero.com", "role": "monitoring"},
            invite_service=FakeInviteService(),  # type: ignore[arg-type]
            db_pool=MagicMock(),
        )

    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_get_client_invitations_rejects_monitoring_service_account() -> None:
    with pytest.raises(HTTPException) as exc:
        await get_client_invitations(
            client_id=1,
            current_user={"email": "probe@balizero.com", "role": "monitoring"},
            invite_service=FakeInviteService(),  # type: ignore[arg-type]
        )

    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_get_client_invitations_allows_a_realistic_free_text_role(
    mock_db_pool: MagicMock,
) -> None:
    """Innocence: a real, free-text team-role title must still pass through
    to the service call (this repo's roles are job titles, not an enum).

    "Board Member" is admin via is_crm_admin's role check (crm_utils.py), so
    the A3 verify_client_access(write=True) gate passes regardless of
    assigned_to — a client row must still exist or it 404s.
    """
    fake_service = FakeInviteService()
    mock_db_pool._mock_conn.fetchrow.return_value = {
        "id": 1,
        "assigned_to": None,
        "created_by": None,
    }

    async def _get_client_invitations(client_id: int) -> list[dict[str, object]]:
        return [{"client_id": client_id, "status": "pending"}]

    fake_service.get_client_invitations = _get_client_invitations  # type: ignore[assignment]

    response = await get_client_invitations(
        client_id=1,
        current_user={"email": "board@balizero.com", "role": "Board Member"},
        invite_service=fake_service,  # type: ignore[arg-type]
        db_pool=mock_db_pool,
    )

    assert response["success"] is True


@pytest.mark.asyncio
async def test_resend_invitation_rejects_monitoring_service_account() -> None:
    with pytest.raises(HTTPException) as exc:
        await resend_invitation(
            client_id=1,
            current_user={"email": "probe@balizero.com", "role": "monitoring"},
            invite_service=FakeInviteService(),  # type: ignore[arg-type]
        )

    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_resend_invitation_allows_a_realistic_free_text_role(
    mock_db_pool: MagicMock,
) -> None:
    """Innocence: a real, free-text team-role title must still pass through
    when the caller is assigned to (or created) the client — "Reception" is
    not an admin role, so the A3 verify_client_access(write=True) gate needs
    an ownership match, unlike the Board-Member case above.
    """
    fake_service = FakeInviteService()
    mock_db_pool._mock_conn.fetchrow.return_value = {
        "id": 1,
        "assigned_to": "reception@balizero.com",
        "created_by": "reception@balizero.com",
    }

    async def _resend_invitation(*, client_id: int, created_by: str) -> dict[str, object]:
        return {
            "client_id": client_id,
            "client_name": "Test Client",
            "email": "client@example.com",
            "invite_url": INVITE_PATH_TEMPLATE.format(token="tok-123"),
            "token": "tok-123",
            "created_by": created_by,
        }

    fake_service.resend_invitation = _resend_invitation  # type: ignore[assignment]

    with patch(
        "backend.app.routers.portal_invite.send_portal_invite_email",
        new=AsyncMock(),
    ):
        response = await resend_invitation(
            client_id=1,
            current_user={"email": "reception@balizero.com", "role": "Reception"},
            invite_service=fake_service,  # type: ignore[arg-type]
            db_pool=mock_db_pool,
        )
    assert response["success"] is True


@pytest.mark.asyncio
async def test_send_invitation_allows_unassigned_tax_department_member(
    monkeypatch: pytest.MonkeyPatch,
    mock_db_pool: MagicMock,
) -> None:
    """Innocence (Zero, 2026-09-14): an active tax-department member may
    invite a client they are not assigned to and did not create."""
    fake_service = FakeInviteService()
    monkeypatch.setattr(
        "backend.app.routers.portal_invite.settings.frontend_portal_url",
        "https://my.balizero.com",
    )
    # First fetchrow = department lookup (tax, active); second = the client
    # row, assigned to someone else entirely — the point being tested.
    mock_db_pool._mock_conn.fetchrow.side_effect = [
        {"department": "tax", "active": True},
        {"id": 11898, "assigned_to": "surya@balizero.com", "created_by": "surya@balizero.com"},
        {"email": "client@example.com"},
    ]

    with patch(
        "backend.app.routers.portal_invite.send_portal_invite_email",
        new=AsyncMock(),
    ):
        response = await send_invitation(
            SendInviteRequest(client_id=11898, email="client@example.com"),
            current_user={"email": "kadek.tax@balizero.com", "role": "Tax Manager"},
            invite_service=fake_service,  # type: ignore[arg-type]
            db_pool=mock_db_pool,
        )

    assert response["success"] is True


@pytest.mark.asyncio
async def test_send_invitation_rejects_inactive_tax_department_member(
    mock_db_pool: MagicMock,
) -> None:
    """Guilt: a deactivated tax-department row must not bypass ownership."""
    mock_db_pool._mock_conn.fetchrow.side_effect = [
        {"department": "tax", "active": False},
        {"id": 11898, "assigned_to": "surya@balizero.com", "created_by": "surya@balizero.com"},
    ]

    with pytest.raises(HTTPException) as exc:
        await send_invitation(
            SendInviteRequest(client_id=11898, email="client@example.com"),
            current_user={"email": "kadek.tax@balizero.com", "role": "Tax Manager"},
            invite_service=FakeInviteService(),  # type: ignore[arg-type]
            db_pool=mock_db_pool,
        )

    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_send_invitation_rejects_non_tax_non_assigned_staff(
    mock_db_pool: MagicMock,
) -> None:
    """Guilt: a non-tax, non-admin, non-assigned team member is still
    refused — the widening is scoped to `department = 'tax'`, not to every
    role that also fails `verify_client_access`."""
    mock_db_pool._mock_conn.fetchrow.side_effect = [
        {"department": "marketing", "active": True},
        {"id": 11898, "assigned_to": "surya@balizero.com", "created_by": "surya@balizero.com"},
    ]

    with pytest.raises(HTTPException) as exc:
        await send_invitation(
            SendInviteRequest(client_id=11898, email="client@example.com"),
            current_user={"email": "reception@balizero.com", "role": "Reception"},
            invite_service=FakeInviteService(),  # type: ignore[arg-type]
            db_pool=mock_db_pool,
        )

    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_send_invitation_tax_member_gets_404_for_missing_client(
    mock_db_pool: MagicMock,
) -> None:
    """The tax-department bypass still checks the client row exists — it is
    not a blanket skip of every check."""
    mock_db_pool._mock_conn.fetchrow.side_effect = [
        {"department": "tax", "active": True},
        None,
    ]

    with pytest.raises(HTTPException) as exc:
        await send_invitation(
            SendInviteRequest(client_id=999999, email="client@example.com"),
            current_user={"email": "kadek.tax@balizero.com", "role": "Tax Manager"},
            invite_service=FakeInviteService(),  # type: ignore[arg-type]
            db_pool=mock_db_pool,
        )

    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_resend_invitation_allows_unassigned_tax_department_member(
    mock_db_pool: MagicMock,
) -> None:
    """Innocence (Zero, 2026-09-14): same widening on the resend path."""
    fake_service = FakeInviteService()
    mock_db_pool._mock_conn.fetchrow.side_effect = [
        {"department": "tax", "active": True},
        {"id": 11898, "assigned_to": "surya@balizero.com", "created_by": "surya@balizero.com"},
    ]

    async def _resend_invitation(*, client_id: int, created_by: str) -> dict[str, object]:
        return {
            "client_id": client_id,
            "client_name": "Test Client",
            "email": "client@example.com",
            "invite_url": INVITE_PATH_TEMPLATE.format(token="tok-123"),
            "token": "tok-123",
            "created_by": created_by,
        }

    fake_service.resend_invitation = _resend_invitation  # type: ignore[assignment]

    with patch(
        "backend.app.routers.portal_invite.send_portal_invite_email",
        new=AsyncMock(),
    ):
        response = await resend_invitation(
            client_id=11898,
            current_user={"email": "kadek.tax@balizero.com", "role": "Tax Manager"},
            invite_service=fake_service,  # type: ignore[arg-type]
            db_pool=mock_db_pool,
        )
    assert response["success"] is True


@pytest.mark.asyncio
async def test_resend_invitation_rejects_non_tax_non_assigned_staff(
    mock_db_pool: MagicMock,
) -> None:
    mock_db_pool._mock_conn.fetchrow.side_effect = [
        {"department": None, "active": True},
        {"id": 11898, "assigned_to": "surya@balizero.com", "created_by": "surya@balizero.com"},
    ]

    with pytest.raises(HTTPException) as exc:
        await resend_invitation(
            client_id=11898,
            current_user={"email": "reception@balizero.com", "role": "Reception"},
            invite_service=FakeInviteService(),  # type: ignore[arg-type]
            db_pool=mock_db_pool,
        )

    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_mailed_link_uses_the_live_portal_default_and_the_real_path(
    mock_db_pool: MagicMock,
) -> None:
    """The link the client clicks, composed by the two halves that really build it.

    Deliberately does NOT monkeypatch `frontend_portal_url`: the production
    machine has FRONTEND_PORTAL_URL unset (measured 2026-09-10), so the FIELD
    DEFAULT is what ships in the mail, and a test that patches the value can
    stay green while the default rots. The path half comes from the service's
    own `INVITE_PATH_TEMPLATE`, not from a hand-written string. The shared
    fixture above used to mint `/portal/invite?token=`, a path
    `InviteService.create_invitation` has not produced for a long time — it now
    reads the same template, so no case in this file can assert a link shape
    the service cannot produce (cross-family review + independent Gear-3 gate,
    2026-09-10).
    """
    db_pool = mock_db_pool
    db_pool._mock_conn.fetchrow.return_value = {
        "id": 11898,
        "assigned_to": None,
        "created_by": None,
        "email": "client@example.com",
    }

    with patch(
        "backend.app.routers.portal_invite.send_portal_invite_email",
        new=AsyncMock(),
    ) as mock_sender:
        await send_invitation(
            SendInviteRequest(client_id=11898, email="client@example.com"),
            current_user={"email": "zero@balizero.com", "role": "Founder"},
            invite_service=FakeInviteService(),  # type: ignore[arg-type]
            db_pool=db_pool,
        )

    assert (
        mock_sender.await_args.kwargs["invite_url"]
        == "https://my.balizero.com/portal/register?token=tok-123"
    )
