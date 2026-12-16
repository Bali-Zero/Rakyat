"""be-crm-h21: the Drive poll serializes with the staff archive route on (client_id, file_id)."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.crm.drive_poll_service import _do_poll_drive_changes
from backend.tests.unit.services.crm.test_drive_poll_service import _configure_current_ownership


@pytest.fixture(autouse=True)
def _configured_root_parents(monkeypatch):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "gdrive_individuals_folder_id", "individuals")
    monkeypatch.setattr(settings, "gdrive_companies_folder_id", "companies")


class _Tx:
    def __init__(self, conn: AsyncMock, events: list[tuple[str, Any]]) -> None:
        self.conn = conn
        self.events = events

    async def __aenter__(self) -> "_Tx":
        self.conn.in_tx = True
        self.events.append(("tx_enter", None))
        return self

    async def __aexit__(self, *_args: Any) -> bool:
        self.conn.in_tx = False
        self.events.append(("tx_exit", None))
        return False


class _Acquire:
    def __init__(self, conn: AsyncMock) -> None:
        self.conn = conn

    async def __aenter__(self) -> AsyncMock:
        return self.conn

    async def __aexit__(self, *_args: Any) -> bool:
        return False


class _Pool:
    def __init__(self, conn: AsyncMock) -> None:
        self.conn = conn

    def acquire(self) -> _Acquire:
        return _Acquire(self.conn)

    async def close(self) -> None:
        return None


def _make_conn(
    *,
    in_lock_existing_id: int | None = None,
    inserted_id: int = 99,
    old_actual_id: int | None = None,
) -> tuple[AsyncMock, AsyncMock, list[tuple[str, Any]]]:
    conn = AsyncMock()
    conn.in_tx = False
    events: list[tuple[str, Any]] = []
    conn.fetchrow.side_effect = [{"value": "start-token"}]
    conn.fetch.side_effect = [
        [
            {
                "client_id": 42,
                "subfolder_name": "01_Immigration",
                "subfolder_id": "folder-immigration",
            },
            {
                "client_id": 42,
                "subfolder_name": "Actual Visa",
                "subfolder_id": "folder-actual-visa",
            },
        ],
        [{"id": 42, "google_drive_folder_id": "client-root-folder"}],
        [],
    ]
    conn.fetchval.side_effect = [None, in_lock_existing_id, inserted_id]

    drive_service = AsyncMock()
    drive_service.list_changes_since.return_value = {
        "changes": [
            {
                "file": {
                    "id": "drive-file-1",
                    "name": "zz-visa.pdf",
                    "mimeType": "application/pdf",
                    "parents": ["folder-actual-visa"],
                },
                "removed": False,
            }
        ],
        "new_page_token": "next-token",
        "more_pages": False,
        "pages_fetched": 1,
    }
    _configure_current_ownership(conn, drive_service)
    inner_metadata = drive_service.get_file_metadata.side_effect

    def metadata(fid: str) -> dict[str, Any]:
        meta = inner_metadata(fid)
        if fid == "folder-actual-visa":
            return {**meta, "parents": ["folder-immigration"]}
        return meta

    drive_service.get_file_metadata.side_effect = metadata

    inner_fetchval = conn.fetchval.side_effect

    async def fetchrow(sql: str, *_args: Any) -> Any:
        events.append(("fetchrow", sql, conn.in_tx))
        if "FROM system_settings" in sql:
            return {"value": "start-token"}
        if "subfolder = 'Actual Visa'" in sql:
            return {"id": old_actual_id} if old_actual_id is not None else None
        raise AssertionError(sql)

    async def fetchval(sql: str, *args: Any) -> Any:
        events.append(("fetchval", sql, args, conn.in_tx))
        return await inner_fetchval(sql, *args)

    async def execute(sql: str, *args: Any) -> Any:
        events.append(("execute", sql, args, conn.in_tx))
        return None

    conn.fetchrow.side_effect = fetchrow
    conn.fetchval.side_effect = fetchval
    conn.execute.side_effect = execute
    conn.transaction = MagicMock(return_value=_Tx(conn, events))
    return conn, drive_service, events


async def _run_poll(
    conn: AsyncMock, drive_service: AsyncMock
) -> tuple[dict[str, Any], AsyncMock, AsyncMock, AsyncMock]:
    ocr_dispatch = AsyncMock(return_value={"dispatched": True})
    mock_invalidate = AsyncMock()
    mock_enqueue = AsyncMock()
    with (
        patch(
            "backend.services.crm.drive_poll_service.asyncpg.create_pool",
            new=AsyncMock(return_value=_Pool(conn)),
        ),
        patch(
            "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
            return_value=drive_service,
        ),
        patch("backend.app.routers.crm_enhanced._dispatch_ocr_by_folder", new=ocr_dispatch),
        patch("backend.services.crm.drive_poll_service.invalidate_crm_stats", new=mock_invalidate),
        patch("backend.services.crm.drive_poll_service._enqueue_guardian_client", new=mock_enqueue),
        patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/db"}, clear=False),
    ):
        result = await _do_poll_drive_changes(acquire_advisory_lock=False)
    return result, ocr_dispatch, mock_invalidate, mock_enqueue


@pytest.mark.asyncio
async def test_poll_skips_without_insert_or_rotation_when_file_appears_under_lock() -> None:
    conn, drive_service, events = _make_conn(in_lock_existing_id=555, old_actual_id=77)
    result, ocr_dispatch, mock_invalidate, mock_enqueue = await _run_poll(conn, drive_service)
    mock_invalidate.assert_not_awaited()
    mock_enqueue.assert_not_awaited()

    assert result["processed"] == 0
    assert result["skipped"] == 1
    assert result["ocr_dispatched"] == 0
    inserts = [e for e in events if e[0] == "fetchval" and "INSERT INTO documents" in e[1]]
    rotations = [
        e for e in events if e[0] == "execute" and "SET subfolder = 'Previous Visa'" in e[1]
    ]
    assert inserts == []
    assert rotations == []
    ocr_dispatch.assert_not_awaited()
    cursor_writes = [e for e in events if e[0] == "execute" and "UPDATE system_settings" in e[1]]
    assert len(cursor_writes) == 1
    assert cursor_writes[0][2] == ("next-token",)


@pytest.mark.asyncio
async def test_poll_takes_archive_lock_before_in_lock_recheck_rotation_and_insert() -> None:
    conn, drive_service, events = _make_conn(
        in_lock_existing_id=None, inserted_id=99, old_actual_id=77
    )
    result, ocr_dispatch, mock_invalidate, mock_enqueue = await _run_poll(conn, drive_service)
    mock_invalidate.assert_awaited_once()
    mock_enqueue.assert_awaited_once()

    assert result["processed"] == 1
    assert result["skipped"] == 0
    lock_calls = [
        (i, e)
        for i, e in enumerate(events)
        if e[0] == "execute" and "pg_advisory_xact_lock(742021, hashtext($1))" in e[1]
    ]
    recheck_calls = [
        (i, e)
        for i, e in enumerate(events)
        if e[0] == "fetchval" and e[1] == "SELECT id FROM documents WHERE file_id = $1"
    ]
    rotation_calls = [
        (i, e)
        for i, e in enumerate(events)
        if e[0] == "execute" and "SET subfolder = 'Previous Visa'" in e[1]
    ]
    insert_calls = [
        (i, e)
        for i, e in enumerate(events)
        if e[0] == "fetchval" and "INSERT INTO documents" in e[1]
    ]
    tx_enter = [i for i, e in enumerate(events) if e[0] == "tx_enter"]
    tx_exit = [i for i, e in enumerate(events) if e[0] == "tx_exit"]

    assert len(lock_calls) == 1
    assert lock_calls[0][1][2] == ("42:drive-file-1",)
    assert lock_calls[0][1][3] is True
    assert len(recheck_calls) == 2
    early_idx, locked_idx = recheck_calls[0][0], recheck_calls[1][0]
    assert recheck_calls[0][1][3] is False
    assert recheck_calls[1][1][3] is True
    assert len(rotation_calls) == 1
    assert len(insert_calls) == 1
    assert len(tx_enter) == 1 and len(tx_exit) == 1
    assert (
        tx_enter[0]
        < lock_calls[0][0]
        < locked_idx
        < rotation_calls[0][0]
        < insert_calls[0][0]
        < tx_exit[0]
    )
    assert early_idx < tx_enter[0]
    ocr_dispatch.assert_awaited_once()
    assert ocr_dispatch.call_args.kwargs["doc_id"] == 99
