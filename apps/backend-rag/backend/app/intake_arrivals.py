"""Private, read-only intake warnings for the supervisors of the whole review queue."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request

from backend.app.utils.crm_utils import is_crm_admin

router = APIRouter()
STATE = Path.home() / ".agent" / "decisions" / "state"
Freshness = Literal["fresh", "stale", "unknown"]

# enqueue commits the instance and its queue row together. Use first content
# arrival, never queue activity, a scan heartbeat, or a pipeline-version replay.
ARRIVALS_SQL = """
SELECT q.source, MAX(i.created_at) AS latest
  FROM document_instances i
  JOIN intake_queue q ON q.instance_id = i.id AND q.blob_hash = i.blob_hash
 WHERE i.created_at >= $1 AND q.created_at >= $1 AND i.byte_size > 0 AND q.source IN ('drive', 'whatsapp')
   AND i.first_source = q.source
   AND NOT EXISTS (
       SELECT 1 FROM document_instances older
        WHERE older.blob_hash = i.blob_hash AND older.created_at < i.created_at
   )
 GROUP BY q.source
"""


def _book_stamp(state: Path) -> datetime | None:
    try:
        # Only an applied reconciliation writes this receipt, after commit.
        # A check with zero changes is a valid reconciliation too.
        report = json.loads((state / "intake_book_mirror.json").read_text())
        if isinstance(report, dict) and report.get("applied") is True:
            return datetime.fromisoformat(report["at"])
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        pass
    return None


def _copy_stamp(state: Path) -> datetime | None:
    try:
        stamp = int((state / "dropbox_intake.last_ok").read_text())
        return datetime.fromtimestamp(stamp, UTC)
    except (OSError, ValueError, OverflowError):
        return None


def status(files: dict[str, datetime], now: datetime, state: Path) -> dict[str, Freshness]:
    def check(stamp: datetime | None, hours: int) -> Freshness:
        if stamp is None or stamp.tzinfo is None or stamp > now:
            return "unknown"
        return "stale" if now - stamp > timedelta(hours=hours) else "fresh"

    # No matching row in a successful lookback is evidence of silence.
    # Dropbox feeds Drive. Its copy receipt cannot clear a Drive warning.
    return {
        "whatsapp": check(files["whatsapp"], 40) if "whatsapp" in files else "stale",
        "drive": check(files["drive"], 24) if "drive" in files else "stale",
        "dropbox": check(_copy_stamp(state), 30),
        "book": check(_book_stamp(state), 1),  # six missed ten-minute intervals
    }


@router.get("/api/intake/review/health/arrivals")
async def arrivals(request: Request) -> dict[str, Freshness]:
    # Mounted only on the local reader, behind its live session check.
    if not is_crm_admin(request.state.user):
        raise HTTPException(403, "Review administrator required")
    start = datetime.now(UTC) - timedelta(hours=40)
    async with request.app.state.db_pool.acquire(timeout=2) as conn:
        rows = await conn.fetch(ARRIVALS_SQL, start, timeout=4)
    return await asyncio.to_thread(status, dict(rows), datetime.now(UTC), STATE)
