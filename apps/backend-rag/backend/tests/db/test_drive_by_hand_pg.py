"""The dry run for the files put by hand in a client's Drive folder.

A local test database only: each test has a schema of its own with copies of the tables. Drive is
a dictionary. All data is invented.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from googleapiclient.errors import HttpError

from backend.app.core.config import settings
from backend.services.crm import drive_by_hand as mod
from backend.services.crm import drive_poll_backlog, drive_poll_service
from backend.services.crm.drive_poll_ownership import FOLDER_MIME
from backend.services.crm.drive_taxonomy import canonical_folders
from backend.services.integrations import service_account_drive_service
from backend.tests.db.test_auto_practice_creator_pg import _is_local_test_dsn
from backend.workers import drive_poll_worker as worker

DSN = os.environ.get("TEST_DATABASE_URL", "")
COPIED = "clients companies documents practices system_settings".split()
# The copy of the schema that CI uses does not have these two: their columns as in production.
MISSING = """
    CREATE TABLE client_drive_subfolders (
        id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL, subfolder_name VARCHAR(50) NOT NULL,
        subfolder_id VARCHAR(100) NOT NULL, created_at TIMESTAMPTZ DEFAULT now(),
        UNIQUE (client_id, subfolder_name));
    CREATE TABLE invoices (id INTEGER PRIMARY KEY, drive_file_id TEXT);
"""
FOLDER = canonical_folders("individual")[1]
ONE, TWO = 11, 12


@pytest_asyncio.fixture
async def conn(monkeypatch):
    if not _is_local_test_dsn(DSN):
        pytest.skip("Requires a local test database (CI shard or pgrun.sh)")
    monkeypatch.setattr(settings, "gdrive_individuals_folder_id", "zz-individuals")
    monkeypatch.setattr(settings, "gdrive_companies_folder_id", "zz-companies")
    # The lock belongs to the whole database: tests that run side by side must not share it.
    monkeypatch.setattr(mod, "_LOCK_ID", uuid4().int % 2**62)
    schema = f"drive_by_hand_{uuid4().hex}"
    connection = await asyncpg.connect(DSN, server_settings={"search_path": schema})
    try:
        await connection.execute(f"CREATE SCHEMA {schema}")
        for table in COPIED:
            await connection.execute(f"CREATE TABLE {table} (LIKE public.{table} INCLUDING ALL)")
        await connection.execute(MISSING)
        for client in (ONE, TWO):
            await connection.execute(
                "INSERT INTO clients (id, full_name, client_type, status, google_drive_folder_id)"
                " VALUES ($1, 'Placeholder', 'individual', 'active', $2)",
                client,
                f"root-{client}",
            )
            await connection.execute(
                "INSERT INTO client_drive_subfolders (id, client_id, subfolder_name, subfolder_id)"
                " VALUES ($1, $1, $2, $3)",
                client,
                FOLDER,
                f"visa-{client}",
            )
        await connection.execute(
            "INSERT INTO companies (id, company_name, google_drive_folder_id, tax_dept_folder_id)"
            " VALUES (1, 'Placeholder', 'company-1', 'company-tax')"
        )
        yield connection
    finally:
        await connection.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await connection.close()


def _refused(status: int, reason: str = "forbidden") -> HttpError:
    content = json.dumps({"error": {"errors": [{"reason": reason}]}}).encode()
    return HttpError(SimpleNamespace(status=status, reason="x"), content)


class _Drive:
    """Two clients, each with a root and one folder; pages of changes; what was asked."""

    def __init__(self) -> None:
        self.files: dict[str, dict | Exception] = {"outsider": {"name": "x", "parents": ["top"]}}
        self.files["top"] = {"name": "y", "parents": []}
        for client in (ONE, TWO):
            self.files[f"root-{client}"] = {"name": "r", "parents": ["zz-individuals"]}
            self.files[f"visa-{client}"] = {"name": FOLDER, "parents": [f"root-{client}"]}
        self.pages: list[list[dict]] = []
        self.read = 0
        self.service = SimpleNamespace(files=lambda: SimpleNamespace(get=self._get))

    async def get_file_metadata(self, file_id: str) -> dict:
        return self._get(file_id, FOLDER_MIME).execute()

    def _get(self, fileId, mime=None, **kwargs):  # noqa: N803  (Drive's own name)
        self.read += 1
        assert mime or kwargs["supportsAllDrives"]
        found = self.files[fileId]
        if isinstance(found, Exception):
            raise found
        meta = {"id": fileId, "mimeType": mime, "trashed": False, **found}
        return SimpleNamespace(execute=lambda: meta)

    async def get_start_page_token(self) -> str:
        return "0"

    async def list_changes_since(self, token, *, max_pages, page_size) -> dict:
        at = int(token)
        page = self.pages[at] if at < len(self.pages) else []
        end = min(at + 1, len(self.pages))
        return {"changes": page, "new_page_token": str(end), "more_pages": end < len(self.pages)}

    def put(self, name="passport.pdf", parent=f"visa-{ONE}", *, file_id="f1", **meta) -> dict:
        self.files[file_id] = {"md5Checksum": f"md5-{file_id}", **meta}
        file = {"id": file_id, "name": name, "mimeType": "application/pdf", "trashed": False}
        return {"fileId": file_id, "removed": False, "file": file | {"parents": [parent]}}


@pytest.fixture
def drive() -> _Drive:
    return _Drive()


async def _look(conn, drive, *pages) -> dict:
    """One look over these pages; returns the record."""
    record = await _record(conn)
    if record is None:
        await mod.look_once(conn, drive)
    drive.pages = [*drive.pages, *pages]
    # each look of the worker has a connection of its own: the lock goes with it
    await mod.look_once(conn, drive)
    await conn.execute("SELECT pg_advisory_unlock_all()")
    return await _record(conn)


async def _record(conn) -> dict | None:
    stored = await conn.fetchval(
        "SELECT value FROM system_settings WHERE key = 'drive_by_hand_dry'"
    )
    return stored and json.loads(stored)


async def _document(conn, client: int, *, file_id="other", content="md5-f1", **more) -> None:
    columns = {
        "id": 900,
        "client_id": client,
        "document_type": "passport",
        "file_name": "x",
        "file_id": file_id,
        "content_hash": content,
        **more,
    }
    marks = ", ".join(f"${n}" for n in range(1, len(columns) + 1))
    await conn.execute(
        f"INSERT INTO documents ({', '.join(columns)}) VALUES ({marks})", *columns.values()
    )


async def test_a_file_put_by_hand_would_be_placed(conn, drive):
    change = drive.put(createdTime="2026-12-26T01:00:00Z", lastModifyingUser={"me": False})
    record = await _look(conn, drive, [change])
    (kept,) = record["files"].values()
    assert kept.pop("day") in record["days"]
    assert kept == {
        "outcome": "place",
        "client": ONE,
        "type": "passport",
        "type_from": "name",
        "visible": True,
        "created": "2026-12-26T01:00:00Z",
        "content": "md5-f1",
        "own_account": False,
        "google_file": False,
    }
    assert list(record["days"].values()) == [{"changes": 1}] and record["more"] is False
    assert "passport.pdf" not in json.dumps(record)


@pytest.mark.parametrize(
    ("name", "visible"), [("passport.pdf", True), ("passport.txt", False), ("passport.MD", False)]
)
async def test_it_says_whether_the_client_would_see_the_file(conn, drive, name, visible):
    record = await _look(conn, drive, [drive.put(name, lastModifyingUser={"me": True})])
    kept = record["files"]["f1"]
    assert (kept["outcome"], kept["visible"], kept["own_account"]) == ("place", visible, True)


async def test_a_file_in_two_folders_is_nobodys(conn, drive):
    change = drive.put()
    change["file"]["parents"] = [f"visa-{ONE}", f"visa-{TWO}"]
    record = await _look(conn, drive, [change])
    assert list(record["days"].values()) == [{"changes": 1, "outside": 1}]


async def test_it_writes_its_own_row_and_nothing_else(conn, drive):
    async def rows() -> dict:
        tables = [*COPIED[:-1], "client_drive_subfolders", "invoices"]
        return {t: await conn.fetch(f"SELECT * FROM {t} ORDER BY id") for t in tables}

    drive.files["nested"] = {"name": "Letters", "parents": [f"visa-{ONE}"]}
    before = await rows()
    await _look(conn, drive, [drive.put(), drive.put(parent="nested", file_id="f2")])
    assert await rows() == before
    keys = await conn.fetch("SELECT key FROM system_settings")
    assert [k["key"] for k in keys] == ["drive_by_hand_dry"]


@pytest.mark.parametrize(
    ("name", "parent", "outcome", "client"),
    [
        ("passport.pdf", "nested", "place", ONE),
        ("passport.pdf", "deep", "too_deep", ONE),
        ("passport.pdf", "down-0", "too_deep", None),
        ("passport.pdf", "long-name", "folder_not_storable", ONE),
        ("passport.pdf", "same-name", "folder_not_storable", ONE),
        ("passport.pdf", f"root-{ONE}", "client_root", ONE),
        ("passport.pdf", "new-folder", "folder_not_known", ONE),
        ("passport.pdf", "company-1", "company_folder", None),
        ("passport.pdf", "company-tax", "company_folder", None),
        ("passport.pdf", "nobody", "no_client_for_folder", None),
        ("passport.pdf", "nobody-visa", "no_client_for_folder", None),
        ("passport.pdf", "nobody-company", "no_client_for_folder", None),
        ("passport.pdf", "zz-individuals", "no_client_for_folder", None),
        ("passport.pdf", "zz-companies", "no_client_for_folder", None),
        ("passport.pdf", "name-of-50", "place", ONE),
        ("passport.pdf", "name-of-another", "place", ONE),
        ("passport.pdf", "outsider", "outside", None),
        ("passport.pdf", "not-shared", "outside", None),
        ("passport.pdf", "gone", "outside", None),
        ("scan0001.pdf", "visa-company", "type_not_clear", ONE),
    ],
)
async def test_the_folder_says_whose_file_it_is(conn, drive, name, parent, outcome, client):
    drive.files |= {
        "nested": {"name": "Letters", "parents": [f"visa-{ONE}"]},
        "deep": {"name": "2024", "parents": ["nested"]},
        "new-folder": {"name": "Stuff", "parents": [f"root-{ONE}"]},
        "not-shared": _refused(403),
        "gone": _refused(404, "notFound"),
        "visa-company": {"name": "Other things", "parents": [f"visa-{ONE}"]},
        "nobody": {"name": "Placeholder", "parents": ["zz-individuals"]},
        "nobody-visa": {"name": FOLDER, "parents": ["nobody"]},
        "nobody-company": {"name": "Placeholder", "parents": ["zz-companies"]},
        "name-of-50": {"name": "x" * 50, "parents": [f"visa-{ONE}"]},
        "name-of-another": {"name": "Of client 12", "parents": [f"visa-{ONE}"]},
        "long-name": {"name": "x" * 51, "parents": [f"visa-{ONE}"]},
        "same-name": {"name": FOLDER, "parents": [f"visa-{ONE}"]},
    }
    drive.files |= {f"down-{n}": {"name": "x", "parents": [f"down-{n + 1}"]} for n in range(30)}
    await conn.execute(
        "INSERT INTO client_drive_subfolders (id, client_id, subfolder_name, subfolder_id)"
        " VALUES (99, $1, 'Of client 12', 'other-of-12')",
        TWO,
    )
    record = await _look(conn, drive, [drive.put(name, parent)])
    if outcome == "outside":
        assert record["files"] == {} and list(record["days"].values()) == [
            {"changes": 1, "outside": 1}
        ]
    else:
        assert record["files"]["f1"]["outcome"] == outcome
        assert record["files"]["f1"].get("client") == client


@pytest.mark.parametrize(
    ("sql", "outcome"),
    [
        ("UPDATE clients SET status = 'archived' WHERE id = 11", "owner_not_certain"),
        (
            "UPDATE clients SET google_drive_folder_id = 'root-11' WHERE id = 12",
            "owner_not_certain",
        ),
        ("UPDATE client_drive_subfolders SET subfolder_id = 'visa-11'", "owner_not_certain"),
        ("UPDATE clients SET drive_folder_id = 'visa-11' WHERE id = 12", "owner_not_certain"),
        ("UPDATE clients SET full_name = 'Another' WHERE id = 11", "place"),
    ],
)
async def test_an_owner_that_is_not_certain_is_refused(conn, drive, sql, outcome):
    await conn.execute(sql)
    record = await _look(conn, drive, [drive.put()])
    assert record["files"]["f1"]["outcome"] == outcome


@pytest.mark.parametrize("parent", ["root-11", "new-folder", "old-root"])
@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE clients SET status = 'archived', drive_folder_id = 'old-root' WHERE id = 11",
        "UPDATE clients SET drive_folder_id = 'old-root' WHERE id = 11;"
        "UPDATE clients SET google_drive_folder_id = 'root-11' WHERE id = 12",
    ],
)
async def test_the_main_folder_of_an_uncertain_owner_is_not_somebody_elses(
    conn, drive, sql, parent
):
    await conn.execute(sql)
    drive.files["new-folder"] = {"name": "Stuff", "parents": ["root-11"]}
    record = await _look(conn, drive, [drive.put(parent=parent)])
    assert record["files"]["f1"]["outcome"] == "owner_not_certain"


async def test_a_folder_moved_in_drive_is_refused_too(conn, drive):
    """The table says client 11, Drive says client 12: only the check on Drive sees it."""
    drive.files[f"visa-{ONE}"]["parents"] = [f"root-{TWO}"]
    record = await _look(conn, drive, [drive.put()])
    assert record["files"]["f1"]["outcome"] == "owner_not_certain"


@pytest.mark.parametrize(
    ("client", "document", "outcome"),
    [
        (ONE, {}, "duplicate"),
        (ONE, {"content": "another"}, "place"),
        (TWO, {}, "place"),
        (ONE, {"is_archived": True}, "place"),
        (ONE, {"status": "deleted"}, "place"),  # by the team
        (ONE, {"deleted_at": datetime(2026, 1, 1, tzinfo=UTC)}, "place"),  # by the client
        (TWO, {"file_id": "f1", "content": None}, "already_registered"),
    ],
)
async def test_a_file_already_there(conn, drive, client, document, outcome):
    await _document(conn, client, **document)
    await conn.execute("UPDATE documents SET created_at = now() - interval '300 days'")
    record = await _look(conn, drive, [drive.put()])
    if outcome == "already_registered":
        assert list(record["days"].values()) == [{"changes": 1, outcome: 1}]
        assert record["files"] == {}
    else:
        assert record["files"]["f1"]["outcome"] == outcome


async def test_an_invoice_is_not_a_file_put_by_hand(conn, drive):
    await conn.execute(
        "INSERT INTO practices (id, client_id, documents) VALUES (1, 11, $1::jsonb)",
        json.dumps({"invoice": {"invoice_drive_id": "f1"}}),
    )
    record = await _look(conn, drive, [drive.put()])
    assert list(record["days"].values()) == [{"changes": 1, "invoice": 1}]
    assert record["files"] == {}


async def test_two_equal_files_and_a_file_that_changes_again(conn, drive):
    first = drive.put(md5Checksum="same")
    twin = drive.put(parent=f"visa-{ONE}", file_id="f2", md5Checksum="same")
    other = drive.put(parent=f"visa-{TWO}", file_id="f3", md5Checksum="same")
    refused = drive.put("scan.pdf", "odds", file_id="f0", md5Checksum="same")
    drive.files["odds"] = {"name": "Odds", "parents": [f"visa-{ONE}"]}
    record = await _look(conn, drive, [refused, first, twin], [first, other])
    outcomes = {k: v["outcome"] for k, v in record["files"].items()}
    assert outcomes == {"f0": "type_not_clear", "f1": "place", "f2": "duplicate", "f3": "place"}
    assert list(record["days"].values()) == [{"changes": 5}]


async def test_a_refused_file_that_is_put_right_is_placed(conn, drive):
    await _look(conn, drive, [drive.put(parent=f"root-{ONE}")])
    record = await _look(conn, drive, [drive.put()])
    assert record["files"]["f1"]["outcome"] == "place"


async def test_what_is_not_a_new_file_is_only_counted(conn, drive):
    folder = drive.put(file_id="d1")
    folder["file"]["mimeType"] = FOLDER_MIME
    trashed = drive.put(file_id="t1")
    trashed["file"]["trashed"] = True
    no_parents = drive.put(file_id="n1")
    del no_parents["file"]["parents"]
    record = await _look(
        conn, drive, [{"fileId": "r1", "removed": True}, folder, trashed, no_parents]
    )
    assert list(record["days"].values()) == [
        {"changes": 4, "removed": 2, "folder": 1, "outside": 1}
    ]
    assert record["files"] == {} and drive.read == 0


async def test_it_starts_from_now_and_goes_on_from_where_it_was(conn, drive):
    drive.pages = [[drive.put(file_id="before")]]
    drive.get_start_page_token = AsyncMock(return_value="1")
    assert await mod.look_once(conn, drive) == 0
    await conn.execute("SELECT pg_advisory_unlock_all()")
    record = await _look(conn, drive, [drive.put(file_id="f1")], [drive.put(file_id="f2")])
    assert sorted(record["files"]) == ["f1", "f2"] and record["token"] == "3"


async def test_a_failure_keeps_the_page_and_an_unreadable_file_does_not(conn, drive):
    good, late = drive.put(file_id="good"), drive.put(parent="busy", file_id="late")
    drive.files |= {"busy": _refused(503, "backendError"), "odd": _refused(403)}
    odd = {"fileId": "odd", "file": {"id": "odd", "name": "x", "parents": [f"visa-{ONE}"]}}
    nameless = drive.put(name=None, file_id="nameless")
    await _look(conn, drive)
    drive.pages = [[good], [odd, nameless, late]]
    with pytest.raises(HttpError):
        await mod.look_once(conn, drive)
    await conn.execute("SELECT pg_advisory_unlock_all()")
    record = await _record(conn)
    assert record["token"] == "1" and list(record["files"]) == ["good"]
    drive.files["busy"] = {"name": "Letters", "parents": [f"visa-{ONE}"]}
    record = await _look(conn, drive)
    assert {k: v["outcome"] for k, v in record["files"].items()} == {
        "good": "place",
        "odd": "unreadable",
        "nameless": "unreadable",
        "late": "place",
    }


async def test_off_stops_it_and_two_workers_do_not_count_twice(conn, drive):
    await _look(conn, drive, [drive.put()])
    drive.pages.append([drive.put(file_id="f2")])
    await conn.execute(
        "INSERT INTO system_settings (key, value) VALUES ('drive_by_hand_mode', 'off')"
    )
    assert await mod.look_once(conn, drive) == 0
    await conn.execute("DELETE FROM system_settings WHERE key = 'drive_by_hand_mode'")
    other = await asyncpg.connect(DSN)
    try:
        assert await other.fetchval("SELECT pg_try_advisory_lock($1)", mod._LOCK_ID)
        assert await mod.look_once(conn, drive) == 0
    finally:
        await other.close()
    assert await mod.look_once(conn, drive) == 1


def test_the_three_jobs_on_drive_have_a_lock_each():
    others = {drive_poll_service._DRIVE_POLL_ADVISORY_LOCK_ID, drive_poll_backlog.BACKLOG_LOCK_ID}
    assert len(others | {mod._LOCK_ID}) == 3


async def test_the_record_has_an_end(conn, drive, monkeypatch):
    monkeypatch.setattr(mod, "_MAX_FILES", 1)
    record = await _look(conn, drive, [drive.put(), drive.put(file_id="f2")])
    assert list(record["files"]) == ["f1"]
    assert list(record["days"].values()) == [{"changes": 2, "not_kept": 1}]


async def test_a_full_record_still_learns_about_the_files_it_holds(conn, drive, monkeypatch):
    monkeypatch.setattr(mod, "_MAX_FILES", 1)
    record = await _look(conn, drive, [drive.put(parent=f"root-{ONE}")], [drive.put()])
    assert record["files"]["f1"]["outcome"] == "place"


async def test_a_look_that_runs_out_of_time_says_so_and_goes_on_later(conn, drive, monkeypatch):
    await _look(conn, drive)
    drive.pages = [[drive.put(file_id=f"f{n}")] for n in range(3)]
    read = drive.list_changes_since

    async def slow(*args, **kwargs):
        await asyncio.sleep(0.2)
        return await read(*args, **kwargs)

    monkeypatch.setattr(drive, "list_changes_since", slow)
    monkeypatch.setattr(mod, "_LOOK_BUDGET_S", 0.1)
    assert await mod.look_once(conn, drive) == 1
    assert (await _record(conn))["more"] is True
    await conn.execute("SELECT pg_advisory_unlock_all()")
    monkeypatch.setattr(mod, "_LOOK_BUDGET_S", 60)
    record = await _look(conn, drive)
    assert len(record["files"]) == 3 and record["more"] is False


@pytest.mark.parametrize(
    ("utc", "day"), [("2026-12-26T15:59", "2026-12-26"), ("2026-12-26T16:01", "2026-12-27")]
)
async def test_the_day_is_the_one_of_bali(conn, drive, monkeypatch, utc, day):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(utc).replace(tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(mod, "datetime", Clock)
    record = await _look(conn, drive, [drive.put()])
    assert list(record["days"]) == [day] and record["files"]["f1"]["day"] == day


async def test_a_network_failure_is_not_an_unreadable_file(conn, drive):
    class Broken(OSError, ValueError):
        """Some network errors are also a ValueError."""

    await _look(conn, drive)
    change = drive.put()
    drive.files["f1"] = Broken("reset")
    drive.pages = [[change]]
    with pytest.raises(OSError):
        await mod.look_once(conn, drive)
    assert (await _record(conn))["token"] == "0"


@pytest.fixture
def worker_look(conn, drive, monkeypatch):
    """The look as the worker makes it: its own connection, the Drive client built for it."""
    built, opened = [], []

    def build(**kwargs):
        built.append((kwargs, threading.current_thread() is threading.main_thread()))
        return drive

    real = asyncpg.connect

    async def connect(dsn, **kwargs):
        schema = await conn.fetchval("SELECT current_schema()")
        opened.append(await real(dsn, server_settings={"search_path": schema}, **kwargs))
        return opened[-1]

    monkeypatch.setattr(service_account_drive_service, "ServiceAccountDriveService", build)
    monkeypatch.setattr(mod.asyncpg, "connect", connect)
    yield built
    # kept until here: a connection that nobody holds is closed by itself, and hides the mistake
    assert opened and all(connection.is_closed() for connection in opened)


async def test_each_look_of_the_worker_gives_its_lock_back(conn, drive, worker_look):
    await mod._look(DSN)
    for n in range(1, 3):
        drive.pages.append([drive.put(file_id=f"f{n}")])
        await mod._look(DSN)
        assert len((await _record(conn))["files"]) == n
        assert await conn.fetchval("SELECT pg_try_advisory_lock($1)", mod._LOCK_ID)
        await conn.execute("SELECT pg_advisory_unlock_all()")
    # never on the worker's own loop, and without the four calls that probe the folders
    assert worker_look == [({"validate_folders": False}, False)] * 3


async def test_a_look_that_hangs_is_ended_and_the_next_one_reads_the_page(
    conn, drive, worker_look, monkeypatch, caplog
):
    await mod._look(DSN)
    drive.pages = [[drive.put()]]
    working, looks, stop = drive.list_changes_since, [], asyncio.Event()

    async def hangs_once(*args, **kwargs):
        looks.append(1)
        if len(looks) == 1:
            await asyncio.Event().wait()
        stop.set()
        return await working(*args, **kwargs)

    drive.list_changes_since = hangs_once
    monkeypatch.setattr(mod, "_EVERY_S", 0.01)
    monkeypatch.setattr(mod, "_LOOK_TIMEOUT_S", 0.5)
    async with asyncio.timeout(10):
        await mod.run_dry_loop(DSN, stop)
    assert "look failed (TimeoutError)" in caplog.text
    assert list((await _record(conn))["files"]) == ["f1"]


async def test_a_refusal_of_drive_is_said_without_its_address(monkeypatch, caplog):
    stop = asyncio.Event()

    async def look(_url):
        stop.set()
        raise _refused(500, "backendError")

    monkeypatch.setattr(mod, "_EVERY_S", 0.01)
    monkeypatch.setattr(mod, "_look", look)
    async with asyncio.timeout(5):
        await mod.run_dry_loop("postgresql://unused", stop)
    assert "look failed (Drive error 500 (backendError))" in caplog.text


async def test_the_loop_goes_on_after_a_failure_and_ends_with_the_worker(monkeypatch, caplog):
    monkeypatch.setattr(mod, "_EVERY_S", 0.01)
    stop, looks = asyncio.Event(), []

    async def look(_url):
        looks.append(1)
        if len(looks) == 1:
            raise asyncpg.InterfaceError("secret text")
        stop.set()

    with patch.object(mod, "_look", look):
        async with asyncio.timeout(5):
            await mod.run_dry_loop("postgresql://unused", stop)
    assert len(looks) == 2
    assert "look failed (InterfaceError)" in caplog.text and "secret text" not in caplog.text


async def test_the_worker_starts_it_and_ends_it(monkeypatch):
    started, ended = asyncio.Event(), []

    async def loop(url, _stop):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            ended.append(url)

    async def nothing(*_args):
        return None

    async def the_reader(_config):
        await started.wait()
        raise RuntimeError("the worker ends")

    for name in ("run_maintenance_loop", "run_passport_loop", "run_visa_loop", "run_backlog_loop"):
        monkeypatch.setattr(worker, name, nothing)
    monkeypatch.setattr(worker, "run_dry_loop", loop)
    monkeypatch.setattr(worker, "run_once", the_reader)
    config = worker.DrivePollWorkerConfig("postgresql://unused", 30, 0, 60, False, False)
    async with asyncio.timeout(5):
        with pytest.raises(RuntimeError, match="the worker ends"):
            await worker.run_forever(config)
    assert ended == ["postgresql://unused"]
