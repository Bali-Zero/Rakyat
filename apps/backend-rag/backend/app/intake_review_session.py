"""Verify staff sessions on the standalone Pro reader using the canonical Fly authority."""

import httpx
from fastapi import HTTPException, Request
from jwt import PyJWTError

from backend.app.core.config import settings
from backend.app.utils.cookie_auth import get_jwt_from_cookie, is_csrf_exempt, validate_csrf
from backend.app.utils.jwt_decode import decode_jwt
from backend.app.utils.service_accounts import is_human_team_member, normalize_role

# A user-supplied credential is sent only to this first-party, non-proxied route.
_AUTHORITY = "https://nuzantara-rag.fly.dev/api/auth/check"


def _unauthorized() -> HTTPException:
    return HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})


def _unavailable() -> HTTPException:
    return HTTPException(503, "Session verification temporarily unavailable")


async def require_review_session(request: Request) -> None:
    if len(request.headers.getlist("authorization")) > 1:
        raise _unauthorized()
    authorization = request.headers.get("authorization")
    if authorization is not None:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise _unauthorized()
        method = "jwt_header"
    else:
        token = get_jwt_from_cookie(request)
        if not token:
            raise _unauthorized()
        if not is_csrf_exempt(request) and not validate_csrf(request):
            raise HTTPException(403, "CSRF validation failed")
        method = "jwt_cookie"

    try:
        claims = decode_jwt(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except (PyJWTError, ValueError, TypeError):
        raise _unauthorized() from None
    if (
        claims.get("type") != "access"
        or not isinstance(claims.get("sub"), str)
        or not claims["sub"]
        or not isinstance(claims.get("email"), str)
        or not claims["email"]
        or not isinstance(claims.get("jti"), str)
        or not claims["jti"]
        or not isinstance(claims.get("iat"), (int, float))
    ):
        raise _unauthorized()
    if not isinstance(claims.get("role"), str) or not is_human_team_member(claims["role"]):
        raise HTTPException(403, "Staff session required")

    # Construct a fresh request to exclude incoming headers, shared cookies and
    # document/claim data. Each decision rechecks revocation and active membership.
    outbound = httpx.Request("GET", _AUTHORITY, headers={"Authorization": f"Bearer {token}"})
    try:
        reply = await request.app.state.review_authority.send(outbound, follow_redirects=False)
    except httpx.RequestError:
        raise _unavailable() from None
    if reply.status_code == 401:
        raise _unauthorized()
    if reply.status_code == 403:
        raise HTTPException(403, "Staff session required")
    if reply.status_code != 200:
        raise _unavailable()
    try:
        result = reply.json()
    except ValueError:
        raise _unavailable() from None
    if isinstance(result, dict) and result.get("valid") is False:
        raise _unauthorized()
    if not isinstance(result, dict) or result.get("valid") is not True:
        raise _unavailable()
    user = result.get("user")
    if not isinstance(user, dict) or not all(
        isinstance(user.get(k), str) and user[k] for k in ("id", "email", "role")
    ):
        raise _unavailable()
    if user["id"] != claims["sub"] or user["email"] != claims["email"]:
        raise _unauthorized()
    if not is_human_team_member(user["role"]) or normalize_role(user["role"]) != normalize_role(
        claims["role"]
    ):
        raise HTTPException(403, "Staff session changed; sign in again")
    request.state.user = {
        "id": user["id"],
        "email": user["email"],
        "role": user["role"],
        "auth_method": method,
    }
    request.state.auth_type = method
