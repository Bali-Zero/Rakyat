"""Tests for the Drive poll backlog measure and the catch-up window (synthetic data only)."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.crm.drive_poll_backlog import (
    MIN_LAG,
    WINDOW_CYCLES,
    measure_backlog,
    next_progress,
)

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
STEP = timedelta(seconds=300)
FOLDER = "application/vnd.google-apps.folder"


def _run_cycles(
    count: int,
    ages: list[float] | float | None,
    *,
    previous: Any = None,
    roundtrip: bool = False,
    start: datetime = T0,
) -> tuple[dict[str, Any], datetime]:
    """Feed `count` cycles; `ages` is the age (seconds) of the oldest change at each cycle."""
    state = previous
    now = start
    for i in range(count):
        age = ages[i] if isinstance(ages, list) else ages
        oldest = None if age is None else (now - timedelta(seconds=age)).isoformat()
        state = next_progress(state, more_pages=True, oldest_change_at=oldest, now=now)
        if roundtrip:
            state = json.loads(json.dumps(state))
        now += STEP
    return state, now


HOUR = 3600.0


def test_stuck_changes_only_on_the_36th_cycle() -> None:
    assert WINDOW_CYCLES == 36 and MIN_LAG == timedelta(hours=1)
    state, _ = _run_cycles(WINDOW_CYCLES - 1, 2 * HOUR)
    assert state["stuck"] is False
    state, _ = _run_cycles(WINDOW_CYCLES, 2 * HOUR)
    assert state["stuck"] is True


def test_age_growing_or_equal_is_stuck_lower_is_not() -> None:
    grow = [2 * HOUR + i * 300 for i in range(WINDOW_CYCLES)]
    assert _run_cycles(WINDOW_CYCLES, grow)[0]["stuck"] is True
    equal = [2 * HOUR] * WINDOW_CYCLES
    assert _run_cycles(WINDOW_CYCLES, equal)[0]["stuck"] is True
    lower = [3 * HOUR - i * 60 for i in range(WINDOW_CYCLES)]
    assert _run_cycles(WINDOW_CYCLES, lower)[0]["stuck"] is False


def test_age_under_min_lag_is_not_stuck() -> None:
    age = MIN_LAG.total_seconds() - 1
    assert _run_cycles(WINDOW_CYCLES, age)[0]["stuck"] is False


def test_unknown_age_at_either_end_is_stuck() -> None:
    assert _run_cycles(WINDOW_CYCLES, None)[0]["stuck"] is True
    start_unknown = [None] + [2 * HOUR] * (WINDOW_CYCLES - 1)
    assert _run_cycles(WINDOW_CYCLES, start_unknown)[0]["stuck"] is True
    end_unknown = [3 * HOUR] * (WINDOW_CYCLES - 1) + [None]
    assert _run_cycles(WINDOW_CYCLES, end_unknown)[0]["stuck"] is True


def test_red_clears_at_the_first_cycle_that_has_caught_up_not_at_a_window_end() -> None:
    state, now = _run_cycles(WINDOW_CYCLES, 2 * HOUR)
    assert state["stuck"] is True
    state, now = _run_cycles(1, 30.0, previous=state, start=now)
    assert state["stuck"] is False  # age known and under MIN_LAG: healthy at once
    assert state["cycles"] == 2  # the window is not touched


def test_red_stays_red_while_the_delay_is_still_over_min_lag_even_if_it_shrinks() -> None:
    state, now = _run_cycles(WINDOW_CYCLES, 5 * HOUR)
    assert state["stuck"] is True
    shrinking = [4 * HOUR - i * 300 for i in range(WINDOW_CYCLES)]  # better, never under 1 hour
    state, now = _run_cycles(WINDOW_CYCLES, shrinking, previous=state, start=now)
    assert state["stuck"] is True  # a full window of improvement does not clear it


def test_unknown_age_keeps_red_and_a_closed_window_does_not_clear_it() -> None:
    state, now = _run_cycles(WINDOW_CYCLES, 2 * HOUR)
    state, now = _run_cycles(1, None, previous=state, start=now)
    assert state["stuck"] is True
    state, _ = _run_cycles(WINDOW_CYCLES, None, previous=state, start=now)
    assert state["stuck"] is True


def test_a_state_of_the_old_shape_is_still_read() -> None:
    old = {
        "cycles": 10,
        "start_age_seconds": 7200.0,
        "age_seconds": 7300.0,
        "stuck": True,
        "window_started_at": T0.isoformat(),
        "updated_at": T0.isoformat(),
    }
    state, _ = _run_cycles(1, 3 * HOUR, previous=old, start=T0 + STEP)
    assert state["stuck"] is True and state["cycles"] == 11
    assert set(state) == set(old)
    state, _ = _run_cycles(1, 600.0, previous=old, start=T0 + STEP)
    assert state["stuck"] is False


def _simulate(arrivals: list[int], read_per_cycle: int = 10) -> list[dict[str, Any]]:
    """The poll against a feed: `arrivals[i]` changes land before cycle i; the poll reads
    `read_per_cycle` oldest first. Returns the progress state after each cycle. Pure."""
    from collections import deque

    queue: deque[datetime] = deque()
    state: Any = None
    now = T0
    states = []
    for arriving in arrivals:
        for k in range(arriving):  # spread inside the 5 minutes
            queue.append(now - STEP + STEP * (k + 1) / max(arriving, 1))
        for _ in range(min(read_per_cycle, len(queue))):
            queue.popleft()
        state = next_progress(
            state,
            more_pages=bool(queue),
            oldest_change_at=queue[0].isoformat() if queue else None,
            now=now,
        )
        states.append(state)
        now += STEP
    return states


def _changes_of(states: list[dict[str, Any]]) -> tuple[int, int]:
    reds = greens = 0
    last = False
    for state in states:
        if state["stuck"] and not last:
            reds += 1
        if last and not state["stuck"]:
            greens += 1
        last = state["stuck"]
    return reds, greens


def test_simulation_thirty_days_of_a_feed_faster_than_the_poll_is_one_change_to_red() -> None:
    cycles_per_day = 288
    day = [18] * 192 + [2] * 96  # 16 busy hours, 8 quiet nights
    arrivals = day * 30
    assert sum(day) > 10 * cycles_per_day  # the feed is faster than the poll, over a day
    states = _simulate(arrivals)
    reds, greens = _changes_of(states)
    assert (reds, greens) == (1, 0)
    assert states[-1]["stuck"] is True


def test_simulation_a_burst_is_red_until_the_delay_is_under_one_hour_then_green_once() -> None:
    # 1,500 changes in one cycle, then a trickle of 1 per cycle; the poll reads 10 per cycle.
    arrivals = [1500] + [1] * 400
    states = _simulate(arrivals)
    reds, greens = _changes_of(states)
    assert (reds, greens) == (1, 1)
    first_red = next(i for i, st in enumerate(states) if st["stuck"])
    first_green = next(i for i in range(first_red, len(states)) if not states[i]["stuck"])
    assert first_red == WINDOW_CYCLES - 1  # the end of the first window
    for i in range(first_red, first_green):
        assert states[i]["stuck"] is True
    assert states[first_green]["age_seconds"] < MIN_LAG.total_seconds()
    assert all(st["stuck"] is False for st in states[first_green:])  # green, and it stays
    assert all(st["age_seconds"] >= MIN_LAG.total_seconds() for st in states[first_red:first_green])


def test_drained_feed_resets_the_window_and_stuck() -> None:
    state, now = _run_cycles(WINDOW_CYCLES, 2 * HOUR)
    drained = next_progress(state, more_pages=False, oldest_change_at=None, now=now)
    assert drained["stuck"] is False
    assert drained["cycles"] == 0
    after, _ = _run_cycles(WINDOW_CYCLES - 1, 2 * HOUR, previous=drained, start=now)
    assert after["stuck"] is False  # a fresh window: 35 cycles say nothing


@pytest.mark.parametrize(
    "garbled",
    [
        None,
        "x",
        42,
        [],
        {},
        {"cycles": "3"},
        {"cycles": True, "start_age_seconds": 1.0, "window_started_at": T0.isoformat()},
        {"cycles": 5, "start_age_seconds": "old", "window_started_at": T0.isoformat()},
        {"cycles": 5, "start_age_seconds": 1.0, "window_started_at": "never"},
        {"cycles": 99, "start_age_seconds": 1.0, "window_started_at": T0.isoformat()},
        {"cycles": 5, "stuck": "yes"},
    ],
)
def test_garbled_previous_is_no_window_and_never_raises(garbled: Any) -> None:
    state = next_progress(garbled, more_pages=True, oldest_change_at=None, now=T0)
    assert state["cycles"] == 1
    assert state["stuck"] is False


def test_slow_recovery_never_goes_red() -> None:
    state: Any = None
    now = T0
    age = 20 * HOUR
    for window in range(10):  # ten windows, the oldest change is 1 hour younger in each
        before_last = WINDOW_CYCLES - 1 if window == 0 else WINDOW_CYCLES - 2
        state, now = _run_cycles(before_last, age, previous=state, start=now)
        age -= HOUR
        state, now = _run_cycles(1, age, previous=state, start=now)
        assert state["stuck"] is False


def test_a_restart_between_cycles_loses_nothing() -> None:
    plain, _ = _run_cycles(WINDOW_CYCLES, 2 * HOUR)
    restarted, _ = _run_cycles(WINDOW_CYCLES, 2 * HOUR, roundtrip=True)
    assert restarted == plain
    mid, now = _run_cycles(20, 2 * HOUR, roundtrip=True)
    rest, _ = _run_cycles(WINDOW_CYCLES - 20, 2 * HOUR, previous=mid, roundtrip=True, start=now)
    assert rest["stuck"] is True


# ----------------------------------------------------------------------------- measure


class _Acquire:
    def __init__(self, conn: Any) -> None:
        self.conn = conn

    async def __aenter__(self) -> Any:
        return self.conn

    async def __aexit__(self, *_args: Any) -> bool:
        return False


class _Pool:
    """A pool that knows the three ownership tables and `documents`, and records every SQL."""

    def __init__(self, *, documented: set[str] | None = None) -> None:
        self.sqls: list[str] = []
        self.documents_calls: list[list[str]] = []
        self.documented = documented or set()
        self.conn = MagicMock()
        self.conn.fetch = AsyncMock(side_effect=self._fetch)
        self.conn.execute = AsyncMock(side_effect=self._record)
        self.conn.fetchval = AsyncMock(side_effect=self._record)
        self.conn.fetchrow = AsyncMock(side_effect=self._record)

    async def _record(self, sql: str, *_args: Any) -> None:
        self.sqls.append(sql)

    async def _fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        self.sqls.append(sql)
        if "FROM client_drive_subfolders" in sql:
            return [{"client_id": 1, "subfolder_name": "Docs", "subfolder_id": "sub-a"}]
        if "FROM clients" in sql:
            return [
                {
                    "id": 1,
                    "google_drive_folder_id": "root-1",
                    "drive_folder_id": None,
                    "client_type": "individual",
                    "deleted_at": None,
                    "status": "active",
                }
            ]
        if "FROM companies" in sql:
            return [
                {
                    "id": 7,
                    "company_name": "Synthetic Co",
                    "google_drive_folder_id": "co-1",
                    "tax_dept_folder_id": None,
                }
            ]
        if "FROM documents" in sql:
            self.documents_calls.append(list(args[0]))
            return [{"file_id": f} for f in args[0] if f in self.documented]
        raise AssertionError(sql)

    def acquire(self) -> _Acquire:
        return _Acquire(self.conn)


def _change(file_id: str, parent: str | None, time: str, **extra: Any) -> dict[str, Any]:
    file_info: dict[str, Any] = {"mimeType": "application/pdf", "trashed": False}
    if parent is not None:
        file_info["parents"] = [parent]
    file_info.update(extra)
    return {"fileId": file_id, "time": time, "removed": False, "file": file_info}


class _Drive:
    """changes().list(...).execute() served from a list of pages."""

    def __init__(self, pages: list[dict[str, Any]], *, error: Exception | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.executes: list[dict[str, Any]] = []
        self._pages = pages
        self._error = error
        self.service = MagicMock()
        self.service.changes.return_value.list.side_effect = self._list

    def _list(self, **kwargs: Any) -> MagicMock:
        self.calls.append(kwargs)
        request = MagicMock()
        page = None if self._error is not None else self._pages[len(self.calls) - 1]

        def execute(**kwargs: Any) -> dict[str, Any]:
            self.executes.append(kwargs)
            if self._error is not None:
                raise self._error
            return page  # type: ignore[return-value]

        request.execute = execute
        return request


def _pages_of(changes: list[dict[str, Any]], per_page: int) -> list[dict[str, Any]]:
    chunks = [changes[i : i + per_page] for i in range(0, len(changes), per_page)] or [[]]
    pages = [{"changes": c, "nextPageToken": f"t{i + 1}"} for i, c in enumerate(chunks)]
    pages[-1].pop("nextPageToken")
    pages[-1]["newStartPageToken"] = "fresh"
    return pages


def _now() -> datetime:
    return T0


async def test_measure_three_pages_and_the_four_groups() -> None:
    changes = [
        _change("f1", "sub-a", "2026-11-20T01:00:00Z"),
        _change("f2", "root-1", "2026-11-20T02:00:00Z"),
        _change("f3", "co-1", "2026-11-20T03:00:00Z"),
        _change("f4", "mystery-1", "2026-11-20T04:00:00Z"),
        _change("f5", "mystery-1", "2026-11-20T05:00:00Z"),
        _change("f6", "mystery-2", "2026-11-20T06:00:00Z"),
        _change("fd", "sub-a", "2026-11-20T07:00:00Z", mimeType=FOLDER),
        _change("fn", None, "2026-11-20T08:00:00Z"),
    ]
    drive = _Drive(_pages_of(changes, 3))
    pool = _Pool()
    result = await measure_backlog(drive, pool, start_token="start", now=_now)
    assert result == {
        "changes_waiting": 8,
        "complete": True,
        "oldest_change_at": "2026-11-20T01:00:00Z",
        "last_change_seen_at": "2026-11-20T08:00:00Z",
        "files_in_client_folders": 1,
        "files_in_refused_folders": 0,
        "files_in_client_roots": 1,
        "files_in_company_folders": 1,
        "files_in_unknown_folders": 3,
        "unknown_folders": 2,
        "pages": 3,
        "measured_at": T0.isoformat(),
    }
    assert [c["pageToken"] for c in drive.calls] == ["start", "t1", "t2"]
    assert all(c["pageSize"] == 1000 for c in drive.calls)
    assert drive.calls[0]["fields"] == (
        "nextPageToken,newStartPageToken,changes(time,removed,fileId,file(mimeType,trashed,parents))"
    )


async def test_a_file_seen_twice_counts_once_and_its_last_state_wins() -> None:
    twice = [
        _change("f1", "sub-a", "2026-11-20T01:00:00Z"),
        _change("f1", "sub-a", "2026-11-20T02:00:00Z"),
        _change("f2", "sub-a", "2026-11-20T03:00:00Z"),
        _change("f2", "sub-a", "2026-11-20T04:00:00Z", trashed=True),
        _change("f3", "sub-a", "2026-11-20T05:00:00Z"),
    ]
    twice.append({"fileId": "f3", "time": "2026-11-20T06:00:00Z", "removed": True})
    result = await measure_backlog(_Drive(_pages_of(twice, 10)), _Pool(), start_token="s", now=_now)
    assert result["changes_waiting"] == 6
    assert result["files_in_client_folders"] == 1  # f1 only: f2 trashed later, f3 removed later


async def test_a_file_already_in_documents_is_not_counted_and_checks_go_in_chunks() -> None:
    many = [_change(f"f{i}", "sub-a", "2026-11-20T01:00:00Z") for i in range(2005)]
    pool = _Pool(documented={"f0", "f1500"})
    result = await measure_backlog(_Drive(_pages_of(many, 1000)), pool, start_token="s", now=_now)
    assert result["files_in_client_folders"] == 2003
    assert [len(call) for call in pool.documents_calls] == [1000, 1000, 5]


async def test_page_cap_and_deadline_say_not_complete() -> None:
    changes = [_change(f"f{i}", "sub-a", "2026-11-20T01:00:00Z") for i in range(6)]
    capped = await measure_backlog(
        _Drive(_pages_of(changes, 2)), _Pool(), start_token="s", max_pages=2, now=_now
    )
    assert capped["complete"] is False
    assert capped["pages"] == 2
    assert capped["changes_waiting"] == 4

    ticks = iter([0.0, 10.0, 999.0, 999.0, 999.0])
    late = await measure_backlog(
        _Drive(_pages_of(changes, 2)),
        _Pool(),
        start_token="s",
        deadline_seconds=240,
        clock=lambda: next(ticks),
        now=_now,
    )
    assert late["complete"] is False
    assert late["pages"] == 2  # the first page is always read, the third is past the deadline


async def test_measure_never_writes_the_saved_position_nor_anything() -> None:
    pool = _Pool()
    changes = [_change("f1", "sub-a", "2026-11-20T01:00:00Z")]
    await measure_backlog(_Drive(_pages_of(changes, 1)), pool, start_token="s", now=_now)
    assert pool.sqls
    for sql in pool.sqls:
        upper = sql.upper()
        assert "DRIVE_POLL_PAGE_TOKEN" not in upper
        assert not re.search(r"\b(INSERT|UPDATE|DELETE)\b", upper)
    drive = _Drive(_pages_of(changes, 1))
    await measure_backlog(drive, pool, start_token="s", now=_now)
    drive.service.files.assert_not_called()


async def test_a_registered_folder_the_poll_refuses_has_its_own_number() -> None:
    class _TwoOwners(_Pool):
        async def _fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
            rows = await super()._fetch(sql, *args)
            if "FROM client_drive_subfolders" in sql:  # a second owner makes sub-a ambiguous
                return rows + [{"client_id": 2, "subfolder_name": "Docs", "subfolder_id": "sub-a"}]
            return rows

    changes = [_change("f1", "sub-a", "2026-11-20T01:00:00Z")]
    result = await measure_backlog(
        _Drive(_pages_of(changes, 1)), _TwoOwners(), start_token="s", now=_now
    )
    assert result["files_in_client_folders"] == 0
    assert result["files_in_refused_folders"] == 1
    assert result["files_in_unknown_folders"] == 0


async def test_a_file_with_two_parents_is_counted_nowhere() -> None:
    two = _change("f1", "sub-a", "2026-11-20T01:00:00Z")
    two["file"]["parents"] = ["sub-a", "root-1"]
    result = await measure_backlog(_Drive(_pages_of([two], 1)), _Pool(), start_token="s", now=_now)
    assert result["changes_waiting"] == 1
    assert result["files_in_client_folders"] == 0
    assert result["files_in_client_roots"] == 0
    assert result["files_in_unknown_folders"] == 0


async def test_the_limits_are_600_pages_and_420_seconds() -> None:
    from backend.services.crm import drive_poll_backlog as module

    assert (module.MAX_PAGES, module.DEADLINE_SECONDS) == (600, 420)
    # 601 pages are there; the walk stops at 600 with its default limit.
    pages = [{"changes": [], "nextPageToken": f"t{i}"} for i in range(700)]
    capped = await measure_backlog(_Drive(pages), _Pool(), start_token="s", now=_now)
    assert capped["pages"] == 600 and capped["complete"] is False
    # The clock moves 60 s at every reading: the 8th check reads 420 s and stops the walk.
    ticks = iter(range(0, 100_000, 60))
    timed = await measure_backlog(
        _Drive(pages), _Pool(), start_token="s", clock=lambda: float(next(ticks)), now=_now
    )
    assert timed["pages"] == 7


async def test_every_page_request_is_retried_by_the_client() -> None:
    drive = _Drive(_pages_of([_change("f1", "sub-a", "2026-11-20T01:00:00Z")], 1))
    await measure_backlog(drive, _Pool(), start_token="s", now=_now)
    assert drive.calls  # one page read
    assert drive.executes and all(kwargs == {"num_retries": 2} for kwargs in drive.executes)


async def test_a_drive_error_propagates_and_nothing_is_written() -> None:
    pool = _Pool()
    with pytest.raises(OSError):
        await measure_backlog(_Drive([], error=OSError("down")), pool, start_token="s", now=_now)
    assert not any("INSERT" in s.upper() or "UPDATE" in s.upper() for s in pool.sqls)


async def test_the_values_carry_no_identifier() -> None:
    changes = [_change("secret-file-id", "secret-folder-id", "2026-11-20T01:00:00Z")]
    result = await measure_backlog(
        _Drive(_pages_of(changes, 1)), _Pool(), start_token="s", now=_now
    )
    dumped = json.dumps(result)
    assert "secret-file-id" not in dumped
    assert "secret-folder-id" not in dumped


# ----------------------------------------------------------------------------- the poll itself


class _PollConn:
    def __init__(self) -> None:
        self.fetchrow = AsyncMock(return_value={"value": "saved-token"})
        self.execute = AsyncMock()
        self.fetch = AsyncMock(return_value=[])
        self.fetchval = AsyncMock(return_value=None)


class _PollPool:
    def __init__(self) -> None:
        self.conn = _PollConn()

    def acquire(self) -> _Acquire:
        return _Acquire(self.conn)

    async def close(self) -> None:
        pass


@pytest.mark.parametrize("with_change", [False, True])
@pytest.mark.parametrize("feed_has_time", [True, False])
async def test_the_poll_passes_the_oldest_change_time_on_and_works_without_it(
    feed_has_time: bool, with_change: bool
) -> None:
    from backend.services.crm.drive_poll_service import _do_poll_drive_changes

    drive = AsyncMock()
    drive.list_changes_since.return_value = {
        # a folder change is read and skipped: this takes the branch that registers files
        "changes": [{"fileId": "x", "file": {"id": "x", "mimeType": FOLDER}}]
        if with_change
        else [],
        "new_page_token": "next",
        "more_pages": True,
        "pages_fetched": 1,
        **({"oldest_change_time": "2026-11-20T01:00:00Z"} if feed_has_time else {}),
    }
    pool = _PollPool()
    with (
        patch(
            "backend.services.crm.drive_poll_service.asyncpg.create_pool",
            new=AsyncMock(return_value=pool),
        ),
        patch(
            "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
            return_value=drive,
        ),
        patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/db"}, clear=False),
    ):
        result = await _do_poll_drive_changes(acquire_advisory_lock=False)
    assert result["status"] == "partial"
    assert result["oldest_change_time"] == ("2026-11-20T01:00:00Z" if feed_has_time else None)
    saved = [c.args for c in pool.conn.execute.await_args_list]
    assert saved and saved[0][1] == "next"  # the position moves exactly as before
