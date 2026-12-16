"""Fly process-group worker for CRM Google Drive polling.

The HTTP API owns status and manual control only. This worker owns the periodic
Drive poll loop so Drive/DB/OCR import chains do not compete with user-facing
API requests inside the same Fly Machine. The worker also runs the CRM
knowledge-graph maintenance jobs (build-mediated and garbage-collect) in
its own task next to the long-running poll loop, never inline and never with --once.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import random
import signal
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
from googleapiclient.errors import HttpError

from backend.services.crm.drive_poll_backlog import measure_backlog, next_progress, parse_time
from backend.services.crm.drive_poll_ownership import drive_error_text
from backend.services.crm.drive_poll_service import poll_drive_changes
from backend.services.integrations.service_account_drive_service import ServiceAccountDriveService
from backend.workers.crm_kg_maintenance import load_kg_maintenance_config, run_maintenance_loop
from backend.workers.passport_ocr import run_passport_loop

logger = logging.getLogger(__name__)

PROGRESS_KEY = "drive_poll_progress"
BACKLOG_KEY = "drive_poll_backlog"
ATTEMPT_KEY = "drive_poll_backlog_attempt_at"
MEASURE_EVERY = timedelta(hours=6)
RETRY_AFTER = timedelta(hours=1)
_MEASURED_STATUSES = frozenset({"ok", "partial", "no_changes"})


@dataclass(frozen=True)
class DrivePollWorkerConfig:
    database_url: str
    interval_seconds: int
    jitter_seconds: int
    timeout_seconds: int
    inline_ocr: bool
    once: bool


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _env_bool(name: str, *, default: bool = False) -> bool:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, *, default: int, minimum: int, maximum: int) -> int:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    try:
        value = int(raw_value)
    except ValueError:
        logger.warning("Invalid %s=%r; using %s", name, raw_value, default)
        return default
    return max(minimum, min(value, maximum))


def load_config(argv: list[str] | None = None) -> DrivePollWorkerConfig:
    parser = argparse.ArgumentParser(description="Run the CRM Drive poll worker")
    parser.add_argument("--once", action="store_true", help="Run one poll cycle and exit")
    args = parser.parse_args(argv)

    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("DATABASE_URL is required")

    return DrivePollWorkerConfig(
        database_url=database_url,
        interval_seconds=_env_int(
            "DRIVE_POLL_WORKER_INTERVAL_SECONDS",
            default=300,
            minimum=30,
            maximum=3600,
        ),
        jitter_seconds=_env_int(
            "DRIVE_POLL_WORKER_JITTER_SECONDS",
            default=10,
            minimum=0,
            maximum=120,
        ),
        timeout_seconds=_env_int(
            "DRIVE_POLL_WORKER_TIMEOUT_SECONDS",
            default=840,
            minimum=60,
            maximum=86_400,
        ),
        inline_ocr=_env_bool("DRIVE_POLL_WORKER_INLINE_OCR", default=False),
        once=args.once or _env_bool("DRIVE_POLL_WORKER_ONCE", default=False),
    )


async def _upsert_setting(conn: asyncpg.Connection, key: str, value: str) -> None:
    await conn.execute(
        """
        INSERT INTO system_settings (key, value, updated_at)
        VALUES ($1, $2, NOW())
        ON CONFLICT (key) DO UPDATE
        SET value = EXCLUDED.value, updated_at = NOW()
        """,
        key,
        value,
    )


async def _record_state(
    pool: asyncpg.Pool,
    *,
    status: str,
    result: dict[str, Any] | None = None,
    error: str | None = None,
    started_at: str | None = None,
    finished_at: str | None = None,
) -> None:
    payload: dict[str, str] = {
        "drive_poll_worker_heartbeat_at": _utc_now_iso(),
        "drive_poll_worker_last_status": status,
    }
    if started_at:
        payload["drive_poll_worker_last_started_at"] = started_at
    if finished_at:
        payload["drive_poll_worker_last_finished_at"] = finished_at
    if result is not None:
        payload["drive_poll_worker_last_result"] = json.dumps(
            result,
            sort_keys=True,
            default=str,
        )
    if error is not None:
        payload["drive_poll_worker_last_error"] = error[:1000]

    async with pool.acquire() as conn:
        for key, value in payload.items():
            await _upsert_setting(conn, key, value)


async def _read_json_setting(pool: asyncpg.Pool, key: str) -> dict[str, Any] | None:
    async with pool.acquire() as conn:
        raw = await conn.fetchval("SELECT value FROM system_settings WHERE key = $1", key)
    if not isinstance(raw, str):
        return None
    try:
        decoded = json.loads(raw)
    except ValueError:
        return None
    return decoded if isinstance(decoded, dict) else None


async def _save_text_setting(pool: asyncpg.Pool, key: str, value: str) -> None:
    async with pool.acquire() as conn:
        await _upsert_setting(conn, key, value)


async def _read_attempt(pool: asyncpg.Pool, now: datetime) -> datetime | None:
    """The time of the last walk that started; unreadable or later than now is no attempt."""
    async with pool.acquire() as conn:
        raw = await conn.fetchval("SELECT value FROM system_settings WHERE key = $1", ATTEMPT_KEY)
    attempt = parse_time(raw)
    return attempt if attempt is not None and attempt <= now else None


async def _save_json_setting(pool: asyncpg.Pool, key: str, value: dict[str, Any]) -> None:
    async with pool.acquire() as conn:
        await _upsert_setting(conn, key, json.dumps(value, sort_keys=True))


async def _record_progress(pool: asyncpg.Pool, result: dict[str, Any], now: datetime) -> None:
    previous = await _read_json_setting(pool, PROGRESS_KEY)
    progress = next_progress(
        previous,
        more_pages=bool(result.get("more_pages")),
        oldest_change_at=result.get("oldest_change_time"),
        now=now,
    )
    await _save_json_setting(pool, PROGRESS_KEY, progress)


async def _record_backlog(pool: asyncpg.Pool, result: dict[str, Any], now: datetime) -> None:
    saved = await _read_json_setting(pool, BACKLOG_KEY)
    if not result.get("more_pages"):
        if saved is not None and saved.get("changes_waiting") == 0:
            return
        await _save_json_setting(
            pool,
            BACKLOG_KEY,
            {"changes_waiting": 0, "complete": True, "pages": 0, "measured_at": now.isoformat()},
        )
        return
    # A walk starts only when the last one started at least RETRY_AFTER ago, whatever its outcome
    # (a crash in the middle counts: the attempt is written before the walk), and the last good
    # measure is at least MEASURE_EVERY old. A saved zero is no measure once changes wait again.
    attempt = await _read_attempt(pool, now)
    if attempt is not None and now - attempt < RETRY_AFTER:
        return
    measured_at = parse_time(saved.get("measured_at")) if saved else None
    if saved is not None and saved.get("changes_waiting") == 0:
        measured_at = None
    if measured_at is not None and measured_at <= now and now - measured_at < MEASURE_EVERY:
        return
    async with pool.acquire() as conn:
        token = await conn.fetchval(
            "SELECT value FROM system_settings WHERE key = 'drive_poll_page_token'"
        )
    if not isinstance(token, str) or not token:
        return
    await _save_text_setting(pool, ATTEMPT_KEY, now.isoformat())
    measured = await measure_backlog(ServiceAccountDriveService(), pool, start_token=token)
    await _save_json_setting(pool, BACKLOG_KEY, measured)


async def _after_cycle(pool: asyncpg.Pool, result: dict[str, Any], now: datetime) -> None:
    """Measure and alarm once the cycle is recorded. A failure here is one warning by kind of
    error and changes nothing of the cycle: not its status, the saved position, nor the heartbeat."""
    if result.get("status") not in _MEASURED_STATUSES:
        return
    for name, step in (("progress", _record_progress), ("backlog", _record_backlog)):
        try:
            await step(pool, result, now)
        except Exception as exc:
            logger.warning("Drive poll worker: %s step failed (%s)", name, type(exc).__name__)


async def run_once(config: DrivePollWorkerConfig) -> dict[str, Any]:
    """Run one Drive poll cycle and persist worker heartbeat/result state."""
    started_at = _utc_now_iso()
    pool = await asyncpg.create_pool(config.database_url, min_size=1, max_size=1)
    try:
        await _record_state(pool, status="running", started_at=started_at)
        result = await asyncio.wait_for(
            poll_drive_changes(
                inline_ocr=config.inline_ocr,
                acquire_advisory_lock=True,
            ),
            timeout=config.timeout_seconds,
        )
        status = str(result.get("status", "unknown"))
        await _record_state(
            pool,
            status=status,
            result=result,
            error="",
            finished_at=_utc_now_iso(),
        )
        logger.info("Drive poll worker cycle finished: %s", result)
        await _after_cycle(pool, result, datetime.now(UTC))
        return result
    except TimeoutError:
        error = f"Drive poll worker exceeded {config.timeout_seconds}s"
        logger.error(error)
        await _record_state(
            pool,
            status="timeout",
            error=error,
            finished_at=_utc_now_iso(),
        )
        return {
            "status": "timeout",
            "error": error,
            "timeout_seconds": config.timeout_seconds,
        }
    except Exception as exc:
        if isinstance(exc, (HttpError, asyncpg.PostgresError)):
            logger.error(
                "Drive poll worker cycle failed: %s: %s",
                type(exc).__name__,
                drive_error_text(exc),
            )
        else:
            logger.exception("Drive poll worker cycle failed")
        safe_error = drive_error_text(exc)
        await _record_state(
            pool,
            status="error",
            error=safe_error,
            finished_at=_utc_now_iso(),
        )
        return {"status": "error", "error": safe_error}
    finally:
        await pool.close()


async def run_forever(config: DrivePollWorkerConfig) -> int:
    """Run the worker loop until SIGINT/SIGTERM."""
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def _request_stop() -> None:
        logger.info("Drive poll worker shutdown requested")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _request_stop)
        except NotImplementedError:
            signal.signal(sig, lambda *_args: _request_stop())

    kg_config = load_kg_maintenance_config()
    kg_task: asyncio.Task[None] | None = None
    passport_task: asyncio.Task[None] | None = None
    if not config.once:
        # CRM KG maintenance belongs to the long-running worker, not --once. It runs in
        # its own task and the poll loop never awaits it, so a stuck maintenance call
        # stalls maintenance only, until the worker restarts.
        kg_task = asyncio.create_task(
            run_maintenance_loop(config.database_url, kg_config, stop_event),
            name="crm-kg-maintenance",
        )
        kg_task.add_done_callback(_log_maintenance_task_end)
        passport_task = asyncio.create_task(
            run_passport_loop(config.database_url, stop_event), name="crm-passport-ocr"
        )
        passport_task.add_done_callback(_log_maintenance_task_end)

    try:
        while not stop_event.is_set():
            await run_once(config)
            if config.once:
                return 0

            sleep_seconds = config.interval_seconds
            if config.jitter_seconds:
                sleep_seconds += random.randint(0, config.jitter_seconds)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=sleep_seconds)
            except TimeoutError:
                continue
    finally:
        stop_event.set()
        pending = {task for task in (kg_task, passport_task) if task and not task.done()}
        if pending:
            for task in pending:
                task.cancel()
            # Best effort: wait briefly for the task's cleanup. This does not bound
            # process exit; Fly's kill_timeout does.
            await asyncio.wait(pending, timeout=10)

    return 0


def _log_maintenance_task_end(task: asyncio.Task[None]) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.error(
            "CRM worker task %s ended unexpectedly (%s)", task.get_name(), type(exc).__name__
        )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        config = load_config(argv)
        return asyncio.run(run_forever(config))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        if isinstance(exc, (HttpError, asyncpg.PostgresError)):
            logger.error(
                "Drive poll worker fatal error: %s: %s",
                type(exc).__name__,
                drive_error_text(exc),
            )
        else:
            logger.exception("Drive poll worker fatal error: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
