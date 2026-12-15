"""
NUZANTARA PRIME - Identity Router
HTTP API endpoints for authentication
"""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field

from backend.app.modules.identity.service import IdentityService
from backend.app.utils.cookie_auth import set_auth_cookies
from backend.services.pii.violation_store import hash_subject
from backend.services.security.brute_force import init_login_detector

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/team", tags=["identity"])

# Service instance (singleton)
_identity_service: IdentityService | None = None


def get_identity_service() -> IdentityService:
    """Get or create IdentityService instance"""
    global _identity_service
    if _identity_service is None:
        _identity_service = IdentityService()
    return _identity_service


# ============================================================================
# Request/Response Models
# ============================================================================


class LoginRequest(BaseModel):
    """Login request model"""

    email: EmailStr = Field(..., description="User email address")
    pin: str = Field(..., min_length=4, max_length=8, description="User PIN (4-8 digits)")


class LoginResponse(BaseModel):
    """Login response model (matches Node.js format exactly)"""

    success: bool
    sessionId: str
    token: str  # JWT token (kept for backward compatibility)
    user: dict  # User object
    permissions: list[str]
    personalizedResponse: bool
    loginTime: str  # ISO timestamp
    csrfToken: str | None = None  # CSRF token for frontend protection


# ============================================================================
# API Endpoints
# ============================================================================


@router.post("/login", response_model=LoginResponse)
async def team_login(request: LoginRequest, req: Request, response: Response) -> LoginResponse:
    """
    Team member login endpoint

    Replicates the exact behavior of Node.js /api/auth/team/login endpoint.

    - Validates email and PIN format
    - Authenticates user against database
    - Generates JWT token (7 days expiry)
    - Sets httpOnly cookie with JWT token
    - Returns user data and permissions

    Returns:
        LoginResponse with JWT token and user data
    """
    client_ip = req.client.host if req else None
    try:
        # S03-S3: same failed-attempt budget as the main login — the helper
        # builds the detector with the same thresholds and the same keys, so
        # a failure recorded on either route counts on the other.
        brute_force = await init_login_detector()

        blocked = False
        if brute_force:
            try:
                blocked = await brute_force.is_blocked(client_ip or "", request.email)
            except Exception as exc:
                # Same graceful degradation as the main login: a failing
                # limiter check must not stop the sign-in; this attempt is
                # served without the failure budget.
                logger.error(
                    "auth.brute_force_check_failed",
                    extra={
                        "error_type": type(exc).__name__,
                        "ip_hash": hash_subject(client_ip),
                        "user_hash": hash_subject(request.email),
                    },
                )

        if blocked:
            logger.warning(
                "S03: Login blocked (brute force) ip_hash=%s user_hash=%s",
                hash_subject(client_ip),
                hash_subject(request.email),
            )
            raise HTTPException(
                status_code=429,
                detail="Too many failed attempts. Please try again later.",
            )

        async def _record_failure() -> None:
            if not brute_force:
                return
            try:
                await brute_force.record_failure(client_ip or "", request.email)
            except Exception as exc:
                # Same graceful degradation as the main login: a failure to
                # record the attempt must not hide the underlying refusal.
                logger.warning(
                    "auth.brute_force_record_failed",
                    extra={
                        "error_type": type(exc).__name__,
                        "ip_hash": hash_subject(client_ip),
                    },
                )

        # Validate PIN format (4-8 digits, same as Node.js)
        if not request.pin.isdigit():
            await _record_failure()
            raise HTTPException(status_code=400, detail="Invalid PIN format. Must be 4-8 digits.")

        if len(request.pin) < 4 or len(request.pin) > 8:
            await _record_failure()
            raise HTTPException(status_code=400, detail="Invalid PIN format. Must be 4-8 digits.")

        # Get service instance
        identity_service = get_identity_service()

        # Authenticate user
        user = await identity_service.authenticate_user(email=request.email, pin=request.pin)

        if not user:
            await _record_failure()
            logger.warning("Team login refused")
            raise HTTPException(status_code=401, detail="Invalid email or PIN. Please try again.")

        # S03-S3: clear the same keys the main login clears on success.
        if brute_force:
            try:
                await brute_force.clear_on_success(client_ip or "", request.email)
            except Exception as exc:
                # Failing to clear only inflates lockout risk on the next
                # attempt; the login itself proceeds (same as the main login).
                logger.warning(
                    "auth.brute_force_clear_failed",
                    extra={
                        "error_type": type(exc).__name__,
                        "ip_hash": hash_subject(client_ip),
                    },
                )

        # Generate session ID (same format as Node.js)
        session_id = f"session_{int(datetime.now(timezone.utc).timestamp() * 1000)}_{user.id}"

        # Create JWT token
        token = identity_service.create_access_token(user, session_id)

        # Get permissions
        permissions = identity_service.get_permissions_for_role(user.role)

        # Set httpOnly JWT cookie and CSRF cookie (7 days = 168 hours)
        csrf_token = set_auth_cookies(
            response=response,
            jwt_token=token,
            max_age_hours=168,  # 7 days to match identity service token expiry
        )

        # Prepare response (matches Node.js format exactly)
        login_time = datetime.now(timezone.utc).isoformat()

        login_response = LoginResponse(
            success=True,
            sessionId=session_id,
            token=token,  # Keep for backward compatibility (WebSocket, mobile)
            user={
                "id": user.id,
                "name": user.name,
                "role": user.role,
                "department": user.department,
                "language": user.language or "en",
                "email": user.email,
            },
            permissions=permissions,
            personalizedResponse=user.personalized_response or False,
            loginTime=login_time,
            csrfToken=csrf_token,  # For frontend CSRF protection
        )

        logger.info(
            "Team login successful: member_hash=%s role=%s", hash_subject(user.id), user.role
        )

        return login_response

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Team login error: type=%s", type(e).__name__)
        raise HTTPException(status_code=500, detail="Authentication service unavailable") from None
