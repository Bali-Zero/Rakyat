"""
Zoho Email Integration Router

OAuth flow and email operations endpoints for Zoho Mail integration.

Endpoints:
- OAuth: /auth/url, /callback, /status, /disconnect
- Folders: /folders
- Emails: /emails (list, get, send, reply, forward, mark, flag, delete)
- Attachments: /emails/{id}/attachments/{aid}
"""

from typing import Any

import asyncpg
from fastapi import APIRouter, Body, Depends, File, HTTPException, Path, Query, Response, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field

from backend.app.core.config import settings
from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers.google_drive import consume_oauth_state, issue_oauth_state
from backend.app.utils.logging_utils import get_logger
from backend.core.cache import invalidate_cache
from backend.services.integrations.zoho_email_service import ZohoEmailService
from backend.services.integrations.zoho_oauth_service import (
    WrongMailboxError,
    ZohoOAuthService,
)

logger = get_logger(__name__)
_MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024  # 25 MB OOM bound

router = APIRouter(prefix="/api/integrations/zoho", tags=["zoho-email"])


class DeleteEmailsRequest(BaseModel):
    """Request model for deleting emails."""

    message_ids: list[str] = Field(..., min_length=1, description="Message IDs to delete")


class AttachmentObject(BaseModel):
    """Model for attachment details required by Zoho API."""

    attachment_id: str = Field(..., description="Attachment ID")
    store_name: str = Field(..., description="Store Name")
    attachment_path: str = Field(..., description="Attachment Path")
    attachment_name: str = Field(..., description="Attachment Name")


# ================================================
# PYDANTIC MODELS
# ================================================


class SendEmailRequest(BaseModel):
    """Request body for sending a new email."""

    to: list[EmailStr] = Field(..., min_length=1, description="Recipient email addresses")
    subject: str = Field(..., min_length=1, max_length=500, description="Email subject")
    # Accept both 'content' and 'html_content' from frontend
    html_content: str | None = Field(None, description="HTML email body content")
    text_content: str | None = Field(None, description="Plain text email body content")
    content: str | None = Field(None, description="Email body content (legacy)")
    cc: list[EmailStr] | None = Field(None, description="CC recipients")
    bcc: list[EmailStr] | None = Field(None, description="BCC recipients")
    attachment_ids: list[AttachmentObject] | None = Field(None, description="Attachments")
    is_html: bool = Field(True, description="Whether content is HTML")

    def get_content(self) -> str:
        """Get email content from whichever field was provided."""
        return self.html_content or self.text_content or self.content or ""


class ReplyEmailRequest(BaseModel):
    """Request body for replying to an email."""

    content: str = Field(..., description="Reply content")
    reply_all: bool = Field(False, description="Reply to all recipients")
    to: str = Field(..., description="Reply to address (original sender)")
    cc: str | None = Field(None, description="CC addresses for reply all")


class ForwardEmailRequest(BaseModel):
    """Request body for forwarding an email."""

    to: list[EmailStr] = Field(..., min_length=1, description="Forward to addresses")
    content: str | None = Field(None, description="Optional additional content")


class MarkReadRequest(BaseModel):
    """Request body for marking emails as read/unread."""

    message_ids: list[str] = Field(..., min_length=1, description="Message IDs to update")
    is_read: bool = Field(True, description="Mark as read (True) or unread (False)")


class ConnectionStatusResponse(BaseModel):
    """Response model for connection status."""

    connected: bool
    email: str | None
    account_id: str | None
    expires_at: str | None


class FolderResponse(BaseModel):
    """Response model for a folder."""

    id: str
    name: str
    path: str
    type: str
    unread_count: int
    total_count: int


class EmailSummaryResponse(BaseModel):
    """Response model for email list item."""

    id: str
    folder_id: str
    subject: str
    sender_email: str
    sender_name: str | None
    snippet: str | None
    has_attachments: bool
    is_read: bool
    is_flagged: bool
    received_at: int | None


class AttachmentResponse(BaseModel):
    """Response model for an attachment."""

    id: str
    name: str
    size: int
    content_type: str


# ================================================
# HELPER FUNCTIONS
# ================================================


def _get_oauth_service(db_pool: asyncpg.Pool) -> ZohoOAuthService:
    """Create ZohoOAuthService instance."""
    return ZohoOAuthService(db_pool)


def _get_email_service(db_pool: asyncpg.Pool) -> ZohoEmailService:
    """Create ZohoEmailService instance."""
    return ZohoEmailService(db_pool)


def _get_user_id(current_user: dict) -> str:
    """
    Extract user_id string from current_user dict.

    Args:
        current_user: User dict from get_current_user

    Returns:
        String user ID (matches team_members.id VARCHAR)

    Raises:
        HTTPException: If user_id is invalid
    """
    user_id = current_user.get("user_id") or current_user.get("id")

    if not user_id:
        raise HTTPException(status_code=400, detail="User ID not found in token")

    # Return as string (team_members.id is VARCHAR)
    return str(user_id)


# ================================================
# OAUTH ENDPOINTS
# ================================================


@router.get("/auth/url")
async def get_auth_url(
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, str]:
    """
    Get Zoho OAuth authorization URL.

    Returns URL to redirect user to Zoho login page.
    Persists a one-time server-side state nonce bound to the authenticated user (TTL=600s).
    """
    oauth_service = _get_oauth_service(db_pool)
    user_id = _get_user_id(current_user)
    if not oauth_service.can_connect(str(current_user.get("email") or "")):
        raise HTTPException(status_code=409, detail="mailbox_cannot_be_connected_here")
    state = await issue_oauth_state("zoho", mode="user", user_id=user_id)

    try:
        auth_url = oauth_service.get_team_authorization_url(state)
        return {"auth_url": auth_url, "state": state}
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/callback")
async def oauth_callback(
    code: str | None = Query(None),
    state: str | None = Query(None),
    error: str | None = Query(None),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> RedirectResponse:
    """
    OAuth callback handler.

    Validates and atomically consumes the one-time server-side state nonce,
    derives user_id exclusively from the server-side state record, and stores tokens.
    """
    frontend_url = settings.frontend_url

    if error:
        logger.warning("Zoho OAuth error received in callback")
        return RedirectResponse(url=f"{frontend_url}/messages?mailbox=cancelled")

    if not isinstance(code, str) or not code or not isinstance(state, str) or not state:
        logger.warning("Missing code or state in Zoho OAuth callback")
        raise HTTPException(status_code=400, detail="Missing OAuth code or state")

    record = await consume_oauth_state(
        "zoho",
        state,
        expected_modes=("user", "admin"),
    )
    user_id = record["user_id"]

    try:
        oauth_service = _get_oauth_service(db_pool)
        if record["mode"] == "admin":
            await oauth_service.exchange_code(code, user_id)
        else:
            await oauth_service.connect_own_mailbox(code, user_id)
        logger.info("Zoho OAuth successful")
        return RedirectResponse(url=f"{frontend_url}/messages?mailbox=connected")
    except HTTPException:
        raise
    except WrongMailboxError:
        logger.warning("Zoho OAuth refused: not the person's own mailbox")
        return RedirectResponse(url=f"{frontend_url}/messages?mailbox=other")
    except Exception as e:
        logger.error("OAuth callback exception: %s: %s", type(e).__name__, e, exc_info=True)
        return RedirectResponse(url=f"{frontend_url}/messages?mailbox=failed")


@router.get("/status", response_model=ConnectionStatusResponse)
async def get_connection_status(
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> ConnectionStatusResponse:
    """
    Check if user has connected Zoho account.

    Returns connection status with email and expiry information.
    """
    try:
        user_id = _get_user_id(current_user)
        oauth_service = _get_oauth_service(db_pool)
        status = await oauth_service.get_connection_status(user_id)

        return ConnectionStatusResponse(
            connected=status["connected"],
            email=status.get("email"),
            account_id=status.get("account_id"),
            expires_at=status.get("expires_at"),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to get connection status: %s", e)
        return ConnectionStatusResponse(
            connected=False,
            email=None,
            account_id=None,
            expires_at=None,
        )


@router.delete("/disconnect")
async def disconnect_account(
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Disconnect Zoho account and remove tokens.

    Revokes OAuth tokens and clears all stored data.
    """
    try:
        user_id = _get_user_id(current_user)
        oauth_service = _get_oauth_service(db_pool)
        await oauth_service.disconnect(user_id)

        await invalidate_cache("zantara:zoho_email:*")
        return {"success": True, "message": "Zoho account disconnected"}
    except Exception as e:
        logger.error("Failed to disconnect: %s", e)
        raise HTTPException(status_code=500, detail="Failed to disconnect account") from e


# ================================================
# FOLDER ENDPOINTS
# ================================================


@router.get("/folders")
async def list_folders(
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    List all email folders.

    Returns object with folders list and unread counts.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)
        folders = await email_service.list_folders(user_id)
        return {"folders": folders}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to list folders: %s", e)
        raise HTTPException(status_code=500, detail="Failed to fetch folders") from e


# ================================================
# EMAIL ENDPOINTS
# ================================================


@router.get("/emails")
async def list_emails(
    folder_id: str = Query("inbox", description="Folder ID"),
    limit: int = Query(50, ge=1, le=200, description="Max emails to return"),
    start: int = Query(0, ge=0, description="Offset for pagination"),
    search: str | None = Query(None, description="Search query"),
    is_unread: bool | None = Query(None, description="Filter by read status"),
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    List emails in a folder with pagination and filtering.

    Returns emails with pagination info.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)

        return await email_service.list_emails(
            user_id=user_id,
            folder_id=folder_id,
            limit=limit,
            start=start,
            search_key=search,
            is_unread=is_unread,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to list emails: %s", e)
        raise HTTPException(status_code=500, detail="Failed to fetch emails") from e


@router.get("/emails/{message_id}")
async def get_email(
    message_id: str = Path(..., description="Email message ID"),
    folder_id: str | None = Query(None, description="Folder ID (required for Zoho API)"),
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Get full email content.

    Returns complete email with body and attachments.
    Automatically marks the email as read.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)
        return await email_service.get_email(user_id, message_id, folder_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to get email: %s", e)
        raise HTTPException(status_code=500, detail="Failed to fetch email") from e


@router.post("/emails")
async def send_email(
    request: SendEmailRequest,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Send a new email.

    Supports HTML content, CC/BCC, and attachments.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)

        result = await email_service.send_email(
            user_id=user_id,
            to=[str(e) for e in request.to],
            subject=request.subject,
            content=request.get_content(),  # Accepts html_content, text_content, or content
            cc=[str(e) for e in request.cc] if request.cc else None,
            bcc=[str(e) for e in request.bcc] if request.bcc else None,
            attachments=[a.model_dump() for a in request.attachment_ids]
            if request.attachment_ids
            else None,
            is_html=request.is_html,
        )
        await invalidate_cache("zantara:zoho_email:*")
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to send email: %s", e)
        raise HTTPException(status_code=500, detail="Failed to send email") from e


@router.get("/emails/search")
async def search_emails(
    query: str = Query(..., min_length=1, description="Search query"),
    limit: int = Query(50, ge=1, le=100, description="Max results"),
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> list[dict[str, Any]]:
    """
    Search emails across all folders.

    Returns matching emails.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)
        return await email_service.search_emails(user_id, query, limit)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to search emails: %s", e)
        raise HTTPException(status_code=500, detail="Failed to search emails") from e


@router.post("/emails/{message_id}/reply")
async def reply_email(
    message_id: str = Path(..., description="Original message ID"),
    request: ReplyEmailRequest = ...,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Reply to an email.

    Supports reply to sender only or reply all.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)

        result = await email_service.reply_email(
            user_id=user_id,
            message_id=message_id,
            content=request.content,
            reply_all=request.reply_all,
            to_address=request.to,
            cc_address=request.cc,
        )
        await invalidate_cache("zantara:zoho_email:*")
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to reply to email: %s", e)
        raise HTTPException(status_code=500, detail="Failed to reply to email") from e


@router.post("/emails/{message_id}/forward")
async def forward_email(
    message_id: str = Path(..., description="Message ID to forward"),
    request: ForwardEmailRequest = ...,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Forward an email.

    Optionally add additional content to forwarded message.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)

        result = await email_service.forward_email(
            user_id=user_id,
            message_id=message_id,
            to=[str(e) for e in request.to],
            content=request.content,
        )
        await invalidate_cache("zantara:zoho_email:*")
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to forward email: %s", e)
        raise HTTPException(status_code=500, detail="Failed to forward email") from e


@router.patch("/emails/mark-read")
async def mark_emails_read(
    request: MarkReadRequest,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, bool]:
    """
    Mark emails as read or unread.

    Supports bulk operation on multiple messages.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)

        success = await email_service.mark_read(
            user_id=user_id,
            message_ids=request.message_ids,
            is_read=request.is_read,
        )
        await invalidate_cache("zantara:zoho_email:*")
        return {"success": success}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to mark emails: %s", e)
        raise HTTPException(status_code=500, detail="Failed to update emails") from e


@router.patch("/emails/{message_id}/flag")
async def toggle_flag(
    message_id: str = Path(..., description="Message ID"),
    is_flagged: bool = Query(..., description="Flag status"),
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, bool]:
    """
    Flag or unflag an email.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)

        success = await email_service.toggle_flag(
            user_id=user_id,
            message_id=message_id,
            is_flagged=is_flagged,
        )
        await invalidate_cache("zantara:zoho_email:*")
        return {"success": success}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to toggle flag: %s", e)
        raise HTTPException(status_code=500, detail="Failed to update email") from e


@router.delete("/emails")
async def delete_emails(
    request: DeleteEmailsRequest = Body(...),
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, bool]:
    """
    Move emails to trash.

    Supports bulk deletion of multiple messages.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)

        success = await email_service.delete_emails(
            user_id=user_id,
            message_ids=request.message_ids,
        )
        await invalidate_cache("zantara:zoho_email:*")
        return {"success": success}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to delete emails: %s", e)
        raise HTTPException(status_code=500, detail="Failed to delete emails") from e


@router.post("/emails/delete")
async def delete_emails_post(
    request: DeleteEmailsRequest = Body(...),
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, bool]:
    """
    Move emails to trash (POST variant for better proxy compatibility).

    Supports bulk deletion of multiple messages.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)

        success = await email_service.delete_emails(
            user_id=user_id,
            message_ids=request.message_ids,
        )
        await invalidate_cache("zantara:zoho_email:*")
        return {"success": success}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to delete emails: %s", e)
        raise HTTPException(status_code=500, detail="Failed to delete emails") from e


# ================================================
# DRAFT ENDPOINTS
# ================================================


class SaveDraftRequest(BaseModel):
    """Request body for saving a draft."""

    to: list[EmailStr] | None = Field(None, description="Recipient email addresses")
    subject: str = Field(..., max_length=500, description="Email subject")
    html_content: str = Field(..., description="Email content")
    cc: list[EmailStr] | None = Field(None, description="CC recipients")
    bcc: list[EmailStr] | None = Field(None, description="BCC recipients")
    attachment_ids: list[AttachmentObject] | None = Field(None, description="Attachments")


@router.post("/drafts")
async def save_draft(
    request: SaveDraftRequest,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Save an email as draft.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)

        result = await email_service.save_draft(
            user_id=user_id,
            to=[str(e) for e in request.to] if request.to else None,
            subject=request.subject,
            content=request.html_content,
            cc=[str(e) for e in request.cc] if request.cc else None,
            bcc=[str(e) for e in request.bcc] if request.bcc else None,
            attachments=[a.model_dump() for a in request.attachment_ids]
            if request.attachment_ids
            else None,
        )
        await invalidate_cache("zantara:zoho_email:*")
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to save draft: %s", e)
        raise HTTPException(status_code=500, detail="Failed to save draft") from e


# ================================================
# ATTACHMENT ENDPOINTS
# ================================================


@router.post("/attachments")
async def upload_attachment(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Upload an attachment.
    Expects multipart/form-data with 'file' field.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)

        raw_size = getattr(file, "size", None)
        if isinstance(raw_size, int) and raw_size > _MAX_ATTACHMENT_BYTES:
            raise HTTPException(
                status_code=413,
                detail="Attachment exceeds maximum size (25 MB)",
            )
        content = await file.read(_MAX_ATTACHMENT_BYTES + 1)
        if len(content) > _MAX_ATTACHMENT_BYTES:
            raise HTTPException(
                status_code=413,
                detail="Attachment exceeds maximum size (25 MB)",
            )
        result = await email_service.upload_attachment(
            user_id=user_id,
            filename=file.filename or "unnamed",
            content=content,
            content_type=file.content_type or "application/octet-stream",
        )
        await invalidate_cache("zantara:zoho_email:*")
        return result

    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to upload attachment: %s", e)
        raise HTTPException(status_code=500, detail="Failed to upload attachment") from e


@router.get("/emails/{message_id}/attachments/{attachment_id}")
async def download_attachment(
    message_id: str = Path(..., description="Message ID"),
    attachment_id: str = Path(..., description="Attachment ID"),
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """
    Download email attachment.

    Returns attachment content as binary stream.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)

        content = await email_service.get_attachment(
            user_id=user_id,
            message_id=message_id,
            attachment_id=attachment_id,
        )

        return Response(
            content=content,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f"attachment; filename={attachment_id}"},
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Failed to download attachment: %s", e)
        raise HTTPException(status_code=500, detail="Failed to download attachment") from e


# ================================================
# UNREAD COUNT ENDPOINT
# ================================================


@router.get("/unread-count")
async def get_unread_count(
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, int]:
    """
    Get total unread email count.

    Useful for displaying badge in navigation.
    """
    try:
        user_id = _get_user_id(current_user)
        email_service = _get_email_service(db_pool)
        count = await email_service.get_unread_count(user_id)
        return {"unread_count": count}
    except ValueError:
        # Not connected - return 0
        return {"unread_count": 0}
    except Exception as e:
        logger.warning("Failed to get unread count: %s", e)
        return {"unread_count": 0}


@router.options("/emails")
async def options_emails() -> dict[str, Any]:
    """Handle OPTIONS requests for DELETE /emails endpoint."""
    return {"detail": "Method allowed"}
