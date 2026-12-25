"""
Practice Status Listener
========================
Asyncio-based PostgreSQL LISTEN handler for the 'practice_changed' channel.

Fired by the pg_notify trigger in migration_075 whenever:
  - practices.status changes          → M5: status milestone emails
  - practices.payment_status changes  → M4: payment confirmation emails

Design:
  - Uses a *dedicated* asyncpg connection (not from the pool) so LISTEN
    never competes with regular queries.
  - Runs as a background asyncio task; auto-reconnects on dropped connections.
  - Dispatches to ProcessAutomationService for email logic already in place.
"""

import asyncio
import contextlib
import contextvars
import html
import json
import os
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid5

import asyncpg
import httpx

from backend.app.core.config import settings
from backend.app.utils.log_safety import choice_for_log, error_location, id_for_log
from backend.app.utils.logging_utils import get_logger
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.accounting.reconcile_service import (
    client_told_today,
    linked_with_emails,
    recorded_without_notifications,
)
from backend.services.crm.automation import (
    ProcessAutomationService,
    _fetch_practice_with_client,
    _log_activity,
    hidden_from_client,
    team_address,
)
from backend.services.crm.delivery_progress import (
    LEGACY,
    NEUTRAL,
    PARTIAL,
    documents_pending,
    wording_of,
)
from backend.services.invoicing.accounting import ACCOUNTING_EMAIL
from backend.services.notifications.email_audit import (
    _bounded_scrub,
    claim_email_once,
    format_send_error,
    log_email_attempt,
    notify_email_failure_critical,
    record_email_result,
)
from backend.services.notifications.email_branding import logo_header_html, team_email_html
from backend.services.notifications.practice_contact import team_contact

logger = get_logger(__name__)

_EMAIL_API_URL = os.getenv(
    "INTERNAL_EMAIL_API_URL",
    "https://nuzantara-rag.fly.dev/api/notifications/send-email",
)
_EMAIL_API_KEY = os.getenv("NUZANTARA_API_KEY", "")

# Status transitions that warrant a client-facing email.
# Maps new_status → human label used in logs (actual email copy lives in ProcessAutomationService).
_CLIENT_NOTIFY_STATUSES: set[str] = {
    "on_process",  # M4 + M5: payment confirmed, work started
    "submitted",  # M5: docs submitted to authority
    "approved",  # M5: practice approved
    "completed",  # M5: documents delivered
}

# The statuses a log line may repeat from a payload; any other value is logged as its type.
_KNOWN_STATUSES = frozenset(_CLIENT_NOTIFY_STATUSES)

# email_send_log.email_type of the client milestone mails, by status. "completed" keeps the
# type the Completed mail has always had (completion_client); the others are new.
_MILESTONE_EMAIL_TYPES: dict[str, str] = {
    "submitted": "status_submitted_client",
    "approved": "status_approved_client",
    "completed": "completion_client",
}

# Providers the audit table accepts (ck_email_send_log_provider); anything else is stored as NULL.
_AUDIT_PROVIDERS = frozenset({"brevo", "zoho"})
_PROVIDER_IN_MESSAGE = re.compile(r"\bvia (brevo|zoho|resend)\b", re.IGNORECASE)


# The team copy of a milestone the client is not told about (hidden practice): never retried.
HIDDEN_MILESTONE_TEAM_EMAIL_TYPE = "milestone_hidden_team"

_PAYMENT_EMAIL_TYPES = frozenset({"payment_client", "payment_team"})

# The client's mails: one for each change, whoever handles it, and the only ones a change made
# while nobody listened still sends.
_ONCE_EMAIL_TYPES = frozenset({"payment_client", *_MILESTONE_EMAIL_TYPES.values()})


# The reads of one change (the two checks, the practice and the client, the completion wording) share
# this budget. A send is never under it: it has its own waits (_AUDIT_WAIT_S, httpx's 30 s).
_READ_BUDGET_S = 20
_AUDIT_WAIT_S = 10  # how long the audit insert or the result update waits for a pool connection


@dataclass
class _Reads:
    """What one change reads before it sends anything: its deadline and the reads already made
    (the handlers use them instead of reading again)."""

    deadline: float
    case: tuple[dict | None, dict | None] | None = None
    start: tuple[dict | None, dict | None] | None = None
    wording: str | None = None
    told: bool | None = None
    ts: float | None = None  # when the change was made, by the database's clock


_READS: contextvars.ContextVar[_Reads | None] = contextvars.ContextVar(
    "practice_reads", default=None
)

# True in the task that goes through the changes made while nobody listened.
_CATCHING_UP: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "practice_catching_up", default=False
)


class _ReadsStalled(Exception):
    """The reads of a change outlasted the budget: nothing is sent for it."""


def _practice_type_of(practice_data: dict) -> str:
    return practice_data.get("practice_type_name") or "Immigration Service"


def _payment_client_subject(practice_data: dict) -> str:
    """The one subject of the client's payment email: client_told_today looks for it."""
    return (
        f"[CLIENT] ✅ Payment Received — Your {_practice_type_of(practice_data)} is Now in Motion!"
    )


def _read_error_class(exc: BaseException) -> str:
    """What a failed read may say in a public log: its class and SQLSTATE, never its text (the
    message, detail and hint of a database error can carry a row's values)."""
    state = getattr(exc, "sqlstate", None)
    return f"{type(exc).__name__} sqlstate={state}" if state else type(exc).__name__


class _BoundedWaitPool:
    """The pool as email_audit sees it, with the wait for a connection bounded (email_audit stays
    as it is for its other senders). waited_out tells a caller that swallows its errors. A sticky
    one refuses every later wait once one timed out: a result update that lost its first wait
    must not go on with a second one that would write half of what it meant to (retry_after)."""

    def __init__(self, pool: Any, sticky: bool = True) -> None:
        self._pool = pool
        self._sticky = sticky
        self.waited_out = False

    @contextlib.asynccontextmanager
    async def acquire(self) -> AsyncIterator[Any]:
        if self._sticky and self.waited_out:
            raise TimeoutError("an earlier wait for a pool connection timed out")
        async with contextlib.AsyncExitStack() as stack:
            try:
                conn = await stack.enter_async_context(self._pool.acquire(timeout=_AUDIT_WAIT_S))
            except TimeoutError:
                self.waited_out = True
                raise
            yield conn


class PaymentEmailNotAudited(RuntimeError):
    """A payment email was withheld because its audit row could not be written."""


class EmailNotDelivered(RuntimeError):
    """The internal send endpoint answered 200 but reported ``success=false``.

    ``delivery_uncertain`` is the keyed (Brevo-only) path's own word that the provider's outcome
    is unknown: the mail may have gone out.
    """

    def __init__(self, message: str, *, delivery_uncertain: bool = False) -> None:
        super().__init__(message)
        self.delivery_uncertain = delivery_uncertain


# A POST that failed AFTER its request was sent: the router may have taken it (its provider chain
# can outlast httpx's 30 s) and the mail may have gone out. A connect failure or a pool timeout
# left nothing. A refusal (400/401/403/404/422) and a success=false that is not delivery_uncertain
# (keyed or unkeyed: an unkeyed answer is never read as uncertain) are definite verdicts; any other
# status, and delivery_uncertain, may have gone out.
_MAY_HAVE_GONE_OUT = (
    httpx.ReadTimeout,
    httpx.WriteTimeout,
    httpx.ReadError,
    httpx.RemoteProtocolError,
    httpx.WriteError,
    httpx.DecodingError,  # the body of an answer the router already acted on
)
# The answers that are a definite refusal of the endpoint (welcome_email_service's rule for the
# same endpoint); any other status (every 5xx, a proxy's 502/504) is uncertain: the upstream may
# have sent the mail before it dropped.
_REFUSED_STATUSES = frozenset({400, 401, 403, 404, 422})
_MAY_HAVE_PREFIX = "stale_sending: may_have_gone_out"
# payment_client sends carry a key deterministic per audit row: the router then takes its keyed,
# Brevo-only path (no Resend/Zoho fallback that could duplicate a request whose answer was lost) and
# says delivery_uncertain when Brevo's outcome is unknown. A retry of the same row reuses the key; a
# new row (a later legitimate send) gets a new one. Other email types stay unkeyed.
_PAYMENT_CLIENT_KEY_NAMESPACE = UUID("3b1f6c5e-7a42-5d0e-9a6c-2f4e8d1b7c93")
_KEYED_EMAIL_TYPES = frozenset({"payment_client"})


_RECONNECT_DELAY_S = 5  # seconds to wait before reconnecting after error
_CATCH_UP_MINUTES = 60  # how far back a new connection looks for the changes nobody heard
_CONNECT_TIMEOUT_S = 10  # asyncpg's own default is 60 s; a half-open connect is given up sooner
# Seconds before the keep-alive ping is treated as a dead connection. Trade-off: a slow but
# healthy DB (SELECT 1 > this) now forces a reconnect; the changes of that window are caught up.
_PING_TIMEOUT_S = 5
_CLOSE_TIMEOUT_S = 3  # seconds a graceful close may take on stop() before the socket is dropped
# Seconds stop() gives the changes already received to finish before it cancels the rest. The
# machines run with Fly's default kill_timeout (5 s: fly.toml sets one only inside
# [http_service], where it does not apply), so the listener stops first and keeps this short.
_DRAIN_TIMEOUT_S = 3
# Seconds the cancelled handlers get to unwind (a pool release can wait) before stop() returns.
_CANCEL_GRACE_S = 1
# The whole stop() (close, drain, grace) ends within this many seconds of its start, under Fly's
# default kill_timeout: a slow close shortens the drain, never the grace or the log line.
_STOP_DEADLINE_S = 4
# What the app's shutdown allows this stop(): its own deadline and a margin.
STOP_BUDGET_S = _STOP_DEADLINE_S + 1


def _practice_of(payload: str) -> Any:
    """The practice a notification names, for a log line; "?" when it cannot be read."""
    try:
        data = json.loads(payload)
    except (TypeError, ValueError):
        return "?"
    return data.get("practice_id", "?") if isinstance(data, dict) else "?"


@dataclass
class _PracticeTurn:
    """The queue of one practice's notifications: its lock and how many hold or wait for it."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    holders: int = 0


class PracticeStatusListener:
    """
    Manages a persistent asyncpg LISTEN connection and dispatches
    notifications to ProcessAutomationService.
    """

    def __init__(self, db_dsn: str, db_pool: asyncpg.Pool) -> None:
        self._db_dsn = db_dsn
        self._db_pool = db_pool
        self._conn: asyncpg.Connection | None = None
        self._running = False
        self._task: asyncio.Task | None = None
        self._handler_tasks: set[asyncio.Task] = set()
        self._practice_turns: dict[Any, _PracticeTurn] = {}
        self._accepting = True
        # Its waits for a connection (audit rows, activity log) are bounded too, 10 s each; what is left
        # unbounded there is statement time, which the pool's command_timeout (60 s) bounds.
        self._process_svc = ProcessAutomationService(_BoundedWaitPool(db_pool, sticky=False))

    # ── Public lifecycle ──────────────────────────────────────────────────

    async def start(self) -> None:
        """Start the background listener task."""
        if self._running:
            return
        self._running = True
        self._accepting = True
        self._task = asyncio.create_task(self._run_loop(), name="practice_status_listener")
        logger.info("✅ PracticeStatusListener started")

    async def stop(self) -> None:
        """Stop the listener and close the dedicated connection, then let the changes already
        received finish: they get _DRAIN_TIMEOUT_S, the ones still running after it are
        cancelled and their practices named in the log, so their emails can be checked by hand.
        """
        self._running = False
        deadline = asyncio.get_running_loop().time() + _STOP_DEADLINE_S
        try:
            if self._task and not self._task.done():
                self._task.cancel()
                try:
                    await self._task
                except asyncio.CancelledError:
                    logger.debug("practice_status_listener task cancelled during stop() — expected")
            await self._close_conn(graceful=True)
            # asyncpg hands a notification to its callback with call_soon: one turn of the loop
            # lets the ones it queued before the close create their tasks, so the drain sees them.
            await asyncio.sleep(0)
        finally:
            # Also when stop() is cancelled before here: what was received is still drained.
            self._accepting = False
            await self._drain_handlers(deadline)
        logger.info("✅ PracticeStatusListener stopped")

    async def _drain_handlers(self, deadline: float) -> None:
        """Wait for the handlers in flight, up to _DRAIN_TIMEOUT_S and no later than the stop's
        deadline less the grace, then cancel the rest.

        No new handler starts once the listener stops accepting, so the set is complete. If
        stop() is itself cancelled while waiting, the rest is cancelled all the same. The
        cancelled handlers are named in the log first, then get _CANCEL_GRACE_S to unwind: a
        stop cut short during the grace has already named them, and a handler whose unwinding
        outlasts the grace (a pool release that waits) finishes it after stop() returns.
        """
        pending = {task for task in self._handler_tasks if not task.done()}
        if not pending:
            return
        left = deadline - asyncio.get_running_loop().time() - _CANCEL_GRACE_S
        try:
            _, pending = await asyncio.wait(
                pending, timeout=max(0.0, min(float(_DRAIN_TIMEOUT_S), left))
            )
        finally:
            # A wait cut short leaves the snapshot taken before it: what finished meanwhile is
            # not named.
            pending = {task for task in pending if not task.done()}
            if pending:
                for task in pending:
                    task.cancel()
                logger.error(
                    "PracticeStatusListener stopped before %d change(s) were handled, their "
                    "emails may be missing (email_send_log shows what went out): %s",
                    len(pending),
                    ", ".join(sorted(task.get_name() for task in pending)),
                )
                await asyncio.wait(pending, timeout=_CANCEL_GRACE_S)

    # ── Internal loop ─────────────────────────────────────────────────────

    async def _run_loop(self) -> None:
        """Outer retry loop — re-connects on errors."""
        while self._running:
            try:
                await self._connect_and_listen()
            except asyncio.CancelledError:
                logger.debug("practice_status_listener retry loop cancelled — exiting cleanly")
                break
            except Exception as exc:
                logger.error(
                    "PracticeStatusListener error, reconnecting in %ss: %s at %s",
                    _RECONNECT_DELAY_S,
                    _read_error_class(exc),
                    error_location(exc),
                )
                # The connection is suspect: drop it without a network round-trip.
                await self._close_conn(graceful=False)
                if self._running:
                    await asyncio.sleep(_RECONNECT_DELAY_S)

    async def _connect_and_listen(self) -> None:
        """Open a dedicated connection, LISTEN, and block until cancelled."""
        self._conn = await asyncpg.connect(self._db_dsn, timeout=_CONNECT_TIMEOUT_S)
        await self._conn.add_listener("practice_changed", self._on_notification)
        logger.info("📡 Listening on PostgreSQL channel 'practice_changed'")
        # After LISTEN, so that no change falls between the two.
        task = asyncio.create_task(self._catch_up(), name="practice_changed: catch-up")
        self._handler_tasks.add(task)
        task.add_done_callback(self._handler_tasks.discard)

        # Keep the connection alive; the callback handles all work.
        while self._running:
            await asyncio.sleep(30)
            # Lightweight ping to detect dropped connections
            try:
                await self._conn.execute("SELECT 1", timeout=_PING_TIMEOUT_S)
            except Exception:
                raise  # triggers reconnect in _run_loop

    async def _catch_up(self) -> None:
        """Send the client's mails of the changes made while nobody listened.

        The trigger of the practices leaves a row of events_outbox beside each notification.
        Most of what is found here was handled live, by this machine or by another one:
        _send_logged sends only what email_send_log does not know.
        """
        _CATCHING_UP.set(True)
        try:
            async with _BoundedWaitPool(self._db_pool).acquire() as conn:
                changes = await conn.fetch(
                    "SELECT payload::text FROM events_outbox WHERE channel = 'practice_changed'"
                    " AND created_at > now() - make_interval(mins => $1) ORDER BY id",
                    _CATCH_UP_MINUTES,
                )
        except Exception as exc:
            logger.error(
                "practice_changed: the changes of the last %s minutes could not be read (%s): "
                "a client mail missed while the listener was down stays missing",
                _CATCH_UP_MINUTES,
                _read_error_class(exc),
            )
            return
        for done, change in enumerate(changes):
            if not self._accepting:
                logger.info("practice_changed: catch-up stopped at %s of %s", done, len(changes))
                return
            await self._handle_notification(change["payload"])
        logger.info("practice_changed: caught up with %s change(s)", len(changes))

    async def _close_conn(self, graceful: bool = False) -> None:
        """Drop the dedicated connection.

        On the error path (``graceful=False``) the socket is terminated synchronously: after a
        timed-out query asyncpg holds a cancel_waiter that only a server reply clears, so an
        UNLISTEN or close() on a half-open socket would wait forever. ``stop()`` asks for a
        graceful close, bounded by ``_CLOSE_TIMEOUT_S`` with terminate() as the fallback.
        """
        conn, self._conn = self._conn, None
        if conn is None or conn.is_closed():
            return
        if graceful:
            try:
                await asyncio.wait_for(self._graceful_close(conn), _CLOSE_TIMEOUT_S)
                return
            except Exception as exc:
                # UU PDP audit: cleanup failure must be visible so orphaned
                # PG listener connections can be correlated with retries.
                logger.warning(
                    "practice_status_listener.close_failed",
                    extra={"error_type": type(exc).__name__, "error": _read_error_class(exc)},
                )
        try:
            conn.terminate()
        except Exception as exc:
            logger.warning(
                "practice_status_listener.terminate_failed",
                extra={"error_type": type(exc).__name__, "error": _read_error_class(exc)},
            )

    async def _graceful_close(self, conn: asyncpg.Connection) -> None:
        await conn.remove_listener("practice_changed", self._on_notification)
        await conn.close()

    # ── Notification callback ─────────────────────────────────────────────

    def _on_notification(
        self,
        connection: asyncpg.Connection,
        pid: int,
        channel: str,
        payload: str,
    ) -> None:
        """
        asyncpg calls this synchronously on the event loop; dispatch async work
        via a tracked task so we never block the LISTEN connection, and keep a
        strong reference so the handler cannot be garbage-collected mid-flight.
        """
        if not self._accepting:
            logger.error(
                "practice_changed: practice=%s arrived while the listener was stopping, not "
                "handled; its emails may be missing (email_send_log shows what went out)",
                id_for_log(_practice_of(payload)),
            )
            return
        task = asyncio.get_running_loop().create_task(
            self._handle_notification(payload), name="practice_changed"
        )
        self._handler_tasks.add(task)
        task.add_done_callback(self._handler_tasks.discard)

    async def _handle_notification(self, payload: str) -> None:
        """Parse payload and dispatch to the right handler.

        A practice's notifications are handled one at a time, in the order Postgres delivered
        them: the start a link answered Yes makes reads whether the payment emails already went
        out (owner 2026-12-06), so an earlier change's emails are on record before it reads.
        """
        try:
            data: dict[str, Any] = json.loads(payload)
        except json.JSONDecodeError:
            logger.warning("practice_changed: invalid JSON payload (%d characters)", len(payload))
            return

        practice_id = data.get("practice_id")
        try:
            hash(practice_id)
        except TypeError:
            logger.warning(
                "practice_changed: payload dropped, its practice_id is a %s, not an id",
                type(practice_id).__name__,
            )
            return
        current = asyncio.current_task()
        if current is not None:
            current.set_name(f"practice_changed: practice={practice_id}")
        async with self._practice_turn(practice_id):
            await self._dispatch(data, payload)

    @contextlib.asynccontextmanager
    async def _practice_turn(self, practice_id: Any) -> AsyncIterator[None]:
        """Wait for the notifications of this practice delivered before this one (FIFO)."""
        turn = self._practice_turns.get(practice_id)
        if turn is None:
            turn = self._practice_turns[practice_id] = _PracticeTurn()
        turn.holders += 1
        try:
            async with turn.lock:
                yield
        finally:
            turn.holders -= 1
            if turn.holders == 0:
                del self._practice_turns[practice_id]

    async def _dispatch(self, data: dict[str, Any], payload: str) -> None:
        """Run the handlers one notification asks for, in its practice's turn."""
        deadline = asyncio.get_running_loop().time() + _READ_BUDGET_S
        token = _READS.set(_Reads(deadline, ts=data.get("ts")))
        try:
            await self._dispatch_reads_then_sends(data, payload)
        except _ReadsStalled:
            return  # already told in the log; the case's later changes go on
        finally:
            _READS.reset(token)

    async def _dispatch_reads_then_sends(self, data: dict[str, Any], payload: str) -> None:
        practice_id: int = data.get("practice_id")
        old_status: str | None = data.get("old_status")
        new_status: str | None = data.get("new_status")
        old_payment: str | None = data.get("old_payment")
        new_payment: str | None = data.get("new_payment")

        logger.info(
            "practice_changed: practice=%s status=%s→%s payment=%s→%s",
            practice_id,
            old_status,
            new_status,
            old_payment,
            new_payment,
        )

        if (
            data.get("issued_visa_silent") is True
            and new_status == "completed"
            and old_payment == new_payment
        ):
            return

        payment_in = old_payment != "paid" and new_payment == "paid"
        milestone = old_status != new_status and new_status in _CLIENT_NOTIFY_STATUSES
        if new_status == "on_process" and _CATCHING_UP.get():
            milestone = False  # the mails of a start have their own sender: not caught up
        if (payment_in or milestone) and await self._recorded_without_notifications(
            practice_id, payload
        ):
            logger.info(
                "practice_changed: practice=%s recorded without notifications (historical or undone)",
                practice_id,
            )
            return

        # ── M4: payment_status → 'paid' ───────────────────────────────────
        # Asya changes payment_status to 'paid' (and separately moves status
        # to 'on_process'). We fire on the payment transition specifically so
        # the payment-confirmation email is decoupled from the process-start email.
        # A link the accountant answered Yes starts a waiting case without moving its payment
        # (recorded before, with no email): its start sends the same emails, as a live
        # confirmation's start does (owner 2026-12-06).
        payment = payment_in or (
            old_status == "sending_invoice"
            and new_status == "on_process"
            and old_payment == new_payment == "paid"
            and await self._linked_with_emails(practice_id, payload)
        )
        if payment or milestone:
            # Every read of the change, for both handlers, before the first send: the sends then
            # cannot spend the reads' budget, and "no email was sent" is true when it runs out.
            await self._prefetch(practice_id, new_status, payment, milestone)
        if (payment or milestone) and _CATCHING_UP.get():
            # Only what is still true: a payment undone or a case moved on tells nothing now.
            practice = (await self._case(practice_id))[0] or {}
            payment = payment and practice.get("payment_status") == "paid"
            milestone = milestone and practice.get("status") == new_status
        if payment:
            await self._on_payment_received(practice_id, data)

        # ── M5: status milestone transitions ─────────────────────────────
        if milestone:
            await self._on_status_changed(practice_id, new_status, data)

    async def _prefetch(
        self, practice_id: Any, new_status: str | None, payment: bool, milestone: bool
    ) -> None:
        reads = _READS.get()
        if reads is None:
            return
        on_process = milestone and new_status == "on_process"
        if payment or (milestone and not on_process):
            reads.case = await self._read(practice_id, self._fetch_case(practice_id))
        if payment:
            reads.told = await self._client_told(practice_id, *reads.case)
        if on_process:
            reads.start = await self._read(practice_id, self._fetch_start(practice_id))
        if milestone and new_status == "completed":
            reads.wording = await self._read(practice_id, self._completion_wording(practice_id))

    async def _client_told(
        self, practice_id: Any, practice_data: dict | None, client_data: dict | None
    ) -> bool:
        """Whether the client already got this payment email today: the payment was recorded,
        undone and recorded again."""
        email = (client_data or {}).get("email")
        if not practice_data or not email or hidden_from_client(practice_data):
            return False
        return await self._read(
            practice_id,
            client_told_today(
                self._db_pool, practice_id, email, _payment_client_subject(practice_data)
            ),
        )

    async def _fetch_start(self, practice_id: int) -> tuple[dict | None, dict | None]:
        return await _fetch_practice_with_client(
            _BoundedWaitPool(self._db_pool, sticky=False), practice_id
        )

    async def _bounded(self, awaitable: Any) -> Any:
        """Run one read inside the change's budget (a TimeoutError when it is spent)."""
        reads = _READS.get()
        if reads is not None:
            deadline = reads.deadline
        else:
            deadline = asyncio.get_running_loop().time() + _READ_BUDGET_S
        async with asyncio.timeout_at(deadline):
            return await awaitable

    async def _read(self, practice_id: Any, awaitable: Any) -> Any:
        """A read of a handler: when the budget runs out nothing is sent for the change."""
        try:
            return await self._bounded(awaitable)
        except TimeoutError as exc:
            logger.error(
                "practice_changed: practice=%s its reads did not finish (the %ss budget of the "
                "change ran out, or one wait of %ss for a pool connection gave up): NO email was "
                "sent for this change and its emails must be checked by hand "
                "(email_send_log shows what went out)",
                practice_id,
                _READ_BUDGET_S,
                _AUDIT_WAIT_S,
            )
            raise _ReadsStalled from exc
        except Exception as exc:
            # CancelledError is a BaseException: it passes, as a stop() cancelling the handler must.
            logger.error(
                "practice_changed: practice=%s a read failed (%s): NO email was sent for this "
                "change and its emails must be checked by hand (email_send_log shows what went "
                "out)",
                practice_id,
                _read_error_class(exc),
            )
            raise _ReadsStalled from exc

    async def _case(self, practice_id: Any) -> tuple[dict | None, dict | None]:
        reads = _READS.get()
        if reads is not None and reads.case is not None:
            return reads.case
        return await self._read(practice_id, self._fetch_case(practice_id))

    async def _recorded_without_notifications(self, practice_id: int, payload: str) -> bool:
        """True when a historical confirmation or an undo (owner rule b) made this change: nobody
        is notified.

        The payload is read again with its numbers as text, so the trigger's `ts` keeps its
        microseconds. A historical confirmation moves the payment and never the practice's status
        (only a live one paid in full starts a case), and an undo that gives a case back its
        `paid` moves the payment only (it moves the status only when it un-starts a case, and
        then the payment leaves `paid`), so a change of status, or a change that leaves the
        payment where it was, is ordinary. If the
        answer cannot be read, nothing is sent: an email about an old payment cannot be taken
        back, a missing one can be sent by hand.
        """
        change = json.loads(payload, parse_float=str, parse_int=str)
        if change.get("old_status") != change.get("new_status"):
            return False
        if change.get("old_payment") == change.get("new_payment"):
            return False
        try:
            return await self._bounded(
                recorded_without_notifications(
                    self._db_pool,
                    practice_id,
                    change.get("ts"),
                    change.get("old_payment"),
                    change.get("new_payment"),
                )
            )
        except Exception as exc:
            logger.error(
                "practice_changed: practice=%s notifications withheld, could not tell whether "
                "the change was historical: %s",
                practice_id,
                _read_error_class(exc),
            )
            return True

    async def _linked_with_emails(self, practice_id: int, payload: str) -> bool:
        """True when a link the accountant answered Yes made this start (LINK_EMAILS_NOTE) and no
        payment email went out for the case since (the earlier changes of the practice were
        handled before this one, their emails on record).

        The payload is read again with its numbers as text, as _recorded_without_notifications
        reads it. If the answer cannot be read, nothing is sent: the emails can be sent by hand,
        an email sent twice cannot be taken back.
        """
        change = json.loads(payload, parse_float=str, parse_int=str)
        try:
            return await self._bounded(
                linked_with_emails(self._db_pool, practice_id, change.get("ts"))
            )
        except Exception as exc:
            logger.error(
                "practice_changed: practice=%s payment emails withheld, could not tell whether "
                "a link asked for them: %s",
                practice_id,
                _read_error_class(exc),
            )
            return False

    # ── M4 handler ────────────────────────────────────────────────────────

    async def _on_payment_received(self, practice_id: int, data: dict) -> None:
        """
        M4 — Payment confirmed by Asya.

        Sends:
          1. Client: payment receipt + "we're starting soon"
          2. Team member (assigned_to): payment in, start working
        """
        assigned_to = team_contact(data) or ACCOUNTING_EMAIL
        try:
            await self._send_payment_emails(practice_id, triggered_by=assigned_to)
        except _ReadsStalled:
            raise
        except (httpx.HTTPError, asyncpg.PostgresError, ValueError) as exc:
            logger.error(
                "M4 payment email failed for practice %s: %s", practice_id, _read_error_class(exc)
            )
        except Exception as exc:
            logger.error(
                "M4 payment email unexpected error for practice %s: %s at %s",
                id_for_log(practice_id),
                _read_error_class(exc),
                error_location(exc),
            )

    async def _told_in_this_change(
        self, practice_id: int, practice_data: dict, client_data: dict
    ) -> bool:
        reads = _READS.get()
        if reads is not None and reads.told is not None:
            return reads.told
        return await self._client_told(practice_id, practice_data, client_data)

    async def _fetch_case(self, practice_id: int) -> tuple[dict | None, dict | None]:
        """The practice and its client: the reads of a change, none of its sends."""
        practice_data = await self._process_svc._fetch_practice_data(practice_id)
        if not practice_data:
            return None, None
        return practice_data, await self._process_svc._fetch_client_data(practice_data["client_id"])

    async def _send_payment_emails(self, practice_id: int, triggered_by: str) -> None:
        """Fetch practice + client data, send payment confirmation emails."""
        practice_data, client_data = await self._case(practice_id)
        if not practice_data:
            logger.error("M4: practice %s not found", practice_id)
            return

        if not client_data:
            logger.error(f"M4: client {practice_data['client_id']} not found")
            return

        # the key is present with NULL for a practice with no type: fall back, never escape None
        practice_type = _practice_type_of(practice_data)
        client_name = client_data["full_name"]
        client_email = client_data.get("email")
        team_member_email = team_address(practice_data)

        # ── Email 1: Client — payment received ──────────────────────────
        if client_email and hidden_from_client(practice_data):
            # Hidden from the client (client_visible = false): nothing is sent or logged
            # as sent, and nothing is retried; the team mail below still goes.
            logger.info("M4: client payment email skipped for practice %s: hidden", practice_id)
        elif client_email and await self._told_in_this_change(
            practice_id, practice_data, client_data
        ):
            logger.info(
                "M4: client payment email skipped for practice %s: the same email went out, or may "
                "have, in the last 24 hours",
                id_for_log(practice_id),
            )
        elif client_email:
            subject = _payment_client_subject(practice_data)
            body = f"""Hi {client_name},

Great news — we've received your payment! 🎉

Your {practice_type} is now officially confirmed and our team is getting ready to start.

What happens next:
• We'll keep you posted by email as your process moves forward
• You can track your progress anytime at https://my.balizero.com
• Your advisor ({team_member_email or "our team"}) will reach out on WhatsApp shortly

Thank you for your trust — we'll take it from here!

Warmly,
Zantara — Bali Zero Team

---
📧 {ACCOUNTING_EMAIL} | 🌐 www.balizero.com | 📱 WhatsApp: {settings.CLIENT_CONTACT_WHATSAPP}
"""
            try:
                sent = await self._send_logged(
                    "payment_client",
                    practice_id,
                    practice_data.get("client_id"),
                    client_email,
                    subject,
                    body,
                    cc=team_member_email
                    if team_member_email and team_member_email != client_email
                    else None,
                    include_logo=True,
                )
                if sent:
                    logger.info(
                        "M4: payment confirmation sent to client %s",
                        redact_identifier_for_log(client_email),
                    )
            except Exception as exc:
                logger.error(
                    "M4: failed to email client %s: %s",
                    redact_identifier_for_log(client_email),
                    _read_error_class(exc),
                )

        # ── Email 2: Team member — with Asya in CC ───────────────────────
        if _CATCHING_UP.get():
            return
        if team_member_email:
            subject = f"[PAYMENT IN] ✅ {client_name} — {practice_type} — Proceed Now"
            # the subject is plain text; everything else is HTML, so a name is escaped here
            safe_client, safe_service, safe_amount = map(
                html.escape,
                (client_name, practice_type, str(practice_data.get("quoted_price", "see CRM"))),
            )
            body = team_email_html(
                title=f"💰 Payment In — {safe_client}",
                intro=(
                    "Asya has verified the payment for this practice. You're clear to start! "
                    f"Any billing questions → <a href='mailto:{ACCOUNTING_EMAIL}' "
                    f"style='color:#1F2937;'>{ACCOUNTING_EMAIL}</a>"
                ),
                meta_rows=[
                    ("Client", safe_client),
                    ("Service", safe_service),
                    ("Practice ID", f"#{practice_id}"),
                    ("Amount", safe_amount),
                ],
                body_html=(
                    "<b>Next steps:</b>"
                    "<ol style='margin:6px 0 4px 18px;padding:0;'>"
                    "<li>Review documents in the CRM</li>"
                    "<li>Contact the client on WhatsApp to introduce yourself</li>"
                    "<li>Begin application preparation</li>"
                    "</ol>"
                ),
                cta_label="Open practice in CRM",
                cta_url=f"https://kita.balizero.com/process/{practice_id}",
                signature="Zantara CRM",
            )
            try:
                # Use internal /send-email endpoint: handles Zoho/Brevo routing + CC support
                await self._send_logged(
                    "payment_team",
                    practice_id,
                    practice_data.get("client_id"),
                    team_member_email,
                    subject,
                    body,
                    cc=ACCOUNTING_EMAIL,
                    prebuilt_html=True,
                )
                logger.info(
                    "M4: team notification sent to %s (CC: asya)",
                    redact_identifier_for_log(team_member_email),
                )
            except Exception as exc:
                logger.error(
                    "M4: failed to email team member %s: %s",
                    redact_identifier_for_log(team_member_email),
                    _read_error_class(exc),
                )
        else:
            logger.warning("M4: no team address for practice %s: team mail skipped", practice_id)

    # ── M5 handler ────────────────────────────────────────────────────────

    async def _on_status_changed(
        self,
        practice_id: int,
        new_status: str,
        data: dict,
    ) -> None:
        """
        M5 — Practice status milestone reached.

        Routes to the correct ProcessAutomationService method based on new_status.
        'on_process' reuses the existing trigger_on_process_start() — no duplication.
        """
        assigned_to = data.get("assigned_to") or "system"
        try:
            if new_status == "on_process":
                # A separate Accounting start never sends mail. Use the committed event,
                # even if another transaction has since undone the payment. A link that
                # explicitly asked for payment emails has already gone through M4 above.
                if (
                    data.get("old_status") == "sending_invoice"
                    and data.get("old_payment") == data.get("new_payment") == "paid"
                ):
                    await _log_activity(
                        self._db_pool,
                        practice_id,
                        assigned_to,
                        "process_started",
                        "Process started - no start emails (payment was already recorded)",
                    )
                    return
                # Existing method already handles client + team emails for this milestone
                # Its reads run here under the budget; the service only sends and logs.
                reads = _READS.get()
                prefetched = (
                    reads.start
                    if reads is not None and reads.start is not None
                    else await self._read(practice_id, self._fetch_start(practice_id))
                )
                await self._process_svc.trigger_on_process_start(
                    practice_id=practice_id,
                    triggered_by=assigned_to,
                    prefetched=prefetched,
                )
            else:
                # Other milestones: submitted, approved, completed
                await self._send_milestone_email(practice_id, new_status, assigned_to)
        except _ReadsStalled:
            raise
        except (httpx.HTTPError, asyncpg.PostgresError, ValueError) as exc:
            logger.error(
                "M5: status milestone handler failed for practice %s new_status=%s: %s",
                id_for_log(practice_id),
                choice_for_log(new_status, _KNOWN_STATUSES),
                _read_error_class(exc),
            )
        except Exception as exc:
            logger.error(
                "M5: status milestone handler unexpected error for practice %s new_status=%s: "
                "%s at %s",
                id_for_log(practice_id),
                choice_for_log(new_status, _KNOWN_STATUSES),
                _read_error_class(exc),
                error_location(exc),
            )

    async def _send_milestone_email(
        self,
        practice_id: int,
        status: str,
        triggered_by: str,
    ) -> None:
        """Send client-facing milestone update for submitted/approved/completed."""
        practice_data, client_data = await self._case(practice_id)
        if not practice_data or not client_data or not client_data.get("email"):
            return
        if hidden_from_client(practice_data):
            logger.info(
                "M5: milestone '%s' email skipped for practice %s: hidden", status, practice_id
            )
            # The client mail carried a CC to the assigned member, so the team is told on its
            # own. Completed is told by CompletedProcessService (team_recipient), one mail.
            if status != "completed" and not _CATCHING_UP.get():
                await self._send_hidden_milestone_team_notice(
                    practice_id, status, practice_data, client_data
                )
            return

        client_name = client_data["full_name"]
        client_email = client_data["email"]
        practice_type = practice_data.get("practice_type_name", "your application")
        team_member_email = practice_data.get("assigned_to")

        wording = LEGACY
        if status == "completed":
            reads = _READS.get()
            wording = (
                reads.wording
                if reads is not None and reads.wording is not None
                else await self._read(practice_id, self._completion_wording(practice_id))
            )
        subject, body = _milestone_content(client_name, practice_type, practice_id, status, wording)

        try:
            sent = await self._send_logged(
                _MILESTONE_EMAIL_TYPES.get(status, f"status_{status}_client"),
                practice_id,
                practice_data.get("client_id"),
                client_email,
                subject,
                body,
                cc=team_member_email
                if team_member_email and team_member_email != client_email
                else None,
                include_logo=True,
            )
            if sent:
                logger.info(
                    "M5: milestone '%s' email sent to %s (practice %s)",
                    status,
                    redact_identifier_for_log(client_email),
                    practice_id,
                )
        except Exception as exc:
            logger.error(
                "M5: milestone email failed for %s: %s",
                redact_identifier_for_log(client_email),
                _read_error_class(exc),
            )

    async def _send_hidden_milestone_team_notice(
        self,
        practice_id: int,
        status: str,
        practice_data: dict,
        client_data: dict,
    ) -> None:
        """Tell the team of a milestone the client was NOT told about (hidden practice)."""
        team_member_email = team_address(practice_data)
        client_name = html.escape(client_data["full_name"])
        service = html.escape(practice_data.get("practice_type_name") or "your application")
        label = status.replace("_", " ").title()
        subject = f"[TEAM] {label} - {client_data['full_name']} - client not notified"
        body = team_email_html(
            title=f"{label} - {client_name}",
            intro=(
                "This practice reached the milestone above. The client was NOT notified because "
                "the practice is hidden from the client portal. Tell the client yourself if "
                "needed, or make the practice visible."
            ),
            meta_rows=[
                ("Client", client_name),
                ("Service", service),
                ("Practice ID", f"#{practice_id}"),
                ("Status", label),
            ],
            body_html="",
            cta_label="Open practice in CRM",
            cta_url=f"https://kita.balizero.com/process/{practice_id}",
            signature="Zantara CRM",
        )
        try:
            await self._send_logged(
                HIDDEN_MILESTONE_TEAM_EMAIL_TYPE,
                practice_id,
                practice_data.get("client_id"),
                team_member_email,
                subject,
                body,
                prebuilt_html=True,
            )
        except Exception as exc:
            logger.error(
                "M5: hidden-milestone team notice failed for %s: %s",
                redact_identifier_for_log(team_member_email),
                _read_error_class(exc),
            )

    async def _completion_wording(self, practice_id: int) -> str:
        """full/legacy keep the old text; any failure says less, never "fully complete"."""
        try:
            async with self._db_pool.acquire(timeout=_READ_BUDGET_S) as conn:
                return wording_of(await documents_pending(conn, practice_id))
        except TimeoutError:
            raise  # the budget (or the wait for a connection) ran out: _read stops the change
        except Exception as exc:
            logger.warning(
                "M5: completion wording failed for practice %s: %s",
                practice_id,
                _read_error_class(exc),
            )
            return NEUTRAL

    async def _send_logged(
        self,
        email_type: str,
        practice_id: int,
        client_id: int | None,
        to_email: str,
        subject: str,
        body: str,
        **send_kwargs: Any,
    ) -> bool:
        """Send through the internal API and audit the attempt in ``email_send_log``. False when
        the client already has this mail, or may have it: nothing is sent.

        Same contract as the other CRM senders: a 'sending' row first, then 'sent' or
        'failed' (a failure shows in the rag log and in /api/admin/email-health; nobody is paged,
        Telegram is retired) and the error is
        re-raised so the caller's own handling is unchanged. The audit never gates the send,
        except for the payment emails: with no audit row a payment email that went out could never
        be seen as told, so it is withheld and the accountant sends it by hand.
        """
        mail = {
            "email_type": email_type,
            "to_email": to_email,
            "subject": subject,
            "practice_id": practice_id,
            "client_id": client_id,
        }
        ts = getattr(_READS.get(), "ts", None)
        catching_up = _CATCHING_UP.get()
        row_id = None
        if email_type in _ONCE_EMAIL_TYPES and (catching_up or ts):
            try:
                row_id = await claim_email_once(
                    _BoundedWaitPool(self._db_pool),
                    **mail,
                    since=None if catching_up else float(ts),
                )
            except Exception as exc:
                if catching_up:
                    logger.error(
                        "practice_changed: practice=%s the %s mail missed while the listener was "
                        "down was NOT sent, could not tell whether the client has it: %s",
                        practice_id,
                        email_type,
                        _read_error_class(exc),
                    )
                    return False
                logger.warning(
                    "practice_changed: practice=%s the %s mail goes out without its claim: %s",
                    practice_id,
                    email_type,
                    _read_error_class(exc),
                )
            else:
                if row_id is None:
                    logger.info(
                        "practice_changed: practice=%s the %s mail is on record already: not sent",
                        practice_id,
                        email_type,
                    )
                    return False
        if row_id is None:
            row_id = await log_email_attempt(_BoundedWaitPool(self._db_pool), **mail)
        if row_id is None and email_type in _PAYMENT_EMAIL_TYPES:
            logger.error(
                "M4: the audit insert failed for practice %s: the %s payment email was NOT sent "
                "and must be sent by hand",
                practice_id,
                email_type,
            )
            raise PaymentEmailNotAudited(
                f"payment email not sent for practice {practice_id}: no audit row"
            )
        if email_type in _KEYED_EMAIL_TYPES and row_id is not None:
            send_kwargs["idempotency_key"] = str(
                uuid5(_PAYMENT_CLIENT_KEY_NAMESPACE, f"{email_type}:{row_id}")
            )
        try:
            provider = await self._send_via_internal_api(to_email, subject, body, **send_kwargs)
        except Exception as exc:
            # The stored text never echoes the recipient: provider errors often do.
            uncertain = isinstance(exc, EmailNotDelivered) and exc.delivery_uncertain
            if (
                isinstance(exc, _MAY_HAVE_GONE_OUT)
                or uncertain
                or (
                    isinstance(exc, httpx.HTTPStatusError)
                    and exc.response.status_code not in _REFUSED_STATUSES
                )
            ):
                # The same 'stale_sending:' text the stale monitor writes for a row left
                # 'sending': the told predicate counts it and a payment_client row is never
                # retried. The row also shows in the email-health pending failures and the caller
                # logs the class (nobody is paged: Telegram is retired). Stored: the class, the
                # status of an HTTP answer and the word delivery_uncertain; never the body.
                err = f"{_MAY_HAVE_PREFIX}: {type(exc).__name__}"
                if isinstance(exc, httpx.HTTPStatusError):
                    err += f" status={exc.response.status_code}"
                elif uncertain:
                    err += " delivery_uncertain"
            else:
                err = _bounded_scrub(format_send_error(exc), 400)
            await self._record_result(
                row_id, practice_id, email_type, status="failed", provider=None, error_message=err
            )
            notify_email_failure_critical(
                email_type=email_type,
                to_email=to_email,
                subject=subject,
                practice_id=practice_id,
                error=err,
            )
            raise
        await self._record_result(
            row_id,
            practice_id,
            email_type,
            status="sent",
            provider=provider if provider in _AUDIT_PROVIDERS else None,
        )
        if catching_up:
            logger.info(
                "practice_changed: practice=%s the %s mail missed while the listener was down "
                "went out now",
                practice_id,
                email_type,
            )
        return True

    async def _record_result(
        self, row_id: int | None, practice_id: int, email_type: str, **result: Any
    ) -> None:
        """The result update, its waits for a connection bounded. When one times out nothing is
        written (the pool is sticky) and the row stays 'sending' (counted as told, and the stale
        monitor settles it): said in the log, never retried."""
        pool = _BoundedWaitPool(self._db_pool)
        await record_email_result(pool, row_id, **result)
        if pool.waited_out:
            went = "went out" if result.get("status") == "sent" else "was NOT delivered"
            logger.error(
                "practice_changed: practice=%s the %s email %s but its audit row %s could not be "
                "updated (no pool connection in %ss): the row stays 'sending', check it by hand",
                practice_id,
                email_type,
                went,
                row_id,
                _AUDIT_WAIT_S,
            )

    async def _send_via_internal_api(
        self,
        to_email: str,
        subject: str,
        body: str,
        cc: str | None = None,
        bcc: str | None = None,
        include_logo: bool = False,
        prebuilt_html: bool = False,
        idempotency_key: str | None = None,
    ) -> str | None:
        """
        Send email via the internal /api/notifications/send-email endpoint.

        Returns the provider the endpoint reports having used ("brevo", "zoho", ...) or None
        when it does not say. Raises :class:`EmailNotDelivered` when the endpoint answers 200
        with ``success=false`` (every provider failed, or delivery is uncertain): HTTP 200 alone
        is not a delivery.

        This endpoint handles Zoho SMTP vs Brevo routing automatically
        (intra-domain @balizero.com → Zoho, external → Brevo) and supports CC/BCC.
        """
        if prebuilt_html:
            html_body = body
        else:
            # the body is plain text with names in it: escape once, then turn newlines to <br>
            html_body = html.escape(body, quote=False).replace("\n", "<br>")
            if include_logo:
                html_body = f"{logo_header_html()}{html_body}"
        payload: dict[str, Any] = {
            "to": to_email,
            "subject": subject,
            "body": html_body,
        }
        if cc:
            payload["cc"] = cc
        if bcc:
            payload["bcc"] = bcc
        if idempotency_key:
            payload["idempotency_key"] = idempotency_key

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                _EMAIL_API_URL,
                headers={"X-API-Key": _EMAIL_API_KEY},
                json=payload,
            )
            response.raise_for_status()
        try:
            answer = response.json()
        except Exception:
            return None
        if not isinstance(answer, dict):
            return None
        message = str(answer.get("message") or "")
        if answer.get("success") is False:
            raise EmailNotDelivered(
                _bounded_scrub(message, 200) or "send endpoint reported failure",
                # only the keyed path says it; an unkeyed answer is never read as uncertain
                delivery_uncertain=bool(idempotency_key)
                and answer.get("delivery_uncertain") is True,
            )
        found = _PROVIDER_IN_MESSAGE.search(message)
        return found.group(1).lower() if found else None


# ── Email copy for status milestones ──────────────────────────────────────────


def _milestone_content(
    client_name: str,
    practice_type: str,
    practice_id: int,
    status: str,
    wording: str = LEGACY,
) -> tuple[str, str]:
    """Return (subject, plain-text body) for a given status milestone.

    ``wording`` only matters for "completed": partial/neutral claim no finished documents.
    """

    portal_url = "https://my.balizero.com"

    if status == "submitted":
        subject = f"[CLIENT] 📤 Update: Your {practice_type} Has Been Submitted!"
        body = f"""Hi {client_name},

Exciting update — we've officially submitted your {practice_type} application to the relevant authorities! 🎉

What to expect now:
• The government will review your application (timing varies by service type)
• We'll monitor progress daily and follow up proactively
• You'll hear from us the moment there's any news

You can check your case status anytime:
{portal_url}

Hang tight — we're on it!

Warmly,
Zantara — Bali Zero Team
"""

    elif status == "approved":
        subject = f"[CLIENT] 🎉 APPROVED! Your {practice_type} is Ready!"
        body = f"""Hi {client_name},

WE DID IT! 🎊

Your {practice_type} has been APPROVED by the authorities!

Next steps:
• Our team will prepare your documents for delivery
• You'll receive your documents shortly (we'll confirm the handover details separately)
• If applicable, we'll also update your records in our system

View your case: {portal_url}

Thank you for choosing Bali Zero. Congratulations! 🥂

Warmly,
Zantara — Bali Zero Team
"""

    elif status == "completed" and wording == PARTIAL:
        subject = f"[CLIENT] Your {practice_type}: first documents delivered"
        body = f"""Hi {client_name},

The first final documents of your {practice_type} are ready in your portal ({portal_url}). The remaining documents will follow; we add them to your portal as soon as they are issued.

Warmly,
Zantara — Bali Zero Team
"""

    elif status == "completed" and wording == NEUTRAL:
        subject = f"[CLIENT] Completed: Your {practice_type}"
        body = f"""Hi {client_name},

Your {practice_type} process is complete. Your advisor will be in touch shortly about the handover.

Warmly,
Zantara — Bali Zero Team
"""

    elif status == "completed":
        subject = f"[CLIENT] ✅ Completed: Your {practice_type} Documents Are Ready"
        body = f"""Hi {client_name},

Your {practice_type} process is now fully complete — your documents are ready! ✅

Your advisor will be in touch shortly to arrange the handover.

For your records, you can always access your case history at:
{portal_url}

It's been a pleasure working with you. If you ever need anything else — visas, company setup, tax assistance — we're always here.

Thank you for trusting Bali Zero!

Warmly,
Zantara — Bali Zero Team

P.S. We'd love to hear about your experience — feel free to leave us a review! ⭐
"""

    else:
        subject = f"[CLIENT] Update on Your {practice_type} (Practice #{practice_id})"
        body = f"""Hi {client_name},

There's been an update on your {practice_type} — status is now: {status}.

Check your portal for details: {portal_url}

The Bali Zero Team
"""

    return subject, body
