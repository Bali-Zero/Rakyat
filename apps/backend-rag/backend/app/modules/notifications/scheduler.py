"""
Notification Scheduler
======================
Scheduled task runner for automated notifications.

Runs daily at 09:00 in the zone the trigger takes when none is given: the host's local zone, which
is UTC on Fly (BALI_TZ is the scheduler's zone and is not passed to a trigger built here). That is
17:00 Bali, not 09:00 Bali; the hour is deliberately unchanged.
Can be triggered manually via API.
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

import asyncpg
from apscheduler.events import EVENT_JOB_MISSED
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

from backend.app.modules.notifications.checker import AlertDeduplicator, ExpiryChecker
from backend.app.modules.notifications.router import get_clients_from_db
from backend.app.modules.notifications.service import NotificationService
from backend.app.utils.log_safety import describe_error, error_location

logger = logging.getLogger(__name__)

# Bali timezone (WITA = UTC+8)
BALI_TZ = "Asia/Makassar"

DAILY_CHECK_HOUR = 9
# A job that starts late (busy loop, a restart across its minute) still runs inside this window.
DAILY_GRACE_S = 3600
HOURLY_GRACE_S = 3000  # a bit under the hour, so a late run never meets the next one
CATCHUP_DELAY_S = 30  # the catch-up runs this long after the start, never inside it


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class NotificationScheduler:
    """Scheduler for automated notification tasks."""

    def __init__(self, db_pool: asyncpg.Pool | None = None) -> None:
        self.scheduler: AsyncIOScheduler | None = None
        self.is_running = False
        self.db_pool = db_pool
        self._daily_check_lock = asyncio.Lock()
        self._send_lock = asyncio.Lock()

    async def start(self) -> None:
        """Start the scheduler."""
        if self.is_running:
            logger.warning("Scheduler already running")
            return

        self.scheduler = AsyncIOScheduler(timezone=BALI_TZ)
        self.scheduler.add_listener(self._on_job_missed, EVENT_JOB_MISSED)

        # Schedule daily check at 09:00 (the host's zone: UTC on Fly, see the module docstring)
        trigger = CronTrigger(hour=DAILY_CHECK_HOUR, minute=0)
        self.scheduler.add_job(
            self._daily_check,
            trigger=trigger,
            misfire_grace_time=DAILY_GRACE_S,
            coalesce=True,
            max_instances=1,
            id="daily_notification_check",
            name="Daily Expiry Check",
            replace_existing=True,
        )

        # Schedule hourly check for any missed alerts
        self.scheduler.add_job(
            self._send_pending_alerts,
            trigger=CronTrigger(minute=0),  # Every hour
            misfire_grace_time=HOURLY_GRACE_S,
            coalesce=True,
            max_instances=1,
            id="hourly_pending_send",
            name="Send Pending Alerts",
            replace_existing=True,
        )

        now = _utcnow()
        due = now.astimezone(trigger.timezone).replace(
            hour=DAILY_CHECK_HOUR, minute=0, second=0, microsecond=0
        )
        if self.db_pool and now >= due:
            # Started after today's time: the check may have been lost with the old process.
            self.scheduler.add_job(
                self._catch_up_daily_check,
                trigger=DateTrigger(run_date=now + timedelta(seconds=CATCHUP_DELAY_S)),
                args=[due],
                id="daily_check_catchup",
                name="Daily Expiry Check Catch-up",
                replace_existing=True,
                misfire_grace_time=DAILY_GRACE_S,
            )

        self.scheduler.start()
        self.is_running = True

        logger.info(
            "Notification scheduler started",
            extra={"timezone": BALI_TZ, "scheduled_jobs": len(self.scheduler.get_jobs())},
        )

    async def stop(self) -> None:
        """Stop the scheduler."""
        if self.scheduler:
            self.scheduler.shutdown()
            self.is_running = False
            logger.info("Notification scheduler stopped")

    @staticmethod
    def _on_job_missed(event: object) -> None:
        logger.warning("Scheduled job missed its window: %s", getattr(event, "job_id", "unknown"))

    async def _catch_up_daily_check(self, due: datetime) -> None:
        """Run today's check once if nothing was written since its time (reads only otherwise)."""
        try:
            async with self.db_pool.acquire() as conn:
                done = await conn.fetchval(
                    "SELECT EXISTS (SELECT 1 FROM notification_alerts WHERE created_at >= $1)",
                    due,
                )
        except Exception as e:
            # Fail open, as the deduplicator does: a repeated check is harmless, a lost one is not.
            logger.error("Catch-up trace query failed: %s", describe_error(e))
            done = False
        if done:
            return
        logger.warning("Daily expiry check left no trace today, running it late")
        await self._daily_check()

    async def _daily_check(self) -> None:
        """Run daily expiry check. Uses lock to prevent concurrent execution."""
        if self._daily_check_lock.locked():
            logger.warning("Daily check already running, skipping")
            return

        async with self._daily_check_lock:
            logger.info("Starting daily expiry check")

            try:
                pool = self.db_pool
                if not pool:
                    logger.error("Database pool not available for scheduler")
                    return

                # Get all active clients
                clients = await get_clients_from_db(pool)

                if not clients:
                    logger.info("No clients to check")
                    return

                # Run expiry check
                checker = ExpiryChecker()
                alerts = checker.check_all_clients(clients)

                # Filter duplicates
                deduplicator = AlertDeduplicator(pool)
                new_alerts = []

                for alert in alerts:
                    should_send = await deduplicator.should_send_alert(
                        alert.client_id,
                        alert.alert_type,
                        min_days_between=1,  # Max 1 alert per day per type
                    )
                    if should_send:
                        new_alerts.append(alert)

                # Store alerts in database
                async with pool.acquire() as conn:
                    for alert in new_alerts:
                        await conn.execute(
                            """
                            INSERT INTO notification_alerts
                            (client_id, alert_type, status, message, email_subject, email_body, created_at)
                            VALUES ($1, $2, $3, $4, $5, $6, $7)
                            ON CONFLICT (client_id, alert_type, created_date)
                            DO NOTHING
                            """,
                            alert.client_id,
                            alert.alert_type.value,
                            alert.status.value,
                            alert.message,
                            alert.email_subject,
                            alert.email_body,
                            alert.created_at,
                        )

                logger.info(
                    "Daily check completed",
                    extra={
                        "clients_checked": len(clients),
                        "alerts_generated": len(alerts),
                        "new_alerts": len(new_alerts),
                    },
                )

                # Immediately send alerts
                await self._send_pending_alerts()

            except Exception as e:
                logger.error("Daily check failed: %s at %s", describe_error(e), error_location(e))

    async def _send_pending_alerts(self) -> None:
        """Send all pending alerts. Uses lock to prevent concurrent execution."""
        if self._send_lock.locked():
            logger.debug("Send pending already running, skipping")
            return

        async with self._send_lock:
            try:
                pool = self.db_pool
                if not pool:
                    logger.error("Database pool not available for scheduler")
                    return
                service = NotificationService(pool)

                pending = await service.get_pending_alerts()

                if not pending:
                    return

                async def get_client_email(client_id: int) -> str | None:
                    async with pool.acquire() as conn:
                        return await conn.fetchval(
                            "SELECT email FROM clients WHERE id = $1",
                            client_id,
                        )

                results = await service.process_alerts_batch(pending, get_client_email)

                successful = sum(1 for r in results if r.success)

                logger.info(
                    "Pending alerts sent",
                    extra={
                        "total": len(results),
                        "successful": successful,
                        "failed": len(results) - successful,
                    },
                )

            except Exception as e:
                logger.error(
                    "Failed to send pending alerts: %s at %s", describe_error(e), error_location(e)
                )


# Global scheduler instance
_scheduler: NotificationScheduler | None = None
_init_lock = asyncio.Lock()


async def init_scheduler(db_pool: asyncpg.Pool | None = None) -> NotificationScheduler:
    """Initialize and start the global scheduler. Thread-safe via lock."""
    global _scheduler
    async with _init_lock:
        if _scheduler and _scheduler.is_running:
            logger.warning("Scheduler already initialized, returning existing instance")
            return _scheduler
        _scheduler = NotificationScheduler(db_pool=db_pool)
        await _scheduler.start()
        return _scheduler


async def stop_scheduler() -> None:
    """Stop the global scheduler."""
    global _scheduler
    if _scheduler:
        await _scheduler.stop()
        _scheduler = None


def get_scheduler() -> NotificationScheduler | None:
    """Get the global scheduler instance."""
    return _scheduler
