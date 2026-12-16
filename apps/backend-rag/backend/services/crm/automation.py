"""
CRM Automation — ProcessAutomationService + shared helpers.

Note (2026-08-08): this module's docstring used to claim it also
"merges" completed_process_service.py (CompletedProcessService) and
waiting_documents_service.py (WaitingDocumentsService) — it never did.
Those two classes were duplicated in here but the standalone files were
never deleted, and the only live callers (crm_practices.py) import from
the standalone modules directly. The duplicates (dead code — zero
production imports, only self-referential tests) were removed.

Shared helpers (_fetch_practice_data, _fetch_client_data,
_send_with_brevo_fallback, _log_activity) are used by ProcessAutomationService.
"""

import html
import os
from typing import Any

import asyncpg
import httpx

from backend.app.core.config import settings
from backend.app.utils.log_safety import describe_error
from backend.app.utils.logging_utils import get_logger
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.common.cache import cache_invalidating
from backend.services.notifications.email_audit import (
    format_send_error,
    log_email_attempt,
    notify_email_failure_critical,
    raise_if_not_delivered,
    record_email_result,
)
from backend.services.notifications.practice_contact import (
    company_contact,
    team_contact,
)

# Internal email API — uses Brevo, from=zantara@balizero.com
_EMAIL_API_URL = os.getenv(
    "INTERNAL_EMAIL_API_URL",
    "https://nuzantara-rag.fly.dev/api/notifications/send-email",
)
_EMAIL_API_KEY = os.getenv("NUZANTARA_API_KEY", os.environ.get("NUZANTARA_API_KEY", ""))

logger = get_logger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Shared helpers (deduplicated from all three services)
# ─────────────────────────────────────────────────────────────────────────────


def hidden_from_client(practice_data: dict | None) -> bool:
    """True only for client_visible = false; NULL or an absent key counts as visible."""
    return bool(practice_data) and practice_data.get("client_visible") is False


def team_address(practice_data: dict) -> str | None:
    """Who gets the team's mail.

    For a practice hidden from the client only company mailboxes, and accounting when the
    practice names none: an outside address, the client's above all, is never written to.
    """
    if hidden_from_client(practice_data):
        # imported here: the invoicing package imports this one while it loads
        from backend.services.invoicing.accounting import ACCOUNTING_EMAIL

        return company_contact(practice_data) or ACCOUNTING_EMAIL
    return team_contact(practice_data)


async def _fetch_practice_data(db_pool: asyncpg.Pool, practice_id: int) -> dict | None:
    """Fetch practice data (with practice_type join) from database."""
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT
                p.*,
                pt.code as practice_type_code,
                pt.name as practice_type_name
            FROM practices p
            LEFT JOIN practice_types pt ON p.practice_type_id = pt.id
            WHERE p.id = $1
            """,
            practice_id,
        )
        return dict(row) if row else None


async def _fetch_client_data(
    db_pool: asyncpg.Pool,
    client_id: int,
    *,
    include_drive: bool = False,
) -> dict | None:
    """Fetch client data from database.

    Args:
        include_drive: if True, include drive_folder_id / drive_final_folder_id columns.
    """
    if include_drive:
        columns = """id, full_name, email, phone,
                     drive_folder_id, drive_folder_url,
                     drive_documents_folder_id, drive_final_folder_id"""
    else:
        columns = "id, full_name, email, phone, address, nationality"

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            f"SELECT {columns} FROM clients WHERE id = $1",
            client_id,
        )
        return dict(row) if row else None


async def _fetch_practice_with_client(
    db_pool: asyncpg.Pool,
    practice_id: int,
    *,
    include_drive: bool = False,
) -> tuple[dict | None, dict | None]:
    """Fetch practice + client in a single connection (eliminates N+1).

    Returns:
        (practice_data, client_data) — either may be None.
    """
    client_cols = (
        "c.id as client_db_id, c.full_name, c.email, c.phone, "
        "c.drive_folder_id, c.drive_folder_url, "
        "c.drive_documents_folder_id, c.drive_final_folder_id"
        if include_drive
        else "c.id as client_db_id, c.full_name, c.email, c.phone, c.address, c.nationality"
    )

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            f"""
            SELECT
                p.*,
                pt.code as practice_type_code,
                pt.name as practice_type_name,
                {client_cols}
            FROM practices p
            LEFT JOIN practice_types pt ON p.practice_type_id = pt.id
            LEFT JOIN clients c ON p.client_id = c.id
            WHERE p.id = $1
            """,
            practice_id,
        )

    if not row:
        return None, None

    row_dict = dict(row)

    # Split into practice_data and client_data
    client_keys = {
        "client_db_id",
        "full_name",
        "email",
        "phone",
        "address",
        "nationality",
        "drive_folder_id",
        "drive_folder_url",
        "drive_documents_folder_id",
        "drive_final_folder_id",
    }
    client_data: dict[str, Any] = {}
    practice_data: dict[str, Any] = {}
    for k, v in row_dict.items():
        if k in client_keys:
            client_data[k] = v
        else:
            practice_data[k] = v

    # Rename client_db_id → id for backward compatibility
    if "client_db_id" in client_data:
        client_data["id"] = client_data.pop("client_db_id")

    if not client_data.get("id"):
        return practice_data, None

    return practice_data, client_data


async def _send_with_brevo_fallback(
    db_pool: asyncpg.Pool,
    to_email: str,
    subject: str,
    body: str,
    *,
    email_type: str,
    practice_id: int | None = None,
    client_id: int | None = None,
    prebuilt_html: bool = False,
) -> None:
    """Send email via Brevo. No provider fallback (2026-09-27, removed).

    ``body`` is plain text, escaped here before its newlines become ``<br>``; a caller with HTML
    already built (and escaped) passes ``prebuilt_html=True`` and it is posted as it is.

    A Zoho fallback used to sit here but called
    ``ZohoEmailService.send_email`` with the wrong keyword arguments
    (``to_email``/``subject``/``body`` vs. the real
    ``user_id``/``to``/``subject``/``content``), and — unlike the sibling
    copies in ``completed_process_service.py``/``waiting_documents_service.py``
    — the resulting ``TypeError`` was not even caught here, so a Brevo
    failure escaped this function with no Telegram page and no
    ``email_send_log`` row at all. Zoho here would only ever be a staff
    member's own OAuth-connected mailbox, not a system identity, which
    contradicts the house rule that CRM mail goes out as
    ``from=zantara@balizero.com`` via Brevo. Every attempt is now audited to
    ``email_send_log`` the same way the other two services do it; a Brevo
    failure is logged (the rag log carries describe_error's fixed family
    label, a plain-int HTTP status when the exception carries one, and the redacted recipient), its
    ``email_send_log`` row reads failed, and it is re-raised so
    the caller's ``*_notified`` flag reflects reality. It shows in the rag log
    and in ``/api/admin/email-health``; nobody is paged, because
    :func:`notify_email_failure_critical` returns at once since the Telegram
    retirement of 2026-11-07.
    """
    row_id = await log_email_attempt(
        db_pool,
        email_type=email_type,
        to_email=to_email,
        subject=subject,
        practice_id=practice_id,
        client_id=client_id,
    )
    try:
        html_body = body if prebuilt_html else html.escape(body, quote=False).replace("\n", "<br>")
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                _EMAIL_API_URL,
                headers={"X-API-Key": _EMAIL_API_KEY},
                json={"to": to_email, "subject": subject, "body": html_body},
            )
            response.raise_for_status()
            raise_if_not_delivered(response)
        logger.info("Email sent to %s via Brevo", redact_identifier_for_log(to_email))
        await record_email_result(db_pool, row_id, status="sent", provider="brevo")
        return
    except Exception as brevo_error:
        brevo_err_msg = format_send_error(brevo_error)
        logger.error(
            "Brevo failed for %s, no fallback provider: %s",
            redact_identifier_for_log(to_email),
            describe_error(brevo_error),
        )
        await record_email_result(
            db_pool,
            row_id,
            status="failed",
            provider="brevo",
            error_message=brevo_err_msg,
        )
        notify_email_failure_critical(
            email_type=email_type,
            to_email=to_email,
            subject=subject,
            practice_id=practice_id,
            error=brevo_err_msg,
        )
        raise


async def _log_activity(
    db_pool: asyncpg.Pool,
    practice_id: int,
    triggered_by: str,
    action: str,
    description: str,
) -> None:
    """Log activity to activity_log table."""
    async with db_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO activity_log (
                entity_type, entity_id, action, performed_by, description
            )
            VALUES ($1, $2, $3, $4, $5)
            """,
            "practice",
            practice_id,
            action,
            triggered_by,
            description,
        )


# ─────────────────────────────────────────────────────────────────────────────
# ProcessAutomationService (from process_automation_service.py)
# ─────────────────────────────────────────────────────────────────────────────


class ProcessAutomationService:
    """Handles automated notifications for practice status changes."""

    def __init__(self, db_pool: asyncpg.Pool) -> None:
        self.db_pool = db_pool

    @cache_invalidating(
        [
            lambda self, practice_id, *a, **k: f"zantara:crm_practice:{practice_id}:*",
            "zantara:crm_practices:*",
            "zantara:crm_activity:*",
        ]
    )
    async def trigger_on_process_start(
        self,
        practice_id: int,
        triggered_by: str,
        prefetched: tuple[dict | None, dict | None] | None = None,
    ) -> dict[str, Any]:
        """
        Trigger when practice status changes to 'on_process'.

        This normally happens after Asya confirms payment and moves the practice on.

        Sends:
        1. Email to client: process starting
        2. Email to team leader: start working

        If the practice is already ``paid`` the payment confirmation emails (client
        thank-you and team "Payment In", see ``PracticeStatusListener``) carry the same
        message, so NO start email goes out here. When the practice reaches On Process
        BEFORE any payment, the start emails are sent and must not claim a payment.

        Args:
            practice_id: ID of the practice
            triggered_by: Email of user who triggered the status change (Asya)

        Returns:
            dict with results of all operations
        """
        logger.info("Process start automation triggered for practice %s", practice_id)

        try:
            practice_data, client_data = (
                prefetched
                if prefetched is not None  # the listener read them under its budget
                else await _fetch_practice_with_client(self.db_pool, practice_id)
            )
            if not practice_data:
                logger.error("Practice %s not found", practice_id)
                return {"success": False, "error": "Practice not found"}
            if not client_data:
                logger.error("Client for practice %s not found", practice_id)
                return {"success": False, "error": "Client not found"}

            if str(practice_data.get("payment_status") or "").lower() == "paid":
                logger.info(
                    "Process start emails skipped for practice %s: payment emails cover it",
                    practice_id,
                )
                await _log_activity(
                    self.db_pool,
                    practice_id,
                    triggered_by,
                    "process_started",
                    "Process started - no start emails (client not notified: practice hidden "
                    "from the client)"
                    if hidden_from_client(practice_data)
                    else "Process started - no start emails (the payment emails already covered it)",
                )
                return {
                    "success": True,
                    "client_notified": False,
                    "team_leader_notified": False,
                    "skipped": "payment_emails_cover_start",
                }

            team_leader_email = team_address(practice_data)
            if not team_leader_email:
                logger.warning("No team leader assigned for practice %s", practice_id)

            results = {
                "client_notified": False,
                "team_leader_notified": False,
            }

            if hidden_from_client(practice_data):
                logger.info(
                    "Process start client email skipped for practice %s: hidden from the client",
                    practice_id,
                )
            elif client_data.get("email"):
                try:
                    await self._send_client_process_start_email(
                        client_email=client_data["email"],
                        client_name=client_data["full_name"],
                        practice_data=practice_data,
                    )
                    results["client_notified"] = True
                    logger.info(
                        "Process start email sent to client %s",
                        redact_identifier_for_log(client_data["email"]),
                    )
                except (httpx.HTTPError, ValueError) as e:
                    # R1 (fresh gate on this PR): this branch no longer attaches
                    # the traceback kwarg — it rendered the exception's own
                    # message a second time, past the %s slot, so a bounce
                    # quoting the address back would survive in
                    # exception.message/.traceback (prod StructuredFormatter)
                    # and the /api/debug/logs ring buffer even though the log
                    # line's own text is clean. The %s slot carries only
                    # describe_error's fixed family label (plus a plain-int HTTP
                    # status), never the exception's text.
                    logger.error(
                        "Failed to send process start email to client: %s",
                        describe_error(e),
                    )
                except Exception as e:
                    logger.error(
                        "Unexpected error sending process start email to client: %s",
                        describe_error(e),
                    )
            else:
                logger.warning(f"Client {client_data['id']} has no email")

            if team_leader_email:
                try:
                    await self._send_team_leader_notification(
                        team_leader_email=team_leader_email,
                        client_name=client_data["full_name"],
                        practice_data=practice_data,
                    )
                    results["team_leader_notified"] = True
                    logger.info(
                        "Process start notification sent to team leader %s",
                        redact_identifier_for_log(team_leader_email),
                    )
                except (httpx.HTTPError, ValueError) as e:
                    # Same R1 fix as the client branch above — no traceback kwarg.
                    logger.error(
                        "Failed to send notification to team leader: %s",
                        describe_error(e),
                    )
                except Exception as e:
                    logger.error(
                        "Unexpected error notifying team leader: %s",
                        describe_error(e),
                    )

            await _log_activity(
                self.db_pool,
                practice_id,
                triggered_by,
                "process_started",
                (
                    "Process started - "
                    + ("notification sent" if results["team_leader_notified"] else "nothing sent")
                    + " to team leader (client not notified: practice hidden from the client)"
                    if hidden_from_client(practice_data)
                    else "Process started - notifications sent to client and team leader"
                ),
            )

            logger.info("Process start automation completed for practice %s", practice_id)
            return {"success": True, **results}

        except Exception as error:
            logger.error(
                "Process start automation failed for practice %s: %s",
                practice_id,
                describe_error(error),
            )
            return {"success": False, "error": str(error)}

    async def _send_client_process_start_email(
        self,
        client_email: str,
        client_name: str,
        practice_data: dict,
    ) -> None:
        """Send a warm, human email announcing the process start (no payment claim)."""
        practice_type = practice_data.get("practice_type_name", "Immigration Service")

        subject = f"[CLIENT] 🎉 Great News {client_name}! We're Starting Your {practice_type}"

        body = f"""Hi {client_name},

Wonderful news! 🎉

We're officially kicking off your {practice_type} process. We're genuinely excited to help you on this journey!

Here's What Happens Next:

📋 Step 1: Document Review
Our team is carefully reviewing all your documents to ensure everything is perfect.

📝 Step 2: Application Preparation
We'll prepare and organize your application for submission to the authorities.

📤 Step 3: Submission
Once ready, we'll submit your application and handle all the back-and-forth with officials.

📊 Step 4: Progress Updates
You'll hear from us at every milestone—no need to wonder what's happening! We'll update you via email and WhatsApp.

⏱️ Timeline:
Processing times vary depending on the service type and government workload, but we'll keep you informed every step of the way. No surprises, we promise!

Track Your Progress:
You can check your case status anytime at https://my.balizero.com

Questions? We're Here!
Feel free to reach out anytime. Whether it's a quick question or just checking in, we love hearing from our clients.

Thank you again for trusting us with your immigration needs. We're honored to be part of your Indonesian journey!

Warmest regards,
Zantara — Bali Zero Team

P.S. Keep an eye on your WhatsApp—we'll be sending you updates there too! 😊

---
💬 Questions? Reply to this email or WhatsApp us at {settings.CLIENT_CONTACT_WHATSAPP}
🌐 Visit us at www.balizero.com
"""

        await _send_with_brevo_fallback(
            self.db_pool,
            client_email,
            subject,
            body,
            email_type="process_start_client",
            practice_id=practice_data.get("id"),
            client_id=practice_data.get("client_id"),
        )

    async def _send_team_leader_notification(
        self,
        team_leader_email: str,
        client_name: str,
        practice_data: dict,
    ) -> None:
        """Send friendly, motivating notification to team leader."""
        practice_type = practice_data.get("practice_type_name", "Immigration Service")

        subject = f"[TEAM] 🚀 Let's Go! Process Started - {client_name}"

        body = f"""Hey there!

Great news—{client_name}'s {practice_type} has just moved to On Process! 🎉

This one's all yours. Here are the details:

👤 Client: {client_name}
🔖 Service: {practice_type}
🆔 Practice ID: {practice_data["id"]}
💰 Amount: {practice_data.get("quoted_price", "N/A")}

Your Mission (should you choose to accept it 😄):
1. Review the client's documents in the CRM
2. Start working your magic on the application
3. Update the status to "SUBMITTED TO GOV" when you're ready
4. Keep the client in the loop via WhatsApp—they love updates!

🎯 Quick Access:
https://kita.balizero.com/process

You've got this! We know you'll handle this case with your usual excellence.

If you need anything or have questions about this case, just holler.

Go get 'em!

Cheers,
Zantara CRM 🤖

P.S. The client is excited to get started—let's make it a great experience! ✨
"""

        await _send_with_brevo_fallback(
            self.db_pool,
            team_leader_email,
            subject,
            body,
            email_type="process_start_team",
            practice_id=practice_data.get("id"),
            client_id=practice_data.get("client_id"),
        )

    # Keep method aliases for backward compatibility with practice_status_listener
    async def _fetch_practice_data(self, practice_id: int) -> dict | None:
        return await _fetch_practice_data(self.db_pool, practice_id)

    async def _fetch_client_data(self, client_id: int) -> dict | None:
        return await _fetch_client_data(self.db_pool, client_id)

    async def _send_with_brevo_fallback(
        self,
        to_email: str,
        subject: str,
        body: str,
        *,
        email_type: str = "process_start_client",
        practice_id: int | None = None,
        client_id: int | None = None,
    ) -> None:
        await _send_with_brevo_fallback(
            self.db_pool,
            to_email,
            subject,
            body,
            email_type=email_type,
            practice_id=practice_id,
            client_id=client_id,
        )

    async def _log_activity(
        self,
        practice_id: int,
        triggered_by: str,
        description: str,
    ) -> None:
        await _log_activity(
            self.db_pool,
            practice_id,
            triggered_by,
            "process_started",
            description,
        )
