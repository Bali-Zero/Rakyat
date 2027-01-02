"""
Light API process entrypoint — CRUD, auth, webhooks, admin.

Process group: 'api' (shared-cpu-1x, 1GB RAM)
Routers: light routers (no RAG/ML dependencies)
Startup: <5s (DB + Redis only, skips SearchService + ZantaraAIClient)

Run via: uvicorn backend.app.main_api:app --host 0.0.0.0 --port 8080
"""

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import FastAPI

from backend.app.setup.sentry_config import init_sentry

init_sentry()

logger = logging.getLogger("zantara.backend")


def _wa_outbox_scheduler_enabled() -> bool:
    return os.getenv("WA_OUTBOX_SCHEDULER_ENABLED", "true").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }


def _wa_outbox_worker_count() -> int:
    """How many concurrent scheduler loops to spawn (P9, spec zantara-wa-spec-v2
    D2.5). K parallelism only ships AFTER the P2-P6 correctness fixes — the
    per-thread advisory lock in wa_outbox_worker.py is what makes >1 worker
    safe (two workers can now claim different rows without ever concurrently
    processing the same thread). Default 2. Any non-integer or non-positive
    value falls back to the default rather than crashing startup.
    """
    raw = os.getenv("WA_OUTBOX_WORKERS", "2")
    try:
        count = int(raw)
    except ValueError:
        logger.warning("WA_OUTBOX_WORKERS=%r is not an int — defaulting to 2", raw)
        return 2
    if count < 1:
        logger.warning("WA_OUTBOX_WORKERS=%d is not positive — defaulting to 2", count)
        return 2
    return count


def _make_wa_bot_generate(app: FastAPI):
    """Build the bot_generate_fn for the wa_outbox scheduler.

    v1.1 (Option B): wires the RAG orchestrator so the Meta-inbox bot actually
    auto-replies. Gated behind the WA_INBOX_BOT_AUTOREPLY flag inside
    generate_bot_reply — when off, it raises and the worker marks the row
    failed/retry (never a wrong send), preserving v1 behaviour by default.

    The pool is bound here via closure because process_outbox_once passes only
    the thread row to bot_generate_fn.
    """
    from backend.services.integrations.wa_inbox_bot import generate_bot_reply

    async def _bot_generate(thread: object) -> str:
        return await generate_bot_reply(app.state.db_pool, thread)

    return _bot_generate


async def _run_wa_outbox_scheduler(app: FastAPI, worker_id: int = 0) -> None:
    """Drain the wa_outbox send-queue by calling process_outbox_once in a loop.

    P9 (spec zantara-wa-spec-v2 D2.5): as of the F1a concurrency pass, up to
    WA_OUTBOX_WORKERS (default 2) instances of this loop run concurrently on
    the 'api' process group — safe because wa_outbox_worker.process_outbox_once
    now holds a per-thread advisory lock across the whole claim→send lifetime
    (P3), so two workers can never process the same thread simultaneously even
    when they claim different rows. Each worker has its own local wakeup.
    A committed webhook can interrupt an idle wait. Polling remains the
    fallback for other processes, recovery and retries. Per-tick exceptions
    are logged and the loop continues after a backoff.
    """
    from backend.services.integrations.wa_outbox_worker import process_outbox_once
    from backend.services.integrations.whatsapp_service import whatsapp_service

    interval = float(os.getenv("WA_OUTBOX_POLL_SECONDS", "3"))
    pool = app.state.db_pool
    wakeups = getattr(app.state, "_wa_outbox_wakeups", ())
    wakeup = wakeups[worker_id] if wakeups else None
    bot_generate_fn = _make_wa_bot_generate(app)
    logger.info("✅ WA outbox scheduler started (worker=%d poll=%ss)", worker_id, interval)
    while True:
        try:
            # Clear before polling so an enqueue during the query is visible
            # even when the query returns an empty queue.
            if wakeup is not None:
                wakeup.clear()
            status = await process_outbox_once(pool, whatsapp_service, bot_generate_fn)
            if status == "idle" and wakeup is not None:
                try:
                    async with asyncio.timeout(interval):
                        await wakeup.wait()
                except TimeoutError:
                    pass
                continue
            # Drain fast while sending, but always yield the loop (sleep(0)
            # would not starve asyncio, but a tiny throttle is safer under a
            # full queue per panel 2026-06-04). Back off fully when idle.
            await asyncio.sleep(0.1 if status == "sent" else interval)
        except asyncio.CancelledError:
            logger.info("🛑 WA outbox scheduler cancelled (worker=%d)", worker_id)
            raise
        except Exception:
            logger.exception("WA outbox scheduler tick failed (worker=%d); backing off", worker_id)
            await asyncio.sleep(interval)


def _garuda_outbox_poll_seconds() -> float:
    """Idle back-off between drain passes. Non-numeric or non-positive values
    fall back to the default rather than crashing startup — the same
    defensiveness `_wa_outbox_worker_count` applies to its own env."""

    raw = os.getenv("GARUDA_OUTBOX_POLL_SECONDS", "5")
    try:
        seconds = float(raw)
    except ValueError:
        logger.warning("GARUDA_OUTBOX_POLL_SECONDS=%r is not a number — defaulting to 5", raw)
        return 5.0
    if seconds <= 0:
        logger.warning("GARUDA_OUTBOX_POLL_SECONDS=%s is not positive — defaulting to 5", seconds)
        return 5.0
    return seconds


def _visa_oracle_sessions_purge_enabled() -> bool:
    """Kill switch for the retention purge below: `VISA_ORACLE_SESSIONS_PURGE_ENABLED`.

    Default ENABLED (retention is a UU PDP data-minimisation requirement, not
    an opt-in feature — migration 317's whole point is that expired rows stop
    existing). "false"/"0" (case-insensitive, whitespace-trimmed) disables it.
    Any OTHER non-empty value — a typo, "off", "no" — is treated as enabled
    (fail toward retention, not away from it) but logs a warning, so a
    misconfigured env var is visible in the deploy log instead of silently
    doing what the operator actually wanted (disable) or silently doing
    nothing wrong at all (a stray "1"/"true"), either of which would go
    unnoticed for the same reason the launchd approach this replaces would
    have: nothing was watching."""

    raw = os.getenv("VISA_ORACLE_SESSIONS_PURGE_ENABLED")
    if raw is None:
        return True
    normalized = raw.strip().lower()
    if normalized in {"false", "0"}:
        return False
    if normalized not in {"true", "1", ""}:
        logger.warning(
            "VISA_ORACLE_SESSIONS_PURGE_ENABLED=%r is not a recognised boolean — "
            "treating as enabled",
            raw,
        )
    return True


#: First tick fires after a random delay in this window rather than
#: immediately on process start — spreads the very first purge across
#: however many `api` machines boot together, instead of all of them hitting
#: the DB in the same instant.
_VISA_ORACLE_PURGE_INITIAL_DELAY_MIN_SECONDS = 30.0
_VISA_ORACLE_PURGE_INITIAL_DELAY_MAX_SECONDS = 120.0

#: Steady-state cadence: about once an hour, jittered so that N machines of
#: the `api` process group (see `_run_visa_oracle_sessions_purge_scheduler`'s
#: docstring for why more than one running this loop at once is fine) do not
#: converge on the same wall-clock second forever.
_VISA_ORACLE_PURGE_INTERVAL_SECONDS = 3600.0
_VISA_ORACLE_PURGE_JITTER_SECONDS = 300.0

#: Same bound `_purge_expired_sessions` defaults to — passed explicitly here
#: too so the two stay visibly in sync rather than one silently trusting the
#: other's default.
_VISA_ORACLE_PURGE_LIMIT = 500


#: How often the drain loop asks `count_undrained` whether anything is stuck.
#: Five minutes: often enough that a burned job is seen the same hour it burns,
#: rare enough that it costs one aggregate query per five minutes rather than
#: one per 100ms pass.
_ALARM_PERIOD_SECONDS = 300.0

#: How often the GARUDA ops alarm READS the database (journal + practices). The
#: tick is 300 s, but the shortest condition it judges is a 4 h practice SLA and
#: a 24 h no-paid window, so a read every 5 minutes buys nothing: 30 minutes
#: bounds the cost at 48 reads a day. An undelivered page bypasses this and is
#: retried on the next tick.
_OPS_ALARM_READ_PERIOD_SECONDS = 1800.0

#: Hard bounds on one ops read, so a slow database cannot hold the tick (the
#: payment outbox drain runs on the same loop): 5 s to get a connection, 5 s per
#: statement (`ops_watch.READ_TIMEOUT_SECONDS`), 15 s over the whole read.
_OPS_READ_ACQUIRE_TIMEOUT_SECONDS = 5.0
_OPS_READ_TOTAL_TIMEOUT_SECONDS = 15.0

#: Advisory-lock name for the OP-04 checkout-expiry sweep. Exactly ONE `api`
#: machine runs the drain loop today (measured 2026-08-28: process group `api`
#: has one machine), which is a scaling accident and not a contract — two would
#: select the SAME candidate rows, because that sweep's query has no
#: `FOR UPDATE SKIP LOCKED` the way the drain's claim does.
_OP04_SWEEP_LOCK = "garuda-op04-checkout-expiry-sweep"

#: Hard bound on ONE sweep pass. It runs INLINE in the single drain coroutine,
#: and `reconcile_expired_checkouts` walks up to `limit` (200) rows strictly
#: sequentially, each one an HTTPS round trip to the payment provider on a
#: client built with `timeout=30.0`. Its per-row `except Exception: continue`
#: means a degraded provider does not cut the pass short — it GUARANTEES the
#: worst case instead: 200 x 30s is roughly 100 minutes with `drain_once` not
#: running, so no customer email and no staff money-anomaly page leaves the
#: queue for that whole window. Exactly the "green log, dead queue" shape the
#: alarm-send beside it is bounded against. A cut-off pass loses nothing: each
#: row commits on its own and the next tick re-selects whatever is left.
_OP04_SWEEP_TIMEOUT_SECONDS = 60.0

#: Rows per sweep pass. Passed EXPLICITLY rather than left to
#: `reconcile_expired_checkouts`'s own default, so the backlog warning below
#: compares against the number this call actually used — comparing against a
#: default we merely assume it kept would be an assertion about someone else's
#: code. Its validator accepts 1..1000.
_OP04_SWEEP_LIMIT = 200

#: Hard ceiling on one alarm delivery. `send_telegram_message` makes 3 attempts
#: with 1s/3s backoff against a 30s-timeout client, so left unbounded it can hold
#: the drain for ~94s. Being late with a page is acceptable; stalling customer
#: emails behind it is not.
_ALARM_SEND_TIMEOUT_SECONDS = 20.0


def _admin_alarm_recipient(settings) -> str:
    """The alarm recipient: a non-blank `ADMIN_NOTIFICATION_EMAIL` env value wins,
    anything blank falls back to `settings.admin_notification_email`. A blank
    value used to win and mute both alarms."""
    from backend.services.garuda_orders.outbox_handlers import (
        resolve_admin_notification_email,
    )

    return resolve_admin_notification_email(settings)


async def _send_outbox_alarm(client: "httpx.AsyncClient", text: str) -> bool:  # noqa: F821
    """Best-effort internal operational page for GARUDA outbox backlogs. NEVER raises.

    Telegram was retired by owner order (2026-11-07), so this sender checks
    `telegram_is_retired()` first and routes the zero-PII operational summary
    through the sanctioned internal email channel (`BrevoEmailSender` to
    `ADMIN_NOTIFICATION_EMAIL` / `settings.admin_notification_email`), never
    calling Telegram or reading `TELEGRAM_BOT_TOKEN`.

    Returns ``True`` ONLY when delivery actually succeeded; caller MUST gate
    `confirm_sent` on the return value so an undelivered alarm never starts
    the suppression window. `test_the_page_names_only_counts_and_job_types`
    pins that `text` carries only counts and `job_type` strings (zero PII).

    The annotation is a STRING because `httpx` is imported inside the scheduler
    rather than at module scope — `test_no_httpx_violators` bans a
    module-level import here.
    """

    import html

    from backend.app.core.config import settings
    from backend.core.telegram_retirement import telegram_is_retired
    from backend.services.garuda_orders.outbox_handlers import (
        BrevoEmailSender,
        EmailSendFailed,
    )

    if not telegram_is_retired():
        logger.error(
            "GARUDA outbox alarm skipped: telegram_is_retired() returned False; "
            "refusing Telegram fallback."
        )
        return False

    recipient = _admin_alarm_recipient(settings)
    api_key = os.getenv("NUZANTARA_API_KEY", "").strip()
    if not recipient or not api_key:
        logger.error(
            "GARUDA outbox alarm has something to report and NO WAY TO SEND IT: "
            "ADMIN_NOTIFICATION_EMAIL or NUZANTARA_API_KEY is unset. The log line "
            "above is the only record."
        )
        return False

    sender = BrevoEmailSender(client, api_key=api_key)
    try:
        await sender.send(
            to=recipient,
            subject="[GARUDA] Outbox backlog alarm",
            html_body=f"<pre>{html.escape(text)}</pre>",
        )
    except EmailSendFailed as exc:
        logger.error("GARUDA outbox alarm could not be delivered: %s", exc)
        return False
    except Exception as exc:
        logger.error("GARUDA outbox alarm unexpected delivery error: %s", exc)
        return False
    return True


async def _send_quarantine_alarm(client: "httpx.AsyncClient", text: str) -> bool:  # noqa: F821
    """Best-effort internal operational page for a REFUSED payment callback. NEVER raises.

    Telegram was retired by owner order (2026-11-07), so this sender checks
    `telegram_is_retired()` first and routes the zero-PII operational summary
    through the sanctioned internal email channel (`BrevoEmailSender` to
    `ADMIN_NOTIFICATION_EMAIL` / `settings.admin_notification_email`), never
    calling Telegram or reading `TELEGRAM_BOT_TOKEN`.

    Returns ``True`` ONLY when delivery actually succeeded; caller MUST gate
    `confirm_sent` on the return value. `test_the_quarantine_page_carries_no_pii`
    pins that `text` carries only counts, closed `quarantine_reason` codes,
    provider event ids, and order ids (zero applicant PII).
    """

    import html

    from backend.app.core.config import settings
    from backend.core.telegram_retirement import telegram_is_retired
    from backend.services.garuda_orders.outbox_handlers import (
        BrevoEmailSender,
        EmailSendFailed,
    )

    if not telegram_is_retired():
        logger.error(
            "GARUDA payment quarantine alarm skipped: telegram_is_retired() "
            "returned False; refusing Telegram fallback."
        )
        return False

    recipient = _admin_alarm_recipient(settings)
    api_key = os.getenv("NUZANTARA_API_KEY", "").strip()
    if not recipient or not api_key:
        logger.error(
            "GARUDA payment quarantine alarm has something to report and NO WAY "
            "TO SEND IT: ADMIN_NOTIFICATION_EMAIL or NUZANTARA_API_KEY is unset. "
            "The log line above is the only record."
        )
        return False

    sender = BrevoEmailSender(client, api_key=api_key)
    try:
        await sender.send(
            to=recipient,
            subject="[GARUDA] Payment quarantine alarm",
            html_body=f"<pre>{html.escape(text)}</pre>",
        )
    except EmailSendFailed as exc:
        logger.error("GARUDA payment quarantine alarm could not be delivered: %s", exc)
        return False
    except Exception as exc:
        logger.error("GARUDA payment quarantine alarm unexpected delivery error: %s", exc)
        return False
    return True


async def _send_internal_alarm(
    client: "httpx.AsyncClient",  # noqa: F821
    text: str,
    *,
    label: str,
    subject: str,
) -> bool:
    """Best-effort internal operational page (the freshness/ops copies of one sender). NEVER raises.

    Telegram was retired by owner order (2026-11-07), so this sender checks
    `telegram_is_retired()` first and routes the zero-PII operational summary
    through the sanctioned internal email channel (`BrevoEmailSender` to
    `ADMIN_NOTIFICATION_EMAIL` / `settings.admin_notification_email`), never
    calling Telegram or reading `TELEGRAM_BOT_TOKEN`. `label` only names the
    alarm in the log lines; `subject` is the mail subject.

    Returns ``True`` ONLY when delivery actually succeeded; caller MUST gate
    `confirm_sent` on the return value.
    """

    import html

    from backend.app.core.config import settings
    from backend.core.telegram_retirement import telegram_is_retired
    from backend.services.garuda_orders.outbox_handlers import (
        BrevoEmailSender,
        EmailSendFailed,
    )

    if not telegram_is_retired():
        logger.error(
            "GARUDA %s alarm skipped: telegram_is_retired() "
            "returned False; refusing Telegram fallback.",
            label,
        )
        return False

    recipient = _admin_alarm_recipient(settings)
    api_key = os.getenv("NUZANTARA_API_KEY", "").strip()
    if not recipient or not api_key:
        logger.error(
            "GARUDA %s alarm has something to report and NO WAY "
            "TO SEND IT: ADMIN_NOTIFICATION_EMAIL or NUZANTARA_API_KEY is unset. "
            "The log line above is the only record.",
            label,
        )
        return False

    sender = BrevoEmailSender(client, api_key=api_key)
    try:
        await sender.send(
            to=recipient,
            subject=subject,
            html_body=f"<pre>{html.escape(text)}</pre>",
        )
    except EmailSendFailed as exc:
        logger.error("GARUDA %s alarm could not be delivered: %s", label, exc)
        return False
    except Exception as exc:
        logger.error("GARUDA %s alarm unexpected delivery error: %s", label, exc)
        return False
    return True


async def _send_freshness_alarm(client: "httpx.AsyncClient", text: str) -> bool:  # noqa: F821
    """Internal page for a truth stamp near its freshness cliff. NEVER raises.

    `test_the_freshness_page_carries_no_pii` pins that `text` carries only
    source names, stamps, ages and days left (zero PII).
    """
    return await _send_internal_alarm(
        client, text, label="freshness", subject="[GARUDA] Rules/price freshness alarm"
    )


async def _send_ops_alarm(client: "httpx.AsyncClient", text: str) -> bool:  # noqa: F821
    """Internal ALERT-ONLY page for the GARUDA operational alarms. NEVER raises.

    `text` carries counts, states, hours and practice ids only (zero PII).
    """
    return await _send_internal_alarm(
        client,
        text,
        label="ops",
        subject="[GARUDA] Operational alarm (no paid order / stalled practice)",
    )


async def _read_ops_alarm_snapshot(pool, now: datetime):
    """One bounded, read-only snapshot for the ops alarm (see `ops_watch`)."""
    from backend.services.garuda_ops import ops_watch

    async with pool.acquire(timeout=_OPS_READ_ACQUIRE_TIMEOUT_SECONDS) as conn:
        return await ops_watch.read_ops_snapshot(conn, now=now)


async def _run_garuda_outbox_scheduler(app: FastAPI) -> None:
    """Drain `garuda_order_outbox` by calling `drain_once` in a loop.

    THIS IS THE THING THAT WAS MISSING. `outbox_consumer.py` and
    `outbox_handlers.py` have existed and been tested for a while, and nothing
    in the repository ever called either of them outside tests — measured across
    every `.py`, `.sh`, `.plist`, `.yml` and `.toml`. So `garuda_order_outbox`
    accumulated rows that no code could consume: a customer who paid received no
    confirmation and produced no CRM practice, not because a handler was wrong
    but because the machine was never switched on. `outbox_consumer.py`'s own
    docstring already said as much — "Nothing schedules this module yet ...
    Built is not armed." This is that act.

    ONE WORKER, DELIBERATELY, unlike the WA scheduler's K. That one needs a
    per-thread advisory lock to make parallel loops safe because two rows of the
    same conversation must not be sent out of order. This queue has no such
    ordering constraint: `drain_once` claims one row at a time under
    `FOR UPDATE SKIP LOCKED` and holds the lock across the handler, so
    concurrency is already safe — it is throughput that a second loop would buy,
    and there is no evidence yet that one is needed. `batch_size` is the knob to
    reach for first.

    MULTIPLE MACHINES ARE SAFE FOR THE SAME REASON. If the `api` process ever
    runs on more than one Fly machine, each gets its own copy of this loop.
    That is the same bet the WA scheduler makes and it holds here too:
    `SKIP LOCKED` steps over a row another transaction holds rather than waiting
    on it, so duplicate schedulers contend at the row and never double-dispatch.
    There is deliberately no leader election, because adding one would be a
    second, weaker guarantee layered over a structural one.

    THE HTTP CLIENT IS OWNED HERE, VIA `async with`. `BrevoEmailSender` takes an
    injected `httpx.AsyncClient` precisely so it is not built per call (Golden
    Rule #10), which means somebody has to own and close it. The first draft did
    that with an explicit `try/finally`, which is behaviourally identical and
    still FAILED `test_no_httpx_violators_outside_http_files`: that guard
    recognises `async with httpx.AsyncClient(...)` and a lazy-singleton
    `is_closed` getter, and nothing else outside `*_http.py`. Taking the
    sanctioned shape is better than claiming `# golden-rule-10-exempt` — the
    exemption would have been true and would still have removed this line from
    every future audit of the rule.
    """

    import httpx

    from backend.services.garuda_flow.freshness_report import collect_real_reports
    from backend.services.garuda_ops import ops_alarm as ops_alarm_mod
    from backend.services.garuda_orders import freshness_alarm as freshness_alarm_mod
    from backend.services.garuda_orders.outbox_alarm import OutboxAlarm
    from backend.services.garuda_orders.outbox_consumer import count_undrained, drain_once
    from backend.services.garuda_orders.outbox_handlers import (
        BrevoEmailSender,
        EmailStaffPageSender,
        build_handlers,
    )
    from backend.services.garuda_orders.payment_inbox_watch import count_quarantined
    from backend.services.garuda_orders.quarantine_alarm import QuarantineAlarm
    from backend.services.garuda_orders.reconciliation import (
        reconcile_expired_checkouts,
    )

    interval = _garuda_outbox_poll_seconds()
    pool = app.state.db_pool
    logger.info("✅ GARUDA outbox scheduler started (poll=%ss)", interval)
    # Provider-switch gate (spec §3.3): in-flight orders on another
    # provider keep routing per-order, but the operator must SEE
    # them — draining before a key retirement is a human act.
    try:
        _selected = getattr(app.state, "garuda_payment_provider", None)
        _selected_name = getattr(_selected, "name", "xendit")
        _inflight_other = await pool.fetchval(
            "SELECT count(*) FROM garuda_orders "
            "WHERE state = 'awaiting_payment' AND provider <> $1",
            _selected_name,
        )
        if _inflight_other:
            logger.warning(
                "⚠️ GARUDA payment provider switch: %s awaiting_payment order(s) "
                "belong to another provider; they keep routing per-order, "
                "drain them before retiring the old provider's keys.",
                _inflight_other,
            )
    except Exception as _probe_exc:
        logger.warning(
            "GARUDA provider-switch in-flight probe failed (non-critical): %s",
            _probe_exc,
        )
    async with httpx.AsyncClient(timeout=30.0) as client:
        # Both customer emails and staff money-anomaly pages share the single
        # injected `httpx.AsyncClient` and `BrevoEmailSender` (Golden Rule #10).
        #
        # WRAPPED, because this runs OUTSIDE the per-tick try below and a failure
        # here killed the whole drain in silence (cross-family seat, Kimi K3,
        # 2026-08-28). `build_handlers` lazily imports `settings` and the portal
        # router at call time, so an import drift or a renamed settings
        # attribute raises HERE — after "scheduler started" was already logged,
        # and before the loop whose except could have reported it. Nothing
        # awaits this task until shutdown, where the exception is swallowed by a
        # bare `except (CancelledError, Exception): pass`. Net effect: the entire
        # GARUDA outbox — customer payment emails included — permanently dead
        # behind a green startup log, which is superscar #2 exactly.
        #
        # The task still dies (there is no safe way to drain without handlers),
        # but it dies LOUDLY: one CRITICAL naming the cause, then the re-raise.
        try:
            email_sender = BrevoEmailSender(client)
            handlers = build_handlers(pool, email_sender, EmailStaffPageSender(email_sender))
        except Exception:
            logger.critical(
                "GARUDA outbox scheduler CANNOT START — build_handlers failed; "
                "the queue will accumulate and NOTHING will be dispatched "
                "(customer emails and staff money-anomaly pages both)",
                exc_info=True,
            )
            raise
        # THE PROBE THAT HAD NO CALLER. `count_undrained` was written as "the
        # numbers a probe needs to go red" and, measured 2026-08-28 on main, had
        # ZERO non-test callers — its only two non-test mentions in the whole
        # tree were COMMENTS promising a failure would "be visible in
        # count_undrained". A comment is not a caller (superscar #2, one stage
        # earlier than W120: there the sentinel read a key the reporter never
        # emitted; here the reporter was never asked). This loop is that caller.
        #
        # NOT ON EVERY PASS: the loop cycles every 100ms while work is flowing,
        # and an extra aggregate query at that rate is a self-inflicted load
        # problem. The cadence is wall-clock from a MONOTONIC source, so a system
        # clock adjustment cannot postpone the check indefinitely.
        alarm = OutboxAlarm()
        # THE THIRD WRITE-ONLY STATE IN THIS SUBSYSTEM. `count_undrained` above
        # and `reconcile_expired_checkouts` below were both armed on 2026-08-28
        # in the same tick; `garuda_payment_inbox.outcome = 'quarantined'` was
        # left behind, and measured 2026-08-29 it had five writers in
        # `repository.py` and zero non-test readers in the whole tree. A
        # quarantined row is an authentic provider callback we refused to act
        # on — the router answered 204, the provider will not retry, and until
        # this line nothing told anyone. Armed on the SAME tick as its two
        # siblings, deliberately: one cadence, one place to look.
        quarantine_alarm = QuarantineAlarm()
        # FOURTH, same tick: the truth stamps' cliff (`freshness.MAX_AGE_DAYS`).
        # When one goes STALE the funnel fails closed and declines every
        # request, silently; this pages `PRE_CLIFF_DAYS` days ahead.
        freshness_alarm = freshness_alarm_mod.FreshnessAlarm()
        next_freshness_info = 0.0
        # FIFTH, same tick: ALERT-ONLY operational alarms (no paid order for
        # 24h once the funnel has sold; a practice OVERDUE in its state). It
        # never shuts anything down.
        ops_alarm = ops_alarm_mod.OpsAlarm()
        next_ops_read = 0.0
        next_alarm_check = 0.0
        seen_unroutable: frozenset[str] = frozenset()
        while True:
            try:
                async with pool.acquire() as conn:
                    stats = await drain_once(conn, handlers)

                # `unroutable_types` is PER PASS and the alarm runs far less
                # often, so the UNION since the last check is what it must see.
                # Reading only the latest pass would let a type that appeared
                # once and then had no row left to claim vanish unreported.
                seen_unroutable |= stats.unroutable_types

                now = time.monotonic()
                if now >= next_alarm_check:
                    next_alarm_check = now + _ALARM_PERIOD_SECONDS
                    # EVERY failure in here is swallowed on purpose. This block
                    # is observability; the drain is the product. An alarm that
                    # can kill the queue it watches is worse than no alarm.
                    try:
                        async with pool.acquire() as conn:
                            undrained = await count_undrained(conn)
                        page = alarm.decide(
                            exhausted=undrained.get("exhausted", 0),
                            unroutable_types=seen_unroutable,
                            now=now,
                        )
                        seen_unroutable = frozenset()
                        if page is not None:
                            # The log line goes out FIRST and unconditionally:
                            # it is the record that survives an unreachable
                            # Telegram.
                            logger.error("GARUDA outbox alarm: %s", page.replace(chr(10), " | "))
                            # BOUNDED, because `send_telegram_message` retries 3
                            # times with 1s/3s backoff against a client whose
                            # timeout is 30s — a worst case of roughly 94
                            # seconds with the drain stopped behind it. The
                            # alarm may be late; the queue may not be blocked.
                            delivered = await asyncio.wait_for(
                                _send_outbox_alarm(client, page),
                                timeout=_ALARM_SEND_TIMEOUT_SECONDS,
                            )
                            # Only NOW does the suppression window start. A page
                            # that never landed must not silence the next hour —
                            # which is what this line did until 2026-08-29, one
                            # line under this very comment, because the sender
                            # returned None on success and failure alike.
                            if delivered:
                                alarm.confirm_sent(time.monotonic())
                    except Exception:
                        logger.exception(
                            "GARUDA outbox alarm check failed; the DRAIN is unaffected"
                        )

                    # THIRD JOB THAT HAD NO CALLER, same tick — the payment
                    # inbox's quarantine. Its own try/except for the same
                    # reason as the block above: this is observability, the
                    # drain is the product, and an alarm that can kill the
                    # queue it watches is worse than no alarm. A separate
                    # block, not a shared one, so a failure reading the inbox
                    # cannot also suppress the outbox page.
                    try:
                        async with pool.acquire() as conn:
                            snapshot = await count_quarantined(conn)
                        page = quarantine_alarm.decide(snapshot, now=now)
                        if page is not None:
                            # The log line goes out FIRST and unconditionally:
                            # it is the record that survives an unreachable
                            # Telegram.
                            logger.error(
                                "GARUDA payment quarantine alarm: %s",
                                page.replace(chr(10), " | "),
                            )
                            delivered = await asyncio.wait_for(
                                _send_quarantine_alarm(client, page),
                                timeout=_ALARM_SEND_TIMEOUT_SECONDS,
                            )
                            # Only a page that ACTUALLY WENT OUT starts the
                            # suppression window. An undelivered one must page
                            # again next tick, not buy an hour of silence.
                            if delivered:
                                quarantine_alarm.confirm_sent(time.monotonic())
                    except Exception:
                        logger.exception(
                            "GARUDA payment quarantine check failed; the DRAIN is unaffected"
                        )

                    # Truth-stamp freshness, its own try/except for the same
                    # reason as the blocks above. `collect_real_reports` is
                    # pure: stamps and the in-memory price catalogue, no DB and
                    # no network, so a failure here cannot touch the drain.
                    try:
                        reports = collect_real_reports()
                        if now >= next_freshness_info:
                            next_freshness_info = (
                                now + freshness_alarm_mod.FRESHNESS_REALERT_SECONDS
                            )
                            logger.info(
                                "GARUDA truth freshness: %s", freshness_alarm_mod.summary(reports)
                            )
                        page = freshness_alarm.decide(reports, now=now)
                        if page is not None:
                            logger.error("GARUDA freshness alarm: %s", page.replace(chr(10), " | "))
                            delivered = await asyncio.wait_for(
                                _send_freshness_alarm(client, page),
                                timeout=_ALARM_SEND_TIMEOUT_SECONDS,
                            )
                            # An undelivered page must page again next tick.
                            if delivered:
                                freshness_alarm.confirm_sent(time.monotonic())
                    except Exception:
                        logger.exception(
                            "GARUDA freshness alarm check failed; the DRAIN is unaffected"
                        )

                    # Operational alarms (alert only), its own try/except for the
                    # same reason as the blocks above. The read is throttled and
                    # bounded; any failure (a database error, a timeout, a send
                    # fault) is logged and pages nothing, and never reaches the
                    # payment outbox drain.
                    try:
                        if now >= next_ops_read or ops_alarm.has_pending_page:
                            next_ops_read = now + _OPS_ALARM_READ_PERIOD_SECONDS
                            wall_now = datetime.now(UTC)

                            ops_snapshot = await asyncio.wait_for(
                                _read_ops_alarm_snapshot(pool, wall_now),
                                timeout=_OPS_READ_TOTAL_TIMEOUT_SECONDS,
                            )
                            logger.info(
                                "GARUDA ops alarm: %s",
                                ops_alarm_mod.summary(ops_snapshot, now=wall_now),
                            )
                            page = ops_alarm.decide(ops_snapshot, now=wall_now)
                            for note in ops_alarm.cleared_notes:
                                logger.info("GARUDA ops alarm cleared: %s", note)
                            if page is not None:
                                logger.error("GARUDA ops alarm: %s", page.replace(chr(10), " | "))
                                delivered = await asyncio.wait_for(
                                    _send_ops_alarm(client, page),
                                    timeout=_ALARM_SEND_TIMEOUT_SECONDS,
                                )
                                # An undelivered page must page again next tick.
                                if delivered:
                                    ops_alarm.confirm_sent()
                    except Exception:
                        logger.exception("GARUDA ops alarm check failed; the DRAIN is unaffected")

                    # SECOND JOB THAT HAD NO CALLER, same tick. On origin/main
                    # `git grep -l reconcile_expired_checkouts` outside tests
                    # returned exactly ONE path: its own definition. Its
                    # docstring says "Intended cadence: a scheduled job, not a
                    # request-path call" and no scheduler ever existed
                    # (superscar #2 — built is not armed; a docstring naming a
                    # cadence is not a cadence).
                    #
                    # Harmless TODAY only because the order lane answers 503
                    # until GARUDA_XENDIT_SECRET_KEY is set, and a landmine the
                    # moment it is: OP-04 commits ONLY from here, so an order
                    # whose checkout window elapsed would sit in
                    # `awaiting_payment` forever — no expiry mail, no terminal
                    # state, and a customer looking at a dead tracker. Arming it
                    # BEFORE the keys land is the whole point.
                    repository = getattr(app.state, "garuda_order_repository", None)
                    if repository is not None:
                        try:
                            async with pool.acquire() as lock_conn:
                                # Lock and unlock on the SAME connection:
                                # `pg_try_advisory_lock` is SESSION-scoped, so
                                # unlocking from a DIFFERENT pooled connection
                                # silently succeeds while releasing nothing.
                                # CORRECTED (adversarial review): that is a
                                # correctness bug in the unlock, not a permanent
                                # outage — asyncpg's reset query on release
                                # includes `SELECT pg_advisory_unlock_all()`
                                # (verified in asyncpg 0.31.0), so the lock
                                # cannot outlive this connection's next return
                                # to the pool. The explicit unlock is still the
                                # right shape: it frees the lock for the NEXT
                                # tick instead of for whenever the pool happens
                                # to recycle the connection.
                                acquired = await lock_conn.fetchval(
                                    "SELECT pg_try_advisory_lock(hashtext($1)::bigint)",
                                    _OP04_SWEEP_LOCK,
                                )
                                if acquired:
                                    summary = None
                                    try:
                                        summary = await asyncio.wait_for(
                                            reconcile_expired_checkouts(
                                                pool, repository, limit=_OP04_SWEEP_LIMIT
                                            ),
                                            timeout=_OP04_SWEEP_TIMEOUT_SECONDS,
                                        )
                                    except TimeoutError:
                                        # Its OWN line, not the generic handler
                                        # below: "the provider is slow" and "the
                                        # sweep is broken" need different
                                        # answers, and a backlog that times out
                                        # every tick is a standing condition
                                        # rather than an incident.
                                        logger.warning(
                                            "GARUDA OP-04 sweep exceeded %.0fs and was cut off; "
                                            "the drain is free again and the next tick resumes it",
                                            _OP04_SWEEP_TIMEOUT_SECONDS,
                                        )
                                    finally:
                                        await lock_conn.fetchval(
                                            "SELECT pg_advisory_unlock(hashtext($1)::bigint)",
                                            _OP04_SWEEP_LOCK,
                                        )
                                    # Quiet when there is nothing to do: this
                                    # fires every 300s forever, and a line per
                                    # tick would bury the ones that matter.
                                    if summary is not None and summary.candidates:
                                        logger.info(
                                            "GARUDA OP-04 sweep: %d candidate(s), %d expired, "
                                            "%d late case(s) opened, %d left for the webhook",
                                            summary.candidates,
                                            summary.expired,
                                            summary.late_cases_opened,
                                            summary.left_for_webhook,
                                        )
                                        if summary.candidates >= _OP04_SWEEP_LIMIT:
                                            # The pass filled its own limit, so
                                            # there is almost certainly more
                                            # behind it. Visible BEFORE a
                                            # customer notices a stale tracker.
                                            logger.warning(
                                                "GARUDA OP-04 sweep hit its %d-row limit — "
                                                "backlog not drained this tick",
                                                _OP04_SWEEP_LIMIT,
                                            )
                        except Exception:
                            # Same rule as the alarm above: this is upkeep, the
                            # drain is the product.
                            logger.exception(
                                "GARUDA OP-04 checkout-expiry sweep failed; the DRAIN is unaffected"
                            )

                # Keep draining while the last pass did real work; back off once
                # it did not. `dispatched` and not `claimed` is the right signal:
                # a pass that only ever claims unroutable or failing rows has
                # nothing to hurry for, and spinning on it would burn their
                # attempt budgets in seconds — the very thing `exclude_ids`
                # exists inside one pass to prevent.
                await asyncio.sleep(0.1 if stats.dispatched else interval)
            except asyncio.CancelledError:
                logger.info("🛑 GARUDA outbox scheduler cancelled")
                raise
            except Exception:
                logger.exception("GARUDA outbox scheduler tick failed; backing off")
                await asyncio.sleep(interval)


async def _run_visa_oracle_sessions_purge_scheduler(app: FastAPI) -> None:
    """Hourly in-process TTL purge for `visa_oracle_sessions` — the retention
    enforcement migration 317 declares (30-day DEFAULT) but does not, on its
    own, DO: nothing was deleting rows once they aged past `expires_at`
    (measured on PROD, read-only, by the Dux: 20 rows, 17 already expired,
    oldest since 2026-04-13).

    SUPERSEDES a launchd-plist + wrapper + one-shot-worker design from the
    first pass at this problem. That design was correctly rejected: a
    `.plist.example` nobody installs and a wrapper that wants its own
    `DATABASE_URL` with DELETE on PROD (a credential only the operator can
    provision) is superscar #2, "exists != armed" — built, never switched on,
    indistinguishable from working right up until someone counts the rows.
    This loop instead reuses the pool THIS PROCESS already holds, the same
    way the GARUDA outbox drain above and the WA outbox scheduler in
    `lifespan_light` do: no new credential, no external installer, nothing
    to forget to `launchctl load`.

    WHY THE `api` PROCESS GROUP AND NOT `rag`/the union app. `visa_oracle` is
    registered `process_groups=_API` in `router_manifest.py` — it is the
    `api` process (this file, `main_api.py`) that actually serves
    `/api/visa-oracle`, and `api` is the always-on group in `fly.toml`
    (`rag` autostops; the DLQ retry loop a few hundred lines up in
    `service_initializer.py::initialize_services_light` was moved to `api`
    for exactly this reason after `rag` autostopping silently starved it for
    a week — 2026-06-21 incident, see that function's own comment). The
    monolithic `initialize_services` / `_database_health_check_loop`
    (`service_initializer.py` ~L573/~L706) that a first read of "follow the
    existing db-health-check pattern" points at belongs to the union app,
    which is not one of `fly.toml`'s three processes (`api`/`rag`/`drive`) —
    code that lives there would never run in production at all. The SHAPE
    (one `asyncio.create_task`, stored on `app.state`, cancelled in the same
    lifespan's shutdown) is preserved; the PROCESS it runs in is corrected.

    MULTIPLE `api` MACHINES RUNNING THIS LOOP AT ONCE IS FINE (scar #10,
    active-active split-brain, considered and dismissed). The DELETE this
    calls is idempotent — it removes the sessions past their TTL and the
    saved visa checks past `VISA_DATA_MAX_AGE_DAYS`, and a
    second machine's identical DELETE issued a moment later simply matches
    zero rows. There is no shared counter, no lease and no leader election
    to get wrong, unlike a true singleton job. Same bet the GARUDA outbox
    loop above and the WA outbox scheduler already make for the same
    process group.

    NEVER RAISES past this function — an unhandled exception here would kill
    the task silently (nothing awaits it until shutdown) and the purge would
    go dark behind a green process, which is the exact failure shape this
    loop exists to avoid reproducing. `_purge_expired_sessions` itself
    already never raises (logs and returns 0 on any DB error); the `except`
    below is a second net for anything unexpected in the scheduling code
    around it, not a claim that the first net has a hole. Deliberately logs
    only the exception CLASS name here, not `str(exc)` — this loop's own
    catch is scheduling machinery, not the query path, so there is no
    argument for carrying more detail into a log line than is needed to see
    that a tick failed.
    """

    import random

    from backend.app.routers.visa_oracle import _purge_expired_sessions
    from backend.services.visa_check.repository import purge_old_visa_checks

    pool = app.state.db_pool
    initial_delay = random.uniform(
        _VISA_ORACLE_PURGE_INITIAL_DELAY_MIN_SECONDS,
        _VISA_ORACLE_PURGE_INITIAL_DELAY_MAX_SECONDS,
    )
    logger.info(
        "✅ visa-oracle session purge scheduler started (first run in %.0fs, then ~%.0fs ± %.0fs)",
        initial_delay,
        _VISA_ORACLE_PURGE_INTERVAL_SECONDS,
        _VISA_ORACLE_PURGE_JITTER_SECONDS,
    )
    await asyncio.sleep(initial_delay)
    while True:
        try:
            # The addresses of the visa reminders follow the same 90 days as the visa data.
            from backend.services.notifications.funnel_email.repository import purge_old_reminders

            await purge_old_reminders(pool, limit=_VISA_ORACLE_PURGE_LIMIT)
            await _purge_expired_sessions(pool, limit=_VISA_ORACLE_PURGE_LIMIT)
            await purge_old_visa_checks(pool, limit=_VISA_ORACLE_PURGE_LIMIT)
        except asyncio.CancelledError:
            logger.info("🛑 visa-oracle session purge scheduler cancelled")
            raise
        except Exception as exc:
            logger.warning(
                "visa-oracle session purge tick failed: %s",
                type(exc).__name__,
            )
        jitter = random.uniform(
            -_VISA_ORACLE_PURGE_JITTER_SECONDS,
            _VISA_ORACLE_PURGE_JITTER_SECONDS,
        )
        await asyncio.sleep(_VISA_ORACLE_PURGE_INTERVAL_SECONDS + jitter)


def _spawn_visa_oracle_sessions_purge_task(app: FastAPI) -> asyncio.Task | None:
    """The actual spawn decision `_background_light_init` calls — same kill-switch-then-
    db_pool-guard shape as the GARUDA outbox block just above it in that function.

    EXTRACTED (council round 1, finding F10, both seats PROVEN): the round-1 test exercised a
    hand-copied mirror of this `if`/`elif`/`else`, not this code — deleting the real spawn from
    `_background_light_init` left that test green. There is now exactly ONE copy of this
    decision, and a test can call it directly instead of reimplementing it.
    """

    if not _visa_oracle_sessions_purge_enabled():
        logger.info(
            "visa-oracle session purge scheduler disarmed "
            "(VISA_ORACLE_SESSIONS_PURGE_ENABLED=false/0)",
        )
        return None
    if getattr(app.state, "db_pool", None) is None:
        logger.warning(
            "⚠️ visa-oracle session purge scheduler NOT started — db_pool unavailable",
        )
        return None
    logger.info("✅ visa-oracle session purge scheduler spawned")
    return asyncio.create_task(_run_visa_oracle_sessions_purge_scheduler(app))


def _first_proof_sweep_enabled() -> bool:
    """Kill switch `FIRST_PROOF_SWEEP_ENABLED`: default on, "false"/"0" turns it off."""
    return os.getenv("FIRST_PROOF_SWEEP_ENABLED", "true").strip().lower() not in {"false", "0"}


def _spawn_first_proof_sweep_task(app: FastAPI) -> asyncio.Task | None:
    """Spawn the sweep that completes practices an older machine left open on a first proof."""
    pool = getattr(app.state, "db_pool", None)
    if not _first_proof_sweep_enabled() or pool is None:
        logger.info("first-proof sweep not started (disabled or db_pool unavailable)")
        return None
    from backend.services.crm.delivery_proof_sweep import run_first_proof_sweep_scheduler

    return asyncio.create_task(run_first_proof_sweep_scheduler(pool))


def _spawn_proof_reminders_task(app: FastAPI) -> asyncio.Task | None:
    """Spawn the runner of the bonus-proof reminder emails (owner rule 2026-11-29)."""
    pool = getattr(app.state, "db_pool", None)
    from backend.app.services.hr.proof_reminders import (
        proof_reminders_enabled,
        run_proof_reminders_scheduler,
    )

    if not proof_reminders_enabled() or pool is None:
        logger.info("proof reminders not started (disabled or db_pool unavailable)")
        return None
    return asyncio.create_task(run_proof_reminders_scheduler(pool))


def _lead_intents_purge_enabled() -> bool:
    """Kill switch for the lead-intent retention purge: `LEAD_INTENTS_PURGE_ENABLED`.

    Same contract as `_visa_oracle_sessions_purge_enabled`: default ENABLED
    (the table is written by a public endpoint, so bounding its growth is not an
    opt-in feature); "false"/"0" disables; any other non-empty value is treated as
    enabled with a warning."""

    raw = os.getenv("LEAD_INTENTS_PURGE_ENABLED")
    if raw is None:
        return True
    normalized = raw.strip().lower()
    if normalized in {"false", "0"}:
        return False
    if normalized not in {"true", "1", ""}:
        logger.warning(
            "LEAD_INTENTS_PURGE_ENABLED=%r is not a recognised boolean — treating as enabled",
            raw,
        )
    return True


#: Same cadence and jitter shape as the visa purge above.
_LEAD_INTENTS_PURGE_INITIAL_DELAY_MIN_SECONDS = 30.0
_LEAD_INTENTS_PURGE_INITIAL_DELAY_MAX_SECONDS = 120.0
_LEAD_INTENTS_PURGE_INTERVAL_SECONDS = 3600.0
_LEAD_INTENTS_PURGE_JITTER_SECONDS = 300.0
#: Rows per DELETE, and the cap on DELETEs per tick (so a tick removes at most
#: batch x loops rows; any remainder waits for the next tick).
_LEAD_INTENTS_PURGE_LIMIT = 500
_LEAD_INTENTS_PURGE_MAX_LOOPS = 20
#: Any row created this calendar month (<=31 days ago, expiring <=7 days later)
#: survives, so the marketing widget's month-to-date `lead_nuovi` count is unchanged.
_LEAD_INTENTS_PURGE_GRACE = timedelta(days=62)


async def _run_lead_intents_purge_scheduler(app: FastAPI) -> None:
    """Hourly in-process TTL purge for `lead_intents`, the visits in `funnel_sessions` and `broker_jobs`.

    `/api/lead/capture` is a public writer into `lead_intents` and
    `LeadIntentRepository.purge_expired` had no caller, so the table grew
    without bound. Same shape as the visa purge above: runs in the
    `api` process group that serves the route, reuses this process's pool,
    and the DELETE is idempotent so several machines running it is fine.

    `broker_jobs`: migration 270 promises that a finished job leaves after 7 days and
    that a dead one loses its client text. Both functions existed with no caller. The
    stale jobs are closed first, which empties their text, then the old ones are removed.

    Each tick calls the bounded purge until a call deletes fewer rows than the
    batch, with `_LEAD_INTENTS_PURGE_MAX_LOOPS` as a hard cap. NEVER RAISES
    past this function; logs only counts and the exception CLASS name (no PII).
    """

    import random

    from backend.core import row_retention
    from backend.services.integrations.wa_broker import expire_stale_jobs, sweep_terminal_rows
    from backend.services.lead_capture.attribution import purge_old_sessions
    from backend.services.lead_capture.repository import LeadIntentRepository

    pool = app.state.db_pool

    async def purge_broker_jobs(_limit: int) -> int:
        await expire_stale_jobs(pool)
        return await sweep_terminal_rows(pool)

    initial_delay = random.uniform(
        _LEAD_INTENTS_PURGE_INITIAL_DELAY_MIN_SECONDS,
        _LEAD_INTENTS_PURGE_INITIAL_DELAY_MAX_SECONDS,
    )
    logger.info(
        "✅ lead-intents purge scheduler started (first run in %.0fs, then ~%.0fs ± %.0fs)",
        initial_delay,
        _LEAD_INTENTS_PURGE_INTERVAL_SECONDS,
        _LEAD_INTENTS_PURGE_JITTER_SECONDS,
    )
    await asyncio.sleep(initial_delay)
    repo = LeadIntentRepository(pool)
    while True:
        purges = {
            "lead-intents": lambda limit: repo.purge_expired(
                limit=limit, grace=_LEAD_INTENTS_PURGE_GRACE
            ),
            "funnel-sessions": lambda limit: purge_old_sessions(pool, limit=limit),
            "broker-jobs": purge_broker_jobs,
        }
        for period in row_retention.switched_on():
            purges[period.table] = lambda limit, period=period: row_retention.purge(
                pool, period, limit
            )
        for name, purge in purges.items():
            try:
                total = 0
                for _ in range(_LEAD_INTENTS_PURGE_MAX_LOOPS):
                    deleted = await purge(_LEAD_INTENTS_PURGE_LIMIT)
                    total += deleted
                    if deleted < _LEAD_INTENTS_PURGE_LIMIT:
                        break
                if total:
                    logger.info("%s purge removed %d expired rows", name, total)
            except asyncio.CancelledError:
                logger.info("🛑 %s purge scheduler cancelled", name)
                raise
            except Exception as exc:
                logger.warning("%s purge tick failed: %s", name, type(exc).__name__)
        jitter = random.uniform(
            -_LEAD_INTENTS_PURGE_JITTER_SECONDS,
            _LEAD_INTENTS_PURGE_JITTER_SECONDS,
        )
        await asyncio.sleep(_LEAD_INTENTS_PURGE_INTERVAL_SECONDS + jitter)


def _spawn_lead_intents_purge_task(app: FastAPI) -> asyncio.Task | None:
    """The spawn decision `_background_light_init` calls: kill switch, then db_pool guard."""

    if not _lead_intents_purge_enabled():
        logger.info("lead-intents purge scheduler disarmed (LEAD_INTENTS_PURGE_ENABLED=false/0)")
        return None
    if getattr(app.state, "db_pool", None) is None:
        logger.warning("⚠️ lead-intents purge scheduler NOT started — db_pool unavailable")
        return None
    logger.info("✅ lead-intents purge scheduler spawned")
    return asyncio.create_task(_run_lead_intents_purge_scheduler(app))


async def _replay_invoice_failures_on_startup(app: FastAPI) -> None:
    """One replay of the buffered invoice-run failures; best effort, logged by type only."""
    try:
        from backend.services.invoicing.invoice_service import InvoiceAutomationService

        await InvoiceAutomationService.replay_pending_failures(app.state.db_pool)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.error(
            "invoice_run_failure_startup_replay_failed",
            extra={
                "context": {
                    "event": "invoice_run_failure_startup_replay_failed",
                    "exception_type": type(exc).__name__,
                }
            },
        )


def _spawn_invoice_failure_replay_task(app: FastAPI) -> asyncio.Task | None:
    """Replay in a task, so it never delays startup; None without a ready pool."""
    if getattr(app.state, "db_pool", None) is None:
        return None
    return asyncio.create_task(_replay_invoice_failures_on_startup(app))


async def _close_db_pool(pool: Any, wait_s: float = 10.0) -> None:
    """Close the pool, and cut it when a connection is not given back: a shutdown must not wait for ever."""
    try:
        await asyncio.wait_for(pool.close(), wait_s)
        logger.info("✅ DB pool closed")
    except TimeoutError:
        pool.terminate()
        logger.warning("⚠️ DB pool not closed in %.0f seconds: connections cut", wait_s)


@asynccontextmanager
async def lifespan_light(app: FastAPI):
    """
    Light lifespan: initializes DB + Redis only, skips RAG services.
    Background init so Fly.io health checks pass within grace period.
    """
    logger.info("🚀 [API PROCESS] Starting light init (DB + Redis)...")
    app.state.process_mode = "light"

    async def _background_light_init():
        from backend.app.setup.service_initializer import initialize_services_light

        try:
            await initialize_services_light(app)
        except Exception as e:
            logger.error("❌ [API PROCESS] DB init failed (degraded mode): %s", e)
            app.state.db_pool = None
            return

        from backend.app.utils.client_pools import validate_client_pools_on_pool

        await validate_client_pools_on_pool(app.state.db_pool)

        # Background workers kill switch — see service_initializer.py note (2026-04-12 incident)
        if os.getenv("DISABLE_BACKGROUND_WORKERS") == "1":
            logger.warning(
                "⚠️ DISABLE_BACKGROUND_WORKERS=1 — skipping Notification Scheduler "
                "+ WA outbox scheduler",
            )
            app.state.notification_scheduler = None
            app.state._wa_outbox_scheduler_tasks = []
            app.state._visa_oracle_sessions_purge_task = None
            app.state._lead_intents_purge_task = None
            app.state._first_proof_sweep_task = None
            app.state._proof_reminders_task = None
            app.state._invoice_failure_replay_task = None
        else:
            # Buffered invoice-run failures become visible even if no later run fails.
            app.state._invoice_failure_replay_task = _spawn_invoice_failure_replay_task(app)
            try:
                from backend.app.modules.notifications.scheduler import init_scheduler

                app.state.notification_scheduler = await init_scheduler(app.state.db_pool)
                logger.info("✅ Notification Scheduler initialized")
            except Exception as e:
                logger.warning("⚠️ Notification Scheduler failed: %s", e)

            # WA Meta inbox outbox scheduler — spawned HERE (not in the outer
            # lifespan) because app.state.db_pool is only set above, inside this
            # background init task; an outer-lifespan task could start with
            # db_pool=None (panel race-fix 2026-06-04). Guard on a real pool.
            #
            # P9: WA_OUTBOX_WORKERS (default 2) independent scheduler loops are
            # spawned, all sharing the same pool + bot_generate_fn closure
            # style (each builds its own closure — cheap, avoids any shared
            # mutable state across workers). Stored as a LIST on app.state
            # (was a single task pre-F1a) so shutdown can cancel every one.
            if not _wa_outbox_scheduler_enabled():
                app.state._wa_outbox_scheduler_tasks = []
                logger.warning(
                    "⚠️ WA outbox scheduler disabled by WA_OUTBOX_SCHEDULER_ENABLED",
                )
            elif getattr(app.state, "db_pool", None) is not None:
                worker_count = _wa_outbox_worker_count()
                app.state._wa_outbox_wakeups = tuple(asyncio.Event() for _ in range(worker_count))
                app.state._wa_outbox_scheduler_tasks = [
                    asyncio.create_task(_run_wa_outbox_scheduler(app, worker_id=i))
                    for i in range(worker_count)
                ]
                logger.info("✅ WA outbox scheduler: %d worker(s) spawned", worker_count)
            else:
                app.state._wa_outbox_scheduler_tasks = []
                logger.warning(
                    "⚠️ WA outbox scheduler NOT started — db_pool unavailable",
                )

            # GARUDA order outbox. Gated by the consumer module's OWN switch
            # rather than a new one: `is_consumer_enabled()` accepts the literal
            # string "true" and nothing else, so an unset variable, a typo, "1",
            # "yes" or "TRUE" all leave this off. That fail-closed default is
            # what makes the queue deployable-but-dark — the code ships, the
            # drain does not start until someone sets the variable on purpose.
            from backend.services.garuda_orders.outbox_consumer import (
                is_consumer_enabled as _garuda_outbox_enabled,
            )

            if not _garuda_outbox_enabled():
                app.state._garuda_outbox_scheduler_task = None
                logger.info(
                    "GARUDA outbox scheduler disarmed "
                    "(GARUDA_OUTBOX_CONSUMER_ENABLED is not the string 'true')",
                )
            elif getattr(app.state, "db_pool", None) is not None:
                app.state._garuda_outbox_scheduler_task = asyncio.create_task(
                    _run_garuda_outbox_scheduler(app)
                )
                logger.info("✅ GARUDA outbox scheduler spawned")
            else:
                app.state._garuda_outbox_scheduler_task = None
                logger.warning(
                    "⚠️ GARUDA outbox scheduler NOT started — db_pool unavailable",
                )

            # visa_oracle_sessions retention purge (migration 317, this PR).
            # Extracted into _spawn_visa_oracle_sessions_purge_task (below
            # _run_visa_oracle_sessions_purge_scheduler) so a test can call
            # the REAL production decision instead of a hand-copied mirror
            # of it (council finding F10, round 1: the mirror stayed green
            # even with the real spawn deleted).
            app.state._visa_oracle_sessions_purge_task = _spawn_visa_oracle_sessions_purge_task(app)
            app.state._lead_intents_purge_task = _spawn_lead_intents_purge_task(app)
            app.state._first_proof_sweep_task = _spawn_first_proof_sweep_task(app)
            app.state._proof_reminders_task = _spawn_proof_reminders_task(app)

            # Portal Champion bomb/penalty takeover producer (Round 2). A task, so
            # it never delays startup; singleton per tick via a Redis lock inside.
            from backend.services.portal.challenge_events import (
                champion_producer_enabled,
                run_champion_event_producer,
            )

            if champion_producer_enabled():
                app.state._champion_event_producer_task = asyncio.create_task(
                    run_champion_event_producer(app)
                )
                logger.info("✅ Portal Champion event producer spawned")
            else:
                app.state._champion_event_producer_task = None
                logger.info(
                    "Portal Champion event producer disarmed (CHAMPION_EVENT_PRODUCER_ENABLED)"
                )

    init_task = asyncio.create_task(_background_light_init())
    app.state._init_task = init_task

    yield

    # Shutdown: cancel every WA outbox scheduler worker BEFORE closing the
    # pool they use (P9 — up to WA_OUTBOX_WORKERS tasks now, was a single task
    # pre-F1a).
    logger.info("🛑 [API PROCESS] Shutting down...")
    # A light init still retrying its pool (`_create_light_db_pool_with_retry`)
    # is cancelled FIRST: left alone it outlives the lifespan, and a retry that
    # succeeded during shutdown would open a pool the close below never sees.
    init_task = getattr(app.state, "_init_task", None)
    if init_task is not None and not init_task.done():
        init_task.cancel()
        try:
            await init_task
        except (asyncio.CancelledError, Exception):
            pass

    wa_tasks = getattr(app.state, "_wa_outbox_scheduler_tasks", None) or []
    for wa_task in wa_tasks:
        wa_task.cancel()
    for wa_task in wa_tasks:
        try:
            await wa_task
        except (asyncio.CancelledError, Exception):
            pass

    # Same order and the same reason: cancel the drain BEFORE the pool it holds
    # a connection from is closed, and await it so its `finally` gets to close
    # the httpx client it owns.
    garuda_task = getattr(app.state, "_garuda_outbox_scheduler_task", None)
    if garuda_task is not None:
        garuda_task.cancel()
        try:
            await garuda_task
        except (asyncio.CancelledError, Exception):
            pass

    # Same order and the same reason as the two tasks above: cancel before
    # the pool it acquires connections from is closed.
    purge_task = getattr(app.state, "_visa_oracle_sessions_purge_task", None)
    if purge_task is not None:
        purge_task.cancel()
        try:
            await purge_task
        except (asyncio.CancelledError, Exception):
            pass

    sweep_task = getattr(app.state, "_first_proof_sweep_task", None)
    if sweep_task is not None:
        sweep_task.cancel()
        try:
            await sweep_task
        except (asyncio.CancelledError, Exception):
            pass

    reminders_task = getattr(app.state, "_proof_reminders_task", None)
    if reminders_task is not None:
        reminders_task.cancel()
        try:
            await reminders_task
        except (asyncio.CancelledError, Exception):
            pass

    lead_purge_task = getattr(app.state, "_lead_intents_purge_task", None)
    if lead_purge_task is not None:
        lead_purge_task.cancel()
        try:
            await lead_purge_task
        except (asyncio.CancelledError, Exception):
            pass

    champion_task = getattr(app.state, "_champion_event_producer_task", None)
    if champion_task is not None:
        champion_task.cancel()
        try:
            await champion_task
        except (asyncio.CancelledError, Exception):
            pass

    from backend.services.hardening.console_probe import stop_console_probe_task

    await stop_console_probe_task(getattr(app.state, "console_probe_task", None))

    db_pool = getattr(app.state, "db_pool", None)
    if db_pool:
        await _close_db_pool(db_pool)
    from backend.app.rag_proxy import close_proxy_client

    await close_proxy_client()
    from backend.services.integrations.wa_inbox_bot import close_rag_client

    await close_rag_client()


def create_api_app() -> FastAPI:
    from fastapi import HTTPException
    from starlette.exceptions import HTTPException as StarletteHTTPException

    from backend.app.core.config import settings
    from backend.app.setup.exception_handlers import (
        general_exception_handler,
        http_exception_handler,
        starlette_http_exception_handler,
    )
    from backend.app.setup.logging_config import configure_logging
    from backend.app.setup.middleware_config import register_middleware
    from backend.app.setup.router_registration import include_light_routers
    from backend.core.plain_json import PlainJSONResponse

    configure_logging()

    api = FastAPI(
        title="Zantara API Worker",
        description="Light CRUD/auth/webhook process — no RAG",
        version=getattr(settings, "VERSION", "5.2.0"),
        lifespan=lifespan_light,
        docs_url="/docs"
        if getattr(settings, "ENVIRONMENT", "production") != "production"
        else None,
        redoc_url=None,
        default_response_class=PlainJSONResponse,
    )

    api.add_exception_handler(HTTPException, http_exception_handler)
    api.add_exception_handler(StarletteHTTPException, starlette_http_exception_handler)
    api.add_exception_handler(Exception, general_exception_handler)

    register_middleware(api)
    include_light_routers(api)

    # Setup rate limiter for article composer (must be after router inclusion, matching app_factory.py)
    from slowapi import _rate_limit_exceeded_handler
    from slowapi.errors import RateLimitExceeded

    from backend.app.routers import article_composer

    api.state.limiter = article_composer.limiter
    api.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # GARUDA VOA public router (`garuda_voa_public.py`) validates `result_id`
    # by hand, never as a Pydantic path constraint, so FastAPI's automatic
    # 422-on-any-parameterized-route default documents an outcome that
    # cannot occur on two of its operations. Same pattern as
    # `app_factory.py::create_app()`'s `_openapi_with_visa_decision_conditionals`
    # — chain onto `app.openapi`, never reassign it outright, so a future
    # wrapper here composes instead of clobbering this one.
    from backend.app.routers.garuda_voa_public import (
        mark_idempotency_key_required,
        strip_unreachable_validation_errors,
    )

    default_openapi = api.openapi

    def _openapi_with_garuda_voa_fix() -> dict:
        # Two scoped GARUDA transforms, composed in one wrapper: the 422
        # strip, and the `Idempotency-Key` required flag the frozen contract
        # declares and FastAPI cannot infer from an optional `Header`.
        return mark_idempotency_key_required(strip_unreachable_validation_errors(default_openapi()))

    api.openapi = _openapi_with_garuda_voa_fix

    # Proxy router: catches heavy routes and forwards to rag process
    # Must be added LAST (after all light routers)
    from backend.app.rag_proxy import create_proxy_router, is_proxy_enabled

    if is_proxy_enabled():
        api.include_router(create_proxy_router())
        logger.info("✅ RAG proxy router registered (forwarding to rag process)")
    else:
        logger.info("ℹ️ RAG proxy disabled (RAG_PROXY_ENABLED=false)")

    return api


app = create_api_app()
