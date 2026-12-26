"""Files put by hand in a client's Drive folder: a dry run that only says what it would do.

The reader that registers Drive files (drive_poll_service) stands months behind. This one starts
from the moment it first runs, with a position of its own, and for each change answers what the
rules of a file loaded from kita would do with it: place it, or refuse it and why. It writes one
row of system_settings and nothing else: no document, no folder, no summary, no message.

It runs in the Drive worker; `drive_by_hand_mode` = 'off' in system_settings stops it. The record
holds ids and reasons, never a file's or a client's name: in `files` each file put by hand, once,
with the last answer about it; in `days` the changes read that day and those that are no such file.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg
from googleapiclient.errors import HttpError

from backend.app.core.config import settings
from backend.app.utils.logging_utils import get_logger
from backend.services.crm.admin_document_visibility import admin_document_not_deleted_clause
from backend.services.crm.drive_poll_ownership import (
    FOLDER_MIME,
    drive_error_text,
    is_billing_file,
    ownership_maps,
    permanent_forbidden_reason,
    revalidate_poll_owner,
)
from backend.services.crm.drive_poll_service import _infer_document_type
from backend.services.crm.drive_registration_visibility import drive_default_client_visible

logger = get_logger(__name__)

MODE_KEY = "drive_by_hand_mode"
RECORD_KEY = "drive_by_hand_dry"
_LOCK_ID = 614_238_904_713  # its own key: ..._711 is the reader's, ..._712 the backlog measure's
_PAGE_SIZE = 100
_LOOK_BUDGET_S = 480  # no new page after this; what is left waits for the next look
_LOOK_TIMEOUT_S = 840
_EVERY_S = 300
_MAX_FILES = 2000
_MAX_DEPTH = 20
_MAX_FOLDER_NAME = 50  # client_drive_subfolders.subfolder_name
_FILE_FIELDS = "id, md5Checksum, createdTime, lastModifyingUser(me)"
# Only counted: these are not files that somebody put in a client's folder.
_NOT_BY_HAND = frozenset({"removed", "folder", "outside", "invoice", "already_registered"})


class _Folders:
    """Whose folder is whose, as the reader knows it, and the unknown folders met in this look."""

    def __init__(self, subfolders: list, clients: list, companies: list) -> None:
        self.eligible, self.roots = ownership_maps(subfolders, clients)
        self.root_of = {client_id: root for root, client_id in self.roots.items()}
        self.company = {c[k] for c in companies for k in c.keys() if c[k]}
        # Every client's folders, the archived and the disputed ones too: a file in there is refused
        # and kept, it is not somebody else's business.
        self.known = {f["subfolder_id"] for f in subfolders} | self.company
        self.known |= {c[k] for c in clients for k in ("google_drive_folder_id", "drive_folder_id")}
        # The two folders that hold all the clients': what is in there and stops at nobody's folder
        # was put for somebody the CRM does not know by that folder.
        self.of_all = {settings.gdrive_individuals_folder_id, settings.gdrive_companies_folder_id}
        self.known |= self.of_all
        self.known.discard(None)
        self.id_of = {(f["client_id"], f["subfolder_name"]): f["subfolder_id"] for f in subfolders}
        self._met: dict[str, dict] = {}

    async def climb(self, drive: Any, folder: str | None) -> tuple[list[dict], str | None]:
        """The unknown folders from here up to the first known one, and that one; None at the top
        of the Drive, the folder where it stopped when it is too far down."""
        path: list[dict] = []
        while folder and folder not in self.known and len(path) < _MAX_DEPTH:
            if folder not in self._met:
                self._met[folder] = await drive.get_file_metadata(folder)
            path.append(self._met[folder])
            parents = self._met[folder].get("parents") or []
            folder = parents[0] if len(parents) == 1 else None
        return path, folder


async def read_folders(conn: Any) -> _Folders:
    return _Folders(
        await conn.fetch(
            "SELECT client_id, subfolder_name, subfolder_id FROM client_drive_subfolders"
        ),
        await conn.fetch(
            "SELECT id, google_drive_folder_id, drive_folder_id, client_type, deleted_at, status"
            " FROM clients"
        ),
        await conn.fetch("SELECT google_drive_folder_id, tax_dept_folder_id FROM companies"),
    )


async def decide(conn: Any, drive: Any, folders: _Folders, change: dict) -> tuple[str, dict]:
    """What the rules do with one change, and what they know of the file. Reads only."""
    file = change.get("file")
    if change.get("removed") or not file or file.get("trashed"):
        return "removed", {}
    if file.get("mimeType") == FOLDER_MIME:
        return "folder", {}
    parents = file.get("parents") or []
    try:
        path, top = await folders.climb(drive, parents[0] if len(parents) == 1 else None)
    except HttpError as exc:
        if exc.resp.status != 404 and permanent_forbidden_reason(exc) is None:
            raise
        return "outside", {}  # a folder that is not shared with us is no client's folder
    if top is None:
        return "outside", {}
    if top not in folders.known:
        return "too_deep", {}

    file_id, name = file["id"], file.get("name", "")
    if await conn.fetchval("SELECT EXISTS (SELECT 1 FROM documents WHERE file_id = $1)", file_id):
        return "already_registered", {}
    if await is_billing_file(conn, file_id):
        return "invoice", {}
    if top in folders.of_all:
        return "no_client_for_folder", {}
    if top in folders.company:
        return "company_folder", {}
    if top in folders.roots:
        return "folder_not_known" if path else "client_root", {"client": folders.roots[top]}
    if top not in folders.eligible:
        return "owner_not_certain", {}
    client_id, folder_name = folders.eligible[top]
    facts: dict[str, Any] = {"client": client_id}
    if len(path) > 1:
        return "too_deep", facts
    if path:
        folder_name = path[0]["name"]
        registered = folders.id_of.get((client_id, folder_name), parents[0])
        if len(folder_name) > _MAX_FOLDER_NAME or registered != parents[0]:
            return "folder_not_storable", facts  # its row cannot be written, or is another folder's

    request = drive.service.files().get(fileId=file_id, fields=_FILE_FIELDS, supportsAllDrives=True)
    meta = await asyncio.to_thread(request.execute)
    facts |= {
        "type": _infer_document_type(name, folder_name),
        "type_from": "folder" if _infer_document_type(name, "") == "other" else "name",
        "visible": drive_default_client_visible(name),
        "created": meta.get("createdTime"),
        "content": meta.get("md5Checksum"),
        # The account the application writes with: its own files, or somebody who uses that account.
        "own_account": bool((meta.get("lastModifyingUser") or {}).get("me")),
        "google_file": str(file.get("mimeType")).startswith("application/vnd.google-apps."),
    }
    if meta.get("md5Checksum") and await conn.fetchval(
        "SELECT EXISTS (SELECT 1 FROM documents WHERE client_id = $1 AND content_hash = $2"
        f" AND is_archived IS NOT TRUE AND {admin_document_not_deleted_clause()})",
        client_id,
        meta["md5Checksum"],
    ):
        return "duplicate", facts
    if facts["type"] == "other":
        return "type_not_clear", facts
    root = folders.root_of[client_id]
    if not await revalidate_poll_owner(conn, drive, client_id, root, parents[0], folder_name):
        return "owner_not_certain", facts
    return "place", facts


async def _outcome(conn: Any, drive: Any, folders: _Folders, change: dict) -> tuple[str, dict]:
    """decide(), where an answer that will never be readable is an outcome. A failure that a retry
    may cure goes up: the page is read again at the next look."""
    try:
        return await decide(conn, drive, folders, change)
    except HttpError as exc:
        if exc.resp.status != 404 and permanent_forbidden_reason(exc) is None:
            raise
    except asyncpg.DataError:
        pass
    except OSError:
        raise  # some network errors are also a ValueError
    except (KeyError, ValueError, TypeError, AttributeError):
        pass
    return "unreadable", {}


def _add(record: dict, change: dict, outcome: str, facts: dict) -> None:
    now = datetime.now(ZoneInfo("Asia/Makassar"))
    day = record["days"].setdefault(now.date().isoformat(), {"changes": 0})
    day["changes"] += 1
    file_id = change.get("fileId") or (change.get("file") or {}).get("id")
    if outcome in _NOT_BY_HAND or not file_id:
        day[outcome] = day.get(outcome, 0) + 1
        return
    files = record["files"]
    seen = files.get(file_id)
    if seen and seen["outcome"] == "place":
        return  # the reader registers a file once: what comes after does not change it
    if outcome == "place" and facts["content"]:
        # The reader would find the first of two equal files among the documents: here it is only
        # in this record.
        placed = {(f["client"], f["content"]) for f in files.values() if f["outcome"] == "place"}
        if (facts["client"], facts["content"]) in placed:
            outcome = "duplicate"
    if seen is None and len(files) >= _MAX_FILES:
        day["not_kept"] = day.get("not_kept", 0) + 1
        return
    files[file_id] = {"day": now.date().isoformat(), "outcome": outcome, **facts}


async def _save(conn: Any, record: dict) -> None:
    await conn.execute(
        "INSERT INTO system_settings (key, value, updated_at) VALUES ($1, $2, NOW())"
        " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()",
        RECORD_KEY,
        json.dumps(record),
    )


async def look_once(conn: Any, drive: Any) -> int:
    """Read what is new since the last look, page by page; returns how many changes."""
    setting = "SELECT value FROM system_settings WHERE key = $1"
    if await conn.fetchval(setting, MODE_KEY) == "off":
        return 0
    if not await conn.fetchval("SELECT pg_try_advisory_lock($1)", _LOCK_ID):
        return 0  # another worker is looking; the lock goes with its connection
    stored = await conn.fetchval(setting, RECORD_KEY)
    if stored is None:
        token = await drive.get_start_page_token()
        since = datetime.now(UTC).isoformat()
        await _save(conn, {"since": since, "token": token, "days": {}, "files": {}})
        return 0
    record = json.loads(stored)
    folders = await read_folders(conn)
    read, deadline, more = 0, time.monotonic() + _LOOK_BUDGET_S, True
    while more and time.monotonic() < deadline:
        page = await drive.list_changes_since(record["token"], max_pages=1, page_size=_PAGE_SIZE)
        for change in page["changes"]:
            _add(record, change, *await _outcome(conn, drive, folders, change))
        record["token"], more = page["new_page_token"], page["more_pages"]
        record["more"] = more  # left true by a look that ran out of time: it does not keep up
        await _save(conn, record)
        read += len(page["changes"])
    return read


async def run_dry_loop(database_url: str, stop_event: asyncio.Event) -> None:
    """The worker's task: one look every 5 minutes. A failure is a warning; the page is kept."""
    while True:
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=_EVERY_S)
            return
        except TimeoutError:
            pass
        try:
            async with asyncio.timeout(_LOOK_TIMEOUT_S):
                await _look(database_url)
        except Exception as exc:
            why = drive_error_text(exc) if isinstance(exc, HttpError) else type(exc).__name__
            logger.warning("Drive files put by hand, dry run: look failed (%s)", why)


async def _look(database_url: str) -> None:
    from backend.services.integrations.service_account_drive_service import (
        ServiceAccountDriveService,
    )

    # Built in a thread: it reads its credentials, and the worker's other tasks go on meanwhile.
    drive = await asyncio.to_thread(ServiceAccountDriveService, validate_folders=False)
    conn = await asyncpg.connect(database_url, timeout=30, command_timeout=60)
    try:
        read = await look_once(conn, drive)
    finally:
        await conn.close(timeout=10)  # and with it the lock
    logger.info("Drive files put by hand, dry run: %s change(s) read", read)
