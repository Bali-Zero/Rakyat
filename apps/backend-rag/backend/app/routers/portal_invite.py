"""
ZANTARA Client Portal - Invitation Flow Router

Handles client invitation and registration:
1. Team sends invite → client receives email with link
2. Client opens the link and presses one button → signed in (a PIN is optional)
3. An old link → a fresh sign-in link to the address on record

Created: 2025-12-30
"""

from typing import Any

import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator

from backend.app.core.config import settings
from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers.auth import (
    LoginResponse,
    open_client_session,
    refuse_sign_in_link,
    send_sign_in_link,
)
from backend.app.services.internal_email import send_internal_email
from backend.app.utils.crm_utils import is_active_tax_department_member, verify_client_access
from backend.app.utils.logging_utils import get_logger
from backend.app.utils.service_accounts import is_human_team_member
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.garuda_portal.customer_email import portal_email
from backend.services.portal import InviteService
from backend.services.portal.invite_service import (
    InvitationAddressNotOnRecord,
    comparable_address,
)
from backend.services.portal.portal_mail import invitation_email

logger = get_logger(__name__)

router = APIRouter(prefix="/api/portal/invite", tags=["portal-invite"])


# ================================================
# PYDANTIC MODELS
# ================================================


class SendInviteRequest(BaseModel):
    """Request to send invitation to a client"""

    client_id: int
    email: EmailStr


class ValidateTokenResponse(BaseModel):
    """Response from token validation"""

    valid: bool = False
    error: str | None = None
    message: str | None = None
    client_name: str | None = None
    email: str | None = None
    invitation_id: int | None = None
    client_id: int | None = None


class CompleteRegistrationRequest(BaseModel):
    """Request to complete registration with PIN"""

    token: str
    pin: str

    @field_validator("pin")
    @classmethod
    def validate_pin(cls, v: str) -> str:
        """Validate PIN is 4-6 digits"""
        if not v.isdigit():
            raise ValueError("PIN must contain only digits")
        if len(v) < 4 or len(v) > 6:
            raise ValueError("PIN must be 4-6 digits")
        return v


class InvitationLinkRequest(BaseModel):
    """The token of an invitation link, sent in the body so no access log holds it"""

    token: str = Field(min_length=1, max_length=512)


class RegistrationResponse(BaseModel):
    """Response from registration completion"""

    success: bool
    message: str
    user_id: str | None = None  # UUID string from team_members
    redirect_to: str | None = None


# ================================================
# HELPER FUNCTIONS
# ================================================


def get_invite_service(db_pool: asyncpg.Pool = Depends(get_database_pool)) -> InviteService:
    """Dependency injection for InviteService"""
    return InviteService(db_pool)


async def send_portal_invite_email(
    *,
    to: str,
    client_name: str,
    invite_url: str,
    db_pool: asyncpg.Pool,
    client_id: int,
    consultant_name: str | None = None,
    garuda_voa: bool = False,
) -> None:
    """Send a client portal invite through the canonical Brevo adapter."""
    await send_internal_email(
        to=to,
        subject=(
            "Open your Visa on Arrival portal | Bali Zero"
            if garuda_voa
            else "Your Bali Zero portal is ready"
        ),
        body=(
            portal_email(invite_url)
            if garuda_voa
            else invitation_email(client_name, invite_url, consultant_name)
        ),
        log_context=f"portal invite client={client_id}",
        raise_on_failure=True,
        email_type="portal_invitation",
        pool=db_pool,
        client_id=client_id,
    )


def _invitation_public_view(result: dict[str, Any]) -> dict[str, Any]:
    """Strip the raw invite credential from a service result before it goes in a response.

    `token` and any URL that embeds it (`invite_url`) are the credential that
    completes registration and takes over — or reactivates — a client's portal
    account (`POST /api/portal/invite/complete` is public, unauthenticated).
    The only legitimate channel for either value is the Brevo email built by
    `send_portal_invite_email`. This view is applied at the ROUTER boundary,
    never inside `InviteService`, because `send_invitation` still needs the
    raw token/URL to build that email before stripping the HTTP response.
    """
    return {key: value for key, value in result.items() if key not in {"token", "invite_url"}}


async def _verify_invite_write_access(client_id: int, current_user: dict, conn) -> None:
    """Client-level write gate for the two portal-invite MUTATIONS (send/resend).

    Standard rule: admin, or the team member assigned to (or who created)
    this client (`verify_client_access(write=True)`). Widened 2026-09-14
    (Zero mandate): a caller whose ACTIVE `team_members` row has
    `department = 'tax'` may invite/resend for ANY client — measured that
    day, every tax role (`tax@`, `angel.tax@`, `kadek.tax@`, `dewaayu.tax@`,
    `faysha.tax@`) has 0 assigned clients, so the standard rule locked all of
    them out of inviting anyone. The client row must still exist: a tax
    caller for a nonexistent/deleted client still gets 404, same as the
    admin/assigned path, so this never becomes a silent no-op write.

    Deliberately NOT applied to `get_client_invitations` (a read, not a
    write) or to any revoke path — this router has none; see PR description.
    """
    if await is_active_tax_department_member(current_user, conn):
        row = await conn.fetchrow(
            "SELECT id FROM clients WHERE id = $1 AND deleted_at IS NULL", client_id
        )
        if not row:
            raise HTTPException(status_code=404, detail="Client not found")
        return

    await verify_client_access(client_id, current_user, conn, allow_assigned=True, write=True)


_NO_ADDRESS_ON_RECORD = (
    "This client has no e-mail on the client record. "
    "Add the client's e-mail to the client record first, then send the invitation."
)
_ONLY_THE_ADDRESS_ON_RECORD = (
    "Invitations are sent only to the e-mail on the client record. "
    "Update the client's e-mail on the client record first, then send the invitation."
)
#: What a failed delivery reports. The sender's exception text can carry the
#: recipient or provider internals, so neither the answer nor the log repeats it.
_DELIVERY_FAILED = "delivery_failed"


async def _stored_invite_address(client_id: int, requested: str | None, conn) -> str:
    """Return the e-mail on the client record, the only address an invitation may go to.

    The address an invitation is sent to becomes the client's login identity, so it is
    never taken from the request: a request address that is not the stored one, compared
    as `comparable_address` spells both, is refused, and so is a client with no stored
    address. With no request address the stored one is used.
    """
    row = await conn.fetchrow(
        "SELECT email FROM clients WHERE id = $1 AND deleted_at IS NULL", client_id
    )
    stored = ((row["email"] if row else None) or "").strip()
    if not stored:
        raise HTTPException(status_code=422, detail=_NO_ADDRESS_ON_RECORD)
    if requested is not None and comparable_address(stored) != comparable_address(str(requested)):
        raise HTTPException(status_code=422, detail=_ONLY_THE_ADDRESS_ON_RECORD)
    return stored


# ================================================
# TEAM-SIDE ENDPOINTS (Require team auth)
# ================================================


@router.post("/send")
async def send_invitation(
    request: SendInviteRequest,
    current_user: dict = Depends(get_current_user),
    invite_service: InviteService = Depends(get_invite_service),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Send invitation to a client (team member action).

    Requires team authentication. Creates invite token and sends email via Brevo.
    """
    # Verify team member role — neither a client nor a service account. This
    # mints a live Brevo invitation email, so "not a client" is the wrong test.
    if not is_human_team_member(current_user.get("role")):
        raise HTTPException(
            status_code=403,
            detail="Clients cannot send invitations",
        )

    # Client-level access check: a human team role alone is not enough — the
    # caller must be assigned to (or admin over) THIS client, OR be an active
    # tax-department member (see `_verify_invite_write_access`). write=True
    # (inside the fallback) also denies machine principals by construction (a
    # service-account email matches neither assigned_to nor created_by). Runs
    # before the try block below so the HTTPException(403/404) raised here is
    # never swallowed by the generic `except Exception` inside it.
    async with db_pool.acquire() as conn:
        await _verify_invite_write_access(request.client_id, current_user, conn)
        invite_email = await _stored_invite_address(request.client_id, request.email, conn)

    try:
        result = await invite_service.create_invitation(
            client_id=request.client_id,
            email=invite_email,
            created_by=current_user.get("email", "system"),
        )

        # Build full invite URL
        # No rstrip here on purpose: the trailing slash is normalised on the
        # SETTING itself, so this router and the GARUDA outbox handler — the
        # other consumer of the same value — cannot disagree about it.
        base_url = settings.frontend_portal_url
        full_invite_url = f"{base_url}{result['invite_url']}"

        # Try to send email via the canonical Brevo adapter.
        email_sent = False
        email_error = None
        try:
            await send_portal_invite_email(
                to=invite_email,
                client_name=result["client_name"],
                invite_url=full_invite_url,
                db_pool=db_pool,
                client_id=request.client_id,
            )
            email_sent = True
            logger.info(f"Invitation email sent (client_id={request.client_id})")
        except Exception as email_err:
            email_error = _DELIVERY_FAILED
            logger.warning(
                "Invitation email not sent (client_id=%s, error=%s)",
                request.client_id,
                type(email_err).__name__,
            )

        logger.info(
            f"Invitation created for client {request.client_id} by {redact_identifier_for_log(current_user.get('email'))}",
        )

        return {
            "success": True,
            "message": "Invitation created"
            + (" and email sent" if email_sent else " (email not sent - check email service)"),
            "email_sent": email_sent,
            "email_error": email_error if not email_sent else None,
            # `full_invite_url` (built above, purely for the Brevo email) is
            # deliberately NOT included here — it embeds the same raw token as
            # `invite_url` and would defeat the point of stripping it.
            "data": _invitation_public_view(result),
        }

    except InvitationAddressNotOnRecord as e:
        raise HTTPException(status_code=422, detail=_ONLY_THE_ADDRESS_ON_RECORD) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error(
            "Failed to create invitation for client %s: %s", request.client_id, type(e).__name__
        )
        raise HTTPException(
            status_code=500,
            detail="Failed to create invitation",
        ) from e


@router.get("/client/{client_id}")
async def get_client_invitations(
    client_id: int,
    current_user: dict = Depends(get_current_user),
    invite_service: InviteService = Depends(get_invite_service),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Get all invitations for a client (team member action).

    Returns invitation history with status (pending/used/expired).
    """
    if not is_human_team_member(current_user.get("role")):
        raise HTTPException(
            status_code=403,
            detail="Clients cannot view invitation history",
        )

    # See send_invitation for the rationale — same client-level gate, run
    # before the try block so its HTTPException is never rewritten to a 500.
    async with db_pool.acquire() as conn:
        await verify_client_access(client_id, current_user, conn, allow_assigned=True, write=True)

    try:
        invitations = await invite_service.get_client_invitations(client_id)
        return {
            "success": True,
            "data": invitations,
        }
    except Exception as e:
        logger.error("Failed to get invitations for client %s: %s", client_id, e)
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve invitations",
        ) from e


@router.post("/resend/{client_id}")
async def resend_invitation(
    client_id: int,
    current_user: dict = Depends(get_current_user),
    invite_service: InviteService = Depends(get_invite_service),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Resend invitation to a client (creates new token).
    """
    if not is_human_team_member(current_user.get("role")):
        raise HTTPException(
            status_code=403,
            detail="Clients cannot resend invitations",
        )

    # See send_invitation for the rationale — same client-level gate, run
    # before the try block so its HTTPException is never rewritten to a 500.
    async with db_pool.acquire() as conn:
        await _verify_invite_write_access(client_id, current_user, conn)

    try:
        result = await invite_service.resend_invitation(
            client_id=client_id,
            created_by=current_user.get("email", "system"),
        )

        full_invite_url = f"{settings.frontend_portal_url}{result['invite_url']}"
        email_sent = False
        email_error = None
        try:
            await send_portal_invite_email(
                to=result["email"],
                client_name=result["client_name"],
                invite_url=full_invite_url,
                db_pool=db_pool,
                client_id=client_id,
            )
            email_sent = True
            logger.info(f"Invitation email sent (client_id={client_id})")
        except Exception as email_err:
            email_error = _DELIVERY_FAILED
            logger.warning(
                "Invitation email not sent (client_id=%s, error=%s)",
                client_id,
                type(email_err).__name__,
            )

        logger.info(
            f"Invitation resent for client {client_id} by {redact_identifier_for_log(current_user.get('email'))}"
        )

        return {
            "success": True,
            "message": "Invitation resent"
            + (" and email sent" if email_sent else " (email not sent - check email service)"),
            "email_sent": email_sent,
            "email_error": email_error if not email_sent else None,
            "data": _invitation_public_view(result),
        }

    except InvitationAddressNotOnRecord as e:
        raise HTTPException(status_code=422, detail=_ONLY_THE_ADDRESS_ON_RECORD) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to resend invitation to client %s: %s", client_id, type(e).__name__)
        raise HTTPException(
            status_code=500,
            detail="Failed to resend invitation",
        ) from e


# ================================================
# PUBLIC ENDPOINTS (No auth required)
# ================================================


@router.get("/validate/{token}")
async def validate_token(
    token: str,
    invite_service: InviteService = Depends(get_invite_service),
) -> ValidateTokenResponse:
    """
    Validate invitation token (public endpoint).

    Called when client clicks invite link. Returns client info if valid.
    """
    try:
        result = await invite_service.validate_token(token)

        if result is None:
            return ValidateTokenResponse(
                valid=False,
                error="invalid_token",
                message="This invitation link is invalid",
            )

        if "error" in result:
            return ValidateTokenResponse(
                valid=False,
                error=result["error"],
                message=result["message"],
            )

        return ValidateTokenResponse(
            valid=True,
            client_name=result["client_name"],
            email=result["email"],
            invitation_id=result["invitation_id"],
            client_id=result["client_id"],
        )

    except Exception as e:
        logger.error("Token validation failed: %s", type(e).__name__)
        return ValidateTokenResponse(
            valid=False,
            error="server_error",
            message="An error occurred while validating the invitation",
        )


@router.post("/complete")
async def complete_registration(
    request: CompleteRegistrationRequest,
    background_tasks: BackgroundTasks,
    invite_service: InviteService = Depends(get_invite_service),
) -> RegistrationResponse:
    """
    Complete client registration by setting PIN (public endpoint).

    Called after client validates token and sets their PIN.
    Creates user account and returns login redirect.
    """
    try:
        result = await invite_service.complete_registration(
            token=request.token,
            pin=request.pin,
        )

        from backend.services.portal.challenge_events import publish_registration_goal

        background_tasks.add_task(
            publish_registration_goal, invite_service.pool, result["client_id"]
        )

        logger.info(f"Client registration completed (client_id={result['client_id']})")

        return RegistrationResponse(
            success=True,
            message="Registration successful! You can now log in.",
            user_id=result["user_id"],
            redirect_to="/portal/login-upgraded",
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Registration failed: %s", type(e).__name__)
        raise HTTPException(
            status_code=500,
            detail="Registration failed. Please try again or contact support.",
        ) from e


@router.post("/enter", response_model=LoginResponse)
async def enter_portal(
    body: InvitationLinkRequest,
    background_tasks: BackgroundTasks,
    req: Request,
    response: Response,
    invite_service: InviteService = Depends(get_invite_service),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> LoginResponse:
    """
    Sign in with an invitation link, no PIN to choose (public endpoint).

    A POST, sent by the client's own press: mail scanners open links, and an
    invitation opens one session only.
    """
    try:
        login = await invite_service.enter(body.token)
    except ValueError:
        await refuse_sign_in_link(req, "Invitation not redeemable")

    from backend.services.portal.challenge_events import publish_registration_goal

    background_tasks.add_task(publish_registration_goal, invite_service.pool, login["client_id"])
    user = {
        "id": login["user_id"],
        "email": login["email"],
        "name": login["name"],
        "role": "client",
        "client_id": login["client_id"],
        "portal_access": True,
    }
    return await open_client_session(user, req, response, db_pool)


@router.post("/renew")
async def renew_link(
    body: InvitationLinkRequest,
    req: Request,
    invite_service: InviteService = Depends(get_invite_service),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Turn an old invitation link into a fresh sign-in link (public endpoint).

    The link is mailed to the address on the client record and to nowhere else; the
    answer is the same for every token and never names the address.
    """
    try:
        address = await invite_service.address_on_record(body.token)
    except Exception as e:
        logger.error("Invitation renewal lookup failed: %s", type(e).__name__)
        address = None
    if address:
        await send_sign_in_link(address, req, db_pool)
    return {
        "success": True,
        "message": "If this invitation is yours, a new sign-in link is on its way.",
    }
