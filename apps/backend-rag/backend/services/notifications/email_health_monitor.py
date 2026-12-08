"""EmailHealthMonitor — retries, stale detection, escalation, daily report.

Runs on a cron schedule via the ``/api/cron/notifiers/email-health``
endpoint (an external scheduler calls it every 30 minutes). Reads ``email_send_log`` written by
``email_audit.py`` and:

1. :meth:`check_and_retry_failed_emails` — re-attempts rows with
   ``status='failed'`` and ``retry_after<NOW()`` and ``attempt_number<3``.
   Uses ``SELECT ... FOR UPDATE SKIP LOCKED`` so two concurrent cron
   passes don't both try to retry the same row.
2. :meth:`check_stale_sendings` — flips rows stuck at ``status='sending'``
   for more than 30 minutes (STALE_SENDING_THRESHOLD) to ``failed`` so the retry path picks them up.
   Guards against a worker crashing mid-send.
3. :meth:`escalate_unrecoverable` — any row with ``status='failed'``
   and ``attempt_number>=3`` (at most 50 per pass) is marked ``escalated`` and a message that
   details at most 15 of them is handed to ``_post_telegram``. Telegram is retired, so that
   returns at once (``telegram_is_retired()`` is true): today the rows are flagged and nobody
   is paged.
4. :meth:`generate_daily_report` — when due (23 hours after the last report; there is no atomic
   once-per-day claim) builds a summary of counts per ``email_type`` × ``status`` for Telegram;
   retired, so today the summary is built and dropped, and nobody receives it.

The monitor does NOT itself send emails in the critical path — it calls
back into the original service's send path via a minimal retry helper
scoped to brevo-only for now (retrying through the full Brevo→Zoho chain
would be re-entrant with the service that just recorded the failure).

Accepted envelope of the retry claim (what is NOT bounded). A retry POST has no total duration
bound: httpx limits inactivity per phase, and this module never cancels a POST (a cancellation of
the caller can still interrupt one: the may-have case). A live pass keeps its claims by a heartbeat that renews their stamp. If the
heartbeat fails for longer than CLAIM_STALE_THRESHOLD while a POST is still running, a later pass
can sweep that row and send it again. Only retry-safe types are ever claimed
(NON_RESURRECTABLE_EMAIL_TYPES are excluded), so the worst case is a duplicate of a retry-safe
email. MAX_ATTEMPTS bounds the chain of new rows, not repeated reclaiming of one unfinished
original.

A row whose POST went out is never released: it leaves the pass's pending set as soon as the POST
returned, before the step that records its outcome acquires a connection, and that step waits for
the pool (no acquire timeout); the beat keeps renewing the row until it is recorded. The beat
shares the API pool, so it cannot renew while that pool is exhausted: if the pool stays exhausted
for more than CLAIM_STALE_THRESHOLD after a POST went out, a pass on another machine can sweep that
row and send it again. A database error while recording can cause two additional POSTs, when the
recording did not commit and the successor stays retryable: the original stays retry_scheduled
under a stamp that stops beating when the pass ends, the sweep returns it to failed 2 hours later
and it is sent (the first additional POST), and the successor left at 'sending' goes stale and is
sent through the retry path (the second). A cleanup error after the UPDATE committed leaves both
rows sent, and a successor at attempt 3 is never claimed, so it adds no second POST.
Also pre-existing and unchanged: a POST still running about 90 minutes after it started is sent
again through its successor (the stale monitor fails the 'sending' successor after 30 minutes and
retries it 1 hour later). Stamp ownership relies on microsecond clock values, strictly increasing
within a pass; an owner-token column (needs a migration) and pruning the stamps list (one stamp per
beat for the pass's life, so unbounded while a POST runs) are the follow-ups.
"""

from __future__ import annotations

import asyncio
import html
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from backend.core.secret_log_redaction import install_telegram_token_redaction
from backend.core.telegram_retirement import telegram_is_retired
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.notifications.email_audit import _bounded_scrub
from backend.services.notifications.email_http import get_email_client

install_telegram_token_redaction()

if TYPE_CHECKING:
    import asyncpg

logger = logging.getLogger(__name__)

_OWNER_CHAT_ID: str = os.getenv("TELEGRAM_OWNER_CHAT_ID", "").strip()
_EMAIL_API_URL = os.getenv(
    "INTERNAL_EMAIL_API_URL",
    "https://nuzantara-rag.fly.dev/api/notifications/send-email",
)
_EMAIL_API_KEY = os.getenv("NUZANTARA_API_KEY", "")

# Raised 10→30 min (2026-06-17, dedup fix). A row stuck at 'sending'
# usually means the send to Brevo SUCCEEDED but the worker died before
# writing 'sent' (observed: rows created 04:00 marked sent 08:13 — a
# 4h DB-write lag, not a real failure). At 10 min the stale sweep was
# firing on emails Brevo had already accepted → the retry path re-sent
# them → clients received duplicates ([RETRY] body). 30 min covers the
# real worker-restart window without re-sending already-delivered mail.
STALE_SENDING_THRESHOLD = timedelta(minutes=30)
MAX_ATTEMPTS = 3
# A retry pass claims up to 50 rows and sends them one by one. Each POST carries a 30 s timeout
# (RETRY_POST_TIMEOUT), but httpx applies it per phase (inactivity), not to the whole request, so
# nothing bounds how long one POST runs and this module never cancels one (a cancellation of
# the caller can still interrupt one: the may-have case). What keeps a live claim live is a heartbeat: while a pass holds claims it
# refreshes their stamp (retry_after) every HEARTBEAT_INTERVAL. A claim still 'retry_scheduled'
# whose stamp is older than CLAIM_STALE_THRESHOLD therefore belongs to a pass that stopped beating
# (exception, restart, deploy): the sweep gives it back and the expiry may close it. The trigger is
# an external scheduler that calls the endpoint every 30 min with a 5 min curl timeout, so the HTTP
# caller can give up while the pass runs on, and a rolling deploy can overlap two machines.
# PASS_TIME_BUDGET stops a pass taking further rows after 20 min, releasing the rest.
RETRY_POST_TIMEOUT = 30.0
PASS_TIME_BUDGET = 20 * 60.0
CLAIM_STALE_THRESHOLD = timedelta(hours=2)
HEARTBEAT_INTERVAL = 10 * 60.0
# Waiting for a pooled connection has no bound of its own (an exhausted pool makes acquire() wait
# for ever). The acquisitions that come before the POST (expiry, sweep, claim, the successor INSERT)
# and the ones that renew or give back a claim (the beat, the release) give up after this. The one
# that records the outcome of a POST that already returned does not. The row has left the pending
# set before that acquisition, so a timeout would not release it, but it would abandon the
# recording: the renewal stops when the pass ends and a later sweep sends the email again.
ACQUIRE_TIMEOUT = 30.0
# A retry is only worth sending soon after the failure: the backoff schedule puts the last retry
# about 5 h after the first attempt (1 h, then 4 h), so nothing legitimate is older than that.
# No existing code bounds a retry's age, so this names the limit: 24 h, which also covers a cron
# outage. A row created before it is never re-sent (a mail months late is worse than none): it is
# closed 'failed' with no retry_after and a 'stale_sending:' reason, which escalate_unrecoverable
# pages and the dashboard shows, and which the told predicate keeps reading as "may have gone out".
RETRY_MAX_AGE = timedelta(hours=24)
EXPIRED_CLAIM_REASON = "stale_sending: orphaned_claim_too_old"
_DAILY_REPORT_STATE_KEY = "email_health_monitor_last_report_utc"


class EmailHealthMonitor:
    """Retry + escalate + report health of outbound email delivery."""

    def __init__(self, db_pool: asyncpg.Pool) -> None:
        self.db_pool = db_pool

    # ------------------------------------------------------------------
    # 1. Retry failed rows
    # ------------------------------------------------------------------

    async def check_and_retry_failed_emails(self) -> dict[str, int]:
        """Retry rows with status='failed' whose retry_after has elapsed.

        Uses SKIP LOCKED so concurrent cron passes don't collide.
        Returns stats: {"considered": N, "retried": N, "succeeded": N,
        "failed_again": N}.
        """
        stats = {"considered": 0, "retried": 0, "succeeded": 0, "failed_again": 0}

        await self._expire_too_old_retries()
        await self._sweep_orphaned_claims()

        # Never claim a type that must not be re-sent: its retry_after is NULL by construction,
        # and this clause keeps a stray value from making it retryable (a released or swept claim
        # may be sent again, which only retry-safe types accept).
        from backend.services.notifications.email_audit import NON_RESURRECTABLE_EMAIL_TYPES

        # One statement claims the batch: the rows are selected FOR UPDATE SKIP LOCKED and flipped
        # to 'retry_scheduled' in the same autocommit statement, so two overlapping passes can never
        # claim the same row and no exception can leave a half-claimed batch. The claim stamps
        # retry_after because the table has no other column that dates it, and the sweep needs the
        # claim's age. The stamp is one application-clock timestamp per pass, not the database's NOW(): it
        # dates the claim for the sweep and names its owner, so the release hands back only rows
        # still holding it. The heartbeat renews it while the pass lives; holder["stamps"] lists
        # every stamp this pass wrote or attempted to write (a row may still hold an earlier one).
        async with self.db_pool.acquire(timeout=ACQUIRE_TIMEOUT) as conn:
            stamp = datetime.now(tz=timezone.utc)
            rows = await conn.fetch(
                """
                UPDATE email_send_log
                   SET status = 'retry_scheduled', retry_after = $4
                 WHERE id IN (
                    SELECT id
                      FROM email_send_log
                     WHERE status = 'failed'
                       AND retry_after IS NOT NULL
                       AND retry_after <= NOW()
                       AND attempt_number < $1
                       AND created_at >= $2
                       AND email_type <> ALL($3::text[])
                     ORDER BY retry_after ASC
                     LIMIT 50
                     FOR UPDATE SKIP LOCKED
                 )
                RETURNING id, email_type, to_email, subject, practice_id,
                          client_id, attempt_number
                """,
                MAX_ATTEMPTS,
                datetime.now(tz=timezone.utc) - RETRY_MAX_AGE,
                list(NON_RESURRECTABLE_EMAIL_TYPES),
                stamp,
            )
        rows = sorted(rows, key=lambda r: r["id"])
        stats["considered"] = len(rows)

        # Retry outside any lock: no row lock is held across network I/O.
        # _retry_single closes the claim it was given (sent / superseded). Whatever is still
        # pending when the pass ends by an exception goes back to 'failed', else it would read
        # 'told' for ever (reconcile_service counts retry_scheduled) with nobody emailed.
        pending = {row["id"] for row in rows}
        # the beat keeps renewing a row until its outcome is recorded, POST sent or not
        held = set(pending)
        deadline = time.monotonic() + PASS_TIME_BUDGET
        holder = {"stamps": [stamp]}
        stop = asyncio.Event()
        body_done = False
        beat = asyncio.create_task(self._heartbeat(held, holder, stop)) if rows else None
        try:
            for row in rows:
                if time.monotonic() >= deadline:
                    logger.warning("EmailHealthMonitor: pass budget spent, releasing the rest")
                    break  # the rest stays pending and the finally releases it
                stats["retried"] += 1
                succeeded = await self._retry_single(row, pending)
                pending.discard(row["id"])
                held.discard(row["id"])
                if succeeded:
                    stats["succeeded"] += 1
                else:
                    stats["failed_again"] += 1
            body_done = True
        finally:
            # The beat is signalled and joined through shield, so a cancellation of this pass never
            # reaches it: an UPDATE in flight finishes. The release is joined the same way and
            # completes. A cancellation of this pass is remembered and re-raised at the end; one
            # that arrives after the loop body raised does not replace the body's exception.
            cancelled: asyncio.CancelledError | None = None
            if beat is not None:
                stop.set()
                while not beat.done():
                    try:
                        await asyncio.shield(beat)
                    except asyncio.CancelledError as exc:
                        if beat.done() and beat.cancelled():
                            logger.warning("EmailHealthMonitor: the claim heartbeat was cancelled")
                            break
                        cancelled = exc
            if pending:
                release = asyncio.ensure_future(
                    self._release_claims(sorted(pending), holder["stamps"])
                )
                while not release.done():
                    try:
                        await asyncio.shield(release)
                    except asyncio.CancelledError as exc:
                        if release.done() and release.cancelled():
                            break
                        cancelled = exc
                if not release.cancelled():
                    release.result()
            if cancelled is not None and body_done:
                raise cancelled

        return stats

    async def _heartbeat(self, pending: set[int], holder: dict, stop: asyncio.Event) -> None:
        """Renew the stamp of the claims still held, every HEARTBEAT_INTERVAL, until stopped.

        Only rows still 'retry_scheduled' under one of this pass's own stamps are renewed: a row
        another pass swept and took holds that pass's stamp (never ours, stamps are microsecond
        timestamps and a reclaim needs ours aged 2 h, i.e. beats stopped), and a closed one is not
        'retry_scheduled'. The new stamp is recorded BEFORE the UPDATE is sent: it may commit and
        the connection cleanup or the reply may still fail, and the rows must stay findable by the
        next beat and by the release. A stamp no row holds is harmless. A failure is logged and
        never ends the pass; a missed beat is covered by CLAIM_STALE_THRESHOLD being many
        intervals long.
        """
        while True:
            try:
                await asyncio.wait_for(stop.wait(), HEARTBEAT_INTERVAL)
                return
            except asyncio.TimeoutError:
                pass
            ids = sorted(pending)
            if not ids:
                continue
            try:
                stamps = holder["stamps"]
                new = max(datetime.now(tz=timezone.utc), max(stamps) + timedelta(microseconds=1))
                held = list(stamps)
                stamps.append(new)
                async with self.db_pool.acquire(timeout=ACQUIRE_TIMEOUT) as conn:
                    await conn.execute(
                        """
                        UPDATE email_send_log SET retry_after = $3
                         WHERE id = ANY($1::bigint[]) AND status = 'retry_scheduled'
                           AND retry_after = ANY($2::timestamptz[])
                        """,
                        ids,
                        held,
                        new,
                    )
            except Exception:
                logger.warning("EmailHealthMonitor: claim heartbeat failed", exc_info=True)

    async def _release_claims(self, ids: list[int], stamps: list[datetime]) -> None:
        """Give claims this pass did not process back to 'failed' (retry_after kept, as stamped).

        Only rows still holding one of this pass's stamps (the claim's and every beat's): after a
        long hang the sweep may have returned a claim and a later pass claimed it again under its
        own stamp, and that one is not ours.
        """
        try:
            async with self.db_pool.acquire(timeout=ACQUIRE_TIMEOUT) as conn:
                await conn.execute(
                    """
                    UPDATE email_send_log
                       SET status = 'failed',
                           retry_after = CASE WHEN created_at < $2 THEN NULL
                                              ELSE COALESCE(retry_after, NOW()) END,
                           error_message = CASE
                               WHEN created_at >= $2 OR starts_with(error_message, 'stale_sending:')
                               THEN error_message ELSE $3
                           END
                     WHERE id = ANY($1::bigint[]) AND status = 'retry_scheduled'
                       AND retry_after = ANY($4::timestamptz[])
                    """,
                    ids,
                    datetime.now(tz=timezone.utc) - RETRY_MAX_AGE,
                    EXPIRED_CLAIM_REASON,
                    stamps,
                )
            logger.warning("EmailHealthMonitor: released %d unprocessed retry claims", len(ids))
        except Exception:
            # Never mask the exception that ended the pass; the next pass's sweep covers these.
            logger.error("EmailHealthMonitor: could not release retry claims", exc_info=True)

    async def _expire_too_old_retries(self) -> None:
        """Close, never retry, a failed or claimed row created before RETRY_MAX_AGE.

        Old orphans (a claim left by a dead pass months ago) and old failed rows with a stale
        retry_after would otherwise be re-sent, however late. They become 'failed' with no
        retry_after and a 'stale_sending:' reason (kept when the row already has it), so the
        escalator pages them. Every email type, resurrectable or not: none may go out now. A claim
        is only closed once its stamp is older than CLAIM_STALE_THRESHOLD: a younger one belongs to
        a live pass, which would write 'sent' over the closure.
        """
        async with self.db_pool.acquire(timeout=ACQUIRE_TIMEOUT) as conn:
            await conn.execute(
                """
                UPDATE email_send_log
                   SET status = 'failed',
                       retry_after = NULL,
                       error_message = CASE
                           WHEN starts_with(error_message, 'stale_sending:') THEN error_message
                           ELSE $2
                       END
                 WHERE (status = 'failed' OR (status = 'retry_scheduled' AND retry_after < $3))
                   AND retry_after IS NOT NULL
                   AND created_at < $1
                """,
                datetime.now(tz=timezone.utc) - RETRY_MAX_AGE,
                EXPIRED_CLAIM_REASON,
                datetime.now(tz=timezone.utc) - CLAIM_STALE_THRESHOLD,
            )

    async def _sweep_orphaned_claims(self) -> int:
        """Return to 'failed' every retry claim older than one pass: its pass died mid-way."""
        from backend.services.notifications.email_audit import NON_RESURRECTABLE_EMAIL_TYPES

        cutoff = datetime.now(tz=timezone.utc) - CLAIM_STALE_THRESHOLD
        async with self.db_pool.acquire(timeout=ACQUIRE_TIMEOUT) as conn:
            swept = await conn.fetch(
                """
                UPDATE email_send_log
                   SET status = 'failed'
                 WHERE status = 'retry_scheduled'
                   AND retry_after IS NOT NULL
                   AND retry_after < $1
                   AND email_type <> ALL($2::text[])
                RETURNING id
                """,
                cutoff,
                list(NON_RESURRECTABLE_EMAIL_TYPES),
            )
        if swept:
            logger.warning("EmailHealthMonitor: swept %d orphaned retry claims", len(swept))
        return len(swept)

    async def _retry_single(self, row: Any, pending: set[int] | None = None) -> bool:
        """Re-attempt delivery for one email_send_log row.

        Inserts a new audit row for the retry attempt (attempt_number+1)
        so the timeline is preserved. The ORIGINAL row (previously
        claimed to ``status='retry_scheduled'``) is closed to the same
        terminal status as the new row so it doesn't accumulate as an
        orphan invisible to the dashboard. Returns True on success.
        """
        original_id = row["id"]
        attempt_n = row["attempt_number"] + 1

        async with self.db_pool.acquire(timeout=ACQUIRE_TIMEOUT) as conn:
            new_id = await conn.fetchval(
                """
                INSERT INTO email_send_log
                    (email_type, practice_id, client_id, to_email,
                     subject, status, attempt_number)
                VALUES ($1, $2, $3, $4, $5, 'sending', $6)
                RETURNING id
                """,
                row["email_type"],
                row["practice_id"],
                row["client_id"],
                row["to_email"],
                (row["subject"] or "")[:500],
                attempt_n,
            )

        # Retry using the same Brevo internal endpoint — we don't have
        # the original body cached (payload_cache is reserved for future
        # retention but not yet populated), so this is a best-effort
        # "synthesize a minimal retry notification" path.
        # The body simply explains this is an automated retry and points
        # to the original subject so the recipient has context.
        retry_body = (
            f"<p>This is an automated retry of a previously-failed email.</p>"
            f"<p><strong>Original subject:</strong> {html.escape((row['subject'] or '')[:200])}</p>"
            f"<p>If you did not expect this message or the original email arrived, "
            f"please disregard.</p>"
            f"<p><em>Retry attempt #{attempt_n} of {MAX_ATTEMPTS}</em></p>"
        )

        err_msg: str | None = None
        try:
            client = await get_email_client()
            resp = await client.post(
                _EMAIL_API_URL,
                headers={"X-API-Key": _EMAIL_API_KEY},
                json={
                    "to": row["to_email"],
                    "subject": f"[RETRY] {(row['subject'] or 'Bali Zero notification')[:480]}",
                    "body": retry_body,
                },
                timeout=RETRY_POST_TIMEOUT,
            )
            resp.raise_for_status()
        except Exception as e:
            from backend.services.notifications.email_audit import format_send_error

            err_msg = format_send_error(e)

        # The POST has returned (or failed): from here the claim is never released. The release
        # would send a row that went out again. Recording the outcome therefore waits for the pool
        # as on main (no acquire timeout), while the heartbeat keeps the claim.
        if pending is not None:
            pending.discard(original_id)

        async with self.db_pool.acquire() as conn:
            if err_msg is None:
                # Close both the new retry row AND the original claim row
                # to 'sent' — the original row was sitting at
                # 'retry_scheduled' and would otherwise never reach a
                # terminal state, becoming dashboard-invisible bloat.
                await conn.execute(
                    """
                    UPDATE email_send_log
                       SET status = 'sent', provider = 'brevo',
                           sent_at = NOW(), retry_after = NULL
                     WHERE id = ANY($1::bigint[])
                    """,
                    [new_id, original_id],
                )
                return True

            # Failed again — compute next retry_after or None to escalate.
            from backend.services.notifications.email_audit import _RETRY_BACKOFF

            next_retry: datetime | None = None
            if attempt_n < len(_RETRY_BACKOFF) + 1 and attempt_n < MAX_ATTEMPTS:
                next_retry = datetime.now(tz=timezone.utc) + _RETRY_BACKOFF[attempt_n - 1]
            # Close the new retry row as 'failed' (it carries the new
            # attempt_number and next retry_after), AND close the original
            # claim row as 'failed' with NULL retry_after so it's treated
            # as already-escalated-to-successor — the new row is the one
            # the retry worker / escalator will now act on.
            await conn.execute(
                """
                UPDATE email_send_log
                   SET status = 'failed', provider = 'brevo',
                       error_message = $2, retry_after = $3
                 WHERE id = $1
                """,
                new_id,
                err_msg[:4000],
                next_retry,
            )
            await conn.execute(
                """
                UPDATE email_send_log
                   SET status = 'superseded',
                       -- keep the stale origin: that send most likely went out, and the
                       -- payment-told check reads the prefix across the whole chain
                       error_message = CASE
                           WHEN starts_with(error_message, 'stale_sending:')
                           THEN 'stale_sending: superseded_by_retry'
                           ELSE 'superseded_by_retry'
                       END,
                       retry_after = NULL
                 WHERE id = $1
                """,
                original_id,
            )
            return False

    # ------------------------------------------------------------------
    # 2. Stale-sending detection
    # ------------------------------------------------------------------

    async def check_stale_sendings(self) -> dict[str, int]:
        """Flip rows stuck at 'sending' for >10 min to 'failed'.

        Symptom of: worker crash, httpx connection timeout not raising,
        pod eviction during send. The retry worker will then re-attempt.
        """
        cutoff = datetime.now(tz=timezone.utc) - STALE_SENDING_THRESHOLD

        # A stale 'sending' row almost always means the send to Brevo
        # already SUCCEEDED but the worker died before writing 'sent'.
        # For client-facing personalized types (welcome / invoice_client /
        # waiting_docs_client — NON_RESURRECTABLE) we therefore do NOT
        # queue a re-send: re-sending would deliver a confusing duplicate
        # ([RETRY]) of a mail the client most likely already received.
        # Instead retry_after stays NULL → escalate_unrecoverable() pages
        # the owner for a one-time manual check. Retry-safe types
        # (team notifications, hr_bonus) keep the +1h retry window.
        # Lazy import (consistent with this module's other email_audit
        # imports) to avoid a circular import at module load time.
        from backend.services.notifications.email_audit import (
            NON_RESURRECTABLE_EMAIL_TYPES,
        )

        nonresurrectable = tuple(NON_RESURRECTABLE_EMAIL_TYPES)

        async with self.db_pool.acquire() as conn:
            updated = await conn.fetch(
                """
                UPDATE email_send_log
                   SET status = 'failed',
                       provider = 'unknown',
                       error_message = 'stale_sending: worker_crash_or_timeout',
                       retry_after = CASE
                           WHEN email_type = ANY($2::text[]) THEN NULL
                           ELSE NOW() + INTERVAL '1 hour'
                       END
                 WHERE status = 'sending'
                   AND created_at < $1
                 RETURNING id, email_type
                """,
                cutoff,
                list(nonresurrectable),
            )

        count = len(updated)
        if count:
            no_resend = sum(1 for r in updated if r["email_type"] in NON_RESURRECTABLE_EMAIL_TYPES)
            logger.warning(
                "EmailHealthMonitor: unstuck %d stale 'sending' rows "
                "(%d client-facing → escalate not re-send)",
                count,
                no_resend,
            )
        return {"unstuck": count}

    # ------------------------------------------------------------------
    # 3. Escalate unrecoverable
    # ------------------------------------------------------------------

    async def escalate_unrecoverable(self) -> dict[str, int]:
        """Escalate rows that can't recover via retry.

        Two categories, both marked ``escalated`` so they're paged once:

        - ``status='failed'`` AND ``attempt_number>=3`` — exhausted retry
          budget for retryable types.
        - ``status='failed'`` AND ``retry_after IS NULL`` AND
          ``attempt_number<3`` — non-resurrectable types (client-facing
          emails with personalized HTML / attachments). These never
          entered the retry queue because retrying with a stub body
          would be worse than alerting the owner for manual recovery.
        """
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, email_type, to_email, subject, practice_id,
                       client_id, attempt_number, error_message, created_at
                  FROM email_send_log
                 WHERE status = 'failed'
                   AND (
                         attempt_number >= $1
                      OR retry_after IS NULL
                   )
                 ORDER BY created_at ASC
                 LIMIT 50
                """,
                MAX_ATTEMPTS,
            )

            if not rows:
                return {"escalated": 0}

            ids = [r["id"] for r in rows]
            await conn.execute(
                """
                UPDATE email_send_log
                   SET status = 'escalated'
                 WHERE id = ANY($1::bigint[])
                """,
                ids,
            )

        # Build consolidated Telegram message
        lines = [
            f"⚠️ *Email escalation* — {len(rows)} unrecoverable message(s)",
            "",
        ]
        for r in rows[:15]:  # hard cap to avoid oversized Telegram message
            # `subject`/`error_message` are caller-supplied free text and can
            # themselves carry the recipient's address (e.g. a provider
            # bounce quoting it back, or a personalized subject line) — see
            # the same note on `notify_email_failure_critical` in
            # email_audit.py. `_bounded_scrub` truncates AND scrubs any
            # email-shaped token, so it replaces the old raw `[:N]` slice
            # rather than stacking on top of it.
            subj = _bounded_scrub((r["subject"] or "").strip(), 60)
            err = _bounded_scrub((r["error_message"] or "").strip(), 80)
            to_email = redact_identifier_for_log(r["to_email"])
            lines.append(f"• `{r['email_type']}` → `{to_email}`\n  _{subj}_\n  error: `{err}`")
        if len(rows) > 15:
            lines.append(f"\n_...and {len(rows) - 15} more (see email_send_log)_")
        lines.append(
            "\nAll flagged `escalated` — manual recovery required via the "
            "`/api/admin/email-health` dashboard."
        )
        _post_telegram("\n".join(lines))

        return {"escalated": len(rows)}

    # ------------------------------------------------------------------
    # 4. Daily report (fires at most once per 24h)
    # ------------------------------------------------------------------

    async def generate_daily_report(self) -> dict[str, Any]:
        """Send a 24h summary to Telegram, but at most once per 24h.

        Uses ``system_settings[email_health_monitor_last_report_utc]`` as
        a lock so the monitor can run every 30 min but only emit one
        daily digest.
        """
        async with self.db_pool.acquire() as conn:
            last_ts_raw = await conn.fetchval(
                "SELECT value FROM system_settings WHERE key = $1",
                _DAILY_REPORT_STATE_KEY,
            )

        now = datetime.now(tz=timezone.utc)
        if last_ts_raw:
            try:
                last_ts = datetime.fromisoformat(last_ts_raw)
                if last_ts.tzinfo is None:
                    last_ts = last_ts.replace(tzinfo=timezone.utc)
                if now - last_ts < timedelta(hours=23):
                    return {"report": "skipped", "reason": "fired_within_24h"}
            except (ValueError, TypeError):
                pass  # corrupt value → run the report and overwrite

        async with self.db_pool.acquire() as conn:
            counts = await conn.fetch(
                """
                SELECT email_type, status, COUNT(*) AS n
                  FROM email_send_log
                 WHERE created_at >= NOW() - INTERVAL '24 hours'
                 GROUP BY email_type, status
                 ORDER BY email_type, status
                """,
            )

        if not counts:
            # Still mark state so we don't re-query immediately.
            await self._mark_report_fired(now)
            return {"report": "empty_window"}

        # Build per-type rollup
        by_type: dict[str, dict[str, int]] = {}
        for row in counts:
            by_type.setdefault(row["email_type"], {})[row["status"]] = row["n"]

        lines = [
            "📊 *Email health — last 24h*",
            "",
        ]
        for et in sorted(by_type.keys()):
            sent = by_type[et].get("sent", 0)
            failed = by_type[et].get("failed", 0)
            esc = by_type[et].get("escalated", 0)
            skipped = by_type[et].get("skipped_idempotent", 0)
            flag = "🚨" if (failed + esc) else "✅"
            lines.append(
                f"{flag} `{et}`: sent={sent} failed={failed} escalated={esc}"
                + (f" skipped={skipped}" if skipped else "")
            )

        _post_telegram("\n".join(lines))
        await self._mark_report_fired(now)
        return {"report": "sent", "lines": len(lines) - 2}

    async def _mark_report_fired(self, ts: datetime) -> None:
        async with self.db_pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO system_settings (key, value, updated_at)
                VALUES ($1, $2, NOW())
                ON CONFLICT (key) DO UPDATE
                  SET value = EXCLUDED.value, updated_at = NOW()
                """,
                _DAILY_REPORT_STATE_KEY,
                ts.isoformat(),
            )

    # ------------------------------------------------------------------
    # Dashboard query helpers (used by /api/admin/email-health)
    # ------------------------------------------------------------------

    async def dashboard_rollup_7d(self) -> list[dict[str, Any]]:
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT email_type, status, COUNT(*) AS n
                  FROM email_send_log
                 WHERE created_at >= NOW() - INTERVAL '7 days'
                 GROUP BY email_type, status
                 ORDER BY email_type, status
                """,
            )
        return [dict(r) for r in rows]

    async def dashboard_pending_failures(self) -> list[dict[str, Any]]:
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, email_type, to_email, subject, attempt_number,
                       error_message, retry_after, created_at, status
                  FROM email_send_log
                 WHERE status IN ('failed', 'escalated')
                 ORDER BY created_at DESC
                 LIMIT 100
                """,
            )
        return [dict(r) for r in rows]

    async def dashboard_provider_failure_rate_7d(self) -> dict[str, float]:
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT provider,
                       SUM(CASE WHEN status = 'sent' THEN 1 ELSE 0 END) AS ok,
                       SUM(CASE WHEN status IN ('failed','escalated') THEN 1 ELSE 0 END) AS ko,
                       COUNT(*) AS total
                  FROM email_send_log
                 WHERE created_at >= NOW() - INTERVAL '7 days'
                   AND provider IS NOT NULL
                 GROUP BY provider
                """,
            )
        result: dict[str, float] = {}
        for r in rows:
            total = r["total"] or 1
            result[r["provider"]] = float(r["ko"]) / float(total)
        return result


# ----------------------------------------------------------------------
# Telegram helper (sync, same pattern as email_audit)
# ----------------------------------------------------------------------


def _post_telegram(text: str) -> None:
    if telegram_is_retired():
        return
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not bot_token:
        logger.warning(
            "EmailHealthMonitor: TELEGRAM_BOT_TOKEN not set; skipping: %s",
            text[:200],
        )
        return
    if not _OWNER_CHAT_ID:
        logger.warning("EmailHealthMonitor: TELEGRAM_OWNER_CHAT_ID not set; skipping")
        return
    try:
        data = urllib.parse.urlencode(
            {"chat_id": _OWNER_CHAT_ID, "text": text, "parse_mode": "Markdown"},
        ).encode()
        urllib.request.urlopen(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            data,
            timeout=10,
        )
    except (urllib.error.URLError, OSError, ValueError) as exc:
        logger.warning("EmailHealthMonitor: Telegram post failed: %s", exc)
