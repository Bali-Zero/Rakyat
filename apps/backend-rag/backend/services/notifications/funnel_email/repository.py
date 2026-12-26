"""CRUD for email_subscriptions — drip scheduler backend."""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
import string
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)

_TOKEN_ALPHABET = string.ascii_letters + string.digits

PENDING_KEY = "pending_fire_at"
# The last confirmation e-mail sent to (address, app). Only a FAILED send removes
# it, and only the claim that set it; confirm, unsubscribe and dedup never touch it.
CONFIRMATION_SENT_KEY = "confirmation_sent_at"
# The time a reminder should have gone out when it was retired as too late (ISO, UTC).
MISSED_KEY = "missed_fire_at"
# The privacy pages promise 90 days at the latest. The purge runs about once an hour and may miss a few turns during a
# release, so it deletes a day earlier.
REMINDER_MAX_AGE_DAYS = 89


def new_unsubscribe_token(length: int = 28) -> str:
    return "".join(secrets.choice(_TOKEN_ALPHABET) for _ in range(length))


def context_hash(payload: dict[str, Any]) -> str:
    """Stable hash for deduplication of the same (email, app, payload)."""
    raw = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


@dataclass(frozen=True)
class EmailSubscription:
    id: int
    email: str
    app: str
    context_hash: str
    trigger_type: str
    next_fire_at: datetime | None
    fired_count: int
    unsubscribed: bool
    unsubscribe_token: str
    payload: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class EmailSubscriptionRepository:
    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def upsert(
        self,
        *,
        email: str,
        app: str,
        trigger_type: str,
        payload: dict[str, Any],
        next_fire_at: datetime | None,
        pending_fire_at: datetime | None = None,
    ) -> EmailSubscription:
        """Insert a subscription once per (email, app, context_hash, trigger_type).

        The table has no unique key on that tuple, so everything runs in one
        transaction behind a per-(email, app) advisory lock: concurrent calls
        for the same email+app serialize. Then, in order:

        1. a row already existing for the tuple is returned unchanged (dedup;
           an unsubscribed row is never re-activated);
        2. otherwise, if the email+app has any unsubscribed row, the most
           recent one is returned unchanged and nothing is inserted (the
           one-click opt-out holds across new result hashes);
        3. otherwise the row is inserted and returned.

        ``pending_fire_at`` holds a row back until the address confirms it
        (double opt-in): the row is stored with ``next_fire_at`` NULL, which
        ``fetch_due`` never returns, and the intended time rides in the
        payload until ``confirm_pending`` moves it into ``next_fire_at``. The
        dedup hash is taken before that marker is added.
        """
        ch = context_hash(payload)
        if pending_fire_at is not None:
            next_fire_at = None
            payload = {**payload, PENDING_KEY: pending_fire_at.isoformat()}
        token = new_unsubscribe_token()
        norm_email = email.lower().strip()
        cols = """id, email, app, context_hash, trigger_type,
                          next_fire_at, fired_count, unsubscribed,
                          unsubscribe_token, payload,
                          created_at, updated_at"""

        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.fetchrow(
                    "SELECT pg_advisory_xact_lock(hashtext($1 || '|' || $2))",
                    norm_email,
                    app,
                )
                row = await conn.fetchrow(
                    f"""
                    SELECT {cols}
                      FROM email_subscriptions
                     WHERE email = $1 AND app = $2 AND context_hash = $3 AND trigger_type = $4
                    """,
                    norm_email,
                    app,
                    ch,
                    trigger_type,
                )
                if row is None:
                    row = await conn.fetchrow(
                        f"""
                        SELECT {cols}
                          FROM email_subscriptions
                         WHERE email = $1 AND app = $2 AND unsubscribed = TRUE
                         ORDER BY id DESC
                         LIMIT 1
                        """,
                        norm_email,
                        app,
                    )
                if row is None:
                    # `$7::text::jsonb`: the parameter is TEXT, so no pool jsonb codec
                    # touches it. Bound as a plain jsonb parameter the production codec would encode
                    # this already-dumped string a second time and the column would hold a
                    # JSON string, on which every `payload ? key` is false.
                    row = await conn.fetchrow(
                        f"""
                        INSERT INTO email_subscriptions
                            (email, app, context_hash, trigger_type,
                             next_fire_at, unsubscribe_token, payload)
                        VALUES ($1, $2, $3, $4, $5, $6, $7::text::jsonb)
                        ON CONFLICT DO NOTHING
                        RETURNING {cols}
                        """,
                        norm_email,
                        app,
                        ch,
                        trigger_type,
                        next_fire_at,
                        token,
                        json.dumps(payload),
                    )

        return self._row_to_sub(row)

    async def get_by_id(self, subscription_id: int) -> EmailSubscription | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, email, app, context_hash, trigger_type,
                       next_fire_at, fired_count, unsubscribed,
                       unsubscribe_token, payload,
                       created_at, updated_at
                  FROM email_subscriptions
                 WHERE id = $1
                """,
                subscription_id,
            )
        return self._row_to_sub(row) if row else None

    async def claim_confirmation(
        self, subscription_id: int, *, now: datetime, not_before: datetime
    ) -> bool:
        """Atomically take the right to send ONE confirmation e-mail per address.

        The limit is per address and app, across every held row and every
        result hash: True only when this row is still held and no row of the
        same address+app carries a claim newer than ``not_before``. Callers
        for one address serialize behind an advisory lock.
        """
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                who = await conn.fetchrow(
                    "SELECT email, app FROM email_subscriptions WHERE id = $1",
                    subscription_id,
                )
                if who is None:
                    return False
                await conn.fetchrow(
                    "SELECT pg_advisory_xact_lock(hashtext($1 || '|' || $2))",
                    who["email"],
                    who["app"],
                )
                row = await conn.fetchrow(
                    """
                    UPDATE email_subscriptions t
                       SET payload = t.payload || jsonb_build_object($2::text, $3::text)
                     WHERE t.id = $1
                       AND t.unsubscribed = FALSE
                       AND t.payload ? $4
                       AND NOT EXISTS (
                           SELECT 1 FROM email_subscriptions o
                            WHERE o.email = t.email AND o.app = t.app
                              AND o.payload ? $2
                              AND (o.payload->>$2)::timestamptz >= $5)
                    RETURNING t.id
                    """,
                    subscription_id,
                    CONFIRMATION_SENT_KEY,
                    now.isoformat(),
                    PENDING_KEY,
                    not_before,
                )
        return row is not None

    async def release_confirmation(self, subscription_id: int, *, stamp: datetime) -> None:
        """Give the claim back after a failed send so a retry may send again.

        Removes the stamp only when it is the one this claim set.
        """
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE email_subscriptions
                   SET payload = payload - $2::text
                 WHERE id = $1 AND payload->>$2 = $3
                """,
                subscription_id,
                CONFIRMATION_SENT_KEY,
                stamp.isoformat(),
            )

    async def confirm_address(self, *, address_digest: str, app: str) -> int | None:
        """Release every held, still-future row of the address (by digest) and app.

        Whatever the row's hash or subscription. A row whose time has already
        passed stays held (it would fire a stale reminder at once). The sent
        stamp is kept: it is the e-mail limit's own fact. Returns the number of
        rows released, or None when the address has no row for the app or has
        opted out (nothing is released).
        """
        digest_sql = "left(encode(sha256(convert_to({c}, 'UTF8')), 'hex'), 32)"
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                state = await conn.fetchrow(
                    f"""
                    SELECT COUNT(*) AS n, COALESCE(BOOL_OR(unsubscribed), FALSE) AS opted_out
                      FROM email_subscriptions
                     WHERE app = $2 AND {digest_sql.format(c="email")} = $1
                    """,
                    address_digest,
                    app,
                )
                if state is None or state["n"] == 0 or state["opted_out"]:
                    return None
                result = await conn.execute(
                    f"""
                    UPDATE email_subscriptions
                       SET next_fire_at = (payload->>$3)::timestamptz,
                           payload = payload - $3::text
                     WHERE app = $2 AND {digest_sql.format(c="email")} = $1
                       AND unsubscribed = FALSE
                       AND next_fire_at IS NULL
                       AND payload ? $3
                       AND (payload->>$3)::timestamptz > NOW()
                    """,
                    address_digest,
                    app,
                    PENDING_KEY,
                )
        try:
            return int(result.split()[-1])
        except (ValueError, IndexError):
            return 0

    async def fetch_due(self, limit: int = 100, *, max_late: timedelta) -> list[EmailSubscription]:
        """Rows whose time has come and is not more than ``max_late`` past."""
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, email, app, context_hash, trigger_type,
                       next_fire_at, fired_count, unsubscribed,
                       unsubscribe_token, payload,
                       created_at, updated_at
                  FROM email_subscriptions
                 WHERE unsubscribed = FALSE
                   AND next_fire_at IS NOT NULL
                   AND next_fire_at <= NOW()
                   AND next_fire_at > NOW() - $2::interval
                 ORDER BY next_fire_at ASC, id ASC
                 LIMIT $1
                """,
                limit,
                max_late,
            )
        return [self._row_to_sub(r) for r in rows]

    async def expire_late(self, *, max_late: timedelta) -> int:
        """Retire every reminder that is more than ``max_late`` past its time.

        One UPDATE: ``next_fire_at`` becomes NULL (never due again by itself, like
        a sent row) and the old time is kept in the payload under MISSED_KEY, as
        ISO text in UTC. ``fired_count`` does not change: nothing was sent. An
        opted-out row is not touched. Returns the number of rows retired.
        """
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                UPDATE email_subscriptions
                   SET payload = COALESCE(payload, '{}'::jsonb) || jsonb_build_object(
                           $1::text,
                           to_char(next_fire_at AT TIME ZONE 'UTC',
                                   'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"')),
                       next_fire_at = NULL
                 WHERE unsubscribed = FALSE
                   AND next_fire_at IS NOT NULL
                   AND next_fire_at <= NOW() - $2::interval
                RETURNING id
                """,
                MISSED_KEY,
                max_late,
            )
        return len(rows)

    async def claim_fire(
        self,
        subscription_id: int,
        *,
        expected_next_fire_at: datetime,
        max_late: timedelta,
    ) -> bool:
        """Take the right to send this row once: True only when it is still due
        as it was read, still not more than ``max_late`` past its time (a batch that
        crosses the limit while sending mails no late reminder; the row stays and
        the next run counts it as missed) and its owner has not opted out. Marks it
        fired in the same statement."""
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                UPDATE email_subscriptions
                   SET fired_count  = fired_count + 1,
                       next_fire_at = NULL
                 WHERE id = $1
                   AND next_fire_at = $2
                   AND next_fire_at > NOW() - $3::interval
                   AND unsubscribed = FALSE
                 RETURNING id
                """,
                subscription_id,
                expected_next_fire_at,
                max_late,
            )
        return row is not None

    async def unsubscribe_by_token(self, token: str) -> int:
        """One-click opt-out. Flips unsubscribed=TRUE for ALL rows sharing
        the same email+app as the token holder. Returns the count touched."""
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT email, app FROM email_subscriptions
                 WHERE unsubscribe_token = $1
                 LIMIT 1
                """,
                token,
            )
            if not row:
                return 0
            result = await conn.execute(
                """
                UPDATE email_subscriptions
                   SET unsubscribed = TRUE,
                       next_fire_at = NULL
                 WHERE email = $1 AND app = $2
                """,
                row["email"],
                row["app"],
            )
        try:
            return int(result.split()[-1])
        except (ValueError, IndexError):
            return 0

    @staticmethod
    def _row_to_sub(row: Any) -> EmailSubscription:
        payload = row["payload"]
        if isinstance(payload, str):
            payload = json.loads(payload)
        return EmailSubscription(
            id=row["id"],
            email=row["email"],
            app=row["app"],
            context_hash=row["context_hash"],
            trigger_type=row["trigger_type"],
            next_fire_at=row["next_fire_at"],
            fired_count=row["fired_count"],
            unsubscribed=row["unsubscribed"],
            unsubscribe_token=row["unsubscribe_token"],
            payload=payload,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


async def purge_old_reminders(pool: Any, *, limit: int = 500) -> int:
    """Delete the visa reminder rows (e-mail address included) older than `REMINDER_MAX_AGE_DAYS`, at most `limit` at a
    time. Returns how many.

    A row whose visa has not expired (for the pre-arrival nudge: whose arrival has not come) stays until that date, the
    day included, because the reminder is the service the person asked for (owner's order, 2026-12-25). Every reminder
    fires before that date, so no row goes before its mail. No date: the 90 days alone. An opted-out row follows the
    same rule, and the opt-out is forgotten with it. While an address has another reminder of the same app still to come,
    its older rows stay too: the unsubscribe link of an old mail works through its own row, and it must still stop the
    others. Rows written before 2026-12-16 hold the payload as a JSON string:
    it is unwrapped to read the date. The dates are ISO text and compared as text, so a bad one cannot stop the purge.
    Rows of any other app are not touched. A database error is logged by its class name and never raised: the next turn
    tries again.
    """
    try:
        async with pool.acquire() as conn:
            result = await conn.execute(
                """
                WITH reminders AS (
                    SELECT id, email, app, created_at,
                           COALESCE(p->>'expiry_date', p->>'arrival_date', '')
                               < to_char(CURRENT_DATE, 'YYYY-MM-DD') AS ended
                      FROM (SELECT *,
                                   CASE jsonb_typeof(payload)
                                        WHEN 'string' THEN (payload #>> '{}')::jsonb
                                        ELSE payload
                                   END AS p
                              FROM email_subscriptions
                             WHERE app IN ('visa_clock', 'visa_match')) r
                )
                DELETE FROM email_subscriptions
                 WHERE id IN (
                    SELECT id
                      FROM reminders old
                     WHERE ended
                       AND created_at < NOW() - make_interval(days => $2)
                       AND NOT EXISTS (SELECT 1 FROM reminders live
                                        WHERE live.email = old.email AND live.app = old.app
                                          AND NOT live.ended)
                     LIMIT $1
                 )
                """,
                limit,
                REMINDER_MAX_AGE_DAYS,
            )
    except Exception as exc:
        logger.warning("visa reminders purge failed: %s", type(exc).__name__)
        return 0
    count = str(result).split()[-1:]
    deleted = int(count[0]) if count and count[0].isdigit() else 0
    if deleted:
        logger.info("visa reminders purge: deleted=%d", deleted)
    return deleted
