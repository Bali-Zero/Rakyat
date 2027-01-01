"""
JWT Authentication Router
Real email+PIN authentication using bcrypt and JWT tokens
"""

from datetime import datetime, timedelta, timezone
from typing import Any, NoReturn
from urllib.parse import urlparse

import asyncpg
import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError
from pydantic import BaseModel, EmailStr

from backend.app.core.config import settings
from backend.app.dependencies import get_database_pool
from backend.app.models import UserProfile
from backend.app.utils.cookie_auth import clear_auth_cookies, get_jwt_from_cookie, set_auth_cookies
from backend.app.utils.jwt_decode import decode_jwt
from backend.app.utils.logging_utils import get_logger, log_error, log_warning
from backend.app.utils.service_accounts import is_group_staff, is_human_team_member
from backend.services.common.background import spawn
from backend.services.lead_capture.attribution import record_signin
from backend.services.pii.violation_store import hash_subject

logger = get_logger(__name__)

# Configuration
JWT_SECRET_KEY = settings.jwt_secret_key
JWT_ALGORITHM = settings.jwt_algorithm
JWT_ACCESS_TOKEN_EXPIRE_HOURS = settings.jwt_access_token_expire_hours

router = APIRouter(prefix="/api/auth", tags=["authentication"])
security = HTTPBearer(auto_error=False)

# ============================================================================
# Pydantic Models
# ============================================================================


class LoginRequest(BaseModel):
    """Login request model"""

    email: EmailStr
    pin: str | None = None
    password: str | None = None  # Alias for pin (backwards compatibility)

    @property
    def credentials(self) -> str:
        """Return pin or password, whichever is provided"""
        return self.pin or self.password or ""


class LoginResponse(BaseModel):
    """Login response model"""

    success: bool
    message: str
    data: dict[str, Any] | None = None


class MagicLinkRequest(BaseModel):
    """Request body for passwordless magic-link login (FASE 6)."""

    email: EmailStr


def _redirect_for_role(role: str) -> str:
    """Return the only post-auth destination owned by a user role."""
    return {
        "client": "/portal",
        "partner": "/portal/partner/dashboard",
    }.get(role, "/dashboard")


# ============================================================================
# Database Dependencies
# ============================================================================

# Use centralized database pool dependency

# ============================================================================
# Authentication Functions
# ============================================================================


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password against bcrypt hash"""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception as e:
        log_error(logger, "Password verification failed", error=e)
        return False


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> Any:
    """Create JWT access token with jti, type, and iat claims (S03 hardening)."""
    import uuid

    to_encode = data.copy()
    now = datetime.now(timezone.utc)

    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(hours=JWT_ACCESS_TOKEN_EXPIRE_HOURS)

    to_encode.update(
        {
            "exp": expire,
            # Preserve sub-second ordering so a token issued immediately after
            # revoke-all is distinguishable from one issued just before it.
            "iat": now.timestamp(),
            "jti": str(uuid.uuid4()),
            "type": "access",
        }
    )
    return jwt.encode(to_encode, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def _get_request_access_token(request: Request) -> str | None:
    """Extract the active access token without logging or returning its value."""
    authorization = request.headers.get("authorization", "")
    if authorization.startswith("Bearer "):
        token = authorization[7:].strip()
        if token:
            return token
    return get_jwt_from_cookie(request)


async def _revoke_request_session(request: Request) -> None:
    """Revoke the current JWT until its own expiry, when revocation is enabled."""
    if not settings.enable_token_revocation:
        logger.warning("Token revocation is disabled; logout is local-only")
        return

    token = _get_request_access_token(request)
    if token is None:
        # This is reachable only in isolated tests that override authentication.
        return

    try:
        payload = decode_jwt(
            token,
            JWT_SECRET_KEY,
            algorithms=[JWT_ALGORITHM],
        )
        jti = payload.get("jti")
        expires_at = payload.get("exp")
        if not isinstance(jti, str) or not jti or not isinstance(expires_at, (int, float)):
            raise HTTPException(status_code=401, detail="Invalid session token")
    except PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid session token") from exc

    ttl_seconds = max(1, int(expires_at - datetime.now(timezone.utc).timestamp()))

    try:
        from backend.core.redis_manager import RedisManager
        from backend.services.security.token_revocation import TokenRevocationService

        redis_client = RedisManager.get_instance().get_async_client()
        revocation_service = TokenRevocationService(redis_client=redis_client)
        await revocation_service.revoke_token(jti, ttl_seconds, reason="logout")
    except Exception as exc:
        logger.error("Token revocation failed during logout: %s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Session revocation service temporarily unavailable",
        ) from exc


def _extract_auth_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None,
) -> str | None:
    """Resolve JWT from Bearer credentials or nz_access_token httpOnly cookie."""
    if credentials is not None and credentials.credentials:
        token = credentials.credentials.strip()
        if token:
            return token
    access_token = _get_request_access_token(request)
    if access_token:
        return access_token
    return None


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """Get current authenticated user from JWT token (Bearer header or httpOnly cookie)."""
    credentials_exception = HTTPException(
        status_code=401,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    raw_token = _extract_auth_token(request, credentials)
    if not raw_token:
        raise credentials_exception

    try:
        payload = decode_jwt(
            raw_token,
            JWT_SECRET_KEY,
            algorithms=[JWT_ALGORITHM],
        )
        user_id: str = payload.get("sub")
        email: str = payload.get("email")
        if user_id is None or email is None:
            raise credentials_exception
    except PyJWTError as e:
        raise credentials_exception from e

    from backend.services.security.token_revocation import (
        RevocationStoreUnavailable,
        is_session_revoked,
    )

    try:
        if await is_session_revoked(payload):
            raise credentials_exception
    except RevocationStoreUnavailable as e:
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable",
        ) from e

    # Get user from database using connection pool
    async with db_pool.acquire() as conn:
        logger.debug("Validating user: %s", user_id)
        # COALESCE, not `full_name as name`: `full_name` is NULLABLE while
        # `name` is NOT NULL, and the two portal write paths only ever fill
        # ONE of them — `ensure_portal_profile` inserts `name` and never
        # `full_name`, and `complete_registration`'s existing-user branch
        # updates neither. Measured on production 2026-09-11: 455 of 540
        # `role='client'` rows carry `full_name IS NULL`, so `name` arrived
        # as None and `UserProfile(**current_user)` — where `name: str` is
        # required — raised a ValidationError that GET /api/auth/profile
        # turned into a bare HTTP 500. The portal's Settings → Account tab
        # rendered "Unable to load profile." for 84% of clients (portal audit
        # finding F-03).
        query = """
            SELECT id::text, email,
                   COALESCE(full_name, name, email) as name,
                   role, 'active' as status, NULL::jsonb as metadata,
                   language as language_preference, avatar
            FROM team_members
            WHERE id::text = $1 AND email = $2 AND active = true
        """
        row = await conn.fetchrow(query, user_id, email)

        if not row:
            log_warning(logger, "User validation failed", user_id=user_id)
            raise credentials_exception

        logger.debug("User validated: %s", user_id)
        return dict(row)


# ============================================================================
# PANOPTICON: Auto Clock-In
# ============================================================================


async def _auto_clockin_if_needed(
    pool: asyncpg.Pool,
    user_id: str,
    email: str,
    role: str,
) -> bool:
    """Auto-clock-in team member on first login of the day. Never raises."""
    # Clients were already excluded here; service accounts are excluded for the
    # same reason and were not, because they had no role of their own. The
    # login-healthcheck probe signs in every 5 minutes on a @balizero.com
    # address, so the email guard below cannot see it — only the role can.
    if not is_human_team_member(role) or not email.endswith("@balizero.com"):
        return False
    # A user id is free text and an old one can have the shape of an address: log its hash then.
    user_ref = hash_subject(user_id) if "@" in str(user_id) else user_id
    try:
        async with pool.acquire() as conn:
            existing = await conn.fetchval(
                """
                SELECT count(*) FROM team_timesheet
                WHERE user_id = $1
                  AND action_type = 'clock_in'
                  AND timestamp AT TIME ZONE 'Asia/Makassar' >= (NOW() AT TIME ZONE 'Asia/Makassar')::date
                """,
                user_id,
            )
            if existing > 0:
                return False
            await conn.execute(
                """
                INSERT INTO team_timesheet (user_id, email, action_type, metadata)
                VALUES ($1, $2, 'clock_in', '{"source": "auto_login"}'::jsonb)
                """,
                user_id,
                email,
            )
            logger.info("🟢 Auto clock-in: user_id=%s (from login)", user_ref)
            return True
    except Exception as exc:
        logger.warning("⚠️ Auto clock-in failed for user_id=%s: %s", user_ref, type(exc).__name__)
        return False


# ============================================================================
# API Endpoints
# ============================================================================


@router.post("/login", response_model=LoginResponse)
async def login(
    request: LoginRequest,
    req: Request,
    response: Response,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> LoginResponse:
    """
    User login with email and PIN

    Returns JWT token and user profile on successful authentication.
    Also sets httpOnly cookie with JWT token and CSRF cookie.
    """
    from backend.services.monitoring.audit_service import get_audit_service

    audit_service = get_audit_service()
    if not audit_service.pool:
        await audit_service.connect()

    client_ip = req.client.host if req else None
    user_agent = req.headers.get("user-agent") if req else None

    try:
        # S03-S3: Brute force detection
        brute_force = None
        try:
            from backend.core.redis_manager import RedisManager
            from backend.services.security.brute_force import (
                BruteForceDetector,
                report_armed_state,
            )

            redis_client = RedisManager.get_instance().get_async_client()
            # get_async_client() RETURNS None when Redis is unavailable, it does
            # not raise — so without this the detector below no-ops on every
            # call and the endpoint loses its rate limiting in total silence.
            report_armed_state(redis_client is not None)
            brute_force = BruteForceDetector(redis_client=redis_client)

            if await brute_force.is_blocked(client_ip or "", request.email):
                logger.warning(
                    "S03: Login blocked (brute force) ip_hash=%s user_hash=%s",
                    hash_subject(client_ip),
                    hash_subject(request.email),
                )
                raise HTTPException(
                    status_code=429,
                    detail="Too many failed attempts. Please try again later.",
                )
        except HTTPException:
            raise
        except Exception as e:
            # Was logger.debug — invisible in prod (fly.toml pins LOG_LEVEL=INFO).
            # Landing here means brute_force stayed None, so every `if brute_force:`
            # below is skipped and this login is unrate-limited. Logged inline
            # rather than via report_armed_state() because the import above is
            # itself inside the try and may be what failed.
            logger.error(
                "S03: login rate limiter NOT ARMED — brute-force detection could "
                "not be initialised, so this login has only the generic 120/min "
                "per-IP bucket: %s",
                e,
            )

        async with db_pool.acquire() as conn:
            # Real database authentication using team_members
            # Use case-insensitive query to handle email case variations
            # A soft-deleted CRM client must not be able to sign in.
            #
            # Until 2026-09-11 this query hit `team_members` alone, with no
            # join to `clients` — so a client whose CRM record carried
            # `deleted_at` but whose `team_members` row was still
            # `active`/`portal_access` with a real PIN logged in
            # successfully. Most portal endpoints then 404'd on first use
            # (the "BUG C" fixes: `portal_dashboard.py`, `portal.py:262`,
            # `send_message`), but not all of them, so the result was a
            # partially-open door rather than the clean cutoff the repo's
            # own comments state as the intent (portal audit bridge F4).
            #
            # Gating HERE closes the whole class, including endpoints added
            # later that forget the filter. `linked_client_id IS NULL` keeps
            # every staff login — which has no client row — untouched; the
            # no-row branch below is the existing generic failure, so this
            # adds no enumeration signal.
            query = """
                SELECT tm.id, tm.email,
                       COALESCE(tm.full_name, tm.name) as name,
                       tm.pin_hash as password_hash, tm.role,
                       'active' as status, NULL::jsonb as metadata,
                       tm.language as language_preference,
                       tm.active, tm.avatar, tm.linked_client_id,
                       tm.portal_access
                FROM team_members tm
                LEFT JOIN clients c ON c.id = tm.linked_client_id
                WHERE LOWER(tm.email) = LOWER($1)
                  AND (tm.linked_client_id IS NULL OR c.deleted_at IS NULL)
            """
            user = await conn.fetchrow(query, request.email)

            if not user:
                await audit_service.log_auth_event(
                    email=request.email,
                    action="failed_login",
                    success=False,
                    ip_address=client_ip,
                    user_agent=user_agent,
                    failure_reason="User not found",
                )
                if brute_force:
                    try:
                        await brute_force.record_failure(client_ip or "", request.email)
                    except Exception as exc:
                        # UU PDP audit: failure to record a brute-force attempt
                        # must not hide the underlying error, even though the
                        # 401 path still proceeds (graceful degradation).
                        logger.warning(
                            "auth.brute_force_record_failed error_type=%s ip_hash=%s",
                            type(exc).__name__,
                            hash_subject(client_ip),
                        )
                raise HTTPException(status_code=401, detail="Invalid email or PIN")

            # Group staff hold an HR card, never an app login: same path as an inactive row.
            if not user["active"] or is_group_staff(user["role"]):
                await audit_service.log_auth_event(
                    email=request.email,
                    action="failed_login",
                    success=False,
                    ip_address=client_ip,
                    user_agent=user_agent,
                    failure_reason="Account inactive",
                )
                if brute_force:
                    try:
                        await brute_force.record_failure(client_ip or "", request.email)
                    except Exception as exc:
                        # UU PDP audit: failure to record a brute-force attempt
                        # must not hide the underlying error, even though the
                        # 401 path still proceeds (graceful degradation).
                        logger.warning(
                            "auth.brute_force_record_failed error_type=%s ip_hash=%s",
                            type(exc).__name__,
                            hash_subject(client_ip),
                        )
                raise HTTPException(status_code=401, detail="Account inactive")

            # Verify PIN
            if not verify_password(request.credentials, user["password_hash"]):
                await audit_service.log_auth_event(
                    email=request.email,
                    action="failed_login",
                    success=False,
                    ip_address=client_ip,
                    user_agent=user_agent,
                    failure_reason="Invalid PIN",
                )
                if brute_force:
                    try:
                        await brute_force.record_failure(client_ip or "", request.email)
                    except Exception as exc:
                        # UU PDP audit: failure to record a brute-force attempt
                        # must not hide the underlying error, even though the
                        # 401 path still proceeds (graceful degradation).
                        logger.warning(
                            "auth.brute_force_record_failed error_type=%s ip_hash=%s",
                            type(exc).__name__,
                            hash_subject(client_ip),
                        )
                raise HTTPException(status_code=401, detail="Invalid email or PIN")

            # A valid PIN is not sufficient to establish a portal session.
            # Keep this check after credential verification so the endpoint
            # does not disclose portal eligibility to unauthenticated callers,
            # and align PIN login with the magic-link eligibility contract.
            if user["role"] == "client" and (
                not user.get("portal_access") or user.get("linked_client_id") is None
            ):
                await audit_service.log_auth_event(
                    email=request.email,
                    action="failed_login",
                    success=False,
                    ip_address=client_ip,
                    user_agent=user_agent,
                    failure_reason="Portal access unavailable",
                )
                logger.warning("Portal PIN login denied for an ineligible client account")
                raise HTTPException(
                    status_code=403,
                    detail="Portal access is not available for this account",
                )

            # Update last login
            await conn.execute(
                "UPDATE team_members SET last_login = NOW(), failed_attempts = 0 WHERE id = $1",
                user["id"],
            )

            # S03-S3: Clear brute force counter on success
            if brute_force:
                try:
                    await brute_force.clear_on_success(client_ip or "", request.email)
                except Exception as exc:
                    # UU PDP audit: failing to clear the counter only inflates
                    # lockout risk on the next attempt; login itself proceeds.
                    logger.warning(
                        "auth.brute_force_clear_failed error_type=%s ip_hash=%s",
                        type(exc).__name__,
                        hash_subject(client_ip),
                    )

            # Create JWT token with role-specific data
            jwt_data = {
                "sub": str(user["id"]),
                "email": user["email"],
                "role": user["role"],
            }

            # Bind portal sessions to the authoritative client record. Refresh
            # already emits this claim; login must use the same contract.
            if user["role"] == "client" and user.get("linked_client_id"):
                jwt_data["client_id"] = user["linked_client_id"]

            access_token_expires = timedelta(hours=JWT_ACCESS_TOKEN_EXPIRE_HOURS)
            access_token = create_access_token(
                data=jwt_data,
                expires_delta=access_token_expires,
            )

            # Determine redirect based on role. Partner users have a dedicated,
            # data-minimized portal and must never land in the team dashboard or
            # the client tenant surface.
            redirect_to = _redirect_for_role(user["role"])

            # Prepare user profile
            user_profile = {
                "id": str(user["id"]),
                "email": user["email"],
                "name": user["name"],
                "role": user["role"],
                "status": user["status"],
                "avatar": user.get("avatar"),
                "metadata": user.get("metadata"),
                "language_preference": user.get("language_preference", "en"),
            }

            # Add client-specific fields
            if user["role"] == "client":
                user_profile["client_id"] = user.get("linked_client_id")
                user_profile["portal_access"] = user.get("portal_access", False)

            # Log success
            await audit_service.log_auth_event(
                email=user["email"],
                action="login",
                success=True,
                ip_address=client_ip,
                user_agent=user_agent,
                user_id=str(user["id"]),
            )

            # PANOPTICON: Auto clock-in on team login
            # Stale caller-side gate removed: `!= "client"` duplicated, less
            # correctly, the guard `_auto_clockin_if_needed` already applies as
            # its own first statement (`is_human_team_member`, see there). Under
            # the old gate a service-role login (e.g. the login-healthcheck
            # probe, role='monitoring') still spawned a coroutine that the
            # callee immediately rejected before any write — ~288/day of
            # pointless spawns, never an attendance record. This makes the
            # caller agree with the callee instead of relying on the callee to
            # catch what the caller let through.
            if is_human_team_member(user["role"]):
                spawn(
                    _auto_clockin_if_needed(db_pool, str(user["id"]), user["email"], user["role"]),
                    name=f"auto-clockin:{user['email']}",
                )

            # Set httpOnly JWT cookie and CSRF cookie
            csrf_token = set_auth_cookies(
                response=response,
                jwt_token=access_token,
                max_age_hours=JWT_ACCESS_TOKEN_EXPIRE_HOURS,
            )

            record_signin(req, jwt_data, db_pool)
            return LoginResponse(
                success=True,
                message="Login successful",
                data={
                    "token": access_token,  # Keep for backward compatibility (WebSocket, mobile)
                    "token_type": "Bearer",
                    "expiresIn": JWT_ACCESS_TOKEN_EXPIRE_HOURS * 3600,
                    "user": user_profile,
                    "csrfToken": csrf_token,  # For frontend CSRF protection
                    "redirectTo": redirect_to,  # Role-based redirect for frontend
                },
            )
    except HTTPException:
        raise
    except Exception as e:
        log_error(logger, "Login error", error=e, exc_info=True)
        await audit_service.log_auth_event(
            email=request.email,
            action="failed_login",
            success=False,
            ip_address=client_ip,
            user_agent=user_agent,
            failure_reason=f"System error: {e!s}",
        )
        raise HTTPException(status_code=500, detail="Authentication service unavailable") from e


# ============================================================================
# Passwordless magic-link login (FASE 6)
# ============================================================================


def _synthetic_email_endpoint_is_safe(to_email: str, api_url: str) -> bool:
    """Keep reserved QA recipients on an explicit loopback mail sink."""
    if not to_email.strip().lower().endswith("@example.com"):
        return True

    try:
        parsed = urlparse(api_url)
        port = parsed.port
    except ValueError:
        return False

    return (
        parsed.scheme in {"http", "https"}
        and parsed.hostname in {"127.0.0.1", "::1", "localhost"}
        and port is not None
        and parsed.username is None
        and parsed.password is None
        and parsed.path == "/api/notifications/send-email"
        and not parsed.params
        and not parsed.query
        and not parsed.fragment
    )


async def _send_magic_link_email(to_email: str, name: str | None, link_url: str) -> bool:
    """Send the magic-link email via Brevo (from=zantara@balizero.com — fixed rule).

    Returns True on success; never raises (a send failure must not change the
    enumeration-safe HTTP response).
    """
    import html
    import os

    import httpx

    # The name is client-controlled text: shown as text, never as markup.
    greeting = f"Hello {html.escape(name)}," if name else "Hello,"
    html_body = (
        f"{greeting}<br><br>"
        "Use the secure link below to sign in to your Bali Zero client portal. "
        f"This link works once and expires in 15 minutes.<br><br>"
        f'<a href="{link_url}">Sign in to my.balizero.com</a><br><br>'
        "If you didn't request this, you can safely ignore this email — your "
        "account stays protected.<br><br>"
        "— Bali Zero"
    )
    api_url = os.getenv(
        "INTERNAL_EMAIL_API_URL",
        "https://nuzantara-rag.fly.dev/api/notifications/send-email",
    )
    api_key = os.getenv("NUZANTARA_API_KEY", "")
    if not _synthetic_email_endpoint_is_safe(to_email, api_url):
        logger.error("Magic-link email rejected unsafe synthetic-recipient endpoint")
        return False
    try:
        async with httpx.AsyncClient(timeout=30.0) as http_client:
            resp = await http_client.post(
                api_url,
                headers={"X-API-Key": api_key},
                json={
                    "to": to_email,
                    "subject": "Your Bali Zero portal sign-in link",
                    "body": html_body,
                    "email_type": "portal_login_link",
                },
            )
            resp.raise_for_status()
        logger.info("📧 Magic-link email dispatched via Brevo")
        return True
    except Exception as e:
        logger.warning("Magic-link email send failed: %s", e)
        return False


async def send_sign_in_link(email: str, req: Request, db_pool: asyncpg.Pool) -> None:
    """Mail a one-time sign-in link to `email` when it belongs to a portal client.

    Never raises and returns nothing, so no caller can tell its visitor whether the
    address is known.
    """
    from backend.services.portal.magic_link_service import MagicLinkService

    client_ip = req.client.host if req and req.client else None
    service = MagicLinkService(db_pool)

    try:
        result = await service.request_magic_link(email, created_ip=client_ip)
    except Exception as e:
        # Type only: a refused write names the address it was refused for.
        logger.error("Magic-link request failed: %s", type(e).__name__)
        result = {"token": None}

    raw_token = result.get("token")
    if raw_token:
        import os

        base = os.getenv("PORTAL_BASE_URL", "https://my.balizero.com").rstrip("/")
        link_url = f"{base}/portal/magic?token={raw_token}"
        spawn(
            _send_magic_link_email(result["email"], result.get("name"), link_url),
            name="magic-link-email",
        )


@router.post("/request-magic-link")
async def request_magic_link(
    body: MagicLinkRequest,
    req: Request,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Request a passwordless sign-in link for a registered portal client.

    Enumeration-safe: the response is identical whether or not the email maps to
    a portal account. A link is emailed only when the email IS an active portal
    client (and is not rate-limited).
    """
    await send_sign_in_link(body.email, req, db_pool)

    # Always the same body — never reveal account existence.
    return {
        "success": True,
        "message": "If an account exists for that email, a sign-in link is on its way.",
    }


@router.get("/verify-magic/{token}", response_model=LoginResponse)
async def verify_magic_link(
    token: str,
    req: Request,
    response: Response,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> LoginResponse:
    """
    Verify a magic-link token and establish a portal session.

    On success issues the SAME JWT + httpOnly cookie + CSRF token as a PIN login,
    so the client lands authenticated. The token is single-use and consumed here.
    """
    from backend.services.portal.magic_link_service import MagicLinkService

    user = await MagicLinkService(db_pool).verify_magic_link(token)
    if not user:
        await refuse_sign_in_link(req, "Invalid or expired magic link")
    return await open_client_session(user, req, response, db_pool)


async def _audit_link_sign_in(req: Request, **event: Any) -> None:
    """Record a link sign-in or its refusal; an audit failure never blocks the visitor."""
    from backend.services.monitoring.audit_service import get_audit_service

    try:
        audit_service = get_audit_service()
        if not audit_service.pool:
            await audit_service.connect()
        await audit_service.log_auth_event(
            ip_address=req.client.host if req and req.client else None,
            user_agent=req.headers.get("user-agent") if req else None,
            **event,
        )
    except Exception as e:
        logger.warning("Link sign-in audit failed: %s", type(e).__name__)


async def refuse_sign_in_link(req: Request, reason: str) -> NoReturn:
    """Audit a link that opens nothing and answer 401, the same for every reason."""
    await _audit_link_sign_in(
        req, email="unknown", action="failed_login", success=False, failure_reason=reason
    )
    raise HTTPException(status_code=401, detail="This sign-in link is invalid or expired.")


async def open_client_session(
    user: dict[str, Any], req: Request, response: Response, db_pool: asyncpg.Pool
) -> LoginResponse:
    """Issue the session of a PIN login to a client an e-mail link has identified."""
    jwt_data = {
        "sub": str(user["id"]),
        "email": user["email"],
        "role": user["role"],
    }
    if user["role"] == "client" and user.get("client_id"):
        jwt_data["client_id"] = user["client_id"]
    access_token = create_access_token(
        data=jwt_data,
        expires_delta=timedelta(hours=JWT_ACCESS_TOKEN_EXPIRE_HOURS),
    )

    await _audit_link_sign_in(
        req, email=user["email"], action="login", success=True, user_id=str(user["id"])
    )
    try:
        # Kita reads this column to tell who has been in; a PIN login writes it too.
        async with db_pool.acquire() as conn:
            await conn.execute(
                "UPDATE team_members SET last_login = NOW() WHERE id = $1", str(user["id"])
            )
    except Exception as e:
        logger.warning("Link sign-in time not recorded: %s", type(e).__name__)

    csrf_token = set_auth_cookies(
        response=response,
        jwt_token=access_token,
        max_age_hours=JWT_ACCESS_TOKEN_EXPIRE_HOURS,
    )

    record_signin(req, jwt_data, db_pool)
    return LoginResponse(
        success=True,
        message="Login successful",
        data={
            "token": access_token,
            "token_type": "Bearer",
            "expiresIn": JWT_ACCESS_TOKEN_EXPIRE_HOURS * 3600,
            "user": {
                "id": str(user["id"]),
                "email": user["email"],
                "name": user["name"],
                "role": user["role"],
                "client_id": user.get("client_id"),
                "portal_access": user.get("portal_access", False),
            },
            "csrfToken": csrf_token,
            "redirectTo": "/portal",
        },
    )


@router.get("/profile", response_model=UserProfile)
async def get_profile(current_user: dict = Depends(get_current_user)) -> UserProfile:
    """Get current user profile"""
    return UserProfile(**current_user)


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    _current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Revoke the active JWT and clear authentication cookies."""
    await _revoke_request_session(request)
    clear_auth_cookies(response)
    return {"success": True, "message": "Logout successful"}


@router.get("/check")
async def check_auth(current_user: dict = Depends(get_current_user)) -> dict[str, Any]:
    """Check if current session is valid"""
    return {
        "valid": True,
        "user": {
            "id": current_user["id"],
            "email": current_user["email"],
            "role": current_user["role"],
        },
    }


@router.get("/csrf-token")
async def get_csrf_token() -> Any:
    """
    Generate CSRF token and session ID for frontend security.
    Returns token in both JSON body and response headers.
    """
    import secrets

    # Generate CSRF token (32 bytes = 64 hex chars)
    csrf_token = secrets.token_hex(32)

    # Generate session ID
    from datetime import datetime, timezone

    session_id = (
        f"session_{int(datetime.now(timezone.utc).timestamp() * 1000)}_{secrets.token_hex(16)}"
    )

    # Return in both JSON and headers
    return {"csrfToken": csrf_token, "sessionId": session_id}

    # Note: FastAPI Response model doesn't support setting headers directly in decorator
    # Headers will be set in the endpoint function


@router.post("/refresh", response_model=LoginResponse)
async def refresh_token(
    response: Response,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> LoginResponse:
    """
    Refresh JWT access token

    Generates a new access token for the authenticated user without requiring
    re-authentication. The user must provide a valid current token.
    Also updates the httpOnly cookie with the new token.
    """
    try:
        # Verify user is still active
        async with db_pool.acquire() as conn:
            query = """
                SELECT id, email,
                       COALESCE(full_name, name) as name,
                       role, 'active' as status,
                       NULL::jsonb as metadata, language as language_preference,
                       linked_client_id, portal_access, avatar
                FROM team_members
                WHERE id::text = $1 AND email = $2 AND active = true
            """
            user = await conn.fetchrow(query, current_user["id"], current_user["email"])

            if not user:
                raise HTTPException(status_code=401, detail="User not found or inactive")

            # Create JWT token with role-specific data
            jwt_data = {
                "sub": str(user["id"]),
                "email": user["email"],
                "role": user["role"],
            }

            # For client users, include linked_client_id in JWT
            if user["role"] == "client" and user.get("linked_client_id"):
                jwt_data["client_id"] = user["linked_client_id"]

            access_token_expires = timedelta(hours=JWT_ACCESS_TOKEN_EXPIRE_HOURS)
            access_token = create_access_token(
                data=jwt_data,
                expires_delta=access_token_expires,
            )

            # Determine redirect based on role
            redirect_to = _redirect_for_role(user["role"])

            # Prepare user profile
            user_profile = {
                "id": str(user["id"]),
                "email": user["email"],
                "name": user["name"],
                "role": user["role"],
                "status": user["status"],
                "avatar": user.get("avatar"),
                "metadata": user.get("metadata"),
                "language_preference": user.get("language_preference", "en"),
            }

            # Add client-specific fields
            if user["role"] == "client":
                user_profile["client_id"] = user.get("linked_client_id")
                user_profile["portal_access"] = user.get("portal_access", False)

            # Update httpOnly JWT cookie and CSRF cookie
            csrf_token = set_auth_cookies(
                response=response,
                jwt_token=access_token,
                max_age_hours=JWT_ACCESS_TOKEN_EXPIRE_HOURS,
            )

            return LoginResponse(
                success=True,
                message="Token refreshed successfully",
                data={
                    "token": access_token,  # Keep for backward compatibility
                    "token_type": "Bearer",
                    "expiresIn": JWT_ACCESS_TOKEN_EXPIRE_HOURS * 3600,
                    "user": user_profile,
                    "csrfToken": csrf_token,  # For frontend CSRF protection
                    "redirectTo": redirect_to,  # Role-based redirect
                },
            )
    except HTTPException:
        raise
    except Exception as e:
        log_error(logger, "Token refresh error", error=e, exc_info=True)
        raise HTTPException(status_code=500, detail="Token refresh failed") from e


@router.post("/revoke-all")
async def revoke_all_sessions(
    request: Request,
    response: Response,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Revoke all active sessions for the current user (S03-S2).

    Sets a timestamped user-level revocation key in Redis. Tokens issued at or
    before that instant are rejected; a subsequent login receives a valid JWT.
    """
    user_email = current_user.get("email", "")
    client_ip = request.client.host if request.client else None

    try:
        from backend.core.redis_manager import RedisManager
        from backend.services.security.token_revocation import TokenRevocationService

        redis_client = RedisManager.get_instance().get_async_client()
        revocation_svc = TokenRevocationService(redis_client=redis_client)
        await revocation_svc.revoke_all_user_tokens(user_email, reason="user_requested")
    except Exception as e:
        logger.error("S03-S2: Revoke-all failed: %s", type(e).__name__)
        raise HTTPException(
            status_code=503,
            detail="Session revocation service temporarily unavailable",
        ) from e

    # Audit log
    try:
        async with db_pool.acquire() as conn:
            from backend.services.security.audit_service import SecurityAuditService

            audit = SecurityAuditService()
            await audit.log_event(
                conn=conn,
                action="revoke_all",
                user_email=user_email,
                ip_address=client_ip,
                success=True,
                details={"reason": "user_requested"},
            )
    except Exception as e:
        logger.warning("S03-S2: Audit log failed for revoke-all: %s", e)

    clear_auth_cookies(response)
    return {"success": True, "message": "All sessions revoked"}


# ============================================================================
# JWT Only Authentication - No Mock Endpoints
# ============================================================================
