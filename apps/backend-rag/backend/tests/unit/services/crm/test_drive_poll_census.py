"""The Drive census: walk, count, rows, due rule, isolation. Synthetic ids only, no network.

Waits and clocks are injected; no test depends on speed.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
import re
import threading
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httplib2
import pytest
from googleapiclient.errors import HttpError
from googleapiclient.http import HttpRequest

from backend.services.crm import drive_poll_backlog as bl
from backend.services.crm import drive_poll_census as dc

NOW = datetime(2030, 1, 10, 12, 0, tzinfo=UTC)
SENTINEL = "SENTINEL-planted-words"  # pragma: allowlist secret
TOKEN = "TOKEN-planted-cursor"  # pragma: allowlist secret


def fid(prefix: str, n: int) -> str:
    return f"{prefix}-{n:08d}"


def http_error(status: int, reason: str | None = None) -> HttpError:
    body = {"error": {"errors": [{"reason": reason}]}} if reason else {}
    return HttpError(httplib2.Response({"status": status}), json.dumps(body).encode())


class Feed:
    """A fake Drive: folder id -> files; the handler reads the ids out of the query."""

    def __init__(self, folders: dict[str, list[dict[str, Any]]], page: int = 1000) -> None:
        self.folders, self.page, self.calls, self.fail = folders, page, [], None
        self.flag_big = False
        self.closed = 0

    def files(self) -> Feed:
        return self

    def close(self) -> None:
        self.closed += 1

    def list(self, **kw: Any) -> Any:
        self.calls.append(kw)
        feed = self

        class Req:
            def execute(self, num_retries: int = 0) -> dict[str, Any]:
                return feed.answer(kw)

        return Req()

    def answer(self, kw: dict[str, Any]) -> dict[str, Any]:
        ids = re.findall(r"'([^']+)' in parents", kw["q"])
        if self.fail:
            self.fail(ids, kw.get("pageToken"))
        items = [f for i in ids for f in self.folders.get(i, [])]
        start = int(kw.get("pageToken") or 0)
        out: dict[str, Any] = {"files": items[start : start + self.page]}
        if self.flag_big and len(ids) > 4 and not kw.get("pageToken"):
            out["incompleteSearch"] = True  # a big batch flags its first page, then is refused
        if start + self.page < len(items):
            out["nextPageToken"] = str(start + self.page)
        return out


def item(
    n: int, parent: str, mime: str = "application/pdf", created: str | None = "2029-01-01T00:00:00Z"
):
    return {"id": fid("file", n), "mimeType": mime, "parents": [parent], "createdTime": created}


def plan_for(scope: dict[str, int], docs: set[int] | None = None, known: set[str] | None = None):
    """``docs``: the clients with a live Drive document (default: all, as in production)."""
    return {"scope": scope, "known": known or set(scope), "order": sorted(scope),
            "with_docs": set(scope.values()) if docs is None else docs,
            "not_live": 0, "company": 0}  # fmt: skip


def walk(feed: Feed, plan: dict[str, Any], stop: threading.Event | None = None, waits=None, **kw):
    kw.setdefault("rng", random.Random(1))
    return dc.census_walk(
        feed,
        plan,
        stop or threading.Event(),
        wait=lambda s: waits.append(s) or False if waits is not None else False,
        utc_now=lambda: NOW,
        **kw,
    )


def row(feed, plan, registered=frozenset(), cutoff=None):
    return dc.summarize(walk(feed, plan), plan, set(registered), cutoff, NOW)


def folders(n: int, client_base: int = 1) -> dict[str, int]:
    return {fid("folder", i): client_base + i for i in range(n)}


def test_refused_batch_is_halved_and_read_again_with_equal_totals():
    scope = folders(20)
    data = {f: [item(i * 2 + k, f) for k in range(2)] for i, f in enumerate(scope)}
    clean = row(Feed(data), plan_for(scope))
    feed = Feed(data, page=3)
    feed.flag_big = True

    def fail(ids, token):
        if len(ids) > 4 and token:  # page two of a big batch is refused, after page one flagged
            raise http_error(400)

    feed.fail = fail
    split = row(feed, plan_for(scope))
    assert split["files_observed"] == clean["files_observed"] == 40
    assert split["enumeration"] == "complete" and split["incomplete_pages"] == 0


def test_rate_limits_and_server_faults_retry_the_same_request_and_never_halve():
    scope = folders(4)
    for err in (http_error(429), http_error(403, "userRateLimitExceeded"), http_error(503)):
        feed, waits, count = Feed({fid("folder", 0): [item(1, fid("folder", 0))]}), [], {"n": 0}

        def fail(ids, token, err=err, count=count):
            count["n"] += 1
            if count["n"] < 3:
                raise err

        feed.fail = fail
        assert walk(feed, plan_for(scope), waits=waits)["reason"] is None
        assert {len(re.findall("in parents", c["q"])) for c in feed.calls[:3]} == {4}  # never split
        assert len(waits) == 2
    feed = Feed({})
    feed.fail = lambda ids, token: (_ for _ in ()).throw(http_error(429))
    assert walk(feed, plan_for(scope), waits=[])["reason"] == "rate_limited"
    assert len(feed.calls) == dc.RETRIES


def test_an_empty_page_with_a_next_token_is_followed():
    scope = {fid("folder", 1): 1}
    pages = iter([{"files": [], "nextPageToken": "t2"}, {"files": [item(1, fid("folder", 1))]}])

    class Svc(Feed):
        def answer(self, kw):
            return next(pages)

    assert row(Svc({}), plan_for(scope))["files_observed"] == 1


def test_the_encoded_query_is_bounded_not_the_raw_one(monkeypatch):
    scope = {"x" * 117 + f"{i:03d}": 1 for i in range(20)}
    ids = list(scope)
    raw, enc = dc._query(ids), quote(dc._query(ids), safe="")
    cap = (len(raw) + len(enc)) // 2
    assert len(raw) < cap < len(enc)
    monkeypatch.setattr(dc, "URL_MAX", cap)
    feed = Feed({})
    walk(feed, plan_for(scope))
    assert max(len(re.findall("in parents", c["q"])) for c in feed.calls) < 20


def test_a_file_in_two_batches_is_counted_once():
    scope = folders(30)
    names = list(scope)
    shared = item(1, names[0])
    shared["parents"] = [names[0], names[25]]  # two folders, two batches
    r = row(Feed({names[0]: [shared], names[25]: [shared]}), plan_for(scope))
    assert r["files_observed"] == 1


def test_kinds_and_scope_words():
    a, b, co, known_dir = fid("folder", 1), fid("folder", 2), fid("comp", 1), fid("folder", 9)
    scope = {a: 1, b: 2}
    kids = fid("child", 1)
    data = {
        a: [item(1, a, dc.FOLDER), item(2, a, dc.SHORTCUT), item(3, a, dc.NATIVE + "document")],
        b: [{"id": kids, "mimeType": dc.FOLDER, "parents": [b]},
            {"id": known_dir, "mimeType": dc.FOLDER, "parents": [b]}],
        co: [item(4, co)],
        kids: [item(5, kids), {"id": fid("deep", 1), "mimeType": dc.FOLDER, "parents": [kids]}],
    }  # fmt: skip
    feed = Feed(data)
    r = row(feed, plan_for(scope, known=set(scope) | {known_dir, co}))
    assert r["files_observed"] == 3  # shortcut, native, child file; a folder is no file
    assert r["missing_google_native"] == 1  # the shortcut is not a Google document
    assert r["deeper_folders_seen"] == 1
    assert r["folders_read"] == 4  # two planned, and two unregistered folders found inside
    asked = {i for c in feed.calls for i in re.findall(r"'([^']+)' in parents", c["q"])}
    assert co not in asked and known_dir not in asked  # known, not read


def test_cutoff_missing_record_and_unknown_dates():
    f = fid("folder", 1)
    data = {f: [item(1, f, created="2028-01-01T00:00:00Z"), item(2, f, created="2029-06-01T00:00:00Z"),
                item(3, f, created=None)]}  # fmt: skip
    plan = plan_for({f: 1})
    cut = datetime(2029, 1, 1, tzinfo=UTC)
    r = row(Feed(data), plan, cutoff=cut)
    assert (r["missing_before"], r["missing_after"], r["missing_unknown_date"]) == (1, 1, 1)
    assert r["cutoff"] == cut.isoformat() and r["oldest_created_at"] == "2028-01-01"
    r = row(Feed(data), plan)
    assert r["cutoff"] is None and r["missing_before"] is None and r["missing_after"] is None


def test_one_folder_not_read_makes_the_run_incomplete_and_a_stop_ends_it():
    scope = folders(3)
    feed = Feed({})
    bad = list(scope)[1]
    feed.fail = lambda ids, token: (_ for _ in ()).throw(http_error(404)) if bad in ids else None
    r = row(feed, plan_for(scope))
    assert (r["enumeration"], r["reason"], r["folders_not_read"]) == (
        "incomplete",
        "folders_not_read",
        1,
    )
    stop, feed = threading.Event(), Feed({})
    feed.fail = lambda ids, token: stop.set()
    out = dc.census_walk(feed, plan_for(folders(60)), stop, wait=lambda s: False)
    assert out["reason"] == "aborted" and len(feed.calls) == 1  # no request after the flag


def test_a_down_api_stops_the_run_instead_of_halving_for_ever():
    feed = Feed({})
    feed.fail = lambda ids, token: (_ for _ in ()).throw(http_error(401))
    out = dc.census_walk(feed, plan_for(folders(40)), threading.Event(), wait=lambda s: False)
    assert out["reason"] == "drive_error" and len(feed.calls) == dc.MAX_REFUSED


def test_time_limit_uses_the_injected_clock():
    ticks = iter(range(0, 10**6, dc.THREAD_SECONDS // 2 + 1))
    out = dc.census_walk(
        Feed({}), plan_for(folders(80)), threading.Event(), clock=lambda: next(ticks)
    )
    assert out["reason"] == "time_limit"


def good_row(**over: Any) -> dict[str, Any]:
    f = fid("folder", 1)
    base = row(Feed({f: [item(1, f)]}), plan_for({f: 1}), cutoff=NOW - timedelta(days=30))
    return {**base, **over}


def test_stored_rows_are_validated_whole_a_bool_is_not_a_count():
    ok = json.dumps(good_row())
    assert dc.read_census(ok, want_complete=True) is not None
    bad = [
        good_row(requests=True), good_row(requests=-1), good_row(requests=1.0), good_row(requests="1"),
        good_row(requests=10**13), good_row(missing_before=False), good_row(missing_before=None),
        good_row(reason="x"), good_row(reason="drive_error"), good_row(enumeration="partial"),
        good_row(at="nope"), good_row(oldest_created_at="2029-1-1"), good_row(cutoff="nope"),
        good_row(enumeration="incomplete", reason=None),
        good_row(folders_not_read=1),  # complete with a folder not read
    ]  # fmt: skip
    for b in bad:
        assert dc.read_census(json.dumps(b)) is None, b
    assert (
        dc.read_census(json.dumps({k: v for k, v in good_row().items() if k != "in_crm"})) is None
    )
    for junk in (None, "", "[]", "{", 5, b"x"):
        assert dc.read_census(junk) is None
    inc = json.dumps(good_row(enumeration="incomplete", reason="time_limit", folders_not_read=2))
    assert dc.read_census(inc, want_complete=True) is None and dc.read_census(inc) is not None


def test_view_is_an_allow_list_and_an_incomplete_run_never_replaces_the_complete_one():
    extra = json.dumps({**good_row(), "secret_name": SENTINEL})
    v = dc.census_view(extra, None, NOW)
    assert SENTINEL not in json.dumps(v) and v["complete"]["at_least"] is False
    names = set(dc._INTS + dc._NULL_INTS) | {
        "enumeration",
        "reason",
        "at",
        "cutoff",
        "oldest_created_at",
        "at_least",
    }
    assert set(v["complete"]) == names and v["out_of_scope"] == dc.SCOPE_OUT
    newer = json.dumps(
        good_row(
            enumeration="incomplete", reason="time_limit", at=(NOW + timedelta(days=1)).isoformat()
        )
    )
    v = dc.census_view(extra, newer, NOW + timedelta(days=2))
    assert v["complete"]["at_least"] is False and v["last_attempt"]["at_least"] is True
    assert v["age_days"] == 2
    assert dc.census_view(extra, extra, NOW)["last_attempt"] is None  # shown once
    assert dc.census_view(None, newer, NOW)["complete"] is None


H = timedelta(hours=1)


@pytest.mark.parametrize(
    ("state", "want"),
    [
        ({}, True),
        ({"mode": ("off", NOW)}, False),
        ({"done": ("ok", NOW - 3 * 24 * H)}, False),
        ({"done": ("ok", NOW - 8 * 24 * H)}, True),
        (
            {"done": ("ok", NOW - 8 * 24 * H), "att": ({"state": "done", "n": 1}, NOW - 23 * H)},
            False,
        ),
        ({"att": ({"state": "done", "n": 1}, NOW - 25 * H)}, True),
        ({"att": ({"state": "running", "n": 1}, NOW - 30 * H / 60)}, False),
        ({"att": ({"state": "running", "n": 1}, NOW - 2 * H)}, True),
        ({"att": ({"state": "running", "n": 4}, NOW - 2 * H)}, False),
        ({"att": ({"state": "running", "n": 4}, NOW - 25 * H)}, True),
        ({"att": ("junk", NOW - 2 * H)}, False),
        ({"att": ({"state": "done", "n": 1}, NOW + H)}, True),
        ({"att": ({"state": "done", "n": True}, NOW - 25 * H)}, True),
    ],
)
def test_due_rule(state, want):
    r: dict[str, Any] = {}
    if "mode" in state:
        r[dc.MODE_KEY] = state["mode"]
    if "done" in state:
        r[dc.CENSUS_KEY] = (json.dumps(good_row()), state["done"][1])
    if "att" in state:
        v, at = state["att"]
        r[dc.ATTEMPT_KEY] = (json.dumps(v) if isinstance(v, dict) else v, at)
    assert dc.census_due(r, NOW) is want


def test_an_invalid_complete_row_does_not_stop_a_new_census():
    r = {dc.CENSUS_KEY: (json.dumps(good_row(requests=True)), NOW - H)}
    assert dc.census_due(r, NOW) is True


# --- the task: a connection double, a service that blocks, real threads ---


class Conn:
    def __init__(self, settings: dict[str, tuple[str, datetime | None]] | None = None) -> None:
        self.settings = settings or {}
        self.writes: list[tuple[str, str]] = []
        self.terminated = False
        self.lock = True
        self.fail_on: str | None = None  # a statement text that raises
        self.dead_after_fail = False  # and then the link is gone
        self.failed = False
        self.stamps: list[Any] = []
        self.depth, self.depths = 0, []  # (key, value, transaction depth) of each write

    def _check(self) -> None:
        if self.failed and self.dead_after_fail:
            raise ConnectionResetError

    async def fetchval(self, sql: str, *args: Any) -> Any:
        self._check()
        return self.lock if "pg_try_advisory_lock" in sql else (NOW if "NOW()" in sql else 1)

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        if self.fail_on and self.fail_on in sql:
            self.failed = True
            raise RuntimeError("boom")
        if "FROM system_settings" in sql:
            return [{"key": k, "value": v, "updated_at": t} for k, (v, t) in self.settings.items()]
        if "DISTINCT client_id" in sql:
            return [{"client_id": 1}]
        if "client_drive_subfolders" in sql:
            return [{"client_id": 1, "subfolder_name": "Docs", "subfolder_id": fid("folder", 1)}]
        if "FROM clients" in sql:
            return [{"id": 1, "google_drive_folder_id": fid("root", 1), "drive_folder_id": None,
                     "client_type": "individual", "deleted_at": None, "status": "active"}]  # fmt: skip
        if "FROM companies" in sql:
            return []
        return [{"file_id": fid("file", 1)}]

    async def fetchrow(self, *args: Any) -> dict[str, Any]:
        return {"now": NOW, "value": None}

    async def execute(self, sql: str, key: str, value: str, *rest: Any) -> None:
        self._check()
        self.writes.append((key, value))
        self.depths.append((key, value, self.depth))
        self.stamps.append(rest[0] if rest else None)

    def transaction(self) -> Any:
        conn = self

        class T:
            async def __aenter__(self) -> None:
                conn.depth += 1

            async def __aexit__(self, *a: Any) -> None:
                conn.depth -= 1

        return T()

    def terminate(self) -> None:
        self.terminated = True


class Blocking:
    """A Drive double whose first request waits for an Event, like a thread that hangs."""

    def __init__(self) -> None:
        self.release, self.entered = threading.Event(), threading.Event()
        self.feed = Feed({fid("folder", 1): [item(1, fid("folder", 1))]})
        self.closed = 0

    def files(self) -> Any:
        self.entered.set()
        self.release.wait()
        return self.feed

    def close(self) -> None:
        self.closed += 1


async def until(ready: Any, *tasks: Any, bound: float = 60) -> None:
    """Wake on the event (or the task) itself, never on a poll; ``bound`` only ends a failure."""
    thread = isinstance(ready, threading.Event)
    waiter = (
        asyncio.get_running_loop().run_in_executor(None, ready.wait, bound) if thread else ready
    )
    await asyncio.wait({waiter, *tasks}, timeout=bound, return_when=asyncio.FIRST_COMPLETED)
    if not (ready.is_set() if thread else ready.done()):
        raise AssertionError("the awaited moment did not come")


async def finish(*tasks: Any) -> None:
    for t in tasks:
        if not t.done():
            t.cancel()
        with contextlib.suppress(BaseException):
            await t


def census_with(conn: Conn, service: Any, **kw: Any) -> dc.Census:
    return dc.Census(
        "x", connect=_connector(conn), make_service=lambda: service, ping_seconds=0.01, **kw
    )


def _connector(conn: Conn):
    async def connect(*a: Any, **k: Any) -> Conn:
        return conn

    return connect


@pytest.mark.asyncio
async def test_a_finished_census_saves_both_rows_and_an_incomplete_one_only_the_last():
    conn = Conn()
    svc = Feed({fid("folder", 1): [item(1, fid("folder", 1))]})
    assert await census_with(conn, svc).measure() == "saved"
    assert [k for k, _ in conn.writes] == [
        dc.ATTEMPT_KEY,
        dc.LAST_KEY,
        dc.CENSUS_KEY,
        dc.ATTEMPT_KEY,
    ]
    assert conn.terminated  # always dropped at the end
    conn2, bad = Conn(), Feed({})
    bad.fail = lambda ids, token: (_ for _ in ()).throw(http_error(404))
    assert await census_with(conn2, bad).measure() == "saved"
    assert dc.CENSUS_KEY not in [k for k, _ in conn2.writes]  # numbers of a short run stay apart
    assert json.loads(conn2.writes[1][1])["enumeration"] == "incomplete"


@pytest.mark.asyncio
async def test_cancel_during_the_walk_drops_the_connection_and_stops_the_thread():
    conn, svc = Conn(), Blocking()
    census = census_with(conn, svc)
    task = asyncio.create_task(census.measure())
    try:
        await until(svc.entered, task)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert conn.terminated and census.stop.is_set()  # the lock goes with the socket
    finally:
        svc.release.set()
        await finish(task)
    await asyncio.wrap_future(census.future)


@pytest.mark.asyncio
async def test_a_hung_thread_is_abandoned_no_second_census_and_no_late_write():
    conn, svc = Conn(), Blocking()
    ticks = iter(range(0, 10**7, dc.ASYNC_SECONDS))
    census = census_with(conn, svc, clock=lambda: next(ticks))
    task = asyncio.create_task(census.measure())
    stop_event = asyncio.Event()
    loop = None
    try:
        await until(task)  # a measure that waits for the thread would never end
        assert task.result() == "abandoned"
        assert census.walking and census.stop.is_set() and conn.terminated
        submitted = census.future
        loop = asyncio.create_task(
            bl.run_backlog_loop(
                "x", stop_event, measurer=census, first_delay_seconds=0, look_every_seconds=0.001
            )
        )
        for _ in range(20):
            await asyncio.sleep(0)
        assert census.future is submitted  # walking: the loop looked and started no other
        before = list(conn.writes)
    finally:
        svc.release.set()
        stop_event.set()
        await finish(task, *([loop] if loop else []))
    await asyncio.wrap_future(submitted)
    assert conn.writes == before  # no late write
    assert [(k, json.loads(v)["state"]) for k, v in before] == [
        (dc.ATTEMPT_KEY, "running"),
        (dc.ATTEMPT_KEY, "done"),  # the deadline closes the attempt: a failed walk
    ]
    assert not _due_after(before, timedelta(minutes=70)) and _due_after(before, 25 * H)
    assert svc.closed == 1


@pytest.mark.asyncio
async def test_the_census_hanging_does_not_stop_the_backlog_measure():
    svc = Blocking()
    census = census_with(Conn(), svc)
    task = asyncio.create_task(census.measure())

    class BConn(Conn):
        async def fetchval(self, sql: str, *a: Any) -> Any:
            if "pg_try_advisory_lock" in sql:
                return True
            return False if "make_interval" in sql else NOW

    try:
        await until(svc.entered, task)
        measure = bl.BacklogMeasure("x", connect=_connector(BConn()))
        assert measure.executor is not census.executor
        assert await measure.measure() == "not_due"  # it ran to its end while the census hangs
    finally:
        svc.release.set()
        await finish(task)


@pytest.mark.asyncio
async def test_the_lock_is_not_taken_twice_and_the_off_row_stops_it():
    conn = Conn()
    conn.lock = False
    assert await census_with(conn, Feed({})).measure() == "locked" and conn.terminated
    off = Conn({dc.MODE_KEY: ("off", NOW)})
    assert await census_with(off, Feed({})).measure() == "not_due" and off.writes == []


def test_the_service_has_a_timeout_and_no_folder_probe(monkeypatch):
    seen: dict[str, Any] = {}

    class Client:
        credentials = object()

        def __init__(self, **kw: Any) -> None:
            seen["client"] = kw
            self.service = type("S", (), {"close": lambda _s: seen.__setitem__("closed", 1)})()

    class Http:
        def __init__(self, **kw: Any) -> None:
            seen["http"] = kw

    import google_auth_httplib2
    import googleapiclient.discovery as disc

    from backend.services.integrations import service_account_drive_service as sads

    monkeypatch.setattr(sads, "ServiceAccountDriveService", Client)
    monkeypatch.setattr(httplib2, "Http", Http)
    monkeypatch.setattr(
        google_auth_httplib2, "AuthorizedHttp", lambda c, http: ("authorized", http)
    )
    monkeypatch.setattr(disc, "build", lambda *a, **k: seen.setdefault("build", k) or "svc")
    dc._default_service()
    assert seen["client"] == {"validate_folders": False} and seen["http"] == {
        "timeout": dc.REQUEST_TIMEOUT
    }
    assert seen["build"]["http"][0] == "authorized"
    assert seen["closed"] == 1  # the client built only for its credentials is closed


def test_the_google_client_logs_of_the_census_thread_leak_nothing(caplog):
    class Bad:
        def request(self, *a: Any, **k: Any):
            return httplib2.Response({"status": 403}), f"<html>{SENTINEL}</html>".encode()

    def go() -> None:
        req = HttpRequest(Bad(), lambda r, c: c, f"https://example.invalid/{SENTINEL}", "GET")
        with pytest.raises(HttpError):
            req.execute(num_retries=0)

    caplog.set_level(logging.DEBUG)
    for name, expect_hidden in (("drive-census_0", True), ("other-thread", False)):
        caplog.clear()
        t = threading.Thread(target=go, name=name)
        t.start()
        t.join()
        assert (SENTINEL not in caplog.text) is expect_hidden  # the poll's own logging is unchanged


def test_nothing_planted_reaches_the_row():
    f = fid("folder", 1)
    data = {f: [{**item(1, f), "name": SENTINEL, "webViewLink": SENTINEL}]}
    feed = Feed(data)
    r = row(feed, plan_for({f: 1}))
    assert SENTINEL not in json.dumps(r) and "name" not in feed.calls[0]["fields"]
    assert TOKEN not in json.dumps(r)


def test_no_walk_time_request_leaves_without_the_fields_and_drive_options():
    f = fid("folder", 1)
    feed = Feed({f: [item(1, f)]})
    walk(feed, plan_for({f: 1}))
    c = feed.calls[0]
    assert c["supportsAllDrives"] and c["includeItemsFromAllDrives"] and c["pageSize"] == 1000
    assert c["fields"] == dc._FIELDS and "trashed = false" in c["q"] and "corpora" not in c


@pytest.mark.asyncio
async def test_company_folders_are_known_references_but_never_read():
    class WithCompany(Conn):
        async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
            if "FROM companies" in sql:
                return [
                    {"google_drive_folder_id": fid("comp", 1), "tax_dept_folder_id": fid("comp", 2)}
                ]
            return await super().fetch(sql, *args)

    plan = await dc.load_plan(WithCompany())
    assert {fid("comp", 1), fid("comp", 2)} <= plan["known"]
    assert not {fid("comp", 1), fid("comp", 2)} & set(plan["order"])
    assert "company_folders" in dc.SCOPE_OUT


async def _failed_attempt(conn: Conn, census: dc.Census) -> list[tuple[str, str]]:
    with pytest.raises(Exception):  # noqa: B017 - the ordinary failure is re-raised
        await census.measure()
    return conn.writes


def _due_after(writes: list[tuple[str, str]], later: timedelta) -> bool:
    rows = {dc.ATTEMPT_KEY: (writes[-1][1], NOW)}
    return dc.census_due(rows, NOW + later)


@pytest.mark.asyncio
async def test_a_failing_plan_closes_the_attempt_and_waits_a_day():
    conn = Conn()
    conn.fail_on = "FROM clients"
    writes = await _failed_attempt(conn, census_with(conn, Feed({})))
    assert [json.loads(v)["state"] for k, v in writes] == ["running", "done"]
    assert not _due_after(writes, timedelta(minutes=70)) and not _due_after(writes, 23 * H)
    assert _due_after(writes, 25 * H)


@pytest.mark.asyncio
async def test_a_failing_client_factory_closes_the_attempt_and_waits_a_day():
    conn = Conn()

    def boom() -> Any:
        raise RuntimeError("no client")

    census = dc.Census("x", connect=_connector(conn), make_service=boom, ping_seconds=0.01)
    writes = await _failed_attempt(conn, census)
    assert [json.loads(v)["state"] for k, v in writes] == ["running", "done"]
    assert dc.LAST_KEY not in [k for k, _ in writes]
    assert not _due_after(writes, timedelta(minutes=70)) and _due_after(writes, 25 * H)


@pytest.mark.asyncio
async def test_a_lost_connection_leaves_the_attempt_running_for_the_restart_rule():
    conn = Conn()
    conn.fail_on, conn.dead_after_fail = "FROM clients", True
    writes = await _failed_attempt(conn, census_with(conn, Feed({})))
    assert [json.loads(v)["state"] for k, v in writes] == ["running"]  # a real cut
    assert _due_after(writes, timedelta(minutes=70)) and conn.terminated


@pytest.mark.asyncio
async def test_the_drive_client_is_closed_on_success_error_and_stop_and_not_kept():
    conn, svc = Conn(), Feed({fid("folder", 1): [item(1, fid("folder", 1))]})
    census = census_with(conn, svc)
    assert await census.measure() == "saved" and svc.closed == 1
    assert census.future.result()["walker"].service is None  # the kept result holds no client
    bad = Feed({})
    with pytest.raises(KeyError):  # a broken plan: the walk itself raises
        census_with(Conn(), bad)._thread({}, threading.Event())
    assert bad.closed == 1
    stopped, flag = Feed({}), threading.Event()
    flag.set()
    out = census_with(Conn(), stopped)._thread(plan_for(folders(3)), flag)
    assert out["reason"] == "aborted" and stopped.closed == 1


@pytest.mark.asyncio
async def test_a_folder_that_is_a_clients_and_a_companys_is_known_but_not_read():
    class Overlap(Conn):
        async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
            if "FROM companies" in sql:  # the client's root is also a company folder
                return [
                    {"google_drive_folder_id": fid("root", 1), "tax_dept_folder_id": fid("comp", 2)}
                ]
            return await super().fetch(sql, *args)

    plan = await dc.load_plan(Overlap())
    assert fid("root", 1) not in plan["scope"] and fid("root", 1) not in plan["order"]
    assert fid("root", 1) in plan["known"] and plan["company"] == 2
    assert plan["not_live"] == 0  # the two counts are never mixed
    feed = Feed(
        {fid("root", 1): [item(9, fid("root", 1))], fid("folder", 1): [item(1, fid("folder", 1))]}
    )
    r = dc.summarize(walk(feed, plan), plan, set(), None, NOW)
    assert r["files_observed"] == 1 and r["folders_of_companies"] == 2
    asked = {i for c in feed.calls for i in re.findall(r"'([^']+)' in parents", c["q"])}
    assert fid("root", 1) not in asked


class _SaveFails(Conn):
    async def execute(self, sql: str, key: str, value: str, *rest: Any) -> None:
        if key == dc.LAST_KEY:
            raise RuntimeError("save broke")
        await super().execute(sql, key, value, *rest)


def _one_folder() -> Feed:
    return Feed({fid("folder", 1): [item(1, fid("folder", 1))]})


# exit: (conn, service, error, attempt states written, due after 70 min, due after 25 h, saved rows)
_EXITS = {
    "walk_raises": (Conn, lambda: Feed({}), RuntimeError, ["running", "done"], False, True, []),
    "walk_incomplete": (Conn, lambda: Feed({}), None, ["running", "done"], False, True, ["last"]),
    "walk_complete": (
        Conn,
        _one_folder,
        None,
        ["running", "done"],
        False,
        True,
        ["last", "census"],
    ),
    "final_save_fails": (
        _SaveFails,
        _one_folder,
        RuntimeError,
        ["running", "done"],
        False,
        True,
        [],
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("name", list(_EXITS))
async def test_every_exit_of_measure_leaves_the_attempt_and_the_lock_as_promised(name, monkeypatch):
    make_conn, make_svc, error, states, soon, later, saved = _EXITS[name]
    conn = make_conn()
    if name == "walk_incomplete":
        svc = Feed({})
        svc.fail = lambda ids, token: (_ for _ in ()).throw(http_error(404))
    else:
        svc = make_svc()
    if name == "walk_raises":  # a fault outside any single request, in the walk itself
        monkeypatch.setattr(
            dc, "census_walk", lambda *a, **k: (_ for _ in ()).throw(RuntimeError())
        )
    census = census_with(conn, svc)
    if error:
        with pytest.raises(error):
            await census.measure()
    else:
        assert await census.measure() == "saved"
    assert [json.loads(v)["state"] for k, v in conn.writes if k == dc.ATTEMPT_KEY] == states
    assert {k for k, _ in conn.writes} - {dc.ATTEMPT_KEY} == {
        {"last": dc.LAST_KEY, "census": dc.CENSUS_KEY}[x] for x in saved
    }
    attempt = [v for k, v in conn.writes if k == dc.ATTEMPT_KEY][-1]
    assert _due_after([(dc.ATTEMPT_KEY, attempt)], timedelta(minutes=70)) is soon
    assert _due_after([(dc.ATTEMPT_KEY, attempt)], 25 * H) is later
    assert conn.terminated  # the lock goes with the session


@pytest.mark.asyncio
async def test_a_cancel_leaves_the_attempt_running_and_writes_nothing_more():
    conn, svc = Conn(), Blocking()
    census = census_with(conn, svc)
    task = asyncio.create_task(census.measure())
    try:
        await until(svc.entered, task)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        svc.release.set()
        await finish(task)
    await asyncio.wrap_future(census.future)
    assert [json.loads(v)["state"] for k, v in conn.writes] == ["running"]  # a real cut
    assert _due_after(conn.writes, timedelta(minutes=70)) and conn.terminated


@pytest.mark.asyncio
async def test_not_due_and_switched_off_write_nothing_and_a_taken_lock_walks_nothing():
    for settings in ({dc.MODE_KEY: ("off", NOW)}, {dc.CENSUS_KEY: (json.dumps(good_row()), NOW)}):
        conn = Conn(settings)
        assert await census_with(conn, Feed({})).measure() == "not_due"
        assert conn.writes == [] and conn.terminated


# --- v4: nothing returned is believed without a comparison ---


class Drive(Feed):
    """A Drive double: folder id -> items, with the known defects switched on by arguments."""

    def __init__(self, folders, *, empty_when=None, omit=(), strip=False, refuse=(), alone=(),
                 silent=False, hide=(), flag_alone=False, page: int = 1000) -> None:  # fmt: skip
        super().__init__(folders, page)
        self.empty_when, self.omit, self.strip = empty_when, set(omit), strip
        self.refuse, self.alone, self.silent = set(refuse), set(alone), silent
        self.hide, self.flag_alone = set(hide), flag_alone

    def answer(self, kw: dict[str, Any]) -> dict[str, Any]:
        ids = re.findall(r"'([^']+)' in parents", kw["q"])
        group = len(ids) > 1
        if self.fail:
            self.fail(ids, kw.get("pageToken"))
        if self.refuse & set(ids) or (not group and self.alone & set(ids)):
            raise http_error(403)
        if self.silent or (self.empty_when and self.empty_when(ids)):
            return {"files": []}
        items = [
            dict(f)
            for i in ids
            if not (group and i in self.omit)
            for f in self.folders.get(i, [])
            if not (group and f.get("id") in self.hide)
        ]
        for f in items:
            if self.strip:
                f.pop("parents")
        start = int(kw.get("pageToken") or 0)
        out: dict[str, Any] = {"files": items[start : start + self.page]}
        if start + self.page < len(items):
            out["nextPageToken"] = str(start + self.page)
        if self.flag_alone and not group:
            out["incompleteSearch"] = True
        return out


class Rng(random.Random):
    """Seeded; ``pick`` forces the control sample; ``chosen`` records it."""

    def __init__(self, seed: int = 1, pick: list[str] | None = None) -> None:
        super().__init__(seed)
        self.pick, self.chosen = pick, []

    def sample(self, population, k, **kw):  # type: ignore[no-untyped-def]
        self.chosen = list(self.pick) if self.pick is not None else super().sample(population, k)
        return self.chosen


def full(scope: dict[str, int], per: int = 1) -> dict[str, list[dict[str, Any]]]:
    return {f: [item(i * 10 + k, f) for k in range(per)] for i, f in enumerate(scope)}


def test_groups_answered_empty_while_the_single_folders_hold_files_lose_nothing():
    scope = folders(60)
    data = full(scope)
    every = row(Drive(data, empty_when=lambda ids: len(ids) > 1), plan_for(scope))
    assert every["enumeration"] == "complete" and every["files_observed"] == 60
    turn = iter(range(10**6))
    half = row(
        Drive(data, empty_when=lambda ids: len(ids) > 1 and next(turn) % 2 == 0), plan_for(scope)
    )
    assert half["enumeration"] == "complete" and half["files_observed"] == 60
    assert row(Drive(data), plan_for(scope))["requests"] < every["requests"]


def test_an_account_that_lists_nothing_anywhere_is_never_complete():
    scope = folders(40)
    r = row(Drive(full(scope), silent=True), plan_for(scope))
    assert (r["enumeration"], r["reason"]) == ("incomplete", "suspicious_empty")
    assert (r["clients_judged"], r["clients_listing_nothing"], r["files_observed"]) == (40, 40, 0)


def _omitting(scope, data, omitted, pick, **kw):
    rng = pick if isinstance(pick, Rng) else Rng(pick=pick)
    plan = plan_for(scope)
    out = walk(Drive(data, omit={omitted}, **kw), plan, rng=rng)
    return dc.summarize(out, plan, set(), None, NOW)


class Sized(Rng):
    """Returns exactly the size asked, with ``want`` in it or (``keep=False``) out of it."""

    def __init__(self, want: str, keep: bool) -> None:
        super().__init__(1)
        self.want, self.keep = want, keep

    def sample(self, population, k, **kw):  # type: ignore[no-untyped-def]
        rest = [p for p in population if p != self.want]
        self.chosen = (([self.want] if self.keep else []) + rest)[:k]
        assert len(self.chosen) == k
        return self.chosen


def test_a_folder_dropped_from_a_groups_answer_is_caught_in_the_sample_and_not_outside_it():
    scope = folders(dc.CONTROL + 40)  # more candidates than the sample holds
    data = full(scope)
    names = sorted(scope)
    caught = _omitting(scope, data, names[3], Sized(names[3], True))
    assert (caught["enumeration"], caught["reason"]) == ("incomplete", "group_mismatch")
    assert caught["control_mismatch"] == 1 and caught["control_folders"] == dc.CONTROL
    missed = _omitting(scope, data, names[3], Sized(names[3], False))  # the declared limit
    assert missed["enumeration"] == "complete" and missed["files_observed"] == len(names) - 1
    assert missed["control_folders"] == dc.CONTROL
    assert "group_omissions_sampled" in dc.SCOPE_OUT


def test_an_old_unregistered_child_folder_seen_only_by_the_control_is_a_mismatch():
    scope = folders(30)
    data = full(scope)
    first = sorted(scope)[0]
    kid = {"id": fid("kid", 1), "mimeType": dc.FOLDER, "parents": [first],
           "createdTime": "2029-01-01T00:00:00Z"}  # fmt: skip
    data[first].append(kid)
    plan, rng = plan_for(scope), Rng(pick=[first])
    r = dc.summarize(walk(Drive(data, hide={kid["id"]}), plan, rng=rng), plan, set(), None, NOW)
    assert (r["reason"], r["control_mismatch"]) == ("group_mismatch", 1)


def test_a_flagged_page_in_the_control_is_not_complete():
    scope = folders(30)  # two groups, so the flag shows only on the single readings of the control
    r = row(Drive(full(scope), flag_alone=True), plan_for(scope))
    assert (r["enumeration"], r["reason"]) == ("incomplete", "incomplete_search")
    assert r["incomplete_pages"] == r["control_folders"] > 0


def test_a_client_with_several_folders_one_of_them_unread_is_not_judged():
    a, b, c = (fid("folder", i) for i in range(3))
    scope = {a: 1, b: 1, c: 2}
    r = row(Drive(full(scope), refuse={b}), plan_for(scope))
    assert (r["clients_judged"], r["folders_not_read"]) == (1, 1)


def test_grouped_follows_the_last_good_reading_both_ways():
    scope = folders(4)
    a, b, c, d = sorted(scope)
    w = dc._Walker(
        Drive(full(scope)), scope, set(scope), threading.Event(), lambda: 0, lambda s: False,
        Rng(), NOW,
    )  # fmt: skip
    w.read([a, b])
    assert w.grouped == {a, b}
    w.read([a])  # then alone
    assert w.grouped == {b}
    w.read([c])
    w.read([c, d])  # alone first, then in a group
    assert w.grouped == {b, c, d}


PDF = "application/pdf"
_BAD = [
    {"mimeType": PDF, "parents": ["P"]},
    {"id": "", "mimeType": PDF, "parents": ["P"]},
    {"id": 5, "mimeType": PDF, "parents": ["P"]},
    {"id": "short", "mimeType": PDF, "parents": ["P"]},
    {"id": "folder-bad-id!", "mimeType": dc.FOLDER, "parents": ["P"]},
    {"mimeType": dc.FOLDER, "parents": ["P"]},
    {"id": "item-nomime-001", "parents": ["P"]},
    {"id": "item-oddpar-001", "mimeType": PDF, "parents": "P"},
    {"id": "item-oddpar-002", "mimeType": PDF, "parents": [7]},
    "not a dict",
    None,
]


@pytest.mark.parametrize("bad", _BAD)
def test_an_item_that_cannot_be_believed_is_counted_kept_out_and_stops_complete(bad):
    f = fid("folder", 1)
    if isinstance(bad, dict) and bad.get("parents") == ["P"]:
        bad = {**bad, "parents": [f]}
    r = row(Feed({f: [item(1, f), bad]}), plan_for({f: 1}))
    assert (r["enumeration"], r["reason"], r["bad_items"]) == ("incomplete", "bad_item", 1)
    assert r["files_observed"] == 1  # only the identifiable file is kept
    forged = {**r, "enumeration": "complete", "reason": None}
    assert dc.read_census(json.dumps(forged)) is None  # a stored complete row cannot carry one


def test_a_files_field_that_is_not_a_list_and_the_control_count_the_same_way():
    class Odd(Feed):
        def answer(self, kw):
            return {"files": "oops"}

    r = row(Odd({}), plan_for({fid("folder", 1): 1}))
    assert (r["reason"], r["bad_items"]) == ("bad_item", 1)
    scope = folders(3)
    data = full(scope)
    data[sorted(scope)[0]].append({"mimeType": PDF})
    r = row(Drive(data), plan_for(scope))
    assert (
        r["reason"] == "bad_item" and r["bad_items"] >= 2
    )  # the group and the control: one counter


def test_the_constructor_log_of_the_drive_client_is_quiet_in_the_census_thread(caplog):
    log = logging.getLogger("backend.services.integrations.service_account_drive_service")
    caplog.set_level(logging.INFO)
    for name, expect_hidden in (("drive-census_0", True), ("other-thread", False)):
        caplog.clear()
        t = threading.Thread(target=lambda: log.info("impersonating: %s", SENTINEL), name=name)
        t.start()
        t.join()
        assert (SENTINEL not in caplog.text) is expect_hidden


@pytest.mark.parametrize(
    ("created", "bad"),
    [("2030-01-10T12:00:00Z", False), ("2030-02-01T00:00:00Z", False), ("2030-01-10T11:59:59Z", True),
     (None, True), ("not a date", True)],
)  # fmt: skip
def test_a_control_item_is_new_only_with_a_valid_date_from_the_start_of_the_walk(created, bad):
    scope = folders(4)
    data = full(scope)
    late = sorted(scope)[1]
    data[late] = [item(99, late, created=created)]
    r = _omitting(scope, data, late, [late])
    assert (r["control_mismatch"] > 0) is bad
    assert (r["reason"] == "group_mismatch") is bad


def test_the_control_size_is_min_of_the_limit_and_the_candidates_and_is_not_a_folder_read():
    for n, want in ((1, 0), (12, 12), (dc.CONTROL + 20, dc.CONTROL)):
        scope = folders(n)
        plain = row(Drive(full(scope)), plan_for(scope))
        assert plain["enumeration"] == "complete" and plain["control_folders"] == want, n
        assert plain["folders_read"] == n  # a control is not read again
    one = row(Drive(full(folders(1))), plan_for(folders(1)))
    assert one["control_folders"] == 0 and one["enumeration"] == "complete"  # the single reading


def test_a_control_cut_short_or_refused_or_stopped_is_never_complete():
    scope = folders(40)
    data = full(scope)
    feed = Drive(data)
    cut = lambda: 0 if len(feed.calls) < 2 else dc.THREAD_SECONDS + 1  # noqa: E731
    r = dc.summarize(walk(feed, plan_for(scope), clock=cut), plan_for(scope), set(), None, NOW)
    assert (r["enumeration"], r["reason"]) == ("incomplete", "time_limit")
    names = sorted(scope)
    refused = _omitting(scope, data, names[0], [names[0]], alone={names[0]})
    assert (refused["enumeration"], refused["reason"]) == ("incomplete", "group_mismatch")
    stop, feed = threading.Event(), Drive(data)
    plan = plan_for(scope)
    feed.fail = lambda ids, token: stop.set() if len(ids) == 1 else None
    stopped = dc.summarize(walk(feed, plan, stop), plan, set(), None, NOW)
    assert (stopped["enumeration"], stopped["reason"]) == ("incomplete", "aborted")


def test_nobody_to_judge_is_not_complete():
    scope = folders(5)
    r = row(Drive(full(scope)), plan_for(scope, docs=set()))
    assert (r["enumeration"], r["reason"], r["clients_judged"]) == ("incomplete", "no_reference", 0)


def test_more_than_half_of_the_judged_clients_listing_nothing_is_a_loss_of_access():
    scope = folders(4)
    names = sorted(scope)
    for empty, reason in ((2, None), (3, "suspicious_empty")):
        data = full(scope)
        for f in names[:empty]:
            data[f] = []
        r = row(Drive(data), plan_for(scope))
        assert r["reason"] == reason and r["clients_judged"] == 4
        assert r["clients_listing_nothing"] == empty


def test_a_small_share_of_clients_listing_nothing_is_complete_with_the_number_shown():
    scope = folders(60)
    data = full(scope)
    for f in sorted(scope)[::13]:
        data[f] = []
    r = row(Drive(data), plan_for(scope))
    assert (r["enumeration"], r["clients_judged"], r["clients_listing_nothing"]) == (
        "complete",
        60,
        5,
    )


def test_a_client_whose_only_file_is_in_an_unregistered_child_is_not_listing_nothing():
    root, kid = fid("root", 1), fid("kid", 1)
    data = {root: [{"id": kid, "mimeType": dc.FOLDER, "parents": [root]}], kid: [item(1, kid)]}
    r = row(Drive(data), plan_for({root: 1}))
    assert (r["clients_judged"], r["clients_listing_nothing"], r["files_observed"]) == (1, 0, 1)
    assert r["enumeration"] == "complete"


def test_a_client_with_a_folder_not_read_is_not_judged():
    scope = folders(4)
    dead = sorted(scope)[0]
    r = row(Drive(full(scope), refuse={dead}), plan_for(scope))
    assert (r["clients_judged"], r["folders_not_read"], r["reason"]) == (3, 1, "folders_not_read")


def test_the_starting_point_moves_and_a_time_limit_leaves_different_folders_out():
    scope = folders(200)
    data = full(scope)
    runs = []
    for seed in (1, 2):
        feed = Drive(data)
        cut = lambda feed=feed: 0 if len(feed.calls) < 3 else dc.THREAD_SECONDS + 1  # noqa: E731
        obs = walk(feed, plan_for(scope), clock=cut, rng=Rng(seed))
        runs.append(set(obs["walker"].files))
        assert obs["reason"] == "time_limit"
    assert runs[0] != runs[1] and len(runs[0]) < 200 and len(runs[1]) < 200
    whole = [set(walk(Drive(data), plan_for(scope), rng=Rng(s))["walker"].files) for s in (1, 2)]
    assert whole[0] == whole[1] and len(whole[0]) == 200  # the same set at the end


def test_a_file_without_a_parent_is_observed_and_counted_and_a_folder_without_one_stops_it():
    scope = folders(3)
    data = full(scope)
    first = sorted(scope)[0]
    data[first].append({"id": fid("file", 900), "mimeType": "application/pdf", "createdTime": None})
    r = row(Drive(data), plan_for(scope))
    assert (r["files_observed"], r["unplaced"], r["enumeration"]) == (4, 1, "complete")
    data[first].append({"id": fid("dir", 1), "mimeType": dc.FOLDER})
    r = row(Drive(data), plan_for(scope))
    assert (r["unplaced"], r["enumeration"], r["reason"]) == (2, "incomplete", "unplaced_folder")


def test_refused_starts_again_after_a_good_answer_so_scattered_dead_folders_do_not_stop_a_run():
    scope = folders(600)
    names = sorted(scope)
    dead = {names[i] for i in range(10, 600, 24)}  # one in each of 25 batches
    assert len(dead) > dc.MAX_REFUSED
    obs = walk(Drive(full(scope), refuse=dead), plan_for(scope))
    assert obs["reason"] is None  # not "drive_error"
    r = dc.summarize(obs, plan_for(scope), set(), None, NOW)
    assert (r["reason"], r["folders_not_read"]) == ("folders_not_read", len(dead))


def test_the_final_save_is_one_transaction():
    conn = Conn()
    svc = _one_folder()
    assert asyncio.run(census_with(conn, svc).measure()) == "saved"
    inside = {
        (k, json.loads(v).get("state") if k == dc.ATTEMPT_KEY else None): d
        for k, v, d in conn.depths
    }
    assert inside == {(dc.ATTEMPT_KEY, "running"): 0, (dc.LAST_KEY, None): 1,
                      (dc.CENSUS_KEY, None): 1, (dc.ATTEMPT_KEY, "done"): 1}  # fmt: skip


def test_the_production_shape_plan_no_document_names_a_folder():
    class Production(Conn):
        async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
            if "FROM documents" in sql:
                assert "subfolder" not in sql  # production has it NULL or matching nothing
                return [{"client_id": 1}, {"client_id": 77}]  # 77 has no live folder
            return await super().fetch(sql, *args)

    plan = asyncio.run(dc.load_plan(Production()))
    assert plan["with_docs"] == {1}
    feed = Drive(full(plan["scope"]), empty_when=lambda ids: len(ids) > 1)
    r = dc.summarize(walk(feed, plan), plan, set(), None, NOW)
    assert (r["enumeration"], r["files_observed"], r["clients_judged"]) == ("complete", 2, 1)


# --- property: on random worlds and every defect, never "complete" with a hole that was sampled ---


def _world(rng: random.Random):
    scope = {fid("f", i): i // 2 + 1 for i in range(rng.randint(2, 70))}
    data: dict[str, list[dict[str, Any]]] = {}
    holder: dict[str, str] = {}
    for n, f in enumerate(scope):
        here = [f] + ([fid("kid", n)] if rng.random() < 0.15 else [])
        if len(here) > 1:
            data[f] = [{"id": here[1], "mimeType": dc.FOLDER, "parents": [f], "createdTime": "2029-01-01T00:00:00Z"}]  # fmt: skip
        p = rng.choice((0.1, 0.5, 0.9))
        for where in here:
            for k in range(rng.randint(1, 3) if rng.random() < p else 0):
                it = item(n * 10 + k + (500 if where != f else 0), where)
                data.setdefault(where, []).append(it)
                holder[it["id"]] = where
    return scope, data, holder


def _defects(name: str, rng: random.Random, scope, data) -> dict[str, Any]:
    k = rng.randint(1, 5)
    every = list(scope) + [i["id"] for v in data.values() for i in v if i["mimeType"] == dc.FOLDER]
    kinds = {
        "empty": {"empty_when": lambda ids: len(ids) > k},
        "omit": {"omit": {f for f in every if rng.random() < 0.3}},
        "strip": {"strip": True},
        "refuse": {"refuse": set(rng.sample(every, min(2, len(every))))},
        "silent": {"silent": True},
    }
    if name == "none":
        return {}
    if name == "all":
        return {k2: v for d in kinds.values() for k2, v in d.items()}
    return kinds[name]


@pytest.mark.parametrize("defect", ["none", "empty", "omit", "strip", "refuse", "silent", "all"])
def test_property_complete_means_the_truth_or_a_hole_outside_the_sample(defect, monkeypatch):
    monkeypatch.setattr(dc, "CONTROL", 4)  # a small sample, so the declared limit shows
    caught = limit = 0
    for seed in range(150):
        rng = random.Random(seed)
        scope, data, holder = _world(rng)
        feed = Drive(data, **_defects(defect, rng, scope, data))
        spy, plan = Rng(seed), plan_for(scope)
        obs = walk(feed, plan, rng=spy)
        r = dc.summarize(obs, plan, set(), None, NOW)
        lost = set(holder) - set(obs["walker"].files)
        assert set(obs["walker"].files) <= set(holder), (defect, seed)
        if defect in ("none", "empty"):
            assert not lost, (defect, seed)
        if r["enumeration"] == "complete":
            assert not (lost and {holder[i] for i in lost} & set(spy.chosen)), (defect, seed)
            limit += bool(lost)
        else:
            caught += bool(lost)
    if defect in ("none", "empty"):
        assert limit == 0
    if defect == "omit":
        assert caught > 0 and limit > 0  # both sides are exercised: not a vacuous property


# --- the family: one reading, one judgement. A fuzz damages ONE response of an honest Drive ---

KINDS = (
    "drop_id empty_id id_type drop_parents foreign_parents parents_type drop_mime not_dict "
    "files_not_list flag remove dup drop_created empty_second_page"
).split()
PLACES = ("group", "half", "single", "second", "control")


class Fuzzy(Drive):
    """An honest Drive that damages the response number ``target`` in the way ``kind``."""

    def __init__(self, folders, target: int, kind: str, pick: int = 0, others=(), **kw) -> None:  # type: ignore[no-untyped-def]
        super().__init__(folders, **kw)
        self.target, self.kind, self.pick, self.others = target, kind, pick, list(others)
        self.hit: dict[str, Any] | None = None
        self.sizes: list[int] = []

    def answer(self, kw: dict[str, Any]) -> dict[str, Any]:
        if kw.get("pageToken") == "second":
            return {"files": []}
        page, n = super().answer(kw), len(self.calls) - 1
        self.sizes.append(len(page["files"]))
        if n != self.target:
            return page
        ids, items, kind = re.findall(r"'([^']+)' in parents", kw["q"]), page["files"], self.kind
        it = items[self.pick % len(items)] if items else {}
        self.hit = {
            "ids": ids,
            "parent": (it.get("parents") or [None])[0],
            "item": dict(it),
            "page": page,
        }
        outside = [o for o in self.others if o not in ids]
        edit = {"drop_id": lambda: it.pop("id"), "empty_id": lambda: it.update(id=""),
                "id_type": lambda: it.update(id=5), "drop_parents": lambda: it.pop("parents"),
                "foreign_parents": lambda: it.update(parents=[outside[0]]),
                "parents_type": lambda: it.update(parents="P"), "drop_mime": lambda: it.pop("mimeType"),
                "drop_created": lambda: it.pop("createdTime")}  # fmt: skip
        if kind in edit:
            edit[kind]()
        elif kind == "not_dict":
            items[self.pick % len(items)] = "junk"
        elif kind == "files_not_list":
            page["files"] = "oops"
        elif kind == "flag":
            page["incompleteSearch"] = True
        elif kind == "remove":
            items.remove(it)
        elif kind == "dup":
            items.append(dict(it))
        elif kind == "empty_second_page":
            page["nextPageToken"] = "second"
        return page


def _believed(f: Any) -> bool:
    """The test's own idea of an item worth believing, written apart from the walker's."""
    return (isinstance(f, dict) and isinstance(f.get("id"), str) and f["id"] != ""
            and isinstance(f.get("mimeType"), str)
            and (f.get("parents") is None or (isinstance(f["parents"], list)
                                              and all(isinstance(p, str) for p in f["parents"]))))  # fmt: skip


def _fuzz_world(rng: random.Random):
    n, share = rng.randint(25, 60), rng.choice((0.2, 0.6, 0.92))
    scope = {fid("f", i): i // 2 + 1 for i in range(n)}
    data: dict[str, list[dict[str, Any]]] = {}
    for i, f in enumerate(scope):
        kids = [fid("kid", i)] if rng.random() < 0.3 else []
        data[f] = [{"id": k, "mimeType": dc.FOLDER, "parents": [f], "createdTime": "2029-01-01T00:00:00Z"} for k in kids]  # fmt: skip
        for where in [f, *kids]:
            for k in range(rng.randint(1, 2) if rng.random() > share else 0):
                data.setdefault(where, []).append(
                    item(i * 10 + k + (500 if where != f else 0), where)
                )
    truth = {x["id"] for v in data.values() for x in v if x["mimeType"] != dc.FOLDER}
    return scope, data, truth


def _places(calls: list[list[str]], controls: int) -> list[str]:
    out: list[str] = []
    for i, ids in enumerate(calls):
        if i >= len(calls) - controls:
            out.append("control")
        elif any(x.startswith("kid") for x in ids):
            out.append("second")
        elif len(ids) == 1:
            out.append("single")
        elif any(set(ids) < set(c) for c in calls[:i]):
            out.append("half")
        else:
            out.append("group")
    return out


def _run(drive: Drive, scope, seed: int):
    spy, plan = Rng(seed), plan_for(scope)
    obs = walk(drive, plan, rng=spy)
    return dc.summarize(obs, plan, set(), None, NOW), obs["walker"], spy


NO_ITEM = ("files_not_list", "flag", "empty_second_page")  # damages that need no item to hit
HARMLESS = ("remove", "dup", "drop_created", "empty_second_page")


def test_fuzz_one_damaged_response_never_gives_a_complete_run_with_a_hole_nobody_declared():
    table = {k: dict.fromkeys(PLACES, 0) for k in KINDS}
    for seed in range(160):
        rng = random.Random(seed)
        scope, data, truth = _fuzz_world(rng)
        k = rng.randint(1, 8)  # odd seeds: the known defect, groups above k answered empty
        honest: dict[str, Any] = {"empty_when": lambda ids, k=k: len(ids) > k} if seed % 2 else {}
        probe = Fuzzy(data, -1, "flag", **honest)  # honest: records the size of every answer
        clean = _run(probe, scope, seed)[0]
        calls = [re.findall(r"'([^']+)' in parents", c["q"]) for c in probe.calls]
        places = _places(calls, clean["control_folders"])
        for ki, kind in enumerate(KINDS):
            fits = [i for i in range(len(calls)) if kind in NO_ITEM or probe.sizes[i]]
            want = [i for i in fits if places[i] == PLACES[(seed + ki) % len(PLACES)]]
            target = rng.choice(want or fits)
            feed = Fuzzy(data, target, kind, pick=rng.randint(0, 9), others=list(scope), **honest)
            result, walker, spy = _run(feed, scope, seed)
            hit, tag = feed.hit, (seed, kind, places[target])
            assert hit is not None, tag
            table[kind][places[target]] += 1
            page = hit["page"]["files"]
            if len(hit["ids"]) > 1 and not any(
                _believed(f) for f in page if isinstance(page, list)
            ):
                skip = {"requests", "control_folders"}  # thrown away: no trace in the final row
                assert {k: v for k, v in result.items() if k not in skip} == {
                    k: v for k, v in clean.items() if k not in skip
                }, tag
            elif result["enumeration"] == "complete":
                lost = truth - set(walker.files)
                if lost:  # declared: an item removed from a reading nobody asks again
                    assert kind == "remove", tag
                    assert places[target] == "single" or hit["parent"] not in spy.chosen, tag
                if (
                    kind in ("drop_parents", "foreign_parents")
                    and hit["item"]["mimeType"] != dc.FOLDER
                ):
                    assert result["unplaced"] >= 1 and not lost, tag
                else:
                    assert kind in HARMLESS, ("complete with damage nobody declared", tag)
    assert sum(sum(v.values()) for v in table.values()) >= 2000
    print("FUZZ_TABLE", table)  # noqa: T201
    assert [(k, p) for k, v in table.items() for p, n in v.items() if n == 0] == []


def test_a_folder_without_parents_seen_only_by_the_control_leaves_a_trace():
    scope = folders(30)
    data = full(scope)
    first = sorted(scope)[0]
    for made in ("2029-01-01T00:00:00Z", "2031-01-01T00:00:00Z"):  # before and after the start
        data[first] = [item(0, first), {"id": fid("kid", 1), "mimeType": dc.FOLDER, "parents": [first], "createdTime": made}]  # fmt: skip
        probe = Fuzzy(data, -1, "flag")
        clean = _run(probe, scope, 1)[0]
        target = len(probe.calls) - clean["control_folders"]  # the first control reading
        feed = Fuzzy(data, target, "drop_parents", pick=1)
        plan = plan_for(scope)
        r = dc.summarize(walk(feed, plan, rng=Rng(pick=[first])), plan, set(), None, NOW)
        assert (r["reason"], r["unplaced"]) == ("unplaced_folder", 1), made


def test_a_group_answer_thrown_away_leaves_no_trace_of_its_bad_item():
    scope = folders(2)
    a, b = sorted(scope)
    data = {a: [item(1, a)], b: []}
    feed = Fuzzy(data, 0, "drop_id")  # the group's only believable item loses its id
    r = row(feed, plan_for(scope))
    assert feed.hit["ids"] == [a, b] and (r["bad_items"], r["reason"]) == (0, None)


def test_a_file_with_two_parents_one_asked_and_one_not_is_placed():
    a, b = sorted(folders(2))
    data = {a: [{**item(1, a), "parents": [a, b]}], b: [item(2, b)]}
    r = row(Drive(data), plan_for({a: 1, b: 2}))
    assert (r["unplaced"], r["enumeration"]) == (0, "complete")
    lone = row(
        Drive({a: [{**item(1, a), "parents": ["elsewhere-0001", b]}]}), plan_for({a: 1, b: 2})
    )
    assert lone["unplaced"] == 1  # not placed in the folder that was asked: the other one is not it
