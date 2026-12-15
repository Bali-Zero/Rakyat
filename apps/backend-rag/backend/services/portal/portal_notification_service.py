"""
Portal Notification Service — inserts portal_messages for client-facing notifications.

Used when the team takes actions that the client should see in their portal:
- Team uploads a document → client sees "New document: passport"
- Practice status changes → client sees "Your KITAS status updated to on_process"
- Profile fields updated → client sees "Your profile has been updated. Status: Active."
"""

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

import asyncpg

from backend.app.utils.logging_utils import get_logger
from backend.services.notifications.email_audit import notify_email_failure_critical
from backend.services.portal._document_visibility import STATUS_SUBJECT

logger = get_logger(__name__)

# Fields that warrant a client notification when updated
SIGNIFICANT_FIELDS = {
    "passport_number",
    "passport_expiry",
    "visa_type",
    "visa_expiry",
    "address",
    "city",
    "province",
    "status",
    "date_of_birth",
}

# Fields that are internal-only and should NOT trigger notifications
INTERNAL_FIELDS = {
    "assigned_to",
    "notes",
    "tags",
    "custom_fields",
    "lead_source",
    "last_contacted_at",
    "avatar_url",
    "service_interest",
}


# How each significant field reads in a client-facing message. Personal data
# (passport number, birth date, address) is named but never quoted: portal
# messages are kept for good, and the portal API masks the passport number
# (K107 / DAI-140).
_FIELD_LABELS = {
    "status": "Status",
    "passport_number": "Passport number",
    "passport_expiry": "Passport expiry",
    "visa_type": "Visa type",
    "visa_expiry": "Visa expiry",
    "address": "Address",
    "city": "City",
    "province": "Province",
    "date_of_birth": "Date of birth",
}
_VALUE_SHOWN_FIELDS = {"status", "passport_expiry", "visa_expiry", "visa_type"}
_DATE_FIELDS = {"passport_expiry", "visa_expiry"}


def _display_value(field: str, value: Any) -> str | None:
    """The new value as a client reads it, or None when it is not shown."""
    if field not in _VALUE_SHOWN_FIELDS or value is None:
        return None
    if field in _DATE_FIELDS:
        if isinstance(value, datetime):
            value = value.date()
        elif isinstance(value, str):
            try:
                value = date.fromisoformat(value.strip()[:10])
            except ValueError:
                return None
        if isinstance(value, date):
            return f"{value.day} {value:%b %Y}"
        return None
    text = str(value).strip().replace("_", " ")
    if not text:
        return None
    return text.title() if field == "status" else text


def describe_profile_change(field: str, value: Any = None) -> str:
    """One line per changed field: "Status: Active" or "Passport number updated"."""
    label = _FIELD_LABELS.get(field) or field.replace("_", " ").capitalize()
    shown = _display_value(field, value)
    return f"{label}: {shown}" if shown else f"{label} updated"


def practice_display_name(practice: Mapping[str, Any]) -> str:
    """Name a practice the way a client should read it.

    The human name from practice_types wins; the internal code is only a
    fallback, and never shown with underscores (a client once read
    "visa_d12_business_1yr" in a portal status message).
    """
    name = practice.get("practice_type_name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    code = practice.get("practice_type_code")
    if isinstance(code, str) and code.strip():
        return code.strip().replace("_", " ")
    return "Practice"


class PortalNotificationService:
    """Inserts team_to_client messages into portal_messages."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self.pool = pool

    async def notify_document_uploaded(
        self,
        client_id: int,
        document_type: str,
        sent_by: str,
        practice_id: int | None = None,
    ) -> int | None:
        """Notify client that a new document was added by the team."""
        if practice_id is not None and await self._practice_is_hidden(practice_id):
            logger.info(
                "Document notice skipped for practice %s: hidden from the client", practice_id
            )
            return None
        doc_display = document_type.replace("_", " ").title()
        return await self._insert_message(
            client_id=client_id,
            practice_id=practice_id,
            subject=f"New document: {doc_display}",
            content=f"A new {doc_display} document has been added to your profile.",
            sent_by=sent_by,
        )

    async def _practice_is_hidden(self, practice_id: int) -> bool:
        """True when the practice is hidden from the client (client_visible = false).

        Only false hides; NULL, true and an unknown practice id count as visible. A failed
        lookup answers True: no message goes out, and the caller's upload is not broken.
        """
        try:
            async with self.pool.acquire() as conn:
                visible = await conn.fetchval(
                    "SELECT client_visible FROM practices WHERE id = $1", practice_id
                )
        except Exception as e:
            logger.error(
                "Could not read the visibility of practice %s; no portal message sent: %s",
                practice_id,
                e,
            )
            return True
        return visible is False

    async def notify_practice_status_changed(
        self,
        client_id: int,
        practice_id: int,
        practice_type: str,
        new_status: str,
        sent_by: str,
    ) -> int | None:
        """Notify client that their practice status changed."""
        status_display = new_status.replace("_", " ").title()
        return await self._insert_message(
            client_id=client_id,
            practice_id=practice_id,
            subject=f"{STATUS_SUBJECT}{practice_type}",
            content=f"Your {practice_type} status has been updated to {status_display}.",
            sent_by=sent_by,
        )

    async def notify_profile_updated(
        self,
        client_id: int,
        updated_fields: list[str],
        sent_by: str,
        new_values: Mapping[str, Any] | None = None,
    ) -> int | None:
        """Notify client that their profile was updated (significant fields only).

        ``new_values`` carries the values just written; status and the
        expiry/visa fields show theirs, personal data only its label.
        """
        significant = [f for f in updated_fields if f in SIGNIFICANT_FIELDS]
        if not significant:
            return None

        values = new_values or {}
        changes = ". ".join(describe_profile_change(f, values.get(f)) for f in significant)
        return await self._insert_message(
            client_id=client_id,
            practice_id=None,
            subject="Profile updated",
            content=f"Your profile has been updated. {changes}.",
            sent_by=sent_by,
        )

    async def _insert_message(
        self,
        client_id: int,
        practice_id: int | None,
        subject: str,
        content: str,
        sent_by: str,
    ) -> int | None:
        """Insert a portal_messages record. Returns message id or None on error."""
        try:
            async with self.pool.acquire() as conn:
                msg_id = await conn.fetchval(
                    """
                    INSERT INTO portal_messages
                        (client_id, practice_id, subject, direction, content, sent_by, is_system_generated)
                    VALUES ($1, $2, $3, 'team_to_client', $4, $5, TRUE)
                    RETURNING id
                    """,
                    client_id,
                    practice_id,
                    subject,
                    content,
                    sent_by,
                )
                logger.info(
                    "Portal notification sent to client %s: %s",
                    client_id,
                    subject,
                )
                return msg_id
        except Exception as e:
            logger.error(
                "Failed to insert portal notification for client %s: %s",
                client_id,
                e,
            )
            # Audit bug #4: previously returned None silently — client lost
            # every status-change notification when insert failed. Report it
            # through the email-critical notifier so operations can recover (nobody is
            # paged since the Telegram retirement of 2026-11-07: the failure is logged
            # above, and no email_send_log row exists for it)
            # (the in-app notification is functionally equivalent to a
            # critical email from the client's point of view).
            notify_email_failure_critical(
                email_type="portal_notification",
                to_email=f"client#{client_id}",
                subject=subject,
                practice_id=practice_id,
                error=f"portal_messages insert failed: {e}",
            )
            return None
