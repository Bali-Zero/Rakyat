"""The Drive poll backlog: the record reader, the alarm and the walk. Synthetic data only."""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from backend.services.crm import drive_poll_backlog as bl

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


def rnd(i: int, waiting: int, *, delay: float | None = 5, complete: bool = True) -> dict[str, Any]:
    """Round i of five, 6 hours apart, the last one 1 hour before NOW."""
    at = NOW - timedelta(hours=1 + 6 * (4 - i))
    return {
        "at": at.isoformat(),
        "waiting": waiting,
        "oldest_at": None if delay is None else (at - timedelta(hours=delay)).isoformat(),
        "complete": complete,
    }


def five(numbers: list[int], **kw: Any) -> list[dict[str, Any]]:
    return [rnd(i, n, **kw) for i, n in enumerate(numbers)]


def problem(rounds: list[dict[str, Any]] | None, updated: datetime | None = NOW) -> str | None:
    record = None if rounds is None else bl.read_record(json.dumps({"rounds": rounds}), NOW)
    return bl.backlog_problem(record, updated, NOW)


@pytest.mark.parametrize(
    ("rounds", "expected"),
    [
        (None, "not_measured"),
        ([rnd(4, 5)], None),
        (five([40, 40, 40, 40, 40]), "not_shrinking"),  # constant queue, 5 h of delay
        (five([40, 50, 60, 70, 80]), "not_shrinking"),  # growing
        (five([80, 70, 60, 50, 40]), None),  # smaller
        (five([40, 70, 20, 90, 40]), "not_shrinking"),  # equal ends: not smaller
        (five([40, 70, 20, 90, 39]), None),  # one smaller
        (five([40, 40, 40, 40, 40])[1:], None),  # 4 rounds are not enough
        (five([0, 0, 0, 0, 0]), None),  # five empty rounds
        (five([40, 40, 40, 40, 40], delay=0.5), None),  # small ordinary queue under an hour
        (five([40, 40, 40, 40, 40], delay=1.0), None),  # exactly an hour is not more
        (five([40, 40, 40, 40, 40], delay=None), "not_shrinking"),  # age unknown
        (five([100, 5000, 100, 100, 100]), "not_shrinking"),  # a burst inside
        (five([100, 100, 100, 100, 99_999]), "not_shrinking"),  # a peak at the end
    ],
)
def test_the_problem_table(rounds: list[dict[str, Any]] | None, expected: str | None) -> None:
    assert problem(rounds) == expected


def test_one_round_that_is_not_behind_keeps_it_green() -> None:
    rounds = five([40, 40, 40, 40, 40])
    rounds[2] = rnd(2, 40, delay=0.2)
    assert problem(rounds) is None
    rounds[2] = rnd(2, 0, delay=None)
    assert problem(rounds) is None


def test_an_incomplete_number_is_never_compared() -> None:
    rounds = five([40, 40, 40, 40, 40])
    rounds[1]["complete"] = False
    assert problem(rounds) is None
    rounds = five([40, 40, 40, 40, 40])
    rounds[4]["complete"] = False
    assert problem(rounds) == "too_many_to_count"


def test_a_measure_a_day_old_is_not_measured() -> None:
    old = [rnd(4, 5)]
    old[0]["at"] = (NOW - timedelta(hours=24)).isoformat()
    assert problem(old) == "not_measured"
    assert problem(five([9, 8, 7, 6, 5]), NOW - timedelta(hours=25)) == "not_measured"
    assert problem(five([9, 8, 7, 6, 5]), None) is None


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "{",
        "[]",
        "null",
        '{"rounds": 3}',
        '{"rounds": []}',
        json.dumps({"rounds": five([1, 2, 3, 4, 5]) + [rnd(4, 1)]}),
        json.dumps({"rounds": [{"at": "2026-12-16T11:00:00Z"}]}),
        json.dumps({"rounds": ["x"]}),
        json.dumps({"rounds": [{**rnd(4, 5), "waiting": True}]}),
        json.dumps({"rounds": [{**rnd(4, 5), "waiting": -1}]}),
        json.dumps({"rounds": [{**rnd(4, 5), "waiting": 1.5}]}),
        json.dumps({"rounds": [{**rnd(4, 5), "waiting": "5"}]}),
        json.dumps({"rounds": [{**rnd(4, 5), "complete": 1}]}),
        json.dumps({"rounds": [{**rnd(4, 5), "at": "not a time"}]}),
        json.dumps({"rounds": [{**rnd(4, 5), "oldest_at": "not a time"}]}),
        json.dumps({"rounds": [{**rnd(4, 5), "at": "9999-12-31T23:59:59-23:59"}]}),
        json.dumps({"rounds": [{**rnd(4, 5), "at": (NOW + timedelta(minutes=6)).isoformat()}]}),
        json.dumps({"rounds": [{**rnd(4, 5), "oldest_at": (NOW + timedelta(days=1)).isoformat()}]}),
        json.dumps({"rounds": [rnd(4, 5), rnd(0, 5)]}),  # out of order
    ],
)
def test_a_garbled_record_is_no_record(raw: Any) -> None:
    assert bl.read_record(raw, NOW) is None


def test_the_reader_keeps_what_is_valid_and_drops_unknown_fields() -> None:
    item = {**rnd(4, 5, delay=None), "file_name": "CANARY"}
    record = bl.read_record(json.dumps({"rounds": [item], "extra": 1}), NOW)
    assert record is not None
    assert set(record[0]) == {"at", "waiting", "oldest_at", "complete"}
    assert record[0]["oldest_at"] is None
    soon = {**rnd(4, 5), "at": (NOW + timedelta(minutes=4)).isoformat()}
    assert bl.read_record(json.dumps({"rounds": [soon]}), NOW) is not None


# --- the walk ----------------------------------------------------------------------------


class _Request:
    def __init__(self, owner: _Client, kwargs: dict[str, Any]) -> None:
        self.owner, self.kwargs = owner, kwargs

    def execute(self) -> dict[str, Any]:
        self.owner.calls.append(self.kwargs)
        outcome = self.owner.script.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _Client:
    """A Drive double: ``script`` is the list of pages (or errors) served in order."""

    def __init__(self, script: list[Any]) -> None:
        self.script, self.calls = list(script), []
        self.service = self

    def changes(self) -> _Client:
        return self

    def list(self, **kwargs: Any) -> _Request:
        return _Request(self, kwargs)


def _page(n: int, first: str | None = None, token: str | None = "t") -> dict[str, Any]:
    changes = [{"time": first if i == 0 else "2026-12-16T10:00:00Z"} for i in range(n)]
    page: dict[str, Any] = {"changes": changes}
    if token:
        page["nextPageToken"] = token
    return page


def _walk(client: _Client, **kw: Any) -> bl.Backlog:
    return bl.count_waiting(client, "start", sleep=lambda _s: None, **kw)


def test_the_walk_counts_all_pages_and_the_first_time_wins() -> None:
    client = _Client([_page(3, "2026-12-16T01:00:00Z"), _page(2), _page(1, token=None)])
    result = _walk(client)
    assert result == bl.Backlog(6, datetime(2026, 12, 16, 1, 0, tzinfo=UTC), True)
    assert [c["pageToken"] for c in client.calls] == ["start", "t", "t"]


def test_the_walk_asks_for_times_only_with_the_polls_options() -> None:
    client = _Client([_page(0, token=None)])
    assert _walk(client) == bl.Backlog(0, None, True)
    call = client.calls[0]
    assert call["fields"] == "nextPageToken,newStartPageToken,changes(time)"
    assert call["supportsAllDrives"] is True
    assert call["includeItemsFromAllDrives"] is True
    assert call["pageSize"] == 1000


def test_an_empty_first_page_does_not_lose_the_oldest_time() -> None:
    client = _Client([_page(0), _page(2, "2026-12-16T03:00:00Z", token=None)])
    assert _walk(client).oldest_at == datetime(2026, 12, 16, 3, 0, tzinfo=UTC)


def test_the_walk_stops_at_the_page_limit() -> None:
    client = _Client([_page(4, "2026-12-16T01:00:00Z") for _ in range(10)])
    result = _walk(client, max_pages=3)
    assert (result.waiting, result.complete) == (12, False)
    assert len(client.calls) == 3


def test_the_walk_stops_at_its_own_clock() -> None:
    ticks = iter([0, 0, 5, 10, 700, 800, 900])
    client = _Client([_page(2) for _ in range(10)])
    result = bl.count_waiting(
        client, "s", sleep=lambda _s: None, clock=lambda: next(ticks), deadline_seconds=600
    )
    assert result.complete is False
    assert result.waiting == 8


def test_a_page_that_fails_once_is_asked_again_and_twice_gives_up() -> None:
    once = _Client([OSError("boom"), _page(2, token=None)])
    assert _walk(once).waiting == 2
    twice = _Client([OSError("boom"), OSError("boom"), _page(2, token=None)])
    with pytest.raises(OSError, match="boom"):
        _walk(twice)


def test_the_walk_obeys_the_stop_signal_between_pages() -> None:
    stop = threading.Event()
    client = _Client([_page(1), _page(1)])
    pauses: list[float] = []

    def pause(seconds: float) -> None:
        pauses.append(seconds)
        stop.set()

    with pytest.raises(bl.WalkStopped):
        bl.count_waiting(client, "s", stop=stop, sleep=pause)
    assert pauses == [0.2]
    assert len(client.calls) == 1


def test_the_view_is_built_by_name() -> None:
    record = bl.read_record(json.dumps({"rounds": five([9, 8, 7, 6, 5])}), NOW)
    assert record is not None
    view = bl.backlog_view(record)
    assert view["changes_waiting"] == 5
    assert view["four_rounds_ago"] == 9
    assert bl.backlog_view(record[1:])["four_rounds_ago"] is None
