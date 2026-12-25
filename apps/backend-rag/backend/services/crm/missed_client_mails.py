"""The client's mails of the practice changes that no listener heard.

A NOTIFY reaches only who listens in that moment; the change stays in events_outbox. When in
doubt, no mail (owner 2026-12-25): a second mail, or one about something a colleague kept silent,
cannot be taken back, while one that stays missing is named in the owner's night summary.
"""

import asyncio
from typing import Any
from uuid import uuid5

import asyncpg

from backend.app.utils.logging_utils import get_logger
from backend.services.accounting.reconcile_service import recorded_without_notifications
from backend.services.crm import practice_status_listener as live

logger = get_logger(__name__)

_LOOK_BACK_MINUTES = 60
# Whoever heard a change gets this time to write its row of email_send_log: the reads of a change
# are bounded at 20 s, each wait for a connection at 10 s, each step of a send at 30 s.
_SETTLE_S = 600
_CLIENT_EMAIL_TYPES = ["payment_client", *live._MILESTONE_EMAIL_TYPES.values()]

# "e" is the last change of its practice: one that another change followed, a silent one, an undo
# or a historical payment included, says nothing any more. The order is the id's, never a clock's.
_IS_LAST = """NOT EXISTS (
    SELECT 1 FROM events_outbox later
    WHERE later.channel = 'practice_changed' AND later.id > e.id
      AND later.payload->>'practice_id' = e.payload->>'practice_id')"""

_MISSED_SQL = f"""
    SELECT e.id, e.payload::text AS payload,
           e.payload->>'new_status' AS status, e.payload->>'new_payment' AS payment
    FROM events_outbox e
    WHERE e.channel = 'practice_changed' AND e.created_at <= $1
      AND e.created_at > $1 - make_interval(mins => $2) AND {_IS_LAST}
      AND NOT EXISTS (
          SELECT 1 FROM email_send_log m
          WHERE m.practice_id = (e.payload->>'practice_id')::int
            AND m.email_type = ANY($3::text[]) AND m.created_at > e.created_at)
    ORDER BY e.id"""

_STILL_TRUE_SQL = """
    SELECT 1 FROM practices
    WHERE id = $1 AND status IS NOT DISTINCT FROM $2 AND payment_status IS NOT DISTINCT FROM $3
      AND client_visible IS NOT FALSE
    FOR NO KEY UPDATE"""

_CLAIM_SQL = f"""
    INSERT INTO email_send_log (email_type, practice_id, client_id, to_email, subject, status)
    SELECT $1::varchar, $2::int, $3::int, $4, $5, 'sending' FROM events_outbox e
    WHERE e.id = $6 AND {_IS_LAST}
      AND NOT EXISTS (SELECT 1 FROM email_send_log WHERE email_type = $1 AND practice_id = $2)
    RETURNING id"""

# The changes of the last day whose client was due a mail and has none marked as sent. What is
# withheld on purpose is left out: hidden, no address, silent, the same mail the day before.
_UNSENT_SQL = """
    SELECT p.id, e.payload->>'ts' AS ts, e.payload->>'old_payment' AS before
    FROM events_outbox e
    CROSS JOIN LATERAL (SELECT e.payload->>'old_payment' IS DISTINCT FROM 'paid' AS now_paid) x
    JOIN practices p ON p.id = (e.payload->>'practice_id')::int
    JOIN clients c ON c.id = p.client_id
    WHERE e.channel = 'practice_changed' AND e.payload->>'new_payment' = 'paid'
      AND e.created_at > now() - interval '24 hours 20 minutes'
      AND e.created_at <= now() - interval '20 minutes'
      AND p.client_visible IS NOT FALSE AND btrim(coalesce(c.email, '')) <> ''
      AND CASE WHEN now_paid THEN p.payment_status = 'paid'
          ELSE e.payload->>'new_status' = 'completed' AND p.status = 'completed'
              AND e.payload->>'old_status' IS DISTINCT FROM 'completed'
              AND NOT e.payload ? 'issued_visa_silent' END
      AND NOT EXISTS (
          SELECT 1 FROM email_send_log s
          WHERE s.practice_id = p.id AND s.status = 'sent'
            AND s.email_type = CASE WHEN now_paid THEN 'payment_client'
                ELSE 'completion_client' END
            AND s.created_at > e.created_at - interval '24 hours')
    ORDER BY e.id"""


class NotCaughtUp(Exception):
    """This mail does not leave here: not the client's, or not certain that it is missing."""


class MissedClientMails(live.PracticeStatusListener):
    """Handles the missed changes as the listener does, one at a time, except for what it sends:
    the client's mail only, and only once it holds the mail's row of email_send_log."""

    def __init__(self, db_pool: asyncpg.Pool) -> None:
        super().__init__(db_dsn="", db_pool=db_pool)
        self._change: Any = None

    async def run(self) -> None:
        """Look once at the hour before now. Cancelled when the listener's connection ends: the
        next connection looks at its own hour."""
        try:
            connected = await self._db_pool.fetchval("SELECT now()")
            await asyncio.sleep(_SETTLE_S)
            changes = await self._db_pool.fetch(
                _MISSED_SQL, connected, _LOOK_BACK_MINUTES, _CLIENT_EMAIL_TYPES
            )
        except Exception as exc:
            logger.error("missed client mails: not looked for (%s)", live._read_error_class(exc))
            return
        for self._change in changes:
            await self._handle_notification(self._change["payload"])
        logger.info("missed client mails: looked at %s change(s)", len(changes))

    async def _on_status_changed(self, practice_id: int, new_status: str, data: dict) -> None:
        if new_status != "on_process":  # the mails of a start have a sender of their own
            await super()._on_status_changed(practice_id, new_status, data)

    async def _send_logged(
        self,
        email_type: str,
        practice_id: int,
        client_id: int | None,
        to_email: str,
        subject: str,
        body: str,
        **send_kwargs: Any,
    ) -> None:
        row_id = None
        if email_type in _CLIENT_EMAIL_TYPES:
            # Another machine, and a colleague who changes the practice, wait for this lock until
            # the row is committed: what is read under it is true when the mail is claimed.
            async with live._BoundedWaitPool(self._db_pool).acquire() as conn, conn.transaction():
                state = (self._change["status"], self._change["payment"])
                if await conn.fetchval(_STILL_TRUE_SQL, practice_id, *state):
                    mail = (email_type, practice_id, client_id, to_email, subject[:500])
                    row_id = await conn.fetchval(_CLAIM_SQL, *mail, self._change["id"])
        if row_id is None:
            raise NotCaughtUp
        if email_type in live._KEYED_EMAIL_TYPES:
            key = uuid5(live._PAYMENT_CLIENT_KEY_NAMESPACE, f"{email_type}:{row_id}")
            send_kwargs["idempotency_key"] = str(key)
        # A stop from here on leaves the row 'sending': its fate is unknown, nobody sends it again.
        try:
            provider = await self._send_via_internal_api(to_email, subject, body, **send_kwargs)
        except Exception as exc:
            error = f"{live._MAY_HAVE_PREFIX}: {type(exc).__name__}"
            await self._record_result(
                row_id, practice_id, email_type, status="failed", provider=None, error_message=error
            )
            raise
        provider = provider if provider in live._AUDIT_PROVIDERS else None
        await self._record_result(row_id, practice_id, email_type, status="sent", provider=provider)
        logger.info("missed client mails: practice=%s %s sent now", practice_id, email_type)


async def client_mails_perhaps_not_sent(pool: asyncpg.Pool) -> str:
    """The line of the owner's night summary: practice numbers, or "" when there is none."""
    try:
        found = {
            f"#{r['id']}": None
            for r in await pool.fetch(_UNSENT_SQL)
            if not await recorded_without_notifications(pool, r["id"], r["ts"], r["before"], "paid")
        }
        return ", ".join(found)
    except Exception as exc:
        logger.error("missed client mails: not counted (%s)", live._read_error_class(exc))
        return "could not be checked tonight"
