"""
Zoho Email Service

Core email operations: list, read, send, reply, forward, search, attachments, etc.

Features:
- List emails with pagination and filtering
- Read full email content
- Send new emails with attachments
- Reply / Reply All / Forward
- Mark read/unread, flag/unflag
- Delete (move to trash)
- Folder management
- Search emails
- Attachment upload/download
"""

import logging
import re
import time
from email.parser import HeaderParser
from typing import Any

import asyncpg
import httpx

from backend.app.core.config import settings
from backend.app.core.constants import HttpTimeoutConstants
from backend.app.metrics import metrics_collector
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.integrations.zoho_oauth_service import OwnMailbox, ZohoOAuthService

logger = logging.getLogger(__name__)

# A Zoho id (folder, message, attachment) as one segment of a Mail API path.
# With `/`, `?`, `#`, `%` or `.` in it the string does not name that object: put
# into `/messages/{id}/...` it rewrites the path and reaches another endpoint of
# the account with the user's token (CodeQL py/partial-ssrf).
_ZOHO_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}\Z")


def _zoho_segment(value: Any) -> str:
    """Return `value` as text when it can be one segment of a Zoho Mail API path.

    Raises ValueError otherwise: the error this service raises when Zoho refuses
    a request, so a caller handles it the way it handles that one.
    """
    text = str(value)
    if not _ZOHO_SEGMENT_RE.match(text):
        raise ValueError("Malformed Zoho id")
    return text


# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================


def _headers_for(token: str) -> dict[str, str]:
    return {"Authorization": f"Zoho-oauthtoken {token}", "Content-Type": "application/json"}


def _decode_body(response: httpx.Response) -> Any:
    """The error body as data, or as text when it is not JSON at all.

    `response.json()` raises on a non-JSON body, and Zoho does send one: a
    request to the wrong host answers `API endpoint not found` in plain text.
    Letting that raise turns a diagnosable HTTP error into an unrelated
    JSONDecodeError three frames away from the request that caused it.
    """
    if not response.content:
        return {}
    try:
        return response.json()
    except ValueError:
        return response.text[:200]


def zoho_error_code(payload: Any) -> str:
    """The errorCode Zoho actually sent, whatever shape it arrived in.

    Zoho is not consistent here, and the inconsistency is not cosmetic. An
    authorization failure arrives as a LIST:

        [2, {"msg": "Error while processing!", "errorCode": "INVALID_OAUTHSCOPE", ...}]

    and the previous code coerced every non-dict body to `{}`, so the one reply
    that says exactly what is wrong was reported as `API error: unknown`. That
    cost a real diagnosis: a missing OAuth scope, a dead token, a malformed
    account id and a wrong API host all printed `unknown`, which made them
    indistinguishable from each other — the guardian that must diagnose was the
    one lying.
    """
    if isinstance(payload, list):
        payload = next((item for item in payload if isinstance(item, dict)), {})
    if not isinstance(payload, dict):
        return "unknown"

    data = payload.get("data")
    if isinstance(data, dict) and data.get("errorCode"):
        return str(data["errorCode"])
    if payload.get("errorCode"):
        return str(payload["errorCode"])

    status = payload.get("status")
    if isinstance(status, dict) and status.get("description"):
        return str(status["description"])
    return "unknown"


def sanitize_filename(filename: str, max_length: int = 200) -> str:
    r"""
    Sanitize filename for email attachment upload.

    Removes/replaces problematic characters that cause Zoho API issues:
    - Removes spaces (replace with underscores)
    - Removes special characters: < > : " / \ | ? * ,
    - Truncates to max_length while preserving extension
    - Ensures filename is not empty

    Args:
        filename: Original filename
        max_length: Maximum filename length (default 200, Zoho limit ~255)

    Returns:
        Sanitized filename safe for email attachment

    Examples:
        >>> sanitize_filename("My File, Name (1).pdf")
        "My_File_Name_1.pdf"
        >>> sanitize_filename("a" * 300 + ".txt")
        "aaaa...aaa.txt"  # Truncated to max_length
    """
    if not filename:
        return "unnamed_file"

    # Split name and extension
    if "." in filename:
        parts = filename.rsplit(".", 1)
        name = parts[0]
        extension = "." + parts[1]
    else:
        name = filename
        extension = ""

    # Remove/replace problematic characters
    # Replace spaces with underscores
    name = name.replace(" ", "_")

    # Remove special characters that cause API issues
    # Keep: letters, numbers, underscore, hyphen, period
    name = re.sub(r'[<>:"/\\|?*,]', "", name)

    # Remove multiple consecutive underscores
    name = re.sub(r"_{2,}", "_", name)

    # Remove leading/trailing underscores
    name = name.strip("_")

    # Ensure name is not empty
    if not name:
        name = "file"

    # Truncate if too long (preserve extension)
    max_name_length = max_length - len(extension)
    if len(name) > max_name_length:
        name = name[:max_name_length].rstrip("_")

    sanitized = name + extension

    # Final safety check
    if not sanitized or sanitized == extension:
        sanitized = "unnamed_file" + extension

    return sanitized


_SAFE_FILENAME_EXT_RE = re.compile(r"[A-Za-z0-9]{1,8}")


def _safe_filename_ext(filename: str) -> str:
    """The file extension for a log line — bounded and whitelisted, never
    the filename itself.

    An unbounded extension is itself a PII surface (`Filename: <full name>`
    is the obvious leak, but even `name.rsplit(".", 1)[-1]` alone can carry
    content when the "extension" is really the tail of a name or address
    with no real dot-extension at all). Anything that is not a short
    alphanumeric token — including one containing `@`, spaces or non-ASCII —
    collapses to `"other"`.

    A non-``str`` ``filename`` (C3, PR #7385 gate follow-up) also collapses
    to `"other"` rather than raising `TypeError` out of `.rsplit`/`.fullmatch`
    — unreachable today (`upload_attachment`'s only caller passes
    ``file.filename or "unnamed"``), but a log-line helper degrading to its
    own safe default is cheaper than a caller having to prove that forever.
    """
    if not isinstance(filename, str):
        return "other"
    ext = filename.rsplit(".", 1)[-1] if "." in filename else ""
    return ext if _SAFE_FILENAME_EXT_RE.fullmatch(ext) else "other"


def _safe_filename_len(filename: str) -> int:
    """``len(filename)`` for a log line / length check — 0 for a non-``str``
    filename rather than `TypeError` (same C3 rationale as
    `_safe_filename_ext`, same unreachable-today caller guarantee)."""
    return len(filename) if isinstance(filename, str) else 0


class ZohoEmailService:
    """
    Handles all Zoho Mail API operations.
    """

    def __init__(self, db_pool: asyncpg.Pool) -> None:
        """
        Initialize ZohoEmailService.

        Args:
            db_pool: PostgreSQL connection pool
        """
        self.db_pool = db_pool
        self.oauth_service = ZohoOAuthService(db_pool)
        self.api_domain = settings.zoho_api_domain
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        """Get or create the shared async client.

        Note: per-request timeouts can be passed directly to client.get/post/request calls.
        """
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=HttpTimeoutConstants.ZOHO_EMAIL_TIMEOUT,
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            )
        return self._client

    async def close(self) -> None:
        """Close the internal async client."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
        await self.oauth_service.close()

    async def _log_activity(
        self,
        user_id: str,
        operation: str,
        email_subject: str | None = None,
        recipient_email: str | None = None,
        has_attachments: bool = False,
        attachment_count: int = 0,
    ) -> None:
        """
        Log email activity for weekly reporting.

        Args:
            user_id: User ID
            operation: Operation type (sent, received, read, deleted, replied, forwarded)
            email_subject: Email subject (optional)
            recipient_email: Recipient email for sent emails (optional)
            has_attachments: Whether email has attachments
            attachment_count: Number of attachments
        """
        try:
            # Get user email from oauth tokens or team_members
            async with self.db_pool.acquire() as conn:
                user_email = await conn.fetchval(
                    """
                    SELECT COALESCE(z.email_address, t.email)
                    FROM team_members t
                    LEFT JOIN zoho_email_tokens z ON z.user_id = t.id
                    WHERE t.id = $1
                    """,
                    user_id,
                )

                if not user_email:
                    user_email = user_id  # Fallback to user_id

                await conn.execute(
                    """
                    INSERT INTO email_activity_log
                    (user_id, user_email, operation, email_subject, recipient_email, has_attachments, attachment_count)
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                    """,
                    user_id,
                    user_email,
                    operation,
                    email_subject[:255] if email_subject else None,
                    recipient_email,
                    has_attachments,
                    attachment_count,
                )
                logger.debug("[Email Activity] Logged %s for user=%s", operation, user_id)
        except Exception as e:
            # Don't fail the main operation if logging fails
            logger.warning("[Email Activity] Failed to log activity: %s", type(e).__name__)

    async def _get_headers(self, user_id: str) -> dict[str, str]:
        """
        Get authenticated headers for API requests.

        Args:
            user_id: User ID

        Returns:
            Headers dict with authorization
        """
        return _headers_for(await self.oauth_service.get_valid_token(user_id))

    async def _get_account_id(self, user_id: str) -> str:
        """
        Get Zoho account ID for user.

        Args:
            user_id: User ID

        Returns:
            Zoho account ID
        """
        return await self.oauth_service.get_account_id(user_id)

    async def _request(
        self,
        user_id: str,
        method: str,
        endpoint: str,
        json_data: dict | None = None,
        params: dict | None = None,
        mailbox: OwnMailbox | None = None,
    ) -> dict[str, Any]:
        """
        Make authenticated request to Zoho Mail API.

        Args:
            user_id: User ID
            method: HTTP method
            endpoint: API endpoint (without /api/accounts/{account_id})
            json_data: JSON body data
            params: Query parameters
            mailbox: The mailbox already chosen by the caller, instead of the user's newest one

        Returns:
            Response JSON data
        """
        if mailbox is not None:
            account_id = mailbox.account_id
            headers = _headers_for(mailbox.access_token)
        else:
            account_id = await self._get_account_id(user_id)
            headers = await self._get_headers(user_id)
        url = f"{self.api_domain}/api/accounts/{account_id}{endpoint}"

        logger.debug("[Email API] %s %s for user=%s", method, endpoint, user_id)

        client = self._get_client()
        response = await client.request(
            method=method,
            url=url,
            headers=headers,
            json=json_data,
            params=params,
            timeout=HttpTimeoutConstants.ZOHO_EMAIL_TIMEOUT,
        )

        if response.status_code >= 400:
            error_data = _decode_body(response)
            code = zoho_error_code(error_data)
            safe_code = code if re.fullmatch(r"[A-Z0-9_]{1,64}", code) else "unknown"
            logger.warning(
                "[Email API] Error: %s %s user=%s status=%s code=%s",
                method,
                endpoint,
                user_id,
                response.status_code,
                safe_code,
            )
            raise ValueError(f"API error: {code}")

        logger.debug(f"[Email API] Success: {method} {endpoint} status={response.status_code}")
        response_data = response.json()
        if not isinstance(response_data, dict):
            logger.warning(
                f"[Email API] Unexpected non-dict response: {method} {endpoint} "
                f"user={user_id} type={type(response_data).__name__}",
            )
            raise ValueError("Unexpected response format from Zoho Mail API")
        return response_data

    # ═══════════════════════════════════════════
    # FOLDER OPERATIONS
    # ═══════════════════════════════════════════

    async def list_folders(self, user_id: str) -> list[dict[str, Any]]:
        """
        List all email folders.

        Args:
            user_id: User ID

        Returns:
            List of folder objects
        """
        logger.info("[Email] Listing folders for user=%s", user_id)
        response = await self._request(user_id, "GET", "/folders")
        folders = response.get("data", [])
        logger.debug(f"[Email] Found {len(folders)} folders for user={user_id}")

        # Transform to format matching frontend EmailFolder
        return [
            {
                "folder_id": f.get("folderId"),
                "folder_name": f.get("folderName"),
                "folder_path": f.get("folderPath", f.get("folderName", "")),
                "folder_type": self._normalize_folder_type(f.get("folderType", "custom")),
                "unread_count": f.get("unreadCount", 0),
                "total_count": f.get("messageCount", 0),
            }
            for f in folders
        ]

    def _normalize_folder_type(self, folder_type: str) -> str:
        """Normalize Zoho folder type to frontend expected values."""
        type_map = {
            "Inbox": "inbox",
            "Sent": "sent",
            "Drafts": "drafts",
            "Trash": "trash",
            "Spam": "spam",
            "Junk": "spam",
        }
        return type_map.get(folder_type, "custom")

    async def create_folder(
        self,
        user_id: str,
        folder_name: str,
        parent_folder_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Create a mail folder.

        Additive by design: Zoho rejects a duplicate name itself, so this does
        not pre-check — a caller that wants idempotence reads `list_folders`
        first. Returns the raw `data` block, which carries the new folderId.

        Args:
            user_id: User ID
            folder_name: Name of the folder to create
            parent_folder_id: Optional parent, for a nested folder

        Returns:
            The created folder as Zoho reports it
        """
        logger.info("[Email] Creating folder %r for user=%s", folder_name, user_id)
        payload: dict[str, Any] = {"folderName": folder_name}
        if parent_folder_id:
            payload["parentFolderId"] = parent_folder_id

        response = await self._request(user_id, "POST", "/folders", json_data=payload)
        data = response.get("data")
        return data if isinstance(data, dict) else {}

    # ═══════════════════════════════════════════
    # EMAIL OPERATIONS
    # ═══════════════════════════════════════════

    async def list_emails(
        self,
        user_id: str,
        folder_id: str = "inbox",
        limit: int = 50,
        start: int = 0,
        search_key: str | None = None,
        is_unread: bool | None = None,
    ) -> dict[str, Any]:
        """
        List emails in a folder with pagination and filtering.

        Args:
            user_id: User ID
            folder_id: Folder ID (default: inbox)
            limit: Max emails to return (max 200)
            start: Offset for pagination
            search_key: Search query
            is_unread: Filter by read status

        Returns:
            Dict with emails, total count, and has_more flag
        """
        logger.info(
            "[Email] Listing emails user=%s folder=%s limit=%s start=%s search=%s",
            user_id,
            folder_id,
            limit,
            start,
            search_key,
        )
        params: dict[str, Any] = {
            "folderId": folder_id,
            "limit": min(limit, 200),
            "start": start,
        }

        if search_key:
            params["searchKey"] = search_key

        if is_unread is not None:
            params["status"] = "unread" if is_unread else "read"

        response = await self._request(user_id, "GET", "/messages/view", params=params)

        emails = response.get("data", [])
        paging = response.get("paging", {})

        # Transform to consistent format matching frontend EmailSummary
        transformed_emails = []
        for email in emails:
            transformed_emails.append(
                {
                    "message_id": email.get("messageId"),
                    "folder_id": email.get("folderId"),
                    "thread_id": email.get("threadId"),
                    "subject": email.get("subject", "(No subject)"),
                    "from": {
                        "address": email.get("fromAddress", ""),
                        "name": email.get("sender", ""),
                    },
                    "to": self._parse_recipients_to_objects(email.get("toAddress", "")),
                    "cc": self._parse_recipients_to_objects(email.get("ccAddress", "")),
                    "snippet": email.get("summary", ""),
                    "has_attachments": email.get("hasAttachment", False),
                    "is_read": email.get("isRead", True),
                    "is_flagged": email.get("isFlagged", False),
                    "date": email.get("receivedTime") or email.get("sentDateInGMT"),
                },
            )

        result = {
            "emails": transformed_emails,
            "total": paging.get("totalCount", len(emails)),
            "has_more": paging.get("hasMoreData", False),
        }
        logger.debug(
            f"[Email] Listed {len(transformed_emails)} emails, total={result['total']}, "
            f"has_more={result['has_more']}",
        )
        return result

    def _parse_recipients(self, recipients_str: str) -> list[str]:
        """Parse comma-separated recipient string to list."""
        if not recipients_str:
            return []
        return [r.strip() for r in recipients_str.split(",") if r.strip()]

    def _parse_recipients_to_objects(self, recipients_str: str) -> list[dict[str, str]]:
        """Parse comma-separated recipient string to list of {address, name} objects."""
        if not recipients_str:
            return []
        result = []
        for r in recipients_str.split(","):
            r = r.strip()
            if r:
                # Handle format like "Name <email>" or just "email"
                if "<" in r and ">" in r:
                    name = r[: r.index("<")].strip().strip('"')
                    address = r[r.index("<") + 1 : r.index(">")].strip()
                else:
                    name = ""
                    address = r
                result.append({"address": address, "name": name})
        return result

    async def get_email(
        self,
        user_id: str,
        message_id: str,
        folder_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Get full email content.

        Args:
            user_id: User ID
            message_id: Message ID
            folder_id: Folder ID (required for Zoho API)

        Returns:
            Full email object with content
        """
        if not folder_id:
            raise ValueError("folder_id is required for Zoho Mail API")

        # Step 1: Get metadata from the list endpoint, which answers the newest
        # messages of the folder and carries the thread of each.
        list_response = await self._request(
            user_id,
            "GET",
            "/messages/view",
            params={"folderId": folder_id, "limit": "50"},
        )
        emails_list = list_response.get("data", [])

        # Find the specific email by messageId
        email = None
        for e in emails_list:
            if str(e.get("messageId")) == str(message_id):
                email = e
                break

        if not email:
            # The mailbox lists older messages too (`list_emails` pages through the
            # folder), and the list above answers only its newest: ask for this one
            # message by its own address.
            email = await self._message_details(user_id, folder_id, message_id)

        if not email:
            raise ValueError(f"Email {message_id} not found in folder {folder_id}")

        # Step 2: Get content from the /content endpoint (this is the only way in Zoho API)
        # The message was found, so its id is one Zoho listed or a number; the
        # folder id is still the caller's. Both go into the path: check both.
        folder_id = _zoho_segment(folder_id)
        message_id = _zoho_segment(message_id)
        content_path = f"/folders/{folder_id}/messages/{message_id}/content"
        content_response = await self._request(user_id, "GET", content_path)
        content = content_response.get("data", {}).get("content", "")

        # Mark as read automatically
        try:
            await self.mark_read(user_id, [message_id], is_read=True)
        except Exception as e:
            logger.warning("Failed to mark email as read: %s", type(e).__name__)

        # Return in format matching frontend EmailDetail
        is_html = "<" in content and ">" in content
        return {
            "message_id": email.get("messageId"),
            "folder_id": email.get("folderId"),
            "thread_id": email.get("threadId"),
            "subject": email.get("subject", "(No subject)"),
            "from": {
                "address": email.get("fromAddress", ""),
                "name": email.get("sender", ""),
            },
            "to": self._parse_recipients_to_objects(email.get("toAddress", "")),
            "cc": self._parse_recipients_to_objects(email.get("ccAddress", "")),
            "bcc": self._parse_recipients_to_objects(email.get("bccAddress", "")),
            "html_content": content if is_html else "",
            "text_content": content if not is_html else "",
            "snippet": email.get("summary", ""),
            "has_attachments": email.get("hasAttachment", False),
            "is_read": True,  # We just marked it read
            "is_flagged": email.get("isFlagged", False),
            "date": email.get("receivedTime") or email.get("sentDateInGMT"),
            "attachments": self._parse_attachments(email.get("attachments", [])),
        }

    async def _message_details(
        self,
        user_id: str,
        folder_id: str,
        message_id: str,
    ) -> dict[str, Any] | None:
        """
        The metadata of one message, read by its own address.

        `GET /folders/{folderId}/messages/{messageId}/details` (Zoho Mail API,
        "Get meta data of an email") answers one object with the keys of a list
        entry, without the thread. Both ids are numbers in that API: anything else
        is not sent, since here they come from the request and go into the path.

        Returns None when Zoho has no such message or does not answer with it;
        the request helper has already logged the status and the error code.
        """
        folder_id, message_id = str(folder_id), str(message_id)
        if not folder_id.isdigit():
            return None
        if not message_id.isdigit():
            return None
        try:
            response = await self._request(
                user_id,
                "GET",
                f"/folders/{folder_id}/messages/{message_id}/details",
            )
        except ValueError:
            return None
        data = response.get("data")
        if not isinstance(data, dict) or str(data.get("messageId")) != str(message_id):
            return None
        logger.info("[Email] Opened a message beyond the newest of its folder by its details")
        return data

    async def get_message_content(
        self,
        user_id: str,
        folder_id: str,
        message_id: str,
    ) -> str:
        """
        Fetch one message body. Reads only — nothing is mutated, nothing re-listed.

        `get_email` above cannot serve a reader that must not disturb the
        mailbox, for two reasons that are easy to miss:

          * it calls `mark_read` on every fetch. For the web UI that is right —
            a human opened the mail. For a batch pass it is not: the mail loop
            selects on `is_unread`, so a --dry-run (which promises to mutate
            nothing) would silently mark the whole unread inbox as read, and the
            next real run would be blind to exactly the mail it was meant to file.
          * it re-lists 50 messages to recover metadata the caller already holds,
            making a pass over N messages cost N listings plus N fetches.

        Returns the body as Zoho stores it — usually HTML. Callers that need
        plain text strip it themselves; this method does not guess.

        Args:
            user_id: User ID
            folder_id: Folder the message lives in (Zoho requires it in the path)
            message_id: Message ID

        Returns:
            The message content, or "" when Zoho reports none
        """
        folder_id = _zoho_segment(folder_id)
        message_id = _zoho_segment(message_id)
        response = await self._request(
            user_id,
            "GET",
            f"/folders/{folder_id}/messages/{message_id}/content",
        )
        data = response.get("data")
        if not isinstance(data, dict):
            return ""
        return str(data.get("content") or "")

    async def get_message_headers(
        self,
        user_id: str,
        folder_id: str,
        message_id: str,
    ) -> dict[str, str]:
        """
        Fetch a message's RFC-822 headers as a dict.

        Only the folder-scoped path exists: `/messages/{id}/header` answers 404
        `URL_RULE_NOT_CONFIGURED` (measured against the live API, not inferred).
        Zoho returns the headers as one raw blob under `headerContent`, so it is
        parsed with the stdlib parser rather than split by hand — headers fold
        across lines and repeat, and a naive `split(":")` gets both wrong.

        Best-effort: an unparseable or absent blob yields `{}`. The caller uses
        these for bulk/auto-submitted detection, where a missing header means
        "no evidence", never "not bulk".

        Args:
            user_id: User ID
            folder_id: Folder the message lives in
            message_id: Message ID

        Returns:
            Header name -> value, last occurrence winning
        """
        folder_id = _zoho_segment(folder_id)
        message_id = _zoho_segment(message_id)
        response = await self._request(
            user_id,
            "GET",
            f"/folders/{folder_id}/messages/{message_id}/header",
        )
        data = response.get("data")
        blob = ""
        if isinstance(data, dict):
            blob = str(data.get("headerContent") or "")
        elif isinstance(data, str):
            blob = data
        if not blob.strip():
            return {}

        parsed = HeaderParser().parsestr(blob)
        return {key: str(value) for key, value in parsed.items()}

    def _parse_attachments(self, attachments: list) -> list[dict]:
        """Parse attachment metadata to match frontend EmailAttachment format."""
        return [
            {
                "attachment_id": a.get("attachmentId"),
                "filename": a.get("attachmentName"),
                "size": a.get("attachmentSize", 0),
                "mime_type": a.get("contentType", "application/octet-stream"),
            }
            for a in attachments
        ]

    async def search_emails(
        self,
        user_id: str,
        query: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """
        Search emails across all folders.

        Args:
            user_id: User ID
            query: Search query
            limit: Max results

        Returns:
            List of matching emails
        """
        response = await self._request(
            user_id,
            "GET",
            "/messages/search",
            params={"searchKey": query, "limit": limit},
        )

        emails = response.get("data", [])
        return [
            {
                "id": email.get("messageId"),
                "folder_id": email.get("folderId"),
                "subject": email.get("subject", "(No subject)"),
                "sender_email": email.get("fromAddress", ""),
                "sender_name": email.get("sender", ""),
                "snippet": email.get("summary", ""),
                "has_attachments": email.get("hasAttachment", False),
                "is_read": email.get("isRead", True),
                "received_at": email.get("receivedTime"),
            }
            for email in emails
        ]

    # ═══════════════════════════════════════════
    # SEND EMAIL
    # ═══════════════════════════════════════════

    async def send_email(
        self,
        user_id: str,
        to: list[str],
        subject: str,
        content: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        attachments: list[dict[str, str]] | None = None,
        is_html: bool = True,
        mailbox: OwnMailbox | None = None,
    ) -> dict[str, Any]:
        """
        Send a new email.

        Args:
            user_id: User ID
            to: Recipient email addresses
            subject: Email subject
            content: Email body content
            cc: CC recipients
            bcc: BCC recipients
            attachments: List of attachment objects (from upload_attachment)
            is_html: Whether content is HTML
            mailbox: Send from this very mailbox (default: the user's newest one)

        Returns:
            Send result with message ID
        """
        start_time = time.time()
        logger.info(
            "[Email] Sending email user=%s to=%s subject_len=%d cc=%s bcc=%s attachments=%d",
            user_id,
            [redact_identifier_for_log(addr) for addr in (to or [])],
            len(subject),
            [redact_identifier_for_log(addr) for addr in cc] if cc else cc,
            [redact_identifier_for_log(addr) for addr in bcc] if bcc else bcc,
            len(attachments or []),
        )
        try:
            # Get sender email from account
            if mailbox is not None:
                from_address = mailbox.email
            else:
                status = await self.oauth_service.get_connection_status(user_id)
                from_address = status.get("email", "")

            payload: dict[str, Any] = {
                "fromAddress": from_address,
                "toAddress": ",".join(to),
                "subject": subject,
                "content": content,
                "mailFormat": "html" if is_html else "plaintext",
            }

            if cc:
                payload["ccAddress"] = ",".join(cc)
            if bcc:
                payload["bccAddress"] = ",".join(bcc)
            if attachments:
                # payload["attachments"] expects list of objects with storeName, attachmentPath, attachmentName
                formatted_attachments = []
                for att in attachments:
                    formatted_attachments.append(
                        {
                            "storeName": att.get("store_name"),
                            "attachmentPath": att.get("attachment_path"),
                            "attachmentName": att.get("attachment_name"),
                        },
                    )
                payload["attachments"] = formatted_attachments

            response = await self._request(
                user_id, "POST", "/messages", json_data=payload, mailbox=mailbox
            )

            message_id = response.get("data", {}).get("messageId")
            duration = time.time() - start_time
            logger.info(
                "[Email] Email sent successfully user=%s message_id=%s", user_id, message_id
            )
            metrics_collector.record_email_operation(
                operation="send",
                user_id=user_id,
                status="success",
                duration_seconds=duration,
            )

            # Log activity for weekly report
            await self._log_activity(
                user_id=user_id,
                operation="sent",
                email_subject=subject,
                recipient_email=to[0] if to else None,
                has_attachments=bool(attachments),
                attachment_count=len(attachments) if attachments else 0,
            )

            return {
                "success": True,
                "message_id": message_id,
            }
        except Exception:
            duration = time.time() - start_time
            metrics_collector.record_email_operation(
                operation="send",
                user_id=user_id,
                status="error",
                duration_seconds=duration,
            )
            metrics_collector.record_email_error(error_type="api_error", operation="send")
            raise

    async def reply_email(
        self,
        user_id: str,
        message_id: str,
        content: str,
        reply_all: bool = False,
        to_address: str | None = None,
        cc_address: str | None = None,
    ) -> dict[str, Any]:
        """
        Reply to an email.

        Args:
            user_id: User ID
            message_id: Original message ID
            content: Reply content
            reply_all: Whether to reply to all recipients
            to_address: Reply recipient (original sender email)
            cc_address: CC addresses for reply all

        Returns:
            Send result
        """
        action = "replyall" if reply_all else "reply"
        logger.info(
            "[Email] Replying to email user=%s message_id=%s reply_all=%s to=%s",
            user_id,
            message_id,
            reply_all,
            redact_identifier_for_log(to_address),
        )

        # Build payload with required toAddress
        payload: dict[str, Any] = {
            "content": content,
            "mailFormat": "html",
        }

        # Zoho API requires toAddress for reply
        if to_address:
            payload["toAddress"] = to_address

        # Add CC for reply all
        if cc_address:
            payload["ccAddress"] = cc_address

        message_id = _zoho_segment(message_id)
        response = await self._request(
            user_id,
            "POST",
            f"/messages/{message_id}/{action}",
            json_data=payload,
        )

        reply_message_id = response.get("data", {}).get("messageId")
        logger.info(
            "[Email] Reply sent successfully user=%s reply_message_id=%s",
            user_id,
            reply_message_id,
        )

        # Log activity for weekly report
        await self._log_activity(
            user_id=user_id,
            operation="replied",
        )

        return {
            "success": True,
            "message_id": reply_message_id,
        }

    async def forward_email(
        self,
        user_id: str,
        message_id: str,
        to: list[str],
        content: str | None = None,
    ) -> dict[str, Any]:
        """
        Forward an email.

        Args:
            user_id: User ID
            message_id: Message to forward
            to: Recipient addresses
            content: Optional additional content

        Returns:
            Send result
        """
        logger.info(
            "[Email] Forwarding email user=%s message_id=%s to=%s",
            user_id,
            message_id,
            [redact_identifier_for_log(addr) for addr in (to or [])],
        )
        payload: dict[str, Any] = {
            "toAddress": ",".join(to),
        }
        if content:
            payload["content"] = content
            payload["mailFormat"] = "html"

        message_id = _zoho_segment(message_id)
        response = await self._request(
            user_id,
            "POST",
            f"/messages/{message_id}/forward",
            json_data=payload,
        )

        fwd_message_id = response.get("data", {}).get("messageId")
        logger.info(
            "[Email] Email forwarded successfully user=%s fwd_message_id=%s",
            user_id,
            fwd_message_id,
        )

        # Log activity for weekly report
        await self._log_activity(
            user_id=user_id,
            operation="forwarded",
            recipient_email=to[0] if to else None,
        )

        return {
            "success": True,
            "message_id": fwd_message_id,
        }

    # ═══════════════════════════════════════════
    # STATUS OPERATIONS
    # ═══════════════════════════════════════════

    async def mark_read(
        self,
        user_id: str,
        message_ids: list[str],
        is_read: bool = True,
    ) -> bool:
        """
        Mark emails as read/unread.

        Args:
            user_id: User ID
            message_ids: List of message IDs
            is_read: True to mark read, False for unread

        Returns:
            Success status
        """
        mode = "markAsRead" if is_read else "markAsUnread"
        logger.info(f"[Email] Marking {len(message_ids)} emails as {mode} user={user_id}")

        await self._request(
            user_id,
            "PUT",
            "/messages",
            json_data={"messageId": message_ids, "mode": mode},
        )

        return True

    async def toggle_flag(
        self,
        user_id: str,
        message_id: str,
        is_flagged: bool,
    ) -> bool:
        """
        Flag/unflag an email.

        Args:
            user_id: User ID
            message_id: Message ID
            is_flagged: True to flag, False to unflag

        Returns:
            Success status
        """
        logger.info(
            "[Email] Toggling flag user=%s message_id=%s flagged=%s",
            user_id,
            message_id,
            is_flagged,
        )
        message_id = _zoho_segment(message_id)
        await self._request(
            user_id,
            "PUT",
            f"/messages/{message_id}",
            json_data={"flagid": "1" if is_flagged else "0"},
        )

        return True

    async def move_to_folder(
        self,
        user_id: str,
        message_ids: list[str],
        folder_id: str,
    ) -> bool:
        """
        Move emails to a folder.

        Args:
            user_id: User ID
            message_ids: List of message IDs
            folder_id: Destination folder ID

        Returns:
            Success status
        """
        logger.info(
            f"[Email] Moving {len(message_ids)} emails to folder={folder_id} user={user_id}",
        )
        await self._request(
            user_id,
            "PUT",
            "/updatemessage",
            json_data={
                "messageId": message_ids,
                "destfolderId": folder_id,
                "mode": "moveMessage",
            },
        )

        return True

    async def delete_emails(
        self,
        user_id: str,
        message_ids: list[str],
    ) -> bool:
        """
        Move emails to trash.

        Refactored to find Trash folder and move messages there, as
        PUT /messages with mode=moveToTrash is deprecated/unsupported if expunge is not set.
        Using move_to_folder is safer and more consistent.

        Args:
            user_id: User ID
            message_ids: List of message IDs

        Returns:
            Success status
        """
        start_time = time.time()
        logger.info(
            f"[Email] Deleting {len(message_ids)} emails user={user_id} message_ids={message_ids}",
        )
        try:
            # Step 1: Find Trash Folder
            folders = await self.list_folders(user_id)
            trash_folder_id = None

            # Try to find folder with type 'trash' (normalized) or name 'Trash'
            for f in folders:
                if f.get("folder_type") == "trash":
                    trash_folder_id = f.get("folder_id")
                    break

            if not trash_folder_id:
                # Fallback: check by name
                for f in folders:
                    if f.get("folder_name", "").lower() in ("trash", "bin", "cestino"):
                        trash_folder_id = f.get("folder_id")
                        break

            if not trash_folder_id:
                # Critical failure if we can't find trash
                logger.error("[Email] Could not find Trash folder for user=%s", user_id)
                raise ValueError("Trash folder not found. Cannot delete emails.")

            # Step 2: Move to Trash
            logger.info("[Email] Moving messages to Trash folder_id=%s", trash_folder_id)
            await self.move_to_folder(user_id, message_ids, trash_folder_id)

            duration = time.time() - start_time
            metrics_collector.record_email_operation(
                operation="delete",
                user_id=user_id,
                status="success",
                duration_seconds=duration,
            )

            # Log activity for weekly report (one entry per delete operation)
            await self._log_activity(
                user_id=user_id,
                operation="deleted",
            )

            return True
        except Exception:
            duration = time.time() - start_time
            metrics_collector.record_email_operation(
                operation="delete",
                user_id=user_id,
                status="error",
                duration_seconds=duration,
            )
            metrics_collector.record_email_error(error_type="api_error", operation="delete")
            raise

    # ═══════════════════════════════════════════
    # ATTACHMENT OPERATIONS
    # ═══════════════════════════════════════════

    async def get_attachment(
        self,
        user_id: str,
        message_id: str,
        attachment_id: str,
    ) -> bytes:
        """
        Download attachment content.

        Args:
            user_id: User ID
            message_id: Message ID
            attachment_id: Attachment ID

        Returns:
            Attachment content as bytes
        """
        logger.info(
            "[Email] Downloading attachment user=%s message_id=%s attachment_id=%s",
            user_id,
            message_id,
            attachment_id,
        )
        account_id = await self._get_account_id(user_id)
        headers = await self._get_headers(user_id)
        del headers["Content-Type"]  # Not needed for download

        message_id = _zoho_segment(message_id)
        attachment_id = _zoho_segment(attachment_id)
        url = f"{self.api_domain}/api/accounts/{account_id}/messages/{message_id}/attachments/{attachment_id}"

        client = self._get_client()
        response = await client.get(
            url,
            headers=headers,
            timeout=HttpTimeoutConstants.ZOHO_EMAIL_LONG_TIMEOUT,
        )

        if response.status_code != 200:
            logger.error(f"[Email] Failed to download attachment: status={response.status_code}")
            raise ValueError(f"Failed to download attachment: {response.status_code}")

        logger.debug(
            f"[Email] Attachment downloaded successfully size={len(response.content)} bytes",
        )
        return response.content

    async def upload_attachment(
        self,
        user_id: str,
        filename: str,
        content: bytes,
        content_type: str,
    ) -> dict[str, str]:
        """
        Upload attachment with validation and sanitization.

        Args:
            user_id: User ID
            filename: File name (will be sanitized)
            content: File content
            content_type: MIME type

        Returns:
            Dictionary with attachment details (id, store_name, path, name)

        Raises:
            ValueError: If file size exceeds 25MB or filename invalid
        """
        # ========================================
        # PRE-VALIDATION
        # ========================================

        original_filename = filename
        file_size_mb = len(content) / (1024 * 1024)

        logger.info(
            "[Email] Upload request user=%s filename_ext=%s filename_len=%d size=%.2fMB type=%s",
            user_id,
            _safe_filename_ext(filename),
            _safe_filename_len(filename),
            file_size_mb,
            content_type,
        )

        # Validate file size (Zoho limit: 25MB per attachment)
        MAX_FILE_SIZE_MB = 25
        MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

        if len(content) > MAX_FILE_SIZE_BYTES:
            # The raised message (to the caller) keeps the real filename; only
            # the LOG line is bounded — see M6, same split R1 used for upload
            # provider errors.
            error_msg = (
                f"File too large: {file_size_mb:.1f}MB exceeds {MAX_FILE_SIZE_MB}MB limit. "
                f"Filename: {filename}"
            )
            logger.error(
                "[Email] File too large user=%s size_mb=%.1f filename_ext=%s filename_len=%d",
                user_id,
                file_size_mb,
                _safe_filename_ext(filename),
                _safe_filename_len(filename),
            )
            raise ValueError(error_msg)

        # Validate filename length before sanitization
        if _safe_filename_len(filename) > 255:
            error_msg = (
                f"Filename too long: {_safe_filename_len(filename)} characters exceeds 255 character limit. "
                f"Filename: {filename}"
            )
            logger.error(
                "[Email] Filename too long user=%s filename_ext=%s filename_len=%d",
                user_id,
                _safe_filename_ext(filename),
                _safe_filename_len(filename),
            )
            raise ValueError(error_msg)

        # Sanitize filename (remove spaces, special chars, truncate)
        sanitized_filename = sanitize_filename(filename, max_length=200)

        if sanitized_filename != original_filename:
            logger.info(
                "[Email] Filename sanitized user=%s original_ext=%s original_len=%d "
                "sanitized_ext=%s sanitized_len=%d",
                user_id,
                _safe_filename_ext(original_filename),
                _safe_filename_len(original_filename),
                _safe_filename_ext(sanitized_filename),
                _safe_filename_len(sanitized_filename),
            )
            filename = sanitized_filename

        # ========================================
        # API CALL
        # ========================================

        account_id = await self._get_account_id(user_id)
        token = await self.oauth_service.get_valid_token(user_id)

        url = f"{self.api_domain}/api/accounts/{account_id}/messages/attachments"

        client = self._get_client()
        try:
            response = await client.post(
                url,
                headers={"Authorization": f"Zoho-oauthtoken {token}"},
                files={"attach": (filename, content, content_type)},
                timeout=HttpTimeoutConstants.ZOHO_EMAIL_LONG_TIMEOUT,
            )

            # ========================================
            # ERROR HANDLING WITH FULL DETAILS
            # ========================================

            if response.status_code != 200:
                # Parse Zoho error response
                error_body = {}
                try:
                    error_body = response.json() if response.content else {}
                except Exception:
                    error_body = {"raw_content": response.text[:500]}

                # Extract error details
                error_data = error_body.get("data", {})
                error_code = error_data.get("errorCode", "UNKNOWN_ERROR")
                error_message = error_data.get("message", "No error message provided")

                # No provider free text, no filename — just enough to triage.
                logger.error(
                    "[Email] Attachment upload failed user=%s status=%s "
                    "filename_ext=%s filename_len=%d",
                    user_id,
                    response.status_code,
                    _safe_filename_ext(filename),
                    _safe_filename_len(filename),
                )

                # Raise informative error for user
                raise ValueError(
                    f"Upload failed for '{original_filename}': {error_code} - {error_message}",
                )

            # ========================================
            # SUCCESS
            # ========================================

            data = response.json()
            attachment_data = data.get("data", {})

            result = {
                "attachment_id": attachment_data.get("attachmentId", ""),
                "store_name": attachment_data.get("storeName", ""),
                "attachment_path": attachment_data.get("attachmentPath", ""),
                "attachment_name": attachment_data.get("attachmentName", filename),
            }

            logger.info(
                "[Email] Attachment uploaded successfully user=%s attachment_id=%s "
                "filename_ext=%s filename_len=%d size=%.2fMB",
                user_id,
                result["attachment_id"],
                _safe_filename_ext(filename),
                _safe_filename_len(filename),
                file_size_mb,
            )

            return result

        except httpx.HTTPError as e:
            logger.error(
                "[Email] HTTP error uploading attachment user=%s type=%s "
                "filename_ext=%s filename_len=%d",
                user_id,
                type(e).__name__,
                _safe_filename_ext(filename),
                _safe_filename_len(filename),
            )
            raise ValueError(f"Network error uploading '{original_filename}': {e!s}")

    # ═══════════════════════════════════════════
    # DRAFT OPERATIONS
    # ═══════════════════════════════════════════

    async def save_draft(
        self,
        user_id: str,
        to: list[str] | None = None,
        subject: str = "",
        content: str = "",
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        attachments: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        """
        Save email as draft.

        Args:
            user_id: User ID
            to: Recipients
            subject: Subject
            content: Content
            cc: CC recipients
            bcc: BCC recipients

        Returns:
            Draft info with message ID
        """
        status = await self.oauth_service.get_connection_status(user_id)
        from_address = status.get("email", "")

        payload: dict[str, Any] = {
            "fromAddress": from_address,
            "subject": subject,
            "content": content,
            "mode": "draft",
            "mailFormat": "html",
        }

        if to:
            payload["toAddress"] = ",".join(to)
        if cc:
            payload["ccAddress"] = ",".join(cc)
        if bcc:
            payload["bccAddress"] = ",".join(bcc)
        if attachments:
            formatted_attachments = []
            for att in attachments:
                formatted_attachments.append(
                    {
                        "storeName": att.get("store_name"),
                        "attachmentPath": att.get("attachment_path"),
                        "attachmentName": att.get("attachment_name"),
                    },
                )
            payload["attachments"] = formatted_attachments

        response = await self._request(user_id, "POST", "/messages", json_data=payload)

        return {
            "success": True,
            "message_id": response.get("data", {}).get("messageId"),
        }

    # ═══════════════════════════════════════════
    # UNREAD COUNT
    # ═══════════════════════════════════════════

    async def get_unread_count(self, user_id: str) -> int:
        """
        Get total unread email count.

        Args:
            user_id: User ID

        Returns:
            Total unread count
        """
        try:
            folders = await self.list_folders(user_id)
            # Sum unread from all folders
            return sum(f.get("unread_count", 0) for f in folders)
        except Exception as e:
            logger.warning("Failed to get unread count: %s", type(e).__name__)
            return 0
