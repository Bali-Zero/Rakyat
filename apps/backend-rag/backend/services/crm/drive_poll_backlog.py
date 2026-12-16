"""How many Drive changes wait for the poll, and whether that number goes down.

The poll reads a slice of the changes feed every cycle and its heartbeat stays green even when
the feed is weeks long. This module measures it from the side: one task beside the poll counts
the changes after the poll's saved position (a count and the time of the oldest, nothing else
is kept) and saves the number every 6 hours. Only numbers, times and fixed words ever enter a
setting, an answer or a log line: no file, folder, client or company name.

``backlog_problem`` is red when, in four rounds (about a day), the queue did not get smaller
and the poll was behind the whole time. A queue that stands still at a constant delay of some
hours IS red: that is what the order asks. The hour of delay is there on purpose: a poll that
keeps up always has a few changes waiting, and two small numbers compared a day apart would
give false alarms. The comparison is between the two ends: after a burst on top of a long queue
the state can stay red for some rounds although the number is falling, and turns green when it
is below the one of four rounds before.

What is not promised: the measure lives in the poll's process and uses the same Drive quota (at
most 5 requests a second, for some minutes, four times a day when it works and at most once an
hour when it fails). What is promised: it cannot hold the poll's loop, connections or threads
and cannot change its data.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

import asyncpg

logger = logging.getLogger(__name__)

ROUNDS = 5  # four rounds between the two ends
MIN_LAG = timedelta(hours=1)
STALE_AFTER = timedelta(hours=24)
FUTURE_SLACK = timedelta(minutes=5)
BACKLOG_KEY = "drive_poll_backlog"
ATTEMPT_KEY = "drive_poll_backlog_attempt"
BACKLOG_LOCK_ID = 614_238_904_712  # its own key; the poll's is ..._711
ATTEMPT_EVERY_SECONDS = 3600
MEASURE_EVERY_SECONDS = 6 * 3600
LOOK_EVERY_SECONDS = 600
MAX_PAGES = 2000
WALK_SECONDS = 600
MEASURE_TIMEOUT_SECONDS = 900
PING_SECONDS = 30
CLOSE_SECONDS = 5
_FIELDS = "nextPageToken,newStartPageToken,changes(time)"


class Backlog(NamedTuple):
    waiting: int
    oldest_at: datetime | None
    complete: bool


class WalkStopped(Exception):
    """The measure was given up while a walk was running."""


def parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def count_waiting(
    drive_client: Any,
    start_token: str,
    *,
    stop: threading.Event | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    max_pages: int = MAX_PAGES,
    deadline_seconds: float = WALK_SECONDS,
) -> Backlog:
    """Walk the feed from the poll's position: a running count and the first change's time."""
    started = clock()
    token: str | None = start_token
    waiting, pages, oldest = 0, 0, None
    while True:
        if stop is not None and stop.is_set():
            raise WalkStopped
        for attempt in (1, 2):
            try:
                page = (
                    drive_client.service.changes()
                    .list(
                        pageToken=token,
                        fields=_FIELDS,
                        supportsAllDrives=True,
                        includeItemsFromAllDrives=True,
                        pageSize=1000,
                    )
                    .execute()
                )
                break
            except Exception:
                if attempt == 2:
                    raise
                sleep(1)
        changes = page.get("changes") or []
        if changes and waiting == 0:
            oldest = parse_time(changes[0].get("time"))
        waiting += len(changes)
        pages += 1
        token = page.get("nextPageToken")
        if not token:
            return Backlog(waiting, oldest, True)
        if pages >= max_pages or clock() - started >= deadline_seconds:
            return Backlog(waiting, oldest, False)
        sleep(0.2)


def read_record(raw: Any, now: datetime) -> list[dict[str, Any]] | None:
    """The saved rounds, validated whole; anything else is no record."""
    try:
        data = json.loads(raw) if isinstance(raw, str) else None
        rounds = data.get("rounds") if isinstance(data, dict) else None
        if not isinstance(rounds, list) or not 1 <= len(rounds) <= ROUNDS:
            return None
        clean: list[dict[str, Any]] = []
        for item in rounds:
            waiting = item["waiting"]
            if not isinstance(waiting, int) or isinstance(waiting, bool) or waiting < 0:
                return None
            if not isinstance(item["complete"], bool):
                return None
            at = parse_time(item["at"])
            oldest = item.get("oldest_at")
            oldest_at = parse_time(oldest) if oldest is not None else None
            if at is None or (oldest is not None and oldest_at is None):
                return None
            if at > now + FUTURE_SLACK or (oldest_at and oldest_at > now + FUTURE_SLACK):
                return None
            if clean and at < clean[-1]["at"]:
                return None
            clean.append(
                {"at": at, "waiting": waiting, "oldest_at": oldest_at, "complete": item["complete"]}
            )
        return clean
    except (KeyError, TypeError, AttributeError, ValueError, RecursionError):
        return None


def backlog_problem(
    rounds: list[dict[str, Any]] | None, record_updated_at: datetime | None, now: datetime
) -> str | None:
    """``not_measured``, ``too_many_to_count``, ``not_shrinking`` or None. Pure."""
    if not rounds or now - rounds[-1]["at"] >= STALE_AFTER:
        return "not_measured"
    if record_updated_at is not None and now - record_updated_at >= STALE_AFTER:
        return "not_measured"
    if not rounds[-1]["complete"]:
        return "too_many_to_count"
    if len(rounds) < ROUNDS or not all(r["complete"] for r in rounds):
        return None
    behind = all(
        r["waiting"] > 0 and (r["oldest_at"] is None or r["at"] - r["oldest_at"] > MIN_LAG)
        for r in rounds
    )
    if behind and rounds[-1]["waiting"] >= rounds[0]["waiting"]:
        return "not_shrinking"
    return None


def backlog_view(rounds: list[dict[str, Any]]) -> dict[str, Any]:
    """The answer's numbers, built by name from a validated record."""
    last = rounds[-1]
    return {
        "changes_waiting": last["waiting"],
        "at_least": not last["complete"],
        "oldest_change_at": last["oldest_at"].isoformat() if last["oldest_at"] else None,
        "measured_at": last["at"].isoformat(),
        "four_rounds_ago": rounds[0]["waiting"] if len(rounds) == ROUNDS else None,
    }


_DUE_SQL = """
SELECT NOT EXISTS (SELECT 1 FROM system_settings WHERE key = $1 AND updated_at IS NOT NULL
         AND updated_at <= NOW() AND updated_at > NOW() - make_interval(secs => $3))
   AND NOT EXISTS (SELECT 1 FROM system_settings WHERE key = $2 AND updated_at IS NOT NULL
         AND updated_at <= NOW() AND updated_at > NOW() - make_interval(secs => $4))
"""
_UPSERT_SQL = """
INSERT INTO system_settings (key, value, updated_at) VALUES ($1, $2, $3)
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at
"""


def _default_client() -> Any:
    from backend.services.integrations.service_account_drive_service import (
        ServiceAccountDriveService,
    )

    return ServiceAccountDriveService(validate_folders=False)


def _walk(make_client: Callable[[], Any], token: str, stop: threading.Event) -> Backlog:
    return count_waiting(make_client(), token, stop=stop)


async def _release(conn: Any) -> None:
    try:
        await asyncio.wait_for(conn.close(), CLOSE_SECONDS)
    except asyncio.CancelledError:
        conn.terminate()
        raise
    except Exception:  # a close that hangs or fails: never keep the lock
        conn.terminate()


class BacklogMeasure:
    """One measure at a time: one own connection, one own walker thread."""

    def __init__(
        self,
        database_url: str,
        *,
        connect: Callable[..., Any] = asyncpg.connect,
        make_client: Callable[[], Any] = _default_client,
    ) -> None:
        self.database_url = database_url
        self.connect = connect
        self.make_client = make_client
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="drive-backlog")
        self.walk_future: Any = None
        self.stop = threading.Event()

    @property
    def walking(self) -> bool:
        return self.walk_future is not None and not self.walk_future.done()

    async def measure(self) -> str:
        conn = await self.connect(self.database_url, timeout=30, command_timeout=30)
        self.stop = stop = threading.Event()
        try:
            if not await conn.fetchval("SELECT pg_try_advisory_lock($1)", BACKLOG_LOCK_ID):
                return "locked"
            if not await conn.fetchval(
                _DUE_SQL, ATTEMPT_KEY, BACKLOG_KEY, ATTEMPT_EVERY_SECONDS, MEASURE_EVERY_SECONDS
            ):
                return "not_due"
            token = await conn.fetchval(
                "SELECT value FROM system_settings WHERE key = 'drive_poll_page_token'"
            )
            if not token:
                return "no_position"
            await conn.execute(_UPSERT_SQL, ATTEMPT_KEY, "1", await conn.fetchval("SELECT NOW()"))
            self.walk_future = self.executor.submit(_walk, self.make_client, token, stop)
            wrapped = asyncio.wrap_future(self.walk_future)
            # An abandoned walk may fail later: read its error so the loop never logs its text.
            wrapped.add_done_callback(lambda f: f.cancelled() or f.exception())
            while not (await asyncio.wait({wrapped}, timeout=PING_SECONDS))[0]:
                await conn.fetchval("SELECT 1")  # a lost connection is a lost lock
            result: Backlog = wrapped.result()
            row = await conn.fetchrow(
                "SELECT NOW() AS now, (SELECT value FROM system_settings WHERE key = $1) AS value",
                BACKLOG_KEY,
            )
            now = row["now"]
            old = read_record(row["value"], now) or []
            entry = {
                "at": now.isoformat(),
                "waiting": result.waiting,
                "oldest_at": result.oldest_at.isoformat() if result.oldest_at else None,
                "complete": result.complete,
            }
            kept = [
                {
                    **r,
                    "at": r["at"].isoformat(),
                    "oldest_at": r["oldest_at"] and r["oldest_at"].isoformat(),
                }
                for r in old
            ]
            payload = json.dumps({"rounds": (kept + [entry])[-ROUNDS:]}, sort_keys=True)
            await conn.execute(_UPSERT_SQL, BACKLOG_KEY, payload, now)
            return "saved"
        finally:
            stop.set()
            await _release(conn)


async def run_backlog_loop(
    database_url: str,
    stop_event: asyncio.Event,
    *,
    measurer: BacklogMeasure | None = None,
    first_delay_seconds: float = 60,
    look_every_seconds: float = LOOK_EVERY_SECONDS,
    measure_timeout_seconds: float | None = None,
    name: str = "backlog",
) -> None:
    """The maintenance task: one look every 10 minutes; any failure is a warning, nothing saved."""
    measurer = measurer or BacklogMeasure(database_url)
    delay = first_delay_seconds
    try:
        while True:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=delay)
                return
            except TimeoutError:
                pass
            delay = look_every_seconds
            if measurer.walking:
                continue
            try:
                await asyncio.wait_for(
                    measurer.measure(), timeout=measure_timeout_seconds or MEASURE_TIMEOUT_SECONDS
                )
            except Exception as exc:
                logger.warning("Drive %s measure failed: %s", name, type(exc).__name__)
    finally:
        measurer.stop.set()
        measurer.executor.shutdown(wait=False, cancel_futures=True)
