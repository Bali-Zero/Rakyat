"""A rare census of the clients' Drive folders: which files seen there are not in the CRM.

It lists the CONTENT of the folders the CRM knows and compares the file ids with
``documents.file_id``. "In the CRM" means any row with that id, of any status: the poll's own
duplicate test. It predicts nothing about what the poll would register. Only numbers, dates and
fixed words are stored, shown or logged: never a name, id, link, query or token. The enumeration
(complete or not) is kept apart from the numbers; the numbers of an incomplete run are "at least"
and never replace the last complete ones. Own lock, connection and thread: a hung census cannot
hold the poll or the backlog measure.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import quote

import asyncpg
from googleapiclient.errors import HttpError

from backend.services.crm.drive_poll_backlog import (
    BACKLOG_KEY,
    PING_SECONDS,
    parse_time,
    read_record,
)
from backend.services.crm.drive_poll_ownership import ownership_maps

logger = logging.getLogger(__name__)

CENSUS_KEY, LAST_KEY = "drive_poll_census", "drive_poll_census_last"
ATTEMPT_KEY, MODE_KEY = "drive_poll_census_attempt", "drive_poll_census_mode"
CENSUS_LOCK_ID = 614_238_904_713  # its own key; the poll's is ..._711, the backlog's ..._712
BATCH, URL_MAX, RETRIES, MAX_REFUSED = 20, 4000, 6, 20
REQUEST_TIMEOUT, THREAD_SECONDS, ASYNC_SECONDS = 30, 2700, 3000
EMPTY_SHARE, MAX_RESTARTS, CONTROL = 0.5, 4, 60
REFRESH, DAY, RESTART_RETRY = timedelta(days=7), timedelta(hours=24), timedelta(hours=1)
NATIVE = "application/vnd.google-apps."
FOLDER, SHORTCUT = NATIVE + "folder", NATIVE + "shortcut"
_ID = re.compile(r"[A-Za-z0-9_-]{10,120}")
_RATE = {"userRateLimitExceeded", "rateLimitExceeded"}
_FIELDS = "nextPageToken,incompleteSearch,files(id,mimeType,parents,createdTime)"
REASONS = frozenset(
    "time_limit rate_limited drive_error aborted incomplete_search folders_not_read "
    "bad_item unplaced_folder group_mismatch no_reference suspicious_empty".split()
)
SCOPE_OUT = (
    "clients_without_registered_folder folders_below_one_unregistered_level "
    "shared_drive_coverage_unproven history_deleted_moved_renamed files_in_not_live_folders "
    "company_folders group_omissions_sampled folders_without_one_owner shortcuts_not_followed"
).split()
_INTS = (
    "files_observed in_crm missing_observed missing_unknown_date missing_google_native "
    "folders_read folders_not_read folders_not_live folders_without_one_owner folders_listing_nothing folders_of_companies incomplete_pages requests "
    "deeper_folders_seen control_folders control_mismatch clients_judged clients_listing_nothing "
    "unplaced bad_items"
).split()
_NULL_INTS = ["missing_before", "missing_after"]


def _int(value: Any) -> bool:
    """A real count: a bool is not one."""
    return type(value) is int and 0 <= value <= 10**12


class _Stop(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason


class _Refused(Exception):
    """Drive refused this query for good (not a rate limit, not a server fault)."""

    def __init__(self, got: list[dict[str, Any]] | None = None) -> None:
        self.got = got or []  # the good items of the pages received before the refusal


class _ThreadFilter(logging.Filter):
    """Drop every record of the Google client made by the census thread, warnings included."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not (record.threadName or "").startswith("drive-census")


_FILTER = _ThreadFilter()
for _name in ("", ".discovery", ".http", ".model", ".errors", ".discovery_cache", "._helpers"):
    logging.getLogger("googleapiclient" + _name).addFilter(_FILTER)
# its constructor logs a digest of the delegated account: quiet in the census thread only
logging.getLogger("backend.services.integrations.service_account_drive_service").addFilter(_FILTER)


def _query(ids: list[str]) -> str:
    return "(" + " or ".join(f"'{i}' in parents" for i in ids) + ") and trashed = false"


class _Walker:
    """The thread's work: list folder contents in batches, merge a batch only when it is whole."""

    def __init__(self, service, scope, known, stop, clock, wait, rng, start) -> None:  # type: ignore[no-untyped-def]
        self.service, self.scope, self.known, self.stop = service, dict(scope), known, stop
        self.clock, self.wait, self.t0, self.rng, self.start = clock, wait, clock(), rng, start
        self.files: dict[str, list[Any]] = {}  # id -> [created, kind]
        self.dirs: set[str] = set()  # every folder item returned, placed or not
        self.read_set: set[str] = set()  # folders with an accepted reading
        self.grouped: set[str] = set()  # their last good reading was inside a group
        self.placed: set[str] = set()  # folders in which the walk placed at least one item
        self.orphans: dict[str, Any] = {}  # items of a refused reading: they must turn up again
        self.listed: set[int] = set()  # clients with at least one item in a folder of theirs
        self.unread: set[str] = set()
        self.children: dict[str, int] = {}
        self.deeper: set[str] = set()
        self.requests = self.incomplete = self.bad_items = 0
        self.lost_files: set[str] = set()  # returned without a parent among the folders asked
        self.lost_dirs: set[str] = set()
        self.control_want = self.control_done = self.control_bad = 0
        self.refused = self.extra = 0
        self.second = False

    def _page(self, q: str, token: str | None) -> dict[str, Any]:
        cause = "drive_error"
        for n in range(RETRIES):
            if self.stop.is_set():
                raise _Stop("aborted")
            if self.clock() - self.t0 > THREAD_SECONDS:
                raise _Stop("time_limit")
            self.requests += 1
            args = {
                "q": q,
                "pageSize": 1000,
                "fields": _FIELDS,
                "pageToken": token,
            }  # None: dropped
            args.update(supportsAllDrives=True, includeItemsFromAllDrives=True)
            try:
                page = self.service.files().list(**args).execute(num_retries=0)
                self.refused = 0
                return page
            except HttpError as exc:
                status = exc.resp.status
                try:  # only Google's reason words, never its text
                    why = {e["reason"] for e in json.loads(exc.content.decode())["error"]["errors"]}
                except (ValueError, KeyError, TypeError, AttributeError):
                    why = set()
                rate = status == 429 or (status == 403 and bool(why & _RATE))
                if not rate and status < 500:
                    self.refused += 1
                    if self.refused >= MAX_REFUSED:  # the credential or the API is down
                        raise _Stop("drive_error") from None
                    raise _Refused from None  # the error text carries the URL: drop it
                cause = "rate_limited" if rate else "drive_error"
            except Exception:
                cause = "drive_error"
            if self.wait(min(2**n + random.random(), 32)):
                raise _Stop("aborted")
        raise _Stop(cause)

    def _list(self, ids: list[str]) -> tuple[list[dict[str, Any]], int, int]:
        """One reading, judged by nobody: good items, items not believed, flagged pages."""
        q, out, bad, flagged, token, tokens = _query(ids), [], 0, 0, None, set()
        while True:  # an empty page may still carry a next token
            try:
                page = self._page(q, token)
            except _Refused:
                raise _Refused(out) from None
            ok = isinstance(page, dict)
            files = page.get("files", ()) if ok else None
            if not isinstance(files, list):  # {} or null or no dict: an empty answer is a list
                files, bad = (
                    [],
                    bad
                    + (
                        not (
                            ok
                            and "files" not in page
                            and isinstance(page.get("incompleteSearch"), bool)
                        )
                    ),
                )
            good, odd = self._sane(files)
            out, bad = out + good, bad + odd
            flagged += ok and page.get("incompleteSearch") is True
            token = page.get("nextPageToken") if ok else None
            if not token:
                return out, bad, flagged
            if token in tokens:  # a token that comes back would pile items up until the limit
                raise _Stop("drive_error")
            tokens.add(token)

    @staticmethod
    def _sane(raw: Any) -> tuple[list[dict[str, Any]], int]:
        """Items Drive can be believed to have returned, and the number of the others."""
        good = []
        for f in raw:
            par = f.get("parents") if isinstance(f, dict) else 0
            ok = isinstance(f, dict) and isinstance(f.get("mimeType"), str)
            ok = ok and isinstance(f.get("id"), str) and _ID.fullmatch(f["id"]) is not None
            ok = ok and (
                par is None or (isinstance(par, list) and all(isinstance(p, str) for p in par))
            )
            if ok:
                good.append(f)
        return good, len(raw) - len(good)

    def _judge(
        self, asked: list[str], reading: tuple[list[dict[str, Any]], int, int]
    ) -> list[dict[str, Any]]:
        """The only place that counts: an ACCEPTED reading (kept in the walk, or a control)."""
        files, bad, flagged = reading
        self.bad_items, self.incomplete = self.bad_items + bad, self.incomplete + flagged
        for f in files:
            if not set(asked) & set(f.get("parents") or []):  # placed against the folders asked
                (self.lost_dirs if f["mimeType"] == FOLDER else self.lost_files).add(f["id"])
        return files

    def _halves(self, ids: list[str]) -> None:
        """Read both halves again; the group's own answer (and its flags) is thrown away."""
        self.read(ids[: len(ids) // 2])
        self.read(ids[len(ids) // 2 :])

    def read(self, ids: list[str]) -> None:
        if len(ids) > 1 and len(quote(_query(ids), safe="")) > URL_MAX:
            self._halves(ids)  # the encoded text is bounded, not the raw one
            return
        try:
            reading = self._list(ids)
        except _Refused as refused:  # halved and read again; one folder takes the blame
            self.orphans.update({f["id"]: f for f in refused.got})
            if len(ids) > 1:
                self._halves(ids)
            else:
                self.unread.add(ids[0])
            return
        if not reading[0] and len(ids) > 1:  # a group's empty answer is never believed
            self._halves(ids)
            return
        files = self._judge(ids, reading)
        self.read_set.update(ids)
        (self.grouped.update if len(ids) > 1 else self.grouped.difference_update)(ids)
        self._merge(files, ids)

    def _unseen(self, f: dict[str, Any]) -> bool:
        """An item the walk missed that was there before it began (or has no readable date)."""
        if f.get("id") in self.files or f.get("id") in self.dirs:
            return False
        made = parse_time(f.get("createdTime"))
        return made is None or made < self.start

    def control(self) -> None:
        """Ask alone a sample of the folders last read inside a group; compare both ways.

        An item the walk never saw is a mismatch, and so is an answer with no item in a folder where
        the walk placed one (a file that goes away during the walk can trip it: the next run clears it).
        """
        pool = sorted(self.grouped)
        chosen = self.rng.sample(pool, min(CONTROL, len(pool)))
        self.control_want = len(chosen)
        for folder in chosen:
            try:
                reading = self._list([folder])
            except _Refused as refused:  # listed in a group, refused alone: they disagree
                self.orphans.update({f["id"]: f for f in refused.got})
                self.control_bad += 1
                continue
            files = self._judge([folder], reading)
            self.control_done += 1
            self.control_bad += sum(self._unseen(f) for f in files)
            self.control_bad += not files and folder in self.placed  # and the other way round

    def _merge(self, files: list[dict[str, Any]], asked: list[str]) -> None:
        for f in files:
            fid, mime, created = f.get("id"), str(f.get("mimeType")), f.get("createdTime")
            hits = [p for p in f.get("parents") or [] if p in asked]
            self.listed.update(self.scope[p] for p in hits)
            self.placed.update(hits)
            if mime == FOLDER:
                self.dirs.add(fid)
                if hits and fid not in self.known and fid not in self.scope:
                    if self.second:
                        self.deeper.add(fid)
                    else:
                        self.children[fid] = self.scope[hits[0]]
                continue
            native = mime.startswith(NATIVE) and mime != SHORTCUT
            self.files.setdefault(fid, [created if isinstance(created, str) else None, native])

    def run(self, order: list[str]) -> None:
        cut = self.rng.randrange(len(order)) if order else 0
        order = order[cut:] + order[:cut]  # a different starting point at every run
        for i in range(0, len(order), BATCH):
            self.read(order[i : i + BATCH])
        kids = list(self.children)  # one more level: unregistered folders found inside
        self.scope.update(self.children)
        self.second, self.extra = True, len(kids)
        for i in range(0, len(kids), BATCH):
            self.read(kids[i : i + BATCH])
        self.control()
        self.control_bad += sum(self._unseen(f) for f in self.orphans.values())


def census_walk(
    service: Any,
    plan: dict[str, Any],
    stop: threading.Event,
    clock: Callable[[], float] = time.monotonic,
    wait: Callable[[float], Any] | None = None,
    rng: random.Random | None = None,
    utc_now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, Any]:
    """The thread body: Drive only, no database. Returns what was seen, in memory."""
    ids = [f for f in plan["order"] if _ID.fullmatch(f)]
    w = _Walker(
        service,
        plan["scope"],
        plan["known"],
        stop,
        clock,
        wait or stop.wait,
        rng or random.Random(),
        utc_now(),
    )
    w.unread |= set(plan["order"]) - set(ids)
    reason = None
    try:
        w.run(ids)
    except _Stop as stopped:
        reason = stopped.reason
    finally:
        w.service = None  # the kept result must not hold the Drive client
    return {"walker": w, "reason": reason, "planned": len(plan["order"]) + w.extra}


def summarize(
    obs: dict[str, Any],
    plan: dict[str, Any],
    registered: set[str],
    cutoff: datetime | None,
    now: datetime,
) -> dict[str, Any]:
    """The row to store: counts, dates and words. The enumeration never hides in the numbers."""
    w = obs["walker"]
    missing = {i: r for i, r in w.files.items() if i not in registered}
    before = after = unknown = 0
    oldest: datetime | None = None
    for r in missing.values():
        t = parse_time(r[0])
        if t is None:
            unknown += 1
            continue
        oldest = t if oldest is None or t < oldest else oldest
        if cutoff is not None:
            before, after = before + (t < cutoff), after + (t >= cutoff)
    owned: dict[int, set[str]] = {}
    for folder, client in w.scope.items():
        owned.setdefault(client, set()).add(folder)
    judged = [c for c in plan["with_docs"] if owned.get(c) and owned[c] <= w.read_set]
    empty = sum(1 for c in judged if c not in w.listed)
    not_read = max(obs["planned"] - len(w.read_set), len(w.unread))
    checks = [
        (obs["reason"], bool(obs["reason"])),
        ("incomplete_search", w.incomplete > 0),
        ("folders_not_read", not_read > 0),
        ("bad_item", w.bad_items > 0),
        ("unplaced_folder", bool(w.lost_dirs)),
        ("group_mismatch", w.control_bad > 0 or w.control_done < w.control_want),
        ("no_reference", not judged),
        ("suspicious_empty", empty > EMPTY_SHARE * len(judged)),
    ]
    reason = next((word for word, bad in checks if bad), None)
    out = {"enumeration": "incomplete" if reason else "complete", "reason": reason}
    out.update(at=now.isoformat(), cutoff=cutoff.isoformat() if cutoff else None)
    out.update(files_observed=len(w.files), in_crm=len(w.files) - len(missing))
    out.update(missing_observed=len(missing), missing_unknown_date=unknown)
    out.update(missing_before=before if cutoff else None, missing_after=after if cutoff else None)
    out.update(oldest_created_at=oldest.date().isoformat() if oldest else None)
    out.update(missing_google_native=sum(1 for r in missing.values() if r[1]))
    out.update(folders_read=len(w.read_set), folders_not_read=not_read)
    out.update(
        folders_without_one_owner=plan["no_owner"],
        folders_listing_nothing=len(w.read_set - w.placed),
    )
    out.update(folders_not_live=plan["not_live"], folders_of_companies=plan["company"])
    out.update(
        control_folders=w.control_done,
        control_mismatch=w.control_bad,
        unplaced=len(w.lost_files | w.lost_dirs),
        bad_items=w.bad_items,
    )
    out.update(clients_judged=len(judged), clients_listing_nothing=empty)
    out.update(incomplete_pages=w.incomplete, requests=w.requests)
    out.update(deeper_folders_seen=len(w.deeper))
    return out


def read_census(raw: Any, *, want_complete: bool = False) -> dict[str, Any] | None:
    """A stored row validated whole and rebuilt by name; anything odd is no row."""
    try:
        d = json.loads(raw) if isinstance(raw, str) else None
        out = {k: d[k] for k in _INTS + _NULL_INTS}
        enum, reason = d["enumeration"], d["reason"]
        cut, oldest = d["cutoff"], d["oldest_created_at"]
        at, cutoff = parse_time(d["at"]), parse_time(cut)
        ok = all(_int(out[k]) for k in _INTS)
        ok = ok and all(out[k] is None or _int(out[k]) for k in _NULL_INTS)
        ok = ok and all((out[k] is None) == (cut is None) for k in _NULL_INTS)
        ok = ok and (cutoff is None) == (cut is None) and at is not None
        ok = ok and enum in ("complete", "incomplete") and reason in REASONS | {None}
        ok = ok and (enum == "complete") == (reason is None)
        ok = ok and not (
            enum == "complete"
            and (out["folders_not_read"] or out["control_mismatch"] or out["bad_items"])
        )
        ok = ok and not (enum == "complete" and not out["clients_judged"])
        ok = ok and not (want_complete and enum != "complete")
        if oldest is not None:
            ok = ok and isinstance(oldest, str) and len(oldest) == 10
            date.fromisoformat(oldest)
        if not ok:
            return None
        out.update(enumeration=enum, reason=reason, oldest_created_at=oldest)
        out.update(at=at.isoformat(), cutoff=cutoff.isoformat() if cutoff else None)
        return out
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        return None


def census_view(complete_raw: Any, last_raw: Any, now: datetime) -> dict[str, Any]:
    """The route's answer: rebuilt from validated rows, so no unknown name can pass."""
    done, last = read_census(complete_raw, want_complete=True), read_census(last_raw)
    when = parse_time(done["at"]) if done else None
    if last and when and parse_time(last["at"]) <= when:  # type: ignore[operator]
        last = None  # the last attempt is the complete run itself: show it once
    return {
        "complete": {**done, "at_least": False} if done else None,
        "last_attempt": {**last, "at_least": True} if last else None,
        "out_of_scope": SCOPE_OUT,
        "interval_days": REFRESH.days,
        "age_days": max(0, (now - when).days) if when else None,
    }


def _attempt(raw: Any) -> tuple[str, int] | None:
    try:
        d = json.loads(raw)
        return (d["state"], d["n"]) if d["state"] in ("running", "done") and _int(d["n"]) else None
    except (ValueError, KeyError, TypeError):
        return None


def census_due(rows: dict[str, tuple[Any, datetime | None]], now: datetime) -> bool:
    """Every 7 days after a COMPLETE run; until one, once a day (a failure waits 24 h, a cut 1 h)."""
    if str((rows.get(MODE_KEY) or ("",))[0]).strip() == "off":
        return False
    done = rows.get(CENSUS_KEY)
    if done and done[1] and timedelta(0) <= now - done[1] < REFRESH:
        if read_census(done[0], want_complete=True):
            return False
    att = rows.get(ATTEMPT_KEY)
    if not att or att[1] is None or now < att[1]:
        return True
    age, state = now - att[1], _attempt(att[0])
    if state is None or state[0] == "done":
        return age >= DAY
    return age >= DAY or (age >= RESTART_RETRY and state[1] < MAX_RESTARTS)


_PLAN_SQL = (
    "SELECT client_id, subfolder_name, subfolder_id FROM client_drive_subfolders",
    "SELECT id, google_drive_folder_id, drive_folder_id, client_type, deleted_at, status"
    " FROM clients",
    "SELECT google_drive_folder_id, tax_dept_folder_id FROM companies",
    "SELECT DISTINCT client_id FROM documents WHERE storage_type = 'google_drive'"
    " AND deleted_at IS NULL AND client_id IS NOT NULL",
)
_ROOTS = ("google_drive_folder_id", "drive_folder_id")
_UPSERT = """INSERT INTO system_settings (key, value, updated_at) VALUES ($1, $2, $3)
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at"""


async def load_plan(conn: Any) -> dict[str, Any]:
    """What to read, judged against ALL original references before any filter on live owners."""
    subs, clients, comps, with_docs = [await conn.fetch(sql) for sql in _PLAN_SQL]
    folder_map, roots = ownership_maps(subs, clients)
    company = {
        c[k] for c in comps for k in ("google_drive_folder_id", "tax_dept_folder_id") if c[k]
    }
    known = {s["subfolder_id"] for s in subs} | company
    known |= {c[k] for c in clients for k in _ROOTS if c[k]}
    scope: dict[str, int] = {f: cid for f, (cid, _name) in folder_map.items()}
    scope |= dict(roots)
    for folder in company:  # a company folder is known, never read, even if a client has it too
        scope.pop(folder, None)
    judge = {r["client_id"] for r in with_docs} & set(scope.values())  # clients with a reference
    live = {  # the same notion of live as ownership_maps
        c["id"]
        for c in clients
        if c["deleted_at"] is None
        and c.get("status") != "archived"
        and (c["client_type"] or "individual") in ("individual", "company")
    }
    tied = {c[k] for c in clients if c["id"] in live for k in _ROOTS if c[k]}
    tied |= {x["subfolder_id"] for x in subs if x["client_id"] in live}
    no_owner = tied - scope.keys() - company  # a live client's, but with no one clear owner
    not_live = len(known - company - scope.keys() - no_owner)
    return {
        "scope": scope,
        "known": known,
        "order": sorted(scope),
        "with_docs": judge,
        "not_live": not_live,
        "no_owner": len(no_owner),
        "company": len(company),
    }


def _default_service() -> Any:
    """Its own Drive client: no folder probes, and a timeout on every request."""
    import google_auth_httplib2
    import httplib2
    from googleapiclient.discovery import build

    from backend.services.integrations.service_account_drive_service import (
        ServiceAccountDriveService,
    )

    client = ServiceAccountDriveService(validate_folders=False)
    try:
        creds = client.credentials  # only the credentials are wanted; its own service is closed
    finally:
        client.service.close()
    http = google_auth_httplib2.AuthorizedHttp(creds, http=httplib2.Http(timeout=REQUEST_TIMEOUT))
    return build("drive", "v3", http=http, cache_discovery=False)


class Census:
    """One census at a time. Fits ``run_backlog_loop``: ``measure``, ``walking``, ``stop``."""

    def __init__(
        self, database_url, *, connect=None, make_service=None, clock=None, ping_seconds=None
    ):  # type: ignore[no-untyped-def]
        self.database_url, self.connect = database_url, connect or asyncpg.connect
        self.make_service, self.clock = make_service or _default_service, clock or time.monotonic
        self.ping_seconds = PING_SECONDS if ping_seconds is None else ping_seconds
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="drive-census")
        self.future: Any = None
        self.stop = threading.Event()

    @property
    def walking(self) -> bool:
        return self.future is not None and not self.future.done()

    def _thread(self, plan: dict[str, Any], stop: threading.Event) -> dict[str, Any]:
        service = self.make_service()
        try:
            return census_walk(service, plan, stop)
        finally:
            service.close()  # on success, error and stop

    async def measure(self) -> str:
        conn = await self.connect(self.database_url, timeout=30, command_timeout=30)
        self.stop = stop = threading.Event()
        try:  # a cancel anywhere ends in the finally: the connection is dropped, the lock goes
            if not await conn.fetchval("SELECT pg_try_advisory_lock($1)", CENSUS_LOCK_ID):
                return "locked"
            got = await conn.fetch(
                "SELECT key, value, updated_at FROM system_settings WHERE key = ANY($1::text[])",
                [CENSUS_KEY, LAST_KEY, ATTEMPT_KEY, MODE_KEY],
            )
            now = await conn.fetchval("SELECT NOW()")
            rows = {r["key"]: (r["value"], r["updated_at"]) for r in got}
            if not census_due(rows, now):
                return "not_due"
            att = rows.get(ATTEMPT_KEY)
            prev = _attempt(att[0]) if att else None
            recent = bool(att and att[1] is not None and timedelta(0) <= now - att[1] < DAY)
            n = prev[1] + 1 if prev and recent else 1
            # First, before anything that can fail: "running" stays only for a real cut.
            await conn.execute(_UPSERT, ATTEMPT_KEY, json.dumps({"state": "running", "n": n}), now)
            try:
                result = await self._run(conn, stop, n)
            except Exception:  # an ordinary failure closes the attempt: due again after 24 h
                await self._close_attempt(conn, n)
                raise
            if result == "abandoned":  # the deadline is a failed walk too, not a cut
                await self._close_attempt(conn, n)
            return result
        finally:
            stop.set()
            conn.terminate()  # drop the socket: the server lets the lock go with the session

    @staticmethod
    async def _close_attempt(conn: Any, n: int) -> None:
        with contextlib.suppress(Exception):  # a lost connection leaves it "running"
            done = json.dumps({"state": "done", "n": n})
            await conn.execute(_UPSERT, ATTEMPT_KEY, done, await conn.fetchval("SELECT NOW()"))

    async def _run(self, conn: Any, stop: threading.Event, n: int) -> str:
        plan = await load_plan(conn)
        self.future = self.executor.submit(self._thread, plan, stop)
        wrapped = asyncio.wrap_future(self.future)
        wrapped.add_done_callback(lambda f: f.cancelled() or f.exception())  # never log text
        t0 = self.clock()
        while not (await asyncio.wait({wrapped}, timeout=self.ping_seconds))[0]:
            await conn.fetchval("SELECT 1")  # a lost connection is a lost lock
            if self.clock() - t0 >= ASYNC_SECONDS:
                return "abandoned"  # the finally stops it; its late result is never read
        obs = wrapped.result()
        ids, registered = list(obs["walker"].files), set()
        for i in range(0, len(ids), 5000):
            sql = "SELECT DISTINCT file_id FROM documents WHERE file_id = ANY($1::text[])"
            registered |= {r["file_id"] for r in await conn.fetch(sql, ids[i : i + 5000])}
        row = await conn.fetchrow(
            "SELECT NOW() AS now, (SELECT value FROM system_settings WHERE key = $1) AS value",
            BACKLOG_KEY,
        )
        rounds = read_record(row["value"], row["now"])
        cutoff = rounds[-1]["oldest_at"] if rounds else None
        result = summarize(obs, plan, registered, cutoff, row["now"])
        payload = json.dumps(result, sort_keys=True)
        async with conn.transaction():
            await conn.execute(_UPSERT, LAST_KEY, payload, row["now"])
            if result["enumeration"] == "complete":
                await conn.execute(_UPSERT, CENSUS_KEY, payload, row["now"])
            done = json.dumps({"state": "done", "n": n})
            await conn.execute(_UPSERT, ATTEMPT_KEY, done, row["now"])
        logger.info("Drive census: %s %s", result["enumeration"], result["reason"])
        return "saved"
