"""
ZANTARA Client Portal - Main Router

Client-facing portal endpoints for:
- Dashboard overview
- Visa & Immigration status
- Company & Licenses
- Tax overview
- Documents
- Messages
- Settings/Preferences

All endpoints require client authentication (role='client').

Created: 2025-12-30
"""

from collections.abc import Callable, Coroutine
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import quote
from zoneinfo import ZoneInfo

import asyncpg
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from backend.app.core.config import settings
from backend.app.dependencies import get_database_pool
from backend.app.utils.logging_utils import get_logger, sanitize_for_log
from backend.core.cache import invalidate_cache
from backend.services.crm.document_reuse import reuse_proposals_for_practice
from backend.services.crm.waits_for import waits_for_practice
from backend.services.portal.upload_validation import (
    PORTAL_UPLOAD_MIME_TYPES,
    DuplicateDocumentError,
)
from backend.services.portal.upload_validation import (
    read_upload_bounded as _read_upload_bounded,
)
from backend.services.portal.upload_validation import (
    validate_upload_type as _validate_upload_type,
)

if TYPE_CHECKING:
    from backend.services.portal import PortalService
else:
    PortalService = Any

logger = get_logger(__name__)

router = APIRouter(prefix="/api/portal", tags=["portal"])

# ================================================
# PYDANTIC MODELS
# ================================================


# The widths of documents.document_type and portal_messages.subject. A longer value used to
# fail at the INSERT: for an upload, after the file was already in the client's Drive folder.
DOCUMENT_TYPE_MAX_LENGTH = 100
MESSAGE_SUBJECT_MAX_LENGTH = 255
# Not a product rule: a bound no typed message reaches, so that one request cannot store
# megabytes that every later read of the thread returns.
MESSAGE_CONTENT_MAX_LENGTH = 20_000


class SendMessageRequest(BaseModel):
    """Request to send a message"""

    model_config = ConfigDict(populate_by_name=True)

    content: str = Field(max_length=MESSAGE_CONTENT_MAX_LENGTH)
    subject: str | None = Field(default=None, max_length=MESSAGE_SUBJECT_MAX_LENGTH)
    practice_id: int | None = Field(
        default=None,
        validation_alias=AliasChoices("practice_id", "practiceId"),
    )


class UpdatePreferencesRequest(BaseModel):
    """Request to update LOCALE preferences.

    Notification consent is not settable here: `notification_prefs`
    (`PUT /api/portal/notifications/prefs`) is the single source of truth,
    because it is the only store `alert_dispatcher` reads. Declaring
    `email_notifications` / `whatsapp_notifications` on this endpoint is how
    the two came to disagree live (portal audit F-04): it answered
    `whatsapp_notifications: true` for an account whose enforced setting was
    false. Pydantic ignores unknown keys by default, so an older client build
    that still sends them keeps working — its values are simply no longer
    written anywhere.
    """

    language: Literal["it", "en", "id", "fr", "ru"] | None = None
    timezone: str | None = None


class PortalResponse(BaseModel):
    """Standard portal response"""

    success: bool
    data: dict | list | None = None
    message: str | None = None


# ================================================
# CLIENT AUTHENTICATION DEPENDENCY
# ================================================


# Superusers that can impersonate any client via ?as_client=<id>.
# Sourced from settings.admin_emails_set (HIGH-7, audit 2026-04-18) — was
# previously hardcoded to {"zero@balizero.com"}. Using a getter so ADMIN_EMAILS
# env var changes propagate without a module reload.
def _superuser_emails() -> frozenset[str]:
    return settings.admin_emails_set


async def _log_impersonation(
    conn: asyncpg.Connection,
    actor_email: str,
    actor_user_id: str | None,
    target_client_id: int,
    path: str,
) -> None:
    """Best-effort audit log for a superuser viewing another client's data."""
    try:
        from backend.services.security.audit_service import SecurityAuditService

        await SecurityAuditService().log_event(
            conn=conn,
            action="portal_impersonation",
            user_email=actor_email,
            user_id=actor_user_id,
            resource_type="client",
            resource_id=str(target_client_id),
            success=True,
            details={"path": path},
        )
    except Exception as e:  # never fail the request because audit broke
        logger.warning("impersonation audit log failed: %s", sanitize_for_log(e))


VIEW_AS_READ_ONLY_DETAIL = "The portal is read-only while viewing as a client"

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# Writes that stay open under view-as, as (METHOD, route template). Keep it
# tiny: POST /messages/{id}/read answers its normal success shape and writes
# nothing (the chat page fires it by itself), so it must not turn into a 403.
VIEW_AS_WRITE_ALLOWLIST: frozenset[tuple[str, str]] = frozenset(
    {("POST", "/api/portal/messages/{message_id}/read")}
)


def is_viewing_as_client(client: dict) -> bool:
    """True when a superuser looks at the portal as a client (?as_client=)."""
    return bool(client.get("impersonating"))


def _refuse_view_as_write(request: Request) -> None:
    """Raise 403 unless this request is a read (or the one allowlisted write).

    Fails closed: a method or route template that is not a string is refused
    before any set membership, so an unhashable value cannot raise TypeError.
    """
    method = getattr(request, "method", None)
    if not isinstance(method, str):
        raise HTTPException(status_code=403, detail=VIEW_AS_READ_ONLY_DETAIL)
    if method in SAFE_METHODS:
        return
    scope = getattr(request, "scope", None)
    route = scope.get("route") if isinstance(scope, dict) else None
    template = getattr(route, "path", None)
    if not isinstance(template, str) or (method, template) not in VIEW_AS_WRITE_ALLOWLIST:
        raise HTTPException(status_code=403, detail=VIEW_AS_READ_ONLY_DETAIL)


async def get_current_client(
    request: Request,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict:
    """
    Get current authenticated client from JWT token.

    Requires:
    - Valid JWT token (from middleware)
    - role = 'client' (bypassed for superusers — see SUPERUSER_EMAILS)
    - linked_client_id set (bypassed for superusers using ?as_client=<id>)

    Superuser impersonation:
        When the JWT belongs to a SUPERUSER_EMAILS account, a query string
        ?as_client=<client_id> overrides the normal lookup and the handler
        operates as if the caller were that client. Each hit is audit-logged
        (security_audit_log action='portal_impersonation').

    Returns:
        dict with: client_id, user_id, email, name, impersonating (bool)
    """
    # Get user from middleware
    if not hasattr(request.state, "user") or not request.state.user:
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = request.state.user
    user_email = (user.get("email") or "").lower()
    user_id = user.get("id") or user.get("user_id")
    is_superuser = user_email in _superuser_emails()

    # ---- Superuser impersonation path ----
    if is_superuser:
        as_client_raw = request.query_params.get("as_client")
        if not as_client_raw:
            # Superuser without as_client → fall through to normal lookup so
            # zero@ can still see their own linked profile if any. If they
            # don't have one (most likely) we 422 with a helpful message.
            async with db_pool.acquire() as conn:
                own = await conn.fetchrow(
                    "SELECT id, email, full_name FROM clients "
                    "WHERE LOWER(email) = LOWER($1) AND deleted_at IS NULL",
                    user_email,
                )
            if own:
                return {
                    "client_id": own["id"],
                    "user_id": str(user_id) if user_id else user_email,
                    "email": own["email"],
                    "name": own["full_name"],
                    "impersonating": False,
                }
            raise HTTPException(
                status_code=422,
                detail="Superuser: select a client via ?as_client=<id>",
            )

        try:
            as_client_id = int(as_client_raw)
        except ValueError as e:
            raise HTTPException(
                status_code=400,
                detail="as_client must be an integer",
            ) from e

        async with db_pool.acquire() as conn:
            target = await conn.fetchrow(
                "SELECT id, email, full_name FROM clients "
                "WHERE id = $1 AND deleted_at IS NULL",
                as_client_id,
            )
            if not target:
                raise HTTPException(
                    status_code=404,
                    detail=f"Client {as_client_id} not found",
                )
            await _log_impersonation(
                conn=conn,
                actor_email=user_email,
                actor_user_id=str(user_id) if user_id else None,
                target_client_id=as_client_id,
                path=str(request.url.path),
            )

        # The one place view-as is granted is the one place it is made
        # read-only: every route that resolves its client here (as a
        # dependency or in its body, under any prefix) is covered. The audit
        # row above is written first, so a refused attempt is recorded.
        _refuse_view_as_write(request)

        return {
            "client_id": target["id"],
            "user_id": str(user_id) if user_id else user_email,
            "email": target["email"],
            "name": target["full_name"],
            "impersonating": True,
        }

    # ---- Normal client path ----
    # Check role is client
    if user.get("role") != "client":
        raise HTTPException(
            status_code=403,
            detail="This endpoint is only accessible to clients",
        )

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="User ID not found in token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, email, full_name, linked_client_id, portal_access
            FROM team_members
            WHERE id = $1 AND role = 'client' AND active = true
            """,
            str(user_id),  # UUID as string, not int
        )

        if not row:
            raise HTTPException(
                status_code=403,
                detail="Client account not found or inactive",
            )

        if not row["portal_access"]:
            raise HTTPException(
                status_code=403,
                detail="Portal access not enabled for this account",
            )

        if not row["linked_client_id"]:
            raise HTTPException(
                status_code=403,
                detail="Client profile not linked to account",
            )

        client_row = await conn.fetchrow(
            "SELECT id FROM clients WHERE id = $1 AND deleted_at IS NULL",
            row["linked_client_id"],
        )
        if not client_row:
            raise HTTPException(
                status_code=403,
                detail="This portal account is no longer active. Please contact Bali Zero.",
            )

        return {
            "client_id": row["linked_client_id"],
            "user_id": row["id"],
            "email": row["email"],
            "name": row["full_name"],
            "impersonating": False,
        }


def get_portal_service(db_pool: asyncpg.Pool = Depends(get_database_pool)) -> PortalService:
    """Dependency injection for PortalService"""
    from backend.services.portal import PortalService as _PortalService

    return _PortalService(db_pool)


# ================================================
# DASHBOARD ENDPOINTS
# ================================================


@router.get("/dashboard")
async def get_dashboard(
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Get client dashboard overview.

    Returns summary of:
    - Active visa status
    - Company status
    - Tax status
    - Pending documents
    - Unread messages
    - Required actions
    """
    try:
        data = await portal_service.get_dashboard(
            client["client_id"],
            current_user=client,
        )
        return {
            "success": True,
            "data": data,
        }
    except ValueError as e:
        # BUG C: get_dashboard raises ValueError("Client X not found") when the
        # linked client row is gone / soft-deleted (it filters
        # `... WHERE id = $1 AND deleted_at IS NULL`). That's a not-found
        # condition, not an internal error — surface 404 so a soft-deleted
        # client's portal doesn't 500 the whole dashboard.
        logger.warning(f"Dashboard client not found for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(f"Failed to get dashboard for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to load dashboard",
        ) from e


# ================================================
# VISA & IMMIGRATION ENDPOINTS
# ================================================


@router.get("/visa")
async def get_visa_status(
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Get visa and immigration status.

    Returns:
    - Current visa details
    - Visa history
    - Immigration documents
    - Renewal warnings
    """
    try:
        data = await portal_service.get_visa_status(
            client["client_id"],
            current_user=client,
        )
        return {
            "success": True,
            "data": data,
        }
    except ValueError as e:
        # Client row is gone / soft-deleted (portal_service filters
        # `... WHERE id = $1 AND deleted_at IS NULL`) → not-found, not a 500.
        # Consistent with get_dashboard above (BUG C).
        logger.warning(f"Visa client not found for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(f"Failed to get visa status for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to load visa information",
        ) from e


# ================================================
# COMPANY ENDPOINTS
# ================================================


@router.get("/companies")
async def get_companies(
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Get list of client's companies.

    For multi-company support - returns all linked companies.
    """
    try:
        companies = await portal_service.get_companies(
            client["client_id"],
            current_user=client,
        )
        return {
            "success": True,
            "data": companies,
        }
    except ValueError as e:
        # CORRECTED 2026-08-20: portal_service.get_companies has no `deleted_at`
        # filter (unlike get_dashboard), so this branch does NOT cover a
        # soft-deleted client. No ValueError source is known on this path
        # today — neither an explicit `raise` nor an implicit one (the
        # mixins' only float()/int() calls are on NUMERIC columns and a
        # clock) — so it is currently unreachable. Kept as a defensive
        # not-found guard in case that changes.
        logger.warning(f"Companies client not found for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(f"Failed to get companies for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to load companies",
        ) from e


@router.get("/company/{company_id}")
async def get_company_detail(
    company_id: int,
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Get detailed company information.

    Returns:
    - Company profile
    - License status
    - Compliance calendar
    - Related documents
    """
    try:
        data = await portal_service.get_company_detail(
            client["client_id"],
            company_id,
            current_user=client,
        )
        if data is None:
            raise HTTPException(
                status_code=404,
                detail="Company not found or not accessible",
            )
        # Map snake_case → camelCase for frontend PortalCompany type.
        # Defensive: `ownership` can be None when the link row was deleted;
        # `data.get("ownership", {})` returns None (not {}) in that case,
        # which would then crash on `.get("is_primary")`.
        ownership = data.get("ownership") or {}
        data["isPrimary"] = ownership.get("is_primary", False)
        data["aktaNo"] = data.pop("akta_no", None)
        data["aktaDate"] = data.pop("akta_date", None)
        data["skNumber"] = data.pop("sk_number", None)
        data["taxOffice"] = data.pop("tax_office", None)
        data["companyStatus"] = data.pop("company_status", None)
        data["investmentType"] = data.pop("investment_type", None)
        data["authorizedCapital"] = data.pop("authorized_capital", None)
        return {
            "success": True,
            "data": data,
        }
    except HTTPException:
        raise
    except ValueError as e:
        # portal_service.get_company_detail raises ValueError("Company not
        # found or not accessible") when the client has no link to this
        # company_id -> not-found, not a 500. Consistent with get_dashboard
        # (BUG C) and the sibling not-found fix in #2149.
        logger.warning(
            f"Company {sanitize_for_log(company_id)} not found or not accessible for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}"
        )
        raise HTTPException(status_code=404, detail="Company not found") from e
    except Exception as e:
        logger.error(f"Failed to get company {sanitize_for_log(company_id)} for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to load company information",
        ) from e


@router.post("/company/{company_id}/select")
async def set_primary_company(
    company_id: int,
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Set primary company for dashboard context.
    """
    try:
        result = await portal_service.set_primary_company(
            client["client_id"],
            company_id,
            current_user=client,
        )
        return {
            "success": True,
            "message": "Primary company updated",
            "data": result,
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to set primary company: %s", sanitize_for_log(e))
        raise HTTPException(
            status_code=500,
            detail="Failed to update primary company",
        ) from e


# ================================================
# TAX ENDPOINTS
# ================================================


@router.get("/taxes")
async def get_tax_overview(
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Get tax overview and calendar.

    Returns:
    - Tax obligations status
    - Upcoming deadlines
    - Tax history
    """
    try:
        data = await portal_service.get_tax_overview(
            client["client_id"],
            current_user=client,
        )
        return {
            "success": True,
            "data": data,
        }
    except ValueError as e:
        # CORRECTED 2026-08-20: portal_service.get_tax_overview has no `deleted_at`
        # filter (unlike get_dashboard), so this branch does NOT cover a
        # soft-deleted client. No ValueError source is known on this path
        # today — neither an explicit `raise` nor an implicit one (the
        # mixins' only float()/int() calls are on NUMERIC columns and a
        # clock) — so it is currently unreachable. Kept as a defensive
        # not-found guard in case that changes.
        logger.warning(
            f"Client not found in get_tax_overview for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}"
        )
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(f"Failed to get tax overview for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to load tax information",
        ) from e


# ================================================
# DOCUMENT ENDPOINTS
# ================================================


@router.get("/documents")
async def get_documents(
    document_type: str | None = Query(None, description="Filter by document type"),
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Get client's documents.

    Only returns client-visible documents.
    Optional filter by document type.
    """
    try:
        documents = await portal_service.get_documents(
            client["client_id"],
            document_type=document_type,
            current_user=client,
        )
        return {
            "success": True,
            "data": documents,
        }
    except ValueError as e:
        # Client soft-deleted / gone (portal_service filters
        # `deleted_at IS NULL`) -> not-found, not a 500. Consistent
        # with get_dashboard (BUG C).
        logger.warning(f"Client not found in get_documents for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(f"Failed to get documents for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to load documents",
        ) from e


@router.post("/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    document_type: str = Form(..., max_length=DOCUMENT_TYPE_MAX_LENGTH),
    practice_id: int | None = Form(None),
    document_purpose: str | None = Form(None),
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Upload a document for the client.

    Accepts multipart form data with:
    - file: The document file
    - document_type: Type of document (passport, nib, etc.)
    - practice_id: Optional practice to link to
    - document_purpose: Optional client-facing note on why this document was
      provided (trust UX — shown back to the client in the vault)
    """
    # Validate file
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided")

    # Validate extension before reading the body.
    file_ext = "." + file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if file_ext not in PORTAL_UPLOAD_MIME_TYPES:
        allowed_extensions = ", ".join(PORTAL_UPLOAD_MIME_TYPES)
        raise HTTPException(
            status_code=400,
            detail=f"File type not allowed. Allowed types: {allowed_extensions}",
        )

    # Read one bounded chunk at a time and probe only one byte beyond the cap.
    try:
        content = await _read_upload_bounded(file)
    except ValueError as e:
        raise HTTPException(
            status_code=413,
            detail="File too large. Maximum size is 10MB",
        ) from e

    if not content:
        raise HTTPException(status_code=400, detail="File is empty")

    # Do not trust the multipart MIME header or filename extension alone.
    try:
        trusted_mime_type = _validate_upload_type(
            file_ext=file_ext,
            declared_mime_type=file.content_type,
            content=content,
        )
    except ValueError as e:
        raise HTTPException(status_code=415, detail=str(e)) from e

    # Cap the client-facing purpose note (trust UX field, not free-form storage)
    purpose = (document_purpose or "").strip() or None
    if purpose and len(purpose) > 500:
        purpose = purpose[:500]

    try:
        document = await portal_service.upload_document(
            client_id=client["client_id"],
            file_content=content,
            file_name=file.filename,
            document_type=document_type,
            mime_type=trusted_mime_type,
            practice_id=practice_id,
            document_purpose=purpose,
            current_user=client,
        )
        return {
            "success": True,
            "message": "Document uploaded successfully",
            "data": document,
        }
    except DuplicateDocumentError as e:
        # Same file name, same client, within the last hour: the client IS
        # found — say what actually happened, as a conflict, not a 404.
        logger.info(f"Duplicate upload rejected for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=409,
            detail=(
                "A file with this name was uploaded less than an hour ago. "
                "Rename the file or wait before uploading it again."
            ),
        ) from e
    except asyncpg.PostgresError as e:
        logger.error(f"Database error uploading document for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to upload document",
        ) from e
    except ValueError as e:
        msg = str(e)
        msg_lower = msg.lower()
        if "client" in msg_lower and "not found" in msg_lower:
            # Client soft-deleted / gone -> not-found, not a 500 (see get_dashboard).
            logger.warning(
                f"Client not found in upload_document for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}"
            )
            raise HTTPException(status_code=404, detail="Client not found") from e
        if "rate limit" in msg_lower:
            logger.warning(
                f"Upload rate limit in upload_document for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}"
            )
            raise HTTPException(status_code=429, detail="Upload rate limit exceeded. Please try again later.") from e
        logger.warning(
            f"Upload validation rejected in upload_document for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}"
        )
        raise HTTPException(status_code=400, detail="Document rejected by upload validation") from e
    except Exception as e:
        logger.error(f"Failed to upload document for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to upload document",
        ) from e


@router.get("/documents/{document_id}/download")
async def download_document(
    document_id: int,
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> Response:
    """
    Download a client-visible document through the portal proxy.

    The client never receives raw Google Drive URLs or file IDs.
    """
    try:
        document = await portal_service.download_document(
            client["client_id"],
            document_id,
            current_user=client,
        )
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found or not downloadable")

        file_name = document["file_name"]
        return Response(
            content=document["content"],
            media_type=document["mime_type"],
            headers={
                "Cache-Control": "private, no-store",
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(file_name)}",
            },
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            f"Failed to download document {sanitize_for_log(document_id)} for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}"
        )
        raise HTTPException(status_code=500, detail="Failed to download document") from e


@router.delete("/documents/{document_id}")
async def delete_document(
    document_id: int,
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Soft-delete a client-visible document.

    The document is hidden from the vault but recoverable for 30 days
    (the file stays in Google Drive and the DB row is preserved).
    """
    try:
        result = await portal_service.soft_delete_document(
            client["client_id"],
            document_id,
            current_user=client,
        )
        if result is None:
            raise HTTPException(status_code=404, detail="Document not found")
        return {
            "success": True,
            "message": "Document removed. You can restore it within 30 days.",
            "data": result,
        }
    except HTTPException:
        raise
    except ValueError as e:
        # Client soft-deleted / gone (portal_service filters
        # `deleted_at IS NULL`) -> not-found, not a 500. Consistent
        # with get_dashboard (BUG C).
        logger.warning(f"Client not found in delete_document for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(
            f"Failed to delete document {sanitize_for_log(document_id)} for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}"
        )
        raise HTTPException(status_code=500, detail="Failed to remove document") from e


@router.post("/documents/{document_id}/restore")
async def restore_document(
    document_id: int,
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """Restore a previously removed document (recovery path)."""
    try:
        result = await portal_service.restore_document(
            client["client_id"],
            document_id,
            current_user=client,
        )
        if result is None:
            raise HTTPException(
                status_code=404,
                detail="Document not found or not eligible for restore",
            )
        return {
            "success": True,
            "message": "Document restored.",
            "data": result,
        }
    except HTTPException:
        raise
    except ValueError as e:
        # Client soft-deleted / gone -> not-found, not a 500 (see get_dashboard).
        logger.warning(
            f"Client not found in restore_document for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}"
        )
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(
            f"Failed to restore document {sanitize_for_log(document_id)} for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}"
        )
        raise HTTPException(status_code=500, detail="Failed to restore document") from e


# ================================================
# MESSAGE ENDPOINTS
# ================================================


@router.get("/messages")
async def get_messages(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Get message thread (polling endpoint).

    Returns messages with pagination.
    Frontend polls this endpoint every 30s.
    """
    try:
        data = await portal_service.get_messages(
            client["client_id"],
            limit=limit,
            offset=offset,
            current_user=client,
        )
        return {
            "success": True,
            "data": data,
        }
    except ValueError as e:
        # CORRECTED 2026-08-20: portal_service.get_messages has no `deleted_at`
        # filter (unlike get_dashboard), so this branch does NOT cover a
        # soft-deleted client. No ValueError source is known on this path
        # today — neither an explicit `raise` nor an implicit one (the
        # mixins' only float()/int() calls are on NUMERIC columns and a
        # clock) — so it is currently unreachable. Kept as a defensive
        # not-found guard in case that changes.
        logger.warning(f"Client not found in get_messages for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(f"Failed to get messages for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to load messages",
        ) from e


@router.post("/messages")
async def send_message(
    request: SendMessageRequest,
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Send a message to the team.
    """
    if is_viewing_as_client(client):
        raise HTTPException(status_code=403, detail=VIEW_AS_READ_ONLY_DETAIL)
    try:
        message = await portal_service.send_message(
            client_id=client["client_id"],
            content=request.content,
            subject=request.subject,
            practice_id=request.practice_id,
            current_user=client,
        )
        return {
            "success": True,
            "message": "Message sent",
            "data": message,
        }
    except ValueError as e:
        # Client soft-deleted / gone (portal_service filters
        # `deleted_at IS NULL`) -> not-found, not a 500. Consistent
        # with get_dashboard (BUG C).
        logger.warning(f"Client not found in send_message for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(f"Failed to send message for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to send message",
        ) from e


@router.post("/messages/{message_id}/read")
async def mark_message_read(
    message_id: int,
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Mark a message as read.
    """
    if is_viewing_as_client(client):
        # The chat page fires this by itself when it opens: answer the normal
        # shape and leave the client's read state alone.
        return {"success": True, "message": "Message marked as read"}
    try:
        result = await portal_service.mark_message_read(
            client["client_id"],
            message_id,
            current_user=client,
        )
        if not result.get("success"):
            raise HTTPException(status_code=404, detail="Message not found")
        return {
            "success": True,
            "message": "Message marked as read",
        }
    except HTTPException:
        raise
    except ValueError as e:
        # CORRECTED 2026-08-20: portal_service.mark_message_read has no `deleted_at`
        # filter (unlike get_dashboard), so this branch does NOT cover a
        # soft-deleted client. No ValueError source is known on this path
        # today — neither an explicit `raise` nor an implicit one (the
        # mixins' only float()/int() calls are on NUMERIC columns and a
        # clock) — so it is currently unreachable. Kept as a defensive
        # not-found guard in case that changes.
        logger.warning(
            f"Client not found in mark_message_read for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}"
        )
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(
            "Failed to mark message %s as read: %s",
            sanitize_for_log(message_id),
            sanitize_for_log(e),
        )
        raise HTTPException(
            status_code=500,
            detail="Failed to update message",
        ) from e


# ================================================
# SETTINGS ENDPOINTS
# ================================================


@router.get("/settings")
async def get_preferences(
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Get client preferences/settings.
    """
    try:
        preferences = await portal_service.get_preferences(
            client["client_id"],
            current_user=client,
        )
        return {
            "success": True,
            "data": preferences,
        }
    except ValueError as e:
        # CORRECTED 2026-08-20: portal_service.get_preferences has no `deleted_at`
        # filter (unlike get_dashboard), so this branch does NOT cover a
        # soft-deleted client. No ValueError source is known on this path
        # today — neither an explicit `raise` nor an implicit one (the
        # mixins' only float()/int() calls are on NUMERIC columns and a
        # clock) — so it is currently unreachable. Kept as a defensive
        # not-found guard in case that changes.
        logger.warning(f"Client not found in get_preferences for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(f"Failed to get preferences for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to load settings",
        ) from e


@router.patch("/settings")
async def update_preferences(
    request: UpdatePreferencesRequest,
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Update client preferences/settings.
    """
    try:
        # Convert to dict, excluding None values
        updates = request.model_dump(exclude_none=True)
        if not updates:
            return {
                "success": True,
                "message": "No changes to apply",
            }

        preferences = await portal_service.update_preferences(
            client["client_id"],
            updates,
            current_user=client,
        )
        return {
            "success": True,
            "message": "Settings updated",
            "data": preferences,
        }
    except ValueError as e:
        # CORRECTED 2026-08-20: portal_service.update_preferences has no `deleted_at`
        # filter (unlike get_dashboard), so this branch does NOT cover a
        # soft-deleted client. No ValueError source is known on this path
        # today — neither an explicit `raise` nor an implicit one (the
        # mixins' only float()/int() calls are on NUMERIC columns and a
        # clock) — so it is currently unreachable. Kept as a defensive
        # not-found guard in case that changes.
        logger.warning(
            f"Client not found in update_preferences for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}"
        )
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(f"Failed to update preferences for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to update settings",
        ) from e


# ================================================
# TIMELINE ENDPOINT
# ================================================


@router.get("/timeline")
async def get_timeline(
    limit: int = Query(50, ge=1, le=100),
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """
    Get client activity timeline.

    Returns recent activity including:
    - Messages sent/received
    - Document uploads
    - Practice updates
    - Upcoming deadlines
    """
    try:
        data = await portal_service.get_timeline(
            client["client_id"],
            limit=limit,
            current_user=client,
        )
        return {
            "success": True,
            "data": data,
        }
    except ValueError as e:
        # CORRECTED 2026-08-20: portal_service.get_timeline has no `deleted_at`
        # filter (unlike get_dashboard), so this branch does NOT cover a
        # soft-deleted client. No ValueError source is known on this path
        # today — neither an explicit `raise` nor an implicit one (the
        # mixins' only float()/int() calls are on NUMERIC columns and a
        # clock) — so it is currently unreachable. Kept as a defensive
        # not-found guard in case that changes.
        logger.warning(f"Client not found in get_timeline for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(f"Failed to get timeline for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to load timeline",
        ) from e


# ================================================
# PROCESS / REQUIRED DOCUMENTS
# ================================================


# The statement of GET /process/required-documents, a module-level constant so the
# Postgres test runs the very text the route sends.
# The two LATERAL joins read staff data only to name who asked for a slot: the RESULT
# carries the newest request's requested_at and the member's name, and no other column of
# practice_document_requests or team_members (a staff address must never reach a client;
# the request's requested_by is read inside the join only). LIMIT 1 on both means a second
# request row on one slot, or two members with one address, cannot double a slot.
REQUIRED_DOCUMENTS_SQL = """
    SELECT
        prd.id, prd.practice_id, prd.document_type, prd.document_label,
        prd.description, prd.is_required, prd.uploaded_by_client,
        -- team_member_notes is DELIBERATELY not selected: it is the
        -- operator's internal note (authoring UI labels it "Team Notes"
        -- / "Add notes for the team..."). The client-facing note is
        -- `description`, which the portal already renders.
        prd.status, prd.client_notes,
        COALESCE(pt.name, p.practice_type_code) as process_name,
        p.status as process_status,
        cr.requested_at AS case_requested_at,
        cm.name AS case_added_by_name
    FROM practice_required_documents prd
    JOIN practices p ON prd.practice_id = p.id
    LEFT JOIN practice_types pt ON p.practice_type_id = pt.id
    LEFT JOIN LATERAL (
        SELECT r.requested_at, r.requested_by
        FROM practice_document_requests r
        WHERE r.practice_id = prd.practice_id AND r.required_document_id = prd.id
        ORDER BY r.id DESC
        LIMIT 1
    ) cr ON TRUE
    LEFT JOIN LATERAL (
        SELECT tm.name
        FROM team_members tm
        WHERE lower(tm.email) = lower(cr.requested_by)
          AND tm.role IS DISTINCT FROM 'client'
        ORDER BY tm.id
        LIMIT 1
    ) cm ON TRUE
    WHERE p.client_id = $1 AND p.status != 'cancelled'
      AND p.client_visible IS NOT FALSE
    ORDER BY (cr.requested_at IS NOT NULL AND prd.status IN ('pending', 'rejected')) DESC,
             prd.is_required DESC, prd.created_at DESC
"""


# The statement that finds which of a client's practices are in a case (`in_case`) and which were
# opened as an extension (`carried`, V5d), so the proposals are read only for those: a client with
# neither costs this one statement and nothing more.
PRACTICES_IN_A_CASE_SQL = """
    SELECT
        (SELECT array_agg(practice_id ORDER BY practice_id)
         FROM practice_case_members
         WHERE practice_id = ANY($1::int[])) AS in_case,
        (SELECT array_agg(extension_practice_id ORDER BY extension_practice_id)
         FROM practice_stay_dates
         WHERE extension_practice_id = ANY($1::int[])) AS carried
"""


async def _practices_in_a_case(
    conn: asyncpg.Connection, practice_ids: set[int]
) -> tuple[list[int], list[int]]:
    """The client's practices that are in a case, and those opened as an extension: the proposals
    are read for both, the waits below only for the first, so a client with neither costs this one
    statement and nothing more. A failed read marks nothing and logs the exception's type."""
    if not practice_ids:
        return [], []
    try:
        row = await conn.fetchrow(PRACTICES_IN_A_CASE_SQL, sorted(practice_ids))
        return list(row["in_case"] or []), list(row["carried"] or [])
    except Exception as e:
        logger.warning("Portal documents: case members not read: %s", type(e).__name__)
        return [], []


async def _slots_on_file(conn: asyncpg.Connection, in_a_case: list[int]) -> dict[int, str | None]:
    """Slot id -> the service the paper comes from, for every slot of these practices that a paper
    already verified in the same case, or on the practice an extension was opened from (V5d), could
    fill (D4a's proposals, the client's own practices only: no assignee scope; an intake document is
    left out: the team confirms it first). The list of
    documents never fails because of this: a failed read leaves the slots of that practice without
    the mark, and logs the exception's type."""
    on_file: dict[int, str | None] = {}
    for practice_id in in_a_case:
        try:
            found = await reuse_proposals_for_practice(
                conn, practice_id, None, include_intake=False, client_view=True
            )
        except Exception as e:
            logger.warning("Portal documents: reuse proposals not read: %s", type(e).__name__)
            continue
        for proposal in found["proposals"] if found else []:
            on_file[proposal["slot_id"]] = proposal["from_service"]
    return on_file


async def _slots_waiting(
    conn: asyncpg.Connection, in_a_case: list[int]
) -> dict[int, dict[str, Any]]:
    """Slot id -> the practice of the same case the paper comes out of (D4d: its service, its
    person's name, and whether that person is the client), for every slot of these practices that
    waits for another practice of the case. The client's own practices only: no assignee scope. A
    failed read leaves the slots of that practice without the mark, and logs the exception's type."""
    waiting: dict[int, dict[str, Any]] = {}
    for practice_id in in_a_case:
        try:
            found = await waits_for_practice(conn, practice_id, None, client_view=True)
        except Exception as e:
            logger.warning("Portal documents: waiting practices not read: %s", type(e).__name__)
            continue
        for slot in found["slots"] if found else []:
            waiting[slot["slot_id"]] = {
                "service": slot["from_service"],
                "person": slot["from_person"],
                "is_client": slot["from_is_client"],
            }
    return waiting


@router.get("/process/required-documents")
async def get_required_documents(
    client: dict = Depends(get_current_client),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Portal-scoped wrapper around the CRM "required documents per client"
    query. The workspace version (/api/crm/clients/client/{id}/...) is
    staff-only and 403s for plain client JWTs, which left /portal/process
    stuck in a loading spinner. Here the client id is derived from the
    caller's JWT (or ?as_client= for superusers) so shareholders can read
    their own process checklist without CRM RBAC.
    """
    client_id = client["client_id"]
    try:
        async with db_pool.acquire() as conn:
            rows = await conn.fetch(REQUIRED_DOCUMENTS_SQL, client_id)
            in_a_case, carried = await _practices_in_a_case(
                conn, {row["practice_id"] for row in rows}
            )
            on_file = await _slots_on_file(conn, sorted({*in_a_case, *carried}))
            waiting = await _slots_waiting(conn, in_a_case)
        items = []
        for row in rows:
            item = {
                "id": row["id"],
                "practice_id": row["practice_id"],
                "process_name": row["process_name"],
                "process_status": row["process_status"],
                "document_type": row["document_type"],
                "document_label": row["document_label"],
                "description": row["description"],
                "is_required": row["is_required"],
                "uploaded_by_client": row["uploaded_by_client"],
                "status": row["status"],
                "client_notes": row["client_notes"],
            }
            if row["id"] in on_file:
                item["on_file"] = {"from_service": on_file[row["id"]]}
            if row["id"] in waiting:
                item["comes_from"] = waiting[row["id"]]
            asked_at = row.get("case_requested_at")
            if asked_at is not None:
                # Only the member's house name travels, never an address.
                name = (row.get("case_added_by_name") or "").strip()
                item["case_request"] = {
                    "added_by": name if name and "@" not in name else None,
                    "added_at": asked_at.isoformat(),
                }
            items.append(item)
        return {"success": True, "data": items}
    except Exception as e:
        logger.error(
            "Failed to get portal required documents for client %s: %s",
            sanitize_for_log(client_id),
            sanitize_for_log(e),
            exc_info=True,
        )
        raise HTTPException(
            status_code=500,
            detail="Failed to load process documents",
        ) from e


# ================================================
# PROFILE ENDPOINT
# ================================================


# Identity fields (passport number, date of birth) leave the API masked by
# default. The full values come only from POST /profile/reveal, for the
# client's own session, and every reveal is audit-logged without the values
# (DAI-140). The masks mirror the profile page: passport keeps its last 3
# characters, date of birth keeps its year.
_IDENTITY_MASK = "\u2022" * 5
_IDENTITY_FIELDS = ("passport_number", "date_of_birth")
_WITA = ZoneInfo("Asia/Makassar")


def _mask_passport_number(value: str | None) -> str | None:
    if not value:
        return None
    return f"{_IDENTITY_MASK}{value[-3:]}" if len(value) > 3 else _IDENTITY_MASK


def _coerce_date(value: date | str | None) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _mask_identity(data: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a profile payload with identity fields masked."""
    dob = _coerce_date(data.get("date_of_birth"))
    today = datetime.now(_WITA).date()
    masked = dict(data)
    masked["passport_number"] = _mask_passport_number(data.get("passport_number"))
    masked["date_of_birth"] = str(dob.year) if dob else None
    masked["identity_masked"] = True
    masked["birthday_today"] = bool(dob and (dob.month, dob.day) == (today.month, today.day))
    return masked


@router.get("/profile")
async def get_profile(
    client: dict = Depends(get_current_client),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Get client profile information.

    Returns complete profile including:
    - Personal info (name, email, phone, DOB, gender, nationality)
    - Passport info (number, expiry)
    - Address
    - Assigned team member
    - Member since date
    """
    try:
        async with db_pool.acquire() as conn:
            # Get client data with assigned team member
            row = await conn.fetchrow(
                """
                SELECT
                    c.id,
                    c.full_name,
                    c.email,
                    c.phone,
                    c.whatsapp,
                    c.nationality,
                    c.passport_number,
                    c.passport_expiry,
                    c.date_of_birth,
                    c.gender,
                    c.address,
                    c.created_at,
                    c.assigned_to,
                    tm.full_name as assigned_to_name,
                    tm.avatar as assigned_to_avatar
                FROM clients c
                LEFT JOIN team_members tm ON c.assigned_to = tm.email
                    AND tm.role IS DISTINCT FROM 'client'
                WHERE c.id = $1 AND c.deleted_at IS NULL
                """,
                client["client_id"],
            )

            if not row:
                # Row missing OR soft-deleted (deleted_at IS NULL above) -> not
                # found, not a 500. Every other client-scoped portal endpoint
                # resolves the client through PortalService, which filters
                # `... WHERE id = $1 AND deleted_at IS NULL` and 404s the same
                # way (see get_dashboard's "BUG C" comment) — this raw-SQL
                # handler now matches that gate instead of serving an archived
                # client's passport/DOB/address (2026-08-20).
                raise HTTPException(status_code=404, detail="Profile not found")

            payload = {
                "success": True,
                "data": {
                    "id": row["id"],
                    "full_name": row["full_name"],
                    "email": row["email"],
                    "phone": row["phone"],
                    "whatsapp": row["whatsapp"],
                    "nationality": row["nationality"],
                    "passport_number": row["passport_number"],
                    "passport_expiry": row["passport_expiry"].isoformat()
                    if row["passport_expiry"]
                    else None,
                    "date_of_birth": row["date_of_birth"].isoformat()
                    if row["date_of_birth"]
                    else None,
                    "gender": row["gender"],
                    "address": row["address"],
                    "member_since": row["created_at"].isoformat() if row["created_at"] else None,
                    "assigned_to": {
                        "email": row["assigned_to"],
                        "name": row["assigned_to_name"] or row["assigned_to"],
                        "avatar_url": row["assigned_to_avatar"],
                    }
                    if row["assigned_to"]
                    else None,
                },
            }
            payload["data"] = _mask_identity(payload["data"])
            return payload
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get profile for client {sanitize_for_log(client['client_id'])}: {sanitize_for_log(e)}")
        raise HTTPException(
            status_code=500,
            detail="Failed to load profile",
        ) from e


@router.post("/profile/reveal")
async def reveal_profile_identity(
    response: Response,
    client: dict = Depends(get_current_client),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Full passport number + date of birth for the signed-in client only.

    Fail-closed: a superuser impersonation session (``?as_client=``) is
    refused — it is somebody else's identity, not the session owner's. The
    reveal is written to security_audit_log with the field names only, never
    the values.
    """
    if client.get("impersonating") or not client.get("client_id"):
        raise HTTPException(status_code=403, detail="Reveal is limited to the client's own session")

    response.headers["Cache-Control"] = "no-store"
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT passport_number, date_of_birth FROM clients WHERE id = $1 AND deleted_at IS NULL",
            client["client_id"],
        )
        if not row:
            raise HTTPException(status_code=404, detail="Profile not found")

        from backend.services.security.audit_service import SecurityAuditService

        # log_event never raises; this wrapper only observes whether its write failed,
        # because a reveal with no audit row must not be answered.
        audit_failed = False

        class _AuditWriteProbe:
            async def execute(self, *args: Any, **kwargs: Any) -> Any:
                nonlocal audit_failed
                try:
                    return await conn.execute(*args, **kwargs)
                except Exception:
                    audit_failed = True
                    raise

        await SecurityAuditService().log_event(
            conn=_AuditWriteProbe(),
            action="portal_identity_reveal",
            user_email=client.get("email"),
            user_id=client.get("user_id"),
            resource_type="client",
            resource_id=str(client["client_id"]),
            success=True,
            details={"fields": list(_IDENTITY_FIELDS)},
        )
        if audit_failed:
            raise HTTPException(status_code=500, detail="Failed to reveal profile identity")

    dob = _coerce_date(row["date_of_birth"])
    return {
        "success": True,
        "data": {
            "passport_number": row["passport_number"],
            "date_of_birth": dob.isoformat() if dob else None,
        },
    }


class UpdateProfileRequest(BaseModel):
    """Request to update client profile (only whitelisted fields)."""

    phone: str | None = None
    whatsapp: str | None = None
    address: str | None = None


class _NoEchoProfileRoute(APIRoute):
    """FastAPI's default 422 echoes the submitted value (`input`, `ctx`, `url`); on the profile
    route that value can be a contact number. A validation error is answered with `loc`, `msg`
    and `type` only; any other exception propagates unchanged."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original(request)
            except RequestValidationError as exc:
                return JSONResponse(
                    status_code=422,
                    content={
                        "detail": [
                            {"loc": list(err["loc"]), "msg": str(err["msg"]), "type": err["type"]}
                            for err in exc.errors()
                        ]
                    },
                )

        return handler


async def update_profile(
    request: UpdateProfileRequest,
    client: dict = Depends(get_current_client),
    portal_service: PortalService = Depends(get_portal_service),
) -> dict[str, Any]:
    """Update client profile. Address is saved; phone/whatsapp become change requests."""
    from backend.services.portal._mixins.billing import ProfileContactRefused

    try:
        fields = {k: v for k, v in request.model_dump().items() if v is not None}
        result = await portal_service.update_profile(
            client["client_id"],
            fields,
            current_user=client,
        )
        if fields:
            await invalidate_cache("zantara:crm_clients_stats:*")
        requested = (result.pop("contact_change_requested", None) or []) if result else []
        return {
            "success": True,
            "data": _mask_identity(result),
            "contact_change_requested": requested,
        }
    except ProfileContactRefused as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except ValueError as e:
        # Client soft-deleted / gone (portal_service filters
        # `deleted_at IS NULL`) -> not-found, not a 500. Consistent
        # with get_dashboard (BUG C).
        # Class name only: asyncpg's argument-error text previews the request content.
        logger.warning(
            f"Client not found in update_profile for client {sanitize_for_log(client['client_id'])}: {type(e).__name__}"
        )
        raise HTTPException(status_code=404, detail="Client not found") from e
    except Exception as e:
        logger.error(
            f"Failed to update profile for client {sanitize_for_log(client['client_id'])}: {type(e).__name__}"
        )
        raise HTTPException(
            status_code=500,
            detail="Failed to update profile",
        ) from e


router.add_api_route(
    "/profile",
    update_profile,
    methods=["PATCH"],
    route_class_override=_NoEchoProfileRoute,
)
