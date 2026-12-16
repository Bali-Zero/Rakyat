"""How far behind the Drive poll is, and whether it is catching up.

The poll reads a bounded slice of the changes feed every cycle. When the feed is longer than a
slice, "there are more" can stay true for weeks without anything being registered, and the
heartbeat stays green. Two things say so here, both numbers and times only (no file name,
folder id, file id, client id or company name ever enters a value, a setting or a log line):

* ``next_progress``: pure, one step per cycle, remembers whether the oldest waiting change
  is getting younger over a window of cycles (``stuck`` when it is not);
* ``measure_backlog``: walks the feed from the saved position and counts what waits, per group
  of owner. It never writes the saved position and never reads a file.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from backend.services.crm.drive_poll_ownership import ownership_maps

WINDOW_CYCLES = 36  # 3 hours at one cycle every 300 s
MIN_LAG = timedelta(hours=1)
DOCUMENTS_CHUNK = 1000
# One measure walks at most 600,000 changes, for at most 8 minutes: with the 5 minutes of
# pause after it, the next heartbeat still comes before the 15 minutes of "stale".
MAX_PAGES = 600
DEADLINE_SECONDS = 480
_FOLDER_MIME = "application/vnd.google-apps.folder"
_FIELDS = (
    "nextPageToken,newStartPageToken,changes(time,removed,fileId,file(mimeType,trashed,parents))"
)


def parse_time(value: Any) -> datetime | None:
    """An RFC 3339 / ISO time as aware UTC; anything else is None."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _age_seconds(oldest_change_at: Any, now: datetime) -> float | None:
    oldest = parse_time(oldest_change_at)
    if oldest is None:
        return None
    return max(0.0, (now - oldest).total_seconds())


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def next_progress(
    previous: Any,
    *,
    more_pages: bool,
    oldest_change_at: Any,
    now: datetime,
) -> dict[str, Any]:
    """One cycle of the catch-up window. Pure; ``previous`` of any shape is never an error."""
    now_iso = now.isoformat()
    age = _age_seconds(oldest_change_at, now)
    if not more_pages:
        return {
            "cycles": 0,
            "start_age_seconds": None,
            "age_seconds": None,
            "stuck": False,
            "window_started_at": now_iso,
            "updated_at": now_iso,
        }

    prev = previous if isinstance(previous, dict) else {}
    stuck = prev.get("stuck") if isinstance(prev.get("stuck"), bool) else False
    cycles = prev.get("cycles")
    window_ok = (
        isinstance(cycles, int)
        and not isinstance(cycles, bool)
        and 1 <= cycles < WINDOW_CYCLES
        and "start_age_seconds" in prev
        and (prev["start_age_seconds"] is None or _is_number(prev["start_age_seconds"]))
        and parse_time(prev.get("window_started_at")) is not None
    )
    if window_ok:
        cycles += 1
        start_age = prev["start_age_seconds"]
        started_at = prev["window_started_at"]
    else:
        cycles, start_age, started_at = 1, age, now_iso

    if cycles >= WINDOW_CYCLES:
        # Unknown at either end is stuck: unknown is not healthy.
        stuck = (
            age is None
            or start_age is None
            or (age >= MIN_LAG.total_seconds() and age >= start_age)
        )
        cycles, start_age, started_at = 1, age, now_iso

    return {
        "cycles": cycles,
        "start_age_seconds": start_age,
        "age_seconds": age,
        "stuck": stuck,
        "window_started_at": started_at,
        "updated_at": now_iso,
    }


async def _documented_ids(pool: Any, file_ids: list[str]) -> set[str]:
    found: set[str] = set()
    async with pool.acquire() as conn:
        for start in range(0, len(file_ids), DOCUMENTS_CHUNK):
            rows = await conn.fetch(
                "SELECT file_id FROM documents WHERE file_id = ANY($1)",
                file_ids[start : start + DOCUMENTS_CHUNK],
            )
            found.update(row["file_id"] for row in rows)
    return found


async def measure_backlog(
    drive_service: Any,
    pool: Any,
    *,
    start_token: str,
    max_pages: int = MAX_PAGES,
    deadline_seconds: float = DEADLINE_SECONDS,
    clock: Callable[[], float] = time.monotonic,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, Any]:
    """Count what waits in the feed from ``start_token`` without moving anything.

    Read-only on the database and on Drive: no write of the saved position, no file read.
    ``complete`` is False when the page cap or the deadline stopped the walk (the numbers are
    then "at least").
    """
    async with pool.acquire() as conn:
        subfolders = await conn.fetch(
            "SELECT client_id, subfolder_name, subfolder_id FROM client_drive_subfolders",
        )
        clients = await conn.fetch(
            """SELECT id, google_drive_folder_id, drive_folder_id, client_type, deleted_at, status
               FROM clients""",
        )
        companies = await conn.fetch(
            """
            SELECT id, company_name, google_drive_folder_id, tax_dept_folder_id
            FROM companies
            WHERE google_drive_folder_id IS NOT NULL
               OR tax_dept_folder_id IS NOT NULL
            """,
        )
    _, root_folder_map = ownership_maps(subfolders, clients)
    client_folder_ids = {sf["subfolder_id"] for sf in subfolders}
    company_folder_ids = {
        company[key]
        for company in companies
        for key in ("google_drive_folder_id", "tax_dept_folder_id")
        if company[key]
    }

    started = clock()
    token: str | None = start_token
    pages = 0
    complete = False
    changes_waiting = 0
    oldest_change_at: str | None = None
    last_change_seen_at: str | None = None
    latest: dict[str, str | None] = {}  # file id -> its single parent, or None when not counted

    while token:
        if pages >= max_pages or (pages > 0 and clock() - started >= deadline_seconds):
            break
        request = drive_service.service.changes().list(
            pageToken=token,
            fields=_FIELDS,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
            pageSize=1000,
        )
        result = await asyncio.to_thread(request.execute)
        pages += 1
        for change in result.get("changes", []):
            changes_waiting += 1
            change_time = change.get("time")
            if oldest_change_at is None:
                oldest_change_at = change_time
            if change_time:
                last_change_seen_at = change_time
            file_id = change.get("fileId")
            if not file_id:
                continue
            info = change.get("file") or {}
            parents = info.get("parents") or []
            counted = (
                not change.get("removed")
                and bool(info)
                and not info.get("trashed")
                and info.get("mimeType") != _FOLDER_MIME
                and len(parents) == 1
            )
            latest[file_id] = parents[0] if counted else None
        token = result.get("nextPageToken")
        if not token:
            complete = True

    client_files: list[str] = []
    in_roots = in_company = 0
    unknown_parents: set[str] = set()
    in_unknown = 0
    for file_id, parent in latest.items():
        if parent is None:
            continue
        if parent in client_folder_ids:
            client_files.append(file_id)
        elif parent in root_folder_map:
            in_roots += 1
        elif parent in company_folder_ids:
            in_company += 1
        else:
            in_unknown += 1
            unknown_parents.add(parent)
    documented = await _documented_ids(pool, client_files) if client_files else set()

    return {
        "changes_waiting": changes_waiting,
        "complete": complete,
        "oldest_change_at": oldest_change_at,
        "last_change_seen_at": last_change_seen_at,
        "files_in_client_folders": sum(1 for f in client_files if f not in documented),
        "files_in_client_roots": in_roots,
        "files_in_company_folders": in_company,
        "files_in_unknown_folders": in_unknown,
        "unknown_folders": len(unknown_parents),
        "pages": pages,
        "measured_at": now().isoformat(),
    }
