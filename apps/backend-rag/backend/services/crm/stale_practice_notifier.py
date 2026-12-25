"""
Stale Practice Notifier Service

Detects practices with no activity for 7+ days and alerts:
- zero@balizero.com (summary of ALL stale practices, grouped by team leader)
- Each unique team leader (individual list of their stale practices), at a company mailbox only

The summary also names the practices whose client perhaps did not get a mail. Nothing here writes
to a client: somebody checks and writes by hand.

Active statuses checked: inquiry, waiting_documents, sending_invoice, on_process
Runs as a scheduled task (daily recommended).
"""

import os
from datetime import datetime, timezone
from typing import Any

import asyncpg

from backend.app.core.config import settings
from backend.app.utils.logging_utils import get_logger
from backend.services.accounting.reconcile_service import recorded_without_notifications
from backend.services.notifications.closed_mailboxes import closed_mailboxes
from backend.services.notifications.email_audit import raise_if_not_delivered
from backend.services.notifications.practice_contact import company_mailboxes
from backend.services.notifications.recipient_redirects import redirect_address

logger = get_logger(__name__)

# Internal email API — Brevo via /api/notifications/send-email, from=zantara@balizero.com
_EMAIL_API_URL = os.getenv(
    "INTERNAL_EMAIL_API_URL",
    "https://nuzantara-rag.fly.dev/api/notifications/send-email",
)
_EMAIL_API_KEY = os.getenv("NUZANTARA_API_KEY", "")

STALE_DAYS = 7

# Statuses considered "active" (non-terminal)
ACTIVE_STATUSES = ("inquiry", "waiting_documents", "sending_invoice", "on_process")

# CRM base URL for individual practice links
CRM_PRACTICE_URL = "https://kita.balizero.com/process/{id}"

# The two mails the practice listener owes a client, each judged by the LAST change that asks for it
# and by what the practice says now: what was undone, done again in silence or recorded as historical
# is not named. A payment told in the day before is not told again, as the listener does. 26 hours, so
# that a night run up to an hour and a half late leaves no gap; a change of the last 20 minutes may
# still be in the listener's hands, and the next night looks at it.
_MAILS_PERHAPS_NOT_SENT_SQL = """
    WITH due AS (
        SELECT DISTINCT ON (mail, e.payload->>'practice_id') mail, e.payload, e.created_at
        FROM events_outbox e
        CROSS JOIN LATERAL (VALUES
            ('payment_client', e.payload->>'new_payment' = 'paid'
                AND e.payload->>'old_payment' IS DISTINCT FROM 'paid'),
            ('completion_client', e.payload->>'new_status' = 'completed'
                AND e.payload->>'old_status' IS DISTINCT FROM 'completed')) AS asks(mail, asked)
        WHERE e.channel = 'practice_changed' AND asked
          AND e.created_at > now() - interval '26 hours'
        ORDER BY mail, e.payload->>'practice_id', e.id DESC)
    SELECT p.id, mail, due.payload->>'ts' AS ts, due.payload->>'old_payment' AS payment_before
    FROM due
    JOIN practices p ON p.id = (due.payload->>'practice_id')::int
    JOIN clients c ON c.id = p.client_id
    WHERE due.created_at < now() - interval '20 minutes'
      AND p.client_visible IS NOT FALSE AND btrim(coalesce(c.email, '')) <> ''
      AND CASE mail WHEN 'payment_client' THEN p.payment_status = 'paid' AND p.status <> 'cancelled'
          ELSE p.status = 'completed' AND NOT due.payload ? 'issued_visa_silent' END
      AND NOT EXISTS (
          SELECT 1 FROM email_send_log s
          WHERE s.practice_id = p.id AND s.email_type = mail AND s.status = 'sent'
            AND s.created_at >= due.created_at
                - CASE mail WHEN 'payment_client' THEN interval '24 hours' ELSE '0' END)
    ORDER BY p.id"""


class StalePracticeNotifier:
    """Service to detect stale practices and notify the admin and team leaders."""

    def __init__(self, db_pool: asyncpg.Pool) -> None:
        self.db_pool = db_pool

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def check_and_notify(self) -> dict[str, Any]:
        """
        Find all active practices with no activity in the last 7 days and send alerts.

        A practice is considered stale when BOTH conditions hold:
        1. practices.updated_at < NOW() - INTERVAL '7 days'
        2. No activity_log entry with entity_type='practice' AND entity_id=p.id
           exists in the last 7 days.

        Sends:
        - One summary email to zero@ with ALL stale practices (HTML table) and the practices whose
          client perhaps did not get a mail. It goes also when one of the two could not be read.
        - One email per unique team leader listing only their stale practices. The assignee is
          free text: only the company mailboxes in it are written to, so a practice whose assignee
          is an outside address, the client's own included, is only in the summary.

        Returns:
            dict with keys: stale_count, leaders_notified, admin_notified, errors
        """
        result: dict[str, Any] = {
            "stale_count": 0,
            "leaders_notified": 0,
            "admin_notified": False,
            "errors": [],
        }

        unsent = await self._client_mails_perhaps_not_sent()
        stale: list[dict[str, Any]] | None = None
        try:
            stale = await self._get_stale_practices()
        except Exception as exc:
            logger.error("Failed to query stale practices", exc_info=True)
            result["errors"].append(f"DB query failed: {exc}")

        if stale == [] and not unsent:
            logger.info("No stale practices found — nothing to notify.")
            return result

        unread = stale is None
        stale = stale or []
        result["stale_count"] = len(stale)

        logger.info(
            "Stale practices found",
            extra={"context": {"count": len(stale), "stale_days": STALE_DAYS}},
        )

        # An address that is read by a colleague under another one is judged by that one, as the
        # mail door does.
        read_at = {
            a.lower(): str(redirect_address(a)).lower()
            for p in stale
            for a in company_mailboxes(p.get("assigned_to"))
        }
        found = await closed_mailboxes(self.db_pool, read_at.values())
        closed = {a for a, mailbox in read_at.items() if mailbox in found}

        # Send summary to admin
        try:
            await self._send_zero_summary(stale, closed, unsent, unread)
            result["admin_notified"] = True
        except Exception as exc:
            logger.error("Failed to send admin summary email", exc_info=True)
            result["errors"].append(f"Admin email failed: {exc}")

        # Group by team leader and send individual alerts
        by_leader: dict[str, list[dict[str, Any]]] = {}
        for practice in stale:
            for leader_email in dict.fromkeys(company_mailboxes(practice.get("assigned_to"))):
                by_leader.setdefault(leader_email, []).append(practice)

        for leader_email, practices in by_leader.items():
            # Its practices are already in the owner's summary.
            if leader_email.lower() in closed:
                continue
            try:
                await self._send_team_leader_alert(leader_email, practices)
                result["leaders_notified"] += 1
            except Exception as exc:
                logger.error(
                    "Failed to send team-leader alert",
                    extra={"context": {"leader": leader_email}},
                    exc_info=True,
                )
                result["errors"].append(f"Leader email ({leader_email}) failed: {exc}")

        logger.info("Stale practice notification run complete", extra={"context": result})
        return result

    # ------------------------------------------------------------------
    # Private: DB query
    # ------------------------------------------------------------------

    async def _get_stale_practices(self) -> list[dict[str, Any]]:
        """
        Return active practices where BOTH:
        1. practices.updated_at < NOW() - INTERVAL '7 days'
        2. No activity_log entry (entity_type='practice', entity_id=p.id)
           exists in the last 7 days.

        Each row contains:
            id, client_name, practice_type_name, status, assigned_to,
            days_stale, updated_at
        """
        query = """
            SELECT
                p.id,
                c.full_name                          AS client_name,
                COALESCE(pt.name, 'N/A')             AS practice_type_name,
                p.status,
                p.assigned_to,
                EXTRACT(
                    DAY FROM (NOW() - p.updated_at)
                )::int                               AS days_stale,
                p.updated_at
            FROM practices p
            JOIN clients c ON c.id = p.client_id
            LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
            WHERE
                p.status = ANY($1::text[])
                AND p.updated_at < NOW() - INTERVAL '7 days'
                AND NOT EXISTS (
                    SELECT 1
                    FROM activity_log al
                    WHERE al.entity_type = 'practice'
                      AND al.entity_id   = p.id
                      AND al.performed_at > NOW() - INTERVAL '7 days'
                )
            ORDER BY p.updated_at ASC
        """
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch(query, list(ACTIVE_STATUSES))
            return [dict(row) for row in rows]

    async def _client_mails_perhaps_not_sent(self) -> str:
        """The practices whose client was due a mail in the last day and has none marked as sent,
        as the summary shows them; "" when there is none."""
        found: dict[str, list[str]] = {"payment_client": [], "completion_client": []}
        try:
            for row in await self.db_pool.fetch(_MAILS_PERHAPS_NOT_SENT_SQL):
                number, mail = row["id"], row["mail"]
                if mail == "payment_client" and await recorded_without_notifications(
                    self.db_pool, number, row["ts"], row["payment_before"], "paid"
                ):
                    continue
                url = CRM_PRACTICE_URL.format(id=number)
                found[mail].append(f'<a href="{url}" style="color:#60a5fa;">#{number}</a>')
        except Exception as exc:
            logger.error("Client mails perhaps not sent: lookup failed (%s)", type(exc).__name__)
            return "could not be checked tonight"
        names = {"payment_client": "payment received", "completion_client": "practice completed"}
        return "; ".join(f"{names[m]} {', '.join(links)}" for m, links in found.items() if links)

    # ------------------------------------------------------------------
    # Private: Email senders
    # ------------------------------------------------------------------

    async def _send_zero_summary(
        self,
        stale: list[dict[str, Any]],
        closed: set[str] | None = None,
        unsent: str = "",
        unread: bool = False,
    ) -> None:
        """
        Send an HTML summary email to zero@ listing ALL stale practices,
        grouped by team leader.
        """
        import httpx

        today: str = datetime.now(tz=timezone.utc).date().isoformat()
        stalled = f"{len(stale)} practices stalled for {STALE_DAYS}+ days"
        if unread:
            stalled = "Stalled practices could not be checked tonight"
        to_check = ", client mails to check" if unsent else ""
        subject = f"[STALE] ⏰ {stalled}{to_check} — {today}"
        if unsent:
            unsent = f'<p style="color:#f87171;">Mail to the client perhaps not sent: {unsent}</p>'

        # Group by leader for the table
        by_leader: dict[str, list[dict[str, Any]]] = {}
        for p in stale:
            leader: str = p.get("assigned_to") or "Non assegnata"
            by_leader.setdefault(leader, []).append(p)

        # Build HTML rows grouped by leader
        rows_html = ""
        for leader, practices in sorted(by_leader.items()):
            title = ", ".join(
                f"{a} (closed account)" if a.lower() in (closed or ()) else a
                for a in (part.strip() for part in leader.split(","))
            )
            rows_html += (
                f'<tr><td colspan="6" style="background:#1e293b;color:#94a3b8;'
                f'padding:6px 10px;font-size:12px;font-weight:600;">'
                f"Team Leader: {title}</td></tr>\n"
            )
            for p in practices:
                crm_url = CRM_PRACTICE_URL.format(id=p["id"])
                updated_str = _fmt_datetime(p.get("updated_at"))
                rows_html += (
                    f"<tr>"
                    f'<td style="{_TD}">'
                    f'<a href="{crm_url}" style="color:#60a5fa;">#{p["id"]}</a></td>'
                    f'<td style="{_TD}">{_esc(p["client_name"])}</td>'
                    f'<td style="{_TD}">{_esc(p["practice_type_name"])}</td>'
                    f'<td style="{_TD}">{_esc(p["status"])}</td>'
                    f'<td style="{_TD}">{updated_str}</td>'
                    f'<td style="{_TD};color:#f87171;font-weight:600;">'
                    f"{p['days_stale']} days</td>"
                    f"</tr>\n"
                )

        body = f"""
        <html>
        <body style="font-family:Arial,sans-serif;background:#0f172a;color:#e2e8f0;padding:24px;">
          <div style="max-width:820px;margin:0 auto;">
            <h2 style="color:#f1f5f9;margin-bottom:4px;">
              \u23f0 Practices stalled for {STALE_DAYS}+ days
            </h2>
            <p style="color:#94a3b8;margin-top:0;">
              Report generated on {today} &mdash; {stalled if unread else f"{len(stale)} total practices"}
            </p>
            {unsent}
            <table style="width:100%;border-collapse:collapse;margin-top:16px;">
              <thead>
                <tr style="background:#1e3a5f;">
                  <th style="{_TH}">ID</th>
                  <th style="{_TH}">Client</th>
                  <th style="{_TH}">Practice type</th>
                  <th style="{_TH}">Status</th>
                  <th style="{_TH}">Last update</th>
                  <th style="{_TH}">Days stale</th>
                </tr>
              </thead>
              <tbody>
                {rows_html}
              </tbody>
            </table>
            <p style="margin-top:24px;font-size:13px;color:#64748b;">
              Sent automatically by Zantara CRM &mdash;
              <a href="https://kita.balizero.com" style="color:#60a5fa;">
                Open CRM
              </a>
            </p>
          </div>
        </body>
        </html>
        """

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                _EMAIL_API_URL,
                headers={"X-API-Key": _EMAIL_API_KEY},
                json={"to": settings.admin_notification_email, "subject": subject, "body": body},
            )
            response.raise_for_status()
            raise_if_not_delivered(response)

        logger.info(
            "Admin summary sent",
            extra={"context": {"to": settings.admin_notification_email, "stale_count": len(stale)}},
        )

    async def _send_team_leader_alert(
        self,
        email: str,
        practices: list[dict[str, Any]],
    ) -> None:
        """
        Send a friendly, actionable email to a team leader listing their stale practices.
        Subject: ⏰ Practices waiting — update needed
        """
        import httpx

        subject = "[TEAM] ⏰ Practices waiting — update needed"

        rows_html = ""
        for p in practices:
            crm_url = CRM_PRACTICE_URL.format(id=p["id"])
            _updated_str = _fmt_datetime(p.get("updated_at"))
            rows_html += (
                f"<tr>"
                f'<td style="{_TD}">'
                f'<a href="{crm_url}" style="color:#60a5fa;">#{p["id"]}</a></td>'
                f'<td style="{_TD}">{_esc(p["client_name"])}</td>'
                f'<td style="{_TD}">{_esc(p["practice_type_name"])}</td>'
                f'<td style="{_TD}">{_esc(p["status"])}</td>'
                f'<td style="{_TD};color:#f87171;font-weight:600;">'
                f"{p['days_stale']} days</td>"
                f"</tr>\n"
            )

        body = f"""
        <html>
        <body style="font-family:Arial,sans-serif;background:#0f172a;color:#e2e8f0;padding:24px;">
          <div style="max-width:700px;margin:0 auto;">
            <h2 style="color:#f1f5f9;margin-bottom:4px;">
              Hi! 👋 Some practices need your attention.
            </h2>
            <p style="color:#cbd5e1;line-height:1.6;">
              Some of your practices have had no updates for <strong>{STALE_DAYS}+ days</strong>.
              Could you check the status and add a note in the CRM?
              A quick update is all it takes to keep things tidy. 🙏
            </p>
            <table style="width:100%;border-collapse:collapse;margin-top:16px;">
              <thead>
                <tr style="background:#1e3a5f;">
                  <th style="{_TH}">ID</th>
                  <th style="{_TH}">Client</th>
                  <th style="{_TH}">Practice type</th>
                  <th style="{_TH}">Status</th>
                  <th style="{_TH}">Days without update</th>
                </tr>
              </thead>
              <tbody>
                {rows_html}
              </tbody>
            </table>
            <p style="margin-top:20px;color:#94a3b8;font-size:13px;">
              Click on the practice ID to open it directly in the CRM.
            </p>
            <p style="margin-top:24px;font-size:13px;color:#64748b;">
              Thank you! \u2014 Zantara CRM
            </p>
          </div>
        </body>
        </html>
        """

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                _EMAIL_API_URL,
                headers={"X-API-Key": _EMAIL_API_KEY},
                json={"to": email, "subject": subject, "body": body},
            )
            response.raise_for_status()
            raise_if_not_delivered(response)

        logger.info(
            "Team-leader alert sent",
            extra={"context": {"to": email, "practice_count": len(practices)}},
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_TH = (
    "padding:8px 12px;text-align:left;font-size:12px;"
    "color:#93c5fd;font-weight:600;border-bottom:1px solid #334155;"
)
_TD = (
    "padding:7px 12px;font-size:13px;border-bottom:1px solid #1e293b;"
    "color:#cbd5e1;vertical-align:top;"
)


def _esc(value: Any) -> str:
    """Minimal HTML escaping for table cell content."""
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _fmt_datetime(value: Any) -> str:
    """Format a datetime or date value to a short readable string."""
    if value is None:
        return "—"
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return str(value)


# ---------------------------------------------------------------------------
# Standalone task entry point (for autonomous scheduler / OpenClaw cron)
# ---------------------------------------------------------------------------


async def run_stale_practice_notifier_task(db_pool: asyncpg.Pool) -> dict[str, Any]:
    """
    Task function for autonomous scheduler.

    Args:
        db_pool: Active asyncpg connection pool.

    Returns:
        Result dict with stale_count, leaders_notified, admin_notified, errors.
    """
    service = StalePracticeNotifier(db_pool)
    return await service.check_and_notify()
