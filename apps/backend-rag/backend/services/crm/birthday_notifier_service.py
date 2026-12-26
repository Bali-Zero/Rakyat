"""
Birthday Notifier Service

Sends personalized birthday emails to clients in their preferred language.
Uses birthplace enrichment data for personalized conversation starters.

Languages supported: IT, EN, ID, UK, RU
Runs daily as a scheduled task.
"""

import asyncio
import json
import logging
import os
from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID, uuid5

import asyncpg
import httpx

from backend.app.core.config import settings
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.integrations.zoho_email_service import ZohoEmailService
from backend.services.notifications.email_audit import EmailNotDelivered, raise_if_not_delivered
from backend.services.notifications.email_branding import logo_header_html

logger = logging.getLogger(__name__)

# Internal email API — uses Brevo, from=zantara@balizero.com
_EMAIL_API_URL = os.getenv(
    "INTERNAL_EMAIL_API_URL",
    "https://nuzantara-rag.fly.dev/api/notifications/send-email",
)
_EMAIL_API_KEY = os.getenv("NUZANTARA_API_KEY", "")

# System user ID for sending emails via Zoho
# Using zero@balizero.com UUID (same as invoice service)
SYSTEM_SENDER_USER_ID = "7dfe56b2-ff63-4d40-b78b-90c018127a02"

# Nationality to language mapping
NATIONALITY_LANGUAGE_MAP = {
    # Italian
    "Italian": "it",
    "Italy": "it",
    "IT": "it",
    # English (default)
    "American": "en",
    "USA": "en",
    "United States": "en",
    "British": "en",
    "UK": "en",
    "United Kingdom": "en",
    "Australian": "en",
    "Australia": "en",
    "Canadian": "en",
    "Canada": "en",
    "Irish": "en",
    "Ireland": "en",
    "New Zealand": "en",
    "Kiwi": "en",
    # Indonesian
    "Indonesian": "id",
    "Indonesia": "id",
    "ID": "id",
    # Ukrainian
    "Ukrainian": "uk",
    "Ukraine": "uk",
    "UA": "uk",
    # Russian
    "Russian": "ru",
    "Russia": "ru",
    "RU": "ru",
    # German (use English)
    "German": "en",
    "Germany": "en",
    "DE": "en",
    # French (use English)
    "French": "en",
    "France": "en",
    "FR": "en",
    # Dutch (use English)
    "Dutch": "en",
    "Netherlands": "en",
    "NL": "en",
}

# Birthday email templates by language
BIRTHDAY_TEMPLATES = {
    "it": {
        "subject": "Buon Compleanno da Bali Zero!",
        "greeting": "Caro/a {name},",
        "message": """
Ti auguriamo un fantastico compleanno! Che questo nuovo anno ti porti tanta gioia, successo e bellissime avventure.

{personalized_note}

Se hai bisogno di assistenza con visti, permessi o qualsiasi altra cosa legata alla tua permanenza in Indonesia, siamo sempre qui per te.

Con i migliori auguri,
Il Team Bali Zero
""",
    },
    "en": {
        "subject": "Happy Birthday from Bali Zero!",
        "greeting": "Dear {name},",
        "message": """
Wishing you a wonderful birthday! May this new year bring you joy, success, and amazing adventures.

{personalized_note}

If you need assistance with visas, permits, or anything related to your stay in Indonesia, we're always here for you.

Warmest wishes,
The Bali Zero Team
""",
    },
    "id": {
        "subject": "Selamat Ulang Tahun dari Bali Zero!",
        "greeting": "Yang terhormat {name},",
        "message": """
Kami mengucapkan selamat ulang tahun! Semoga tahun baru ini membawa kebahagiaan, kesuksesan, dan petualangan yang luar biasa.

{personalized_note}

Jika Anda membutuhkan bantuan dengan visa, izin, atau hal lain yang berkaitan dengan tinggal di Indonesia, kami selalu siap membantu.

Salam hangat,
Tim Bali Zero
""",
    },
    "uk": {
        "subject": "З Днем Народження від Bali Zero!",
        "greeting": "Дорогий/Дорога {name},",
        "message": """
Вітаємо з Днем Народження! Нехай цей новий рік принесе вам радість, успіх та неймовірні пригоди.

{personalized_note}

Якщо вам потрібна допомога з візами, дозволами чи будь-чим іншим, пов'язаним з перебуванням в Індонезії, ми завжди поруч.

З найкращими побажаннями,
Команда Bali Zero
""",
    },
    "ru": {
        "subject": "С Днем Рождения от Bali Zero!",
        "greeting": "Дорогой/Дорогая {name},",
        "message": """
Поздравляем с Днем Рождения! Пусть этот новый год принесет вам радость, успех и удивительные приключения.

{personalized_note}

Если вам нужна помощь с визами, разрешениями или чем-либо еще, связанным с пребыванием в Индонезии, мы всегда рядом.

С наилучшими пожеланиями,
Команда Bali Zero
""",
    },
}


# Same split as welcome/welcome_email_service.py (_PRE_WRITE_ERRORS, _REFUSED_STATUSES), kept
# local on purpose so the two senders do not import each other.
# Failures that happen before the request is written to the wire: nothing was sent.
_PRE_WRITE_ERRORS = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
# Statuses by which the endpoint validated the request and refused it: nothing was sent.
_REFUSED_STATUSES = frozenset({400, 401, 403, 404, 422})

# One key for one greeting: the endpoint then sends through a single provider and answers
# `delivery_uncertain` when it cannot tell, instead of running its own fallback chain.
BIRTHDAY_IDEMPOTENCY_NAMESPACE = UUID("3b1c6f0e-9d52-5c7a-8e41-2f6a0d9b7c35")

# Text of the claim row. Fixed and neutral: the admin dashboard needs a subject on every row.
_CLAIM_SUBJECT = "Birthday greeting"

# A greeting is claimed in notification_alerts, whose daily unique index uses the UTC date.
# The claim also refuses when this client was claimed in the last 36 hours, so a run that
# crosses 00:00 UTC (the birthday list is picked by UTC date) cannot greet the same client on
# both dates. A birthday comes once a year, so the window never hides a real greeting.
# `birthday` is NOT used as alert_type: it belongs to the NotificationScheduler and would
# collide on the same daily index.
_CLAIM_SQL = """
    INSERT INTO notification_alerts (client_id, alert_type, status, message, email_subject)
    SELECT $1::int, 'birthday_email_sent', 'pending', 'birthday greeting claimed', $2::text
    WHERE NOT EXISTS (
        SELECT 1 FROM notification_alerts
        WHERE client_id = $1::int
          AND alert_type = 'birthday_email_sent'
          AND created_at > NOW() - INTERVAL '36 hours'
    )
    ON CONFLICT (client_id, alert_type, created_date) DO NOTHING
    RETURNING id
"""


def birthday_idempotency_key(client_id: int, day: date) -> str:
    """Same client and same UTC day give the same key, so a repeated send is one delivery."""
    return str(uuid5(BIRTHDAY_IDEMPOTENCY_NAMESPACE, f"birthday:{client_id}:{day.isoformat()}"))


def _brevo_surely_not_sent(exc: Exception) -> bool:
    """True only when the Brevo leg PROVES nothing was sent, so Zoho may take over."""
    if isinstance(exc, _PRE_WRITE_ERRORS):
        return True
    return isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in _REFUSED_STATUSES


class BirthdayNotifierService:
    """Service to send personalized birthday emails to clients."""

    def __init__(self, db_pool: asyncpg.Pool) -> None:
        self.db_pool = db_pool
        self.email_service = ZohoEmailService(db_pool)

    async def get_todays_birthdays(self) -> list[dict]:
        """
        Get clients with birthday today.

        Returns:
            List of clients celebrating birthday today
        """
        today = datetime.now(timezone.utc)
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT
                    id, full_name, email, nationality, date_of_birth,
                    birthplace, custom_fields
                FROM clients
                WHERE
                    date_of_birth IS NOT NULL
                    AND email IS NOT NULL
                    AND email != ''
                    AND status = 'active'
                    AND EXTRACT(MONTH FROM date_of_birth) = $1
                    AND EXTRACT(DAY FROM date_of_birth) = $2
                """,
                today.month,
                today.day,
            )
            return [dict(row) for row in rows]

    def get_language_for_nationality(self, nationality: str | None) -> str:
        """
        Get language code based on nationality.

        Args:
            nationality: Client's nationality

        Returns:
            Language code (it, en, id, uk, ru)
        """
        if not nationality:
            return "en"  # Default to English
        return NATIONALITY_LANGUAGE_MAP.get(nationality, "en")

    def get_personalized_note(self, client: dict) -> str:
        """
        Generate personalized note from birthplace enrichment data.

        Args:
            client: Client dictionary with custom_fields

        Returns:
            Personalized note string or empty string
        """
        custom_fields = client.get("custom_fields")
        if not custom_fields:
            return ""

        if isinstance(custom_fields, str):
            try:
                custom_fields = json.loads(custom_fields)
            except json.JSONDecodeError as exc:
                logger.debug(
                    "birthday_notifier.custom_fields_parse_failed",
                    extra={"reason": str(exc)[:80]},
                )
                return ""

        enrichment = custom_fields.get("birthplace_enrichment", {}).get("data", {})
        if not enrichment:
            return ""

        # Build personalized note from enrichment data
        notes = []

        # Use conversation starters if available
        starters = enrichment.get("conversation_starters", [])
        if starters:
            notes.append(starters[0])

        # Mention famous people from birthplace
        famous = enrichment.get("famous_people", [])
        if famous and client.get("birthplace"):
            notes.append(
                f"As someone from {client['birthplace']}, home of {famous[0]}, you bring a special perspective!",
            )

        # Mention local specialties
        specialties = enrichment.get("local_specialties", [])
        if specialties:
            notes.append(f"We hope you get to enjoy some {specialties[0]} today!")

        return " ".join(notes) if notes else ""

    def build_email_content(self, client: dict, language: str) -> tuple[str, str]:
        """
        Build email subject and HTML content.

        Args:
            client: Client dictionary
            language: Language code

        Returns:
            Tuple of (subject, html_content)
        """
        template = BIRTHDAY_TEMPLATES.get(language, BIRTHDAY_TEMPLATES["en"])

        # Get first name for greeting
        full_name = client.get("full_name", "")
        first_name = full_name.split()[0] if full_name else "Friend"

        # Get personalized note
        personalized = self.get_personalized_note(client)
        if not personalized:
            personalized = "We value you as a client and appreciate your trust in us."

        subject = "[CLIENT] " + template["subject"]
        greeting = template["greeting"].format(name=first_name)
        message = template["message"].format(
            name=first_name,
            personalized_note=personalized,
        )

        # Build HTML email
        html_content = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                {logo_header_html()}
                <h2 style="color: #2c3e50;">{greeting}</h2>
                <p style="white-space: pre-line;">{message}</p>
                <hr style="border: none; border-top: 1px solid #eee; margin: 30px 0;">
                <p style="font-size: 12px; color: #666;">
                    <strong>Zantara — Bali Zero Team</strong><br>
                    📧 asya@balizero.com | 📱 WhatsApp: {settings.CLIENT_CONTACT_WHATSAPP}<br>
                    <a href="https://www.balizero.com" style="color: #3498db;">www.balizero.com</a>
                </p>
            </div>
        </body>
        </html>
        """

        return subject, html_content

    async def send_birthday_email(self, client: dict) -> bool:
        """
        Send birthday email to a single client.

        Args:
            client: Client dictionary

        Returns:
            True if email sent successfully
        """
        try:
            # Language ENFORCED ENGLISH-ONLY 2026-05-26 per operator decree
            # (was self.get_language_for_nationality(client.get("nationality")))
            language = "en"
            subject, html_content = self.build_email_content(client, language)

            idempotency_key = birthday_idempotency_key(
                client["id"], datetime.now(timezone.utc).date()
            )

            # Primary: Brevo. A keyed request is sent by the endpoint through one provider:
            # success=true means accepted; success=false with delivery_uncertain=false means
            # the provider certainly sent nothing (not configured, request refused), so Zoho
            # may take over; delivery_uncertain=true means it may have gone out, so no Zoho.
            sent_via_brevo = False
            try:
                async with httpx.AsyncClient(timeout=30.0) as http_client:
                    response = await http_client.post(
                        _EMAIL_API_URL,
                        headers={"X-API-Key": _EMAIL_API_KEY},
                        json={
                            "to": client["email"],
                            "subject": subject,
                            "body": html_content,
                            "idempotency_key": idempotency_key,
                        },
                    )
                    response.raise_for_status()
                    raise_if_not_delivered(response)
                sent_via_brevo = True
                logger.info(
                    "Birthday email sent to %s via Brevo (%s)",
                    redact_identifier_for_log(client["email"]),
                    language,
                )
            except EmailNotDelivered as brevo_err:
                if brevo_err.delivery_uncertain:
                    # The mail may already be on its way: a second send could reach the
                    # client twice, so this one counts as failed and is not retried here.
                    logger.warning(
                        "Birthday email to %s: delivery uncertain, not sent again",
                        redact_identifier_for_log(client["email"]),
                    )
                    return False
                logger.warning(
                    "Brevo failed for birthday %s, trying Zoho: %s",
                    redact_identifier_for_log(client["email"]),
                    type(brevo_err).__name__,
                )
            except Exception as brevo_err:
                if not _brevo_surely_not_sent(brevo_err):
                    # ReadTimeout, RemoteProtocolError, a 5xx or anything unknown can happen
                    # AFTER Brevo accepted the mail: a Zoho send could reach the client twice.
                    logger.warning(
                        "Birthday email to %s: delivery uncertain, not sent again",
                        redact_identifier_for_log(client["email"]),
                    )
                    return False
                logger.warning(
                    "Brevo failed for birthday %s, trying Zoho: %s",
                    redact_identifier_for_log(client["email"]),
                    type(brevo_err).__name__,
                )

            # Fallback: Zoho
            if not sent_via_brevo:
                await self.email_service.send_email(
                    user_id=SYSTEM_SENDER_USER_ID,
                    to=[client["email"]],
                    subject=subject,
                    content=html_content,
                    is_html=True,
                )
                logger.info(
                    "Birthday email sent to %s via Zoho (%s)",
                    redact_identifier_for_log(client["email"]),
                    language,
                )

            return True

        except Exception as e:
            # Type only, never the message or traceback: an exception raised
            # while mailing a client can carry the client's address in its
            # text, and `redact_identifier_for_log` only covers the argument
            # this line passes itself.
            logger.error(
                "Failed to send birthday email to %s: %s",
                redact_identifier_for_log(client.get("email")),
                type(e).__name__,
            )
            return False

    async def _claim_greeting(self, client: dict) -> int | None:
        """Claim today's greeting for a client; None when it was already claimed."""
        async with self.db_pool.acquire() as conn:
            return await conn.fetchval(_CLAIM_SQL, client["id"], _CLAIM_SUBJECT)

    async def _settle_claim(self, claim_id: int, success: bool) -> None:
        """Record the outcome on the claim row; the send already happened either way."""
        try:
            async with self.db_pool.acquire() as conn:
                await conn.execute(
                    "UPDATE notification_alerts SET status = $2::text,"
                    " sent_at = CASE WHEN $2::text = 'sent' THEN NOW() ELSE sent_at END"
                    " WHERE id = $1",
                    claim_id,
                    "sent" if success else "failed",
                )
        except Exception as settle_err:
            logger.error("Birthday claim update failed: %s", type(settle_err).__name__)

    async def run_birthday_notifications(self) -> dict[str, Any]:
        """
        Run birthday notifications for today.

        Returns:
            Statistics dictionary
        """
        stats = {
            "date": datetime.now(timezone.utc).isoformat(),
            "birthdays_found": 0,
            "sent": 0,
            "failed": 0,
            "skipped_already_greeted": 0,
        }

        try:
            # Get today's birthdays
            clients = await self.get_todays_birthdays()
            stats["birthdays_found"] = len(clients)

            if not clients:
                logger.info("No birthdays today")
                return stats

            logger.info(f"Found {len(clients)} birthdays today")

            # Send emails
            for client in clients:
                # Claim the day BEFORE sending: at most one greeting per client per day.
                # A failed or uncertain send keeps its claim and is NOT retried the same
                # day (at-most-once). No durable claim means no send.
                try:
                    claim_id = await self._claim_greeting(client)
                except Exception as claim_err:
                    logger.error("Birthday claim failed: %s", type(claim_err).__name__)
                    stats["failed"] += 1
                    continue
                if claim_id is None:
                    stats["skipped_already_greeted"] += 1
                    continue

                success = await self.send_birthday_email(client)
                await self._settle_claim(claim_id, success)
                if success:
                    stats["sent"] += 1
                else:
                    stats["failed"] += 1

                # Small delay between emails
                await asyncio.sleep(2)

            logger.info("Birthday notifications complete: %s", stats)
            return stats

        except Exception as e:
            logger.error("Birthday notification run failed: %s", type(e).__name__)
            stats["error"] = type(e).__name__
            return stats


async def run_birthday_notifier_task(db_pool: asyncpg.Pool) -> dict[str, Any]:
    """
    Task function for autonomous scheduler.

    Args:
        db_pool: Database connection pool

    Returns:
        Task result statistics
    """
    service = BirthdayNotifierService(db_pool)
    return await service.run_birthday_notifications()
