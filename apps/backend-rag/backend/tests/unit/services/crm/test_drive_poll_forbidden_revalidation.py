"""be-crm-h38: only a permanent 403 refusal (by structured Drive reason) is skipped."""

import json
import logging
import ssl
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import pytest
from googleapiclient.errors import HttpError
from httplib2 import Response

from backend.app.core.config import settings
from backend.services.crm import drive_poll_ownership
from backend.services.crm.drive_poll_forbidden import (
    forget_forbidden_file,
    record_forbidden_file,
)
from backend.services.crm.drive_poll_ownership import (
    FOLDER_MIME,
    drive_error_text,
    revalidate_poll_owner,
)


@pytest.fixture(autouse=True)
def configured_roots(monkeypatch):
    monkeypatch.setattr(settings, "gdrive_individuals_folder_id", "individuals")
    monkeypatch.setattr(settings, "gdrive_companies_folder_id", "companies")


class _Tx:
    async def __aenter__(self) -> "_Tx":
        return self

    async def __aexit__(self, *_args: Any) -> bool:
        return False


def _http_error(status: int, body: bytes) -> HttpError:
    return HttpError(Response({"status": str(status)}), body)


def _reason_body(*reasons: str, message: str = "synthetic") -> bytes:
    return json.dumps(
        {
            "error": {
                "errors": [{"reason": r, "domain": "global"} for r in reasons],
                "code": 403,
                "message": message,
            }
        }
    ).encode("utf-8")


def client(cid=11, root="root", **kwargs):
    return {
        "id": cid,
        "google_drive_folder_id": root,
        "client_type": "individual",
        "deleted_at": None,
        **kwargs,
    }


def folder(cid=11, name="01_Profile", fid="profile"):
    return {"client_id": cid, "subfolder_name": name, "subfolder_id": fid}


def metadata(fid, name, parent):
    return {"id": fid, "name": name, "parents": [parent], "mimeType": FOLDER_MIME, "trashed": False}


def valid_context(rows=None, refs=None):
    conn = AsyncMock()
    conn.fetch.side_effect = [
        rows if rows is not None else [client()],
        refs if refs is not None else [folder()],
    ]
    conn.fetchval.return_value = False
    drive = MagicMock()
    drive.get_file_metadata = AsyncMock(
        side_effect=[
            metadata("root", "Client", "individuals"),
            metadata("profile", "01_Profile", "root"),
        ]
    )
    return conn, drive


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reason", ["forbidden", "insufficientFilePermissions", "appNotAuthorizedToFile"]
)
@pytest.mark.parametrize("site", ["root", "ancestor"])
async def test_permanent_403_reason_skips_and_records_reason(reason, site):
    conn, drive = valid_context()
    error = _http_error(403, _reason_body(reason))
    drive.get_file_metadata.side_effect = (
        [error] if site == "root" else [metadata("root", "Client", "individuals"), error]
    )
    refusals: list[str] = []
    assert not await revalidate_poll_owner(
        conn, drive, 11, "root", "profile", "01_Profile", refusals=refusals
    )
    assert refusals == [reason]
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_permanent_403_with_rate_limit_message_is_skipped():
    conn, drive = valid_context()
    drive.get_file_metadata.side_effect = [
        _http_error(403, _reason_body("forbidden", message="User Rate Limit Exceeded"))
    ]
    refusals: list[str] = []
    assert not await revalidate_poll_owner(
        conn, drive, 11, "root", "profile", "01_Profile", refusals=refusals
    )
    assert refusals == ["forbidden"]
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_permanent_403_without_refusals_list_still_skips():
    conn, drive = valid_context()
    drive.get_file_metadata.side_effect = [_http_error(403, _reason_body("forbidden"))]
    assert not await revalidate_poll_owner(conn, drive, 11, "root", "profile", "01_Profile")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,body",
    [
        (403, _reason_body("rateLimitExceeded")),
        (403, _reason_body("userRateLimitExceeded")),
        (403, _reason_body("sharingRateLimitExceeded")),
        (403, _reason_body("dailyLimitExceeded")),
        (403, _reason_body("forbidden", "rateLimitExceeded")),
        (403, _reason_body("rateLimitExceeded", "forbidden")),
        (
            403,
            _reason_body(
                "rateLimitExceeded", message="The user does not have sufficient permissions"
            ),
        ),
        (403, _reason_body("userRateLimitExceeded", message="Forbidden")),
        (403, b"not json"),
        (403, b'{"error":{}}'),
        (403, b'{"error":{"errors":[]}}'),
        (403, b'{"error":{"errors":[{"domain":"global"}]}}'),
        (403, b'{"error":{"errors":[{"reason":null}]}}'),
        (403, b'{"error":{"errors":"forbidden"}}'),
        (403, b'{"error":"forbidden"}'),
        (403, b"\xff\xfe\x80"),
        (401, _reason_body("forbidden")),
        (429, _reason_body("forbidden")),
        (500, _reason_body("forbidden")),
        (503, _reason_body("forbidden")),
    ],
    ids=[
        "rateLimitExceeded",
        "userRateLimitExceeded",
        "sharingRateLimitExceeded",
        "dailyLimitExceeded",
        "mixed-forbidden-first",
        "mixed-rate-first",
        "rate-reason-permission-message",
        "rate-reason-forbidden-message",
        "not-json",
        "missing-errors",
        "empty-errors",
        "entry-without-reason",
        "null-reason",
        "errors-not-a-list",
        "error-not-a-dict",
        "non-utf8",
        "401",
        "429",
        "500",
        "503",
    ],
)
async def test_non_permanent_or_unreadable_403_reraises_same_error(status, body):
    conn, drive = valid_context()
    error = _http_error(status, body)
    drive.get_file_metadata.side_effect = [error]
    refusals: list[str] = []
    with pytest.raises(HttpError) as caught:
        await revalidate_poll_owner(
            conn, drive, 11, "root", "profile", "01_Profile", refusals=refusals
        )
    assert caught.value is error
    assert refusals == []
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_404_still_skips_without_recording_a_refusal():
    conn, drive = valid_context()
    drive.get_file_metadata.side_effect = [
        _http_error(404, b'{"error":{"errors":[{"reason":"notFound"}]}}')
    ]
    refusals: list[str] = []
    assert not await revalidate_poll_owner(
        conn, drive, 11, "root", "profile", "01_Profile", refusals=refusals
    )
    assert refusals == []
    conn.execute.assert_not_awaited()


@pytest.mark.parametrize(
    "status,body,expected",
    [
        (403, _reason_body("forbidden"), "forbidden"),
        (403, _reason_body("insufficientFilePermissions"), "insufficientFilePermissions"),
        (403, _reason_body("appNotAuthorizedToFile"), "appNotAuthorizedToFile"),
        (
            403,
            _reason_body("insufficientFilePermissions", "forbidden"),
            "forbidden",
        ),
        (403, _reason_body("rateLimitExceeded"), None),
        (403, _reason_body("forbidden", "dailyLimitExceeded"), None),
        (403, b'{"error":{"errors":[{"reason":"forbidden"}],"message":"Forbidden"}}', "forbidden"),
        (403, b'{"error":{"errors":[{"reason":"rateLimitExceeded"}],"message":"forbidden"}}', None),
        (403, b"not json", None),
        (403, b"", None),
        (403, b"\xff", None),
        (403, b"[]", None),
        (403, b'{"error":{"errors":[{}]}}', None),
        (404, _reason_body("forbidden"), None),
        (429, _reason_body("forbidden"), None),
        (503, _reason_body("forbidden"), None),
    ],
)
def test_permanent_forbidden_reason_table(status, body, expected):
    assert drive_poll_ownership.permanent_forbidden_reason(_http_error(status, body)) == expected


def _poll_change(file_id: str, parent: str = "zz-profile") -> dict[str, Any]:
    return {
        "file": {
            "id": file_id,
            "name": f"{file_id}.pdf",
            "mimeType": "application/pdf",
            "parents": [parent],
        },
        "removed": False,
    }


def _build_poll_mocks(
    changes: list[dict[str, Any]],
    metadata_errors: dict[str, list[Any]],
    stored_settings: dict[str, str] | None = None,
):
    from backend.services.crm.drive_poll_service import _do_poll_drive_changes  # noqa: F401

    conn = AsyncMock()
    conn.transaction = MagicMock(return_value=_Tx())
    conn.fetchrow.return_value = {"value": "start-token"}
    subfolders = [{"client_id": 42, "subfolder_name": "01_Profile", "subfolder_id": "zz-profile"}]
    clients = [
        {
            "id": 42,
            "google_drive_folder_id": "zz-root",
            "drive_folder_id": None,
            "client_type": "individual",
            "deleted_at": None,
            "status": "active",
        }
    ]
    inserted_files: list[str] = []

    async def fetch(sql, *_args):
        if "FROM client_drive_subfolders" in sql:
            return subfolders
        if "FROM clients" in sql:
            return clients
        if "FROM companies" in sql:
            return []
        raise AssertionError(sql)

    async def fetchval(sql, *args):
        if "FROM system_settings" in sql:
            assert stored_settings is not None
            return stored_settings.get(args[0])
        if "EXISTS" in sql:
            return False
        if "SELECT id FROM documents" in sql:
            return None
        if "INSERT INTO documents" in sql:
            inserted_files.append(args[4])
            return 900 + len(inserted_files)
        if "INSERT INTO client_drive_subfolders" in sql:
            if len(args[1]) > 50:  # subfolder_name is VARCHAR(50) in production
                raise asyncpg.StringDataRightTruncationError("value too long")
            if not any(sf["subfolder_id"] == args[2] for sf in subfolders):
                subfolders.append(
                    {"client_id": args[0], "subfolder_name": args[1], "subfolder_id": args[2]}
                )
            return args[2]
        raise AssertionError(sql)

    async def execute(sql, *args):
        if "INSERT INTO system_settings" in sql:
            assert stored_settings is not None
            stored_settings.setdefault(args[0], "[]")
            return None
        if "UPDATE system_settings SET value = $2" in sql:
            assert stored_settings is not None
            stored_settings[args[0]] = args[1]
            return None
        if "UPDATE system_settings" in sql:
            return None
        return None

    conn.fetch.side_effect = fetch

    conn.fetchval.side_effect = fetchval
    conn.execute.side_effect = execute

    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    pool.close = AsyncMock()

    drive = MagicMock()
    drive.list_changes_since = AsyncMock(
        return_value={"changes": changes, "new_page_token": "next-token"}
    )
    metadata_by_id = {
        "zz-file-1": {"id": "zz-file-1", "size": "0"},
        "zz-file-2": {"id": "zz-file-2", "size": "0"},
        "zz-root": metadata("zz-root", "Client", "individuals"),
        "zz-profile": metadata("zz-profile", "01_Profile", "zz-root"),
        "zz-nested": metadata("zz-nested", "Attachments", "zz-profile"),
    }
    metadata_calls: dict[str, int] = {}

    async def get_metadata(fid):
        metadata_calls[fid] = metadata_calls.get(fid, 0) + 1
        queued = metadata_errors.get(fid)
        if queued and metadata_calls[fid] <= len(queued):
            item = queued[metadata_calls[fid] - 1]
            if isinstance(item, Exception):
                raise item
            return item
        return metadata_by_id[fid]

    drive.get_file_metadata = AsyncMock(side_effect=get_metadata)
    return conn, pool, drive, inserted_files


async def _run_poll(pool: MagicMock, drive: MagicMock) -> dict[str, Any]:
    from backend.services.crm.drive_poll_service import _do_poll_drive_changes

    with (
        patch(
            "backend.services.crm.drive_poll_service.asyncpg.create_pool",
            AsyncMock(return_value=pool),
        ),
        patch(
            "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
            return_value=drive,
        ),
        patch("backend.services.crm.drive_poll_service._enqueue_guardian_client", AsyncMock()),
        patch("backend.services.crm.drive_poll_service.invalidate_crm_stats", AsyncMock()),
        patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/ownership"}),
    ):
        return await _do_poll_drive_changes(inline_ocr=False, acquire_advisory_lock=False)


def _cursor_writes(conn: AsyncMock) -> list[Any]:
    return [
        c
        for c in conn.execute.call_args_list
        if "UPDATE system_settings" in c.args[0] and "drive_poll_page_token" in c.args[0]
    ]


def _site_errors(site: str, error: Exception) -> dict[str, list[Any]]:
    ok_nested = metadata("zz-nested", "Attachments", "zz-profile")
    return {
        "folder_metadata": {"zz-nested": [error]},
        "revalidation_root": {"zz-root": [error]},
        "revalidation_ancestor": {"zz-nested": [ok_nested, error]},
    }[site]


@pytest.mark.asyncio
@pytest.mark.parametrize("site", ["folder_metadata", "revalidation_root", "revalidation_ancestor"])
@pytest.mark.parametrize(
    "error",
    [
        _http_error(503, b'{"error":{"message":"synthetic"}}'),
        _http_error(429, _reason_body("rateLimitExceeded")),
        _http_error(403, _reason_body("rateLimitExceeded", message="User Rate Limit Exceeded")),
        _http_error(401, _reason_body("authError")),
        asyncpg.PostgresError("synthetic db unavailable"),
        TimeoutError("synthetic timeout"),
        ConnectionResetError("synthetic reset"),
        ssl.SSLCertVerificationError("synthetic certificate"),  # an OSError and a ValueError
    ],
    ids=["503", "429", "403-rateLimitExceeded", "401", "postgres", "timeout", "reset", "ssl"],
)
async def test_unknown_parent_temporary_error_stops_cycle_without_cursor_or_entry(
    site, error, caplog
):
    stored: dict[str, str] = {}
    conn, pool, drive, inserted_files = _build_poll_mocks(
        [_poll_change("zz-file-1", parent="zz-nested"), _poll_change("zz-file-2")],
        _site_errors(site, error),
        stored,
    )
    record = AsyncMock(wraps=record_forbidden_file)
    with patch("backend.services.crm.drive_poll_service.record_forbidden_file", record):
        with pytest.raises((HttpError, asyncpg.PostgresError, OSError)) as caught:
            await _run_poll(pool, drive)

    assert caught.value is error
    record.assert_not_awaited()
    assert inserted_files == []
    assert stored == {}
    assert _cursor_writes(conn) == []
    # once the client is known, the log says whose folder stopped the poll
    assert ("could not check a folder of client 42" in caplog.text) is (site != "folder_metadata")


@pytest.mark.asyncio
@pytest.mark.parametrize("site", ["folder_metadata", "revalidation_root", "revalidation_ancestor"])
@pytest.mark.parametrize(
    "error,expected_reason",
    [
        (_http_error(404, _reason_body("notFound")), None),
        (_http_error(403, _reason_body("forbidden")), "forbidden"),
        (
            _http_error(403, _reason_body("insufficientFilePermissions")),
            "insufficientFilePermissions",
        ),
        (
            _http_error(403, _reason_body("appNotAuthorizedToFile")),
            "appNotAuthorizedToFile",
        ),
    ],
    ids=["404", "403-forbidden", "403-insufficientFilePermissions", "403-appNotAuthorizedToFile"],
)
async def test_unknown_parent_permanent_refusal_skips_one_file_and_registers_next(
    site, error, expected_reason
):
    stored: dict[str, str] = {}
    conn, pool, drive, inserted_files = _build_poll_mocks(
        [_poll_change("zz-file-1", parent="zz-nested"), _poll_change("zz-file-2")],
        _site_errors(site, error),
        stored,
    )
    result = await _run_poll(pool, drive)

    assert result["processed"] == 1
    assert result["skipped"] == 1
    assert inserted_files == ["zz-file-2"]
    cursor_writes = _cursor_writes(conn)
    assert len(cursor_writes) == 1
    assert cursor_writes[0].args[1:] == ("next-token",)
    if site == "folder_metadata" or expected_reason is None:
        assert result["forbidden_skipped"] == 0
        assert stored == {}
    else:
        assert result["forbidden_skipped"] == 1
        state = json.loads(stored["drive_poll_forbidden_files"])
        assert state["dropped"] == 0
        assert len(state["files"]) == 1
        entry = state["files"][0]
        assert entry["file_id"] == "zz-file-1"
        assert entry["folder_id"] == "zz-nested"
        assert entry["client_id"] == 42
        assert entry["reason"] == expected_reason
        assert entry["times"] == 1


@pytest.mark.asyncio
async def test_unknown_parent_permanent_403_of_known_client_is_listed_once():
    stored: dict[str, str] = {}
    refusal = _http_error(403, _reason_body("forbidden"))
    conn, pool, drive, inserted_files = _build_poll_mocks(
        [_poll_change("zz-file-1", parent="zz-nested")],
        {"zz-root": [refusal, refusal]},
        stored,
    )
    record = AsyncMock(wraps=record_forbidden_file)
    with patch("backend.services.crm.drive_poll_service.record_forbidden_file", record):
        first = await _run_poll(pool, drive)
        second = await _run_poll(pool, drive)

    assert first["processed"] == 0
    assert first["forbidden_skipped"] == 1
    assert second["processed"] == 0
    assert second["forbidden_skipped"] == 1
    assert record.await_count == 2
    assert inserted_files == []
    assert len(_cursor_writes(conn)) == 2
    state = json.loads(stored["drive_poll_forbidden_files"])
    assert state["dropped"] == 0
    assert len(state["files"]) == 1
    entry = state["files"][0]
    assert entry["file_id"] == "zz-file-1"
    assert entry["folder_id"] == "zz-nested"
    assert entry["client_id"] == 42
    assert entry["reason"] == "forbidden"
    assert entry["times"] == 2


@pytest.mark.asyncio
async def test_poll_skips_permanent_403_file_records_it_and_moves_cursor_for_the_rest():
    from backend.services.crm.drive_poll_service import _do_poll_drive_changes

    stored: dict[str, str] = {}
    conn, pool, drive, inserted_files = _build_poll_mocks(
        [_poll_change("zz-file-1"), _poll_change("zz-file-2")],
        {"zz-root": [_http_error(403, _reason_body("forbidden"))]},
        stored,
    )
    with (
        patch(
            "backend.services.crm.drive_poll_service.asyncpg.create_pool",
            AsyncMock(return_value=pool),
        ),
        patch(
            "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
            return_value=drive,
        ),
        patch("backend.services.crm.drive_poll_service._enqueue_guardian_client", AsyncMock()),
        patch("backend.services.crm.drive_poll_service.invalidate_crm_stats", AsyncMock()),
        patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/ownership"}),
    ):
        result = await _do_poll_drive_changes(inline_ocr=False, acquire_advisory_lock=False)

    assert result["processed"] == 1
    assert result["skipped"] == 1
    assert result["forbidden_skipped"] == 1
    assert inserted_files == ["zz-file-2"]
    cursor_writes = [
        c
        for c in conn.execute.call_args_list
        if "UPDATE system_settings" in c.args[0] and "drive_poll_page_token" in c.args[0]
    ]
    assert len(cursor_writes) == 1
    assert cursor_writes[0].args[1:] == ("next-token",)
    state = json.loads(stored["drive_poll_forbidden_files"])
    assert state["dropped"] == 0
    assert len(state["files"]) == 1
    entry = state["files"][0]
    assert entry["file_id"] == "zz-file-1"
    assert entry["folder_id"] == "zz-profile"
    assert entry["client_id"] == 42
    assert entry["reason"] == "forbidden"
    assert entry["times"] == 1


@pytest.mark.asyncio
async def test_second_poll_of_same_forbidden_file_updates_one_entry_without_duplicating():
    from backend.services.crm.drive_poll_service import _do_poll_drive_changes

    stored: dict[str, str] = {}
    conn, pool, drive, inserted_files = _build_poll_mocks(
        [_poll_change("zz-file-1")],
        {"zz-root": [_http_error(403, _reason_body("appNotAuthorizedToFile"))]},
        stored,
    )

    async def always_forbidden_root(fid):
        if fid == "zz-root":
            raise _http_error(403, _reason_body("appNotAuthorizedToFile"))
        return {
            "zz-file-1": {"id": "zz-file-1", "size": "0"},
            "zz-profile": metadata("zz-profile", "01_Profile", "zz-root"),
        }[fid]

    drive.get_file_metadata.side_effect = always_forbidden_root
    with (
        patch(
            "backend.services.crm.drive_poll_service.asyncpg.create_pool",
            AsyncMock(return_value=pool),
        ),
        patch(
            "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
            return_value=drive,
        ),
        patch("backend.services.crm.drive_poll_service._enqueue_guardian_client", AsyncMock()),
        patch("backend.services.crm.drive_poll_service.invalidate_crm_stats", AsyncMock()),
        patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/ownership"}),
    ):
        first = await _do_poll_drive_changes(inline_ocr=False, acquire_advisory_lock=False)
        second = await _do_poll_drive_changes(inline_ocr=False, acquire_advisory_lock=False)

    assert first["forbidden_skipped"] == 1
    assert second["forbidden_skipped"] == 1
    assert inserted_files == []
    state = json.loads(stored["drive_poll_forbidden_files"])
    assert state["dropped"] == 0
    assert len(state["files"]) == 1
    assert state["files"][0]["file_id"] == "zz-file-1"
    assert state["files"][0]["times"] == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        _http_error(503, b'{"error":{"message":"synthetic"}}'),
        _http_error(403, _reason_body("rateLimitExceeded", message="User Rate Limit Exceeded")),
    ],
    ids=["503", "403-rateLimitExceeded"],
)
async def test_poll_transient_or_rate_limit_error_propagates_without_cursor_or_entry(error):
    from backend.services.crm.drive_poll_service import _do_poll_drive_changes

    stored: dict[str, str] = {}
    conn, pool, drive, inserted_files = _build_poll_mocks(
        [_poll_change("zz-file-1")],
        {"zz-root": [error]},
        stored,
    )
    record = AsyncMock()
    with (
        patch(
            "backend.services.crm.drive_poll_service.asyncpg.create_pool",
            AsyncMock(return_value=pool),
        ),
        patch(
            "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
            return_value=drive,
        ),
        patch("backend.services.crm.drive_poll_service._enqueue_guardian_client", AsyncMock()),
        patch("backend.services.crm.drive_poll_service.invalidate_crm_stats", AsyncMock()),
        patch("backend.services.crm.drive_poll_service.record_forbidden_file", record),
        patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/ownership"}),
    ):
        with pytest.raises(HttpError) as caught:
            await _do_poll_drive_changes(inline_ocr=False, acquire_advisory_lock=False)

    assert caught.value is error
    record.assert_not_awaited()
    assert inserted_files == []
    assert stored == {}
    cursor_writes = [
        c
        for c in conn.execute.call_args_list
        if "UPDATE system_settings" in c.args[0] and "drive_poll_page_token" in c.args[0]
    ]
    assert cursor_writes == []


@pytest.mark.asyncio
async def test_poll_failing_forbidden_record_propagates_without_cursor_or_document():
    from backend.services.crm.drive_poll_service import _do_poll_drive_changes

    stored: dict[str, str] = {}
    conn, pool, drive, inserted_files = _build_poll_mocks(
        [_poll_change("zz-file-1")],
        {"zz-root": [_http_error(403, _reason_body("forbidden"))]},
        stored,
    )
    record = AsyncMock(side_effect=RuntimeError("synthetic db write failure"))
    with (
        patch(
            "backend.services.crm.drive_poll_service.asyncpg.create_pool",
            AsyncMock(return_value=pool),
        ),
        patch(
            "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
            return_value=drive,
        ),
        patch("backend.services.crm.drive_poll_service._enqueue_guardian_client", AsyncMock()),
        patch("backend.services.crm.drive_poll_service.invalidate_crm_stats", AsyncMock()),
        patch("backend.services.crm.drive_poll_service.record_forbidden_file", record),
        patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/ownership"}),
    ):
        with pytest.raises(RuntimeError, match="synthetic db write failure"):
            await _do_poll_drive_changes(inline_ocr=False, acquire_advisory_lock=False)

    record.assert_awaited_once()
    assert record.await_args.kwargs == {
        "file_id": "zz-file-1",
        "folder_id": "zz-profile",
        "client_id": 42,
        "reason": "forbidden",
    }
    assert inserted_files == []
    cursor_writes = [
        c
        for c in conn.execute.call_args_list
        if "UPDATE system_settings" in c.args[0] and "drive_poll_page_token" in c.args[0]
    ]
    assert cursor_writes == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reason",
    [
        "domainPolicy",
        "teamDriveMembershipRequired",
        "accessNotConfigured",
        "insufficientPermissions",
    ],
)
async def test_non_permanent_403_reason_reraises(reason):
    conn, drive = valid_context()
    error = _http_error(403, _reason_body(reason))
    assert drive_poll_ownership.permanent_forbidden_reason(error) is None
    drive.get_file_metadata.side_effect = [error]
    refusals: list[str] = []
    with pytest.raises(HttpError) as caught:
        await revalidate_poll_owner(
            conn, drive, 11, "root", "profile", "01_Profile", refusals=refusals
        )
    assert caught.value is error
    assert refusals == []
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("site", ["known_folder", "unknown_parent"])
@pytest.mark.parametrize(
    "reason",
    [
        "domainPolicy",
        "teamDriveMembershipRequired",
        "accessNotConfigured",
        "insufficientPermissions",
    ],
)
async def test_poll_non_permanent_403_reason_stops_cycle_without_cursor_or_entry(site, reason):
    stored: dict[str, str] = {}
    parent = "zz-profile" if site == "known_folder" else "zz-nested"
    error = _http_error(403, _reason_body(reason))
    conn, pool, drive, inserted_files = _build_poll_mocks(
        [_poll_change("zz-file-1", parent=parent), _poll_change("zz-file-2")],
        {"zz-root": [error]},
        stored,
    )
    record = AsyncMock(wraps=record_forbidden_file)
    with patch("backend.services.crm.drive_poll_service.record_forbidden_file", record):
        with pytest.raises(HttpError) as caught:
            await _run_poll(pool, drive)

    assert caught.value is error
    record.assert_not_awaited()
    assert inserted_files == []
    assert stored == {}
    assert _cursor_writes(conn) == []


@pytest.mark.asyncio
async def test_poll_forgets_listed_file_once_registered():
    stored = {
        "drive_poll_forbidden_files": json.dumps(
            {
                "files": [
                    {
                        "file_id": file_id,
                        "folder_id": "zz-profile",
                        "client_id": 42,
                        "reason": "forbidden",
                        "first_seen": "2026-12-16T10:00:00+00:00",
                        "last_seen": "2026-12-16T10:00:00+00:00",
                        "times": 1,
                    }
                    for file_id in ("zz-file-1", "zz-file-other")
                ],
                "dropped": 2,
            }
        )
    }
    conn, pool, drive, inserted_files = _build_poll_mocks(
        [_poll_change("zz-file-1"), _poll_change("zz-file-2")],
        {},
        stored,
    )
    forget = AsyncMock(wraps=forget_forbidden_file)
    with patch("backend.services.crm.drive_poll_service.forget_forbidden_file", forget):
        result = await _run_poll(pool, drive)

    assert result["processed"] == 2
    assert inserted_files == ["zz-file-1", "zz-file-2"]
    assert [c.kwargs["file_id"] for c in forget.await_args_list] == [
        "zz-file-1",
        "zz-file-2",
    ]
    locked_reads = [
        c
        for c in conn.fetchval.call_args_list
        if "FROM system_settings" in c.args[0] and "FOR UPDATE" in c.args[0]
    ]
    assert len(locked_reads) == 1
    state = json.loads(stored["drive_poll_forbidden_files"])
    assert [e["file_id"] for e in state["files"]] == ["zz-file-other"]
    assert state["dropped"] == 2


def _uri_http_error(status: int, body: bytes) -> HttpError:
    return HttpError(
        Response({"status": str(status)}),
        body,
        uri="https://www.googleapis.com/drive/v3/files/zz-secret-folder",
    )


async def _run_public_poll(
    pool: MagicMock, drive: MagicMock, breaker: Any
) -> tuple[dict[str, Any], MagicMock]:
    from backend.services.crm import drive_poll_service

    alert = MagicMock()
    with (
        patch(
            "backend.services.crm.drive_poll_service.asyncpg.create_pool",
            AsyncMock(return_value=pool),
        ),
        patch(
            "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
            return_value=drive,
        ),
        patch("backend.services.crm.drive_poll_service._enqueue_guardian_client", AsyncMock()),
        patch("backend.services.crm.drive_poll_service.invalidate_crm_stats", AsyncMock()),
        patch.object(drive_poll_service, "_drive_circuit_breaker", breaker),
        patch.object(drive_poll_service, "_send_telegram_alert", alert),
        patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/ownership"}),
    ):
        result = await drive_poll_service.poll_drive_changes(
            inline_ocr=False, acquire_advisory_lock=False
        )
    return result, alert


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "site,status,reason",
    [
        ("folder_metadata", 503, "backendError"),
        ("folder_metadata", 403, "rateLimitExceeded"),
        ("revalidation_root", 503, "backendError"),
        ("revalidation_root", 403, "rateLimitExceeded"),
        ("revalidation_ancestor", 503, "backendError"),
        ("revalidation_ancestor", 403, "rateLimitExceeded"),
        ("content_hash", 503, "backendError"),
        ("content_hash", 403, "rateLimitExceeded"),
        ("list_changes", 503, "backendError"),
        ("list_changes", 403, "rateLimitExceeded"),
        ("folder_metadata", 404, "notFound"),
        ("revalidation_root", 403, "forbidden"),
    ],
)
async def test_poll_drive_error_logs_and_result_carry_no_drive_id(
    site: str, status: int, reason: str, caplog: pytest.LogCaptureFixture
):
    from backend.services.crm.drive_poll_service import DriveCircuitBreaker

    error = _uri_http_error(status, _reason_body(reason, message="Failed for zz-secret-folder"))
    if site == "content_hash":
        errors = {"zz-file-1": [error]}
        changes = [_poll_change("zz-file-1")]
    elif site == "list_changes":
        errors = {}
        changes = [_poll_change("zz-file-1")]
    else:
        errors = _site_errors(site, error)
        changes = [_poll_change("zz-file-1", parent="zz-nested"), _poll_change("zz-file-2")]

    stored: dict[str, str] = {}
    conn, pool, drive, inserted_files = _build_poll_mocks(changes, errors, stored)
    if site == "list_changes":
        drive.list_changes_since = AsyncMock(side_effect=error)

    with caplog.at_level(logging.DEBUG):
        result, alert = await _run_public_poll(pool, drive, DriveCircuitBreaker())

    expected = f"Drive error {status} ({reason})"
    if status in (503, 403) and reason != "forbidden" and site != "content_hash":
        assert result == {"status": "error", "error": expected}
        assert _cursor_writes(conn) == []
        alert.assert_not_called()
    elif site == "content_hash":
        assert result["status"] == "ok"
        assert result["processed"] == 1
        assert inserted_files == ["zz-file-1"]
        alert.assert_not_called()
    else:
        assert result["status"] == "ok"
        assert result["processed"] == 1
        assert inserted_files == ["zz-file-2"]
        alert.assert_not_called()

    formatted = [logging.Formatter().format(record) for record in caplog.records]
    assert formatted
    assert all("zz-secret-folder" not in line for line in formatted)
    assert "zz-secret-folder" not in json.dumps(result)


@pytest.mark.asyncio
@pytest.mark.parametrize("status,reason", [(503, "backendError"), (403, "rateLimitExceeded")])
async def test_circuit_breaker_open_alert_carries_no_drive_id(
    status: int, reason: str, caplog: pytest.LogCaptureFixture
):
    from backend.services.crm.drive_poll_service import DriveCircuitBreaker

    error = _uri_http_error(status, _reason_body(reason, message="Failed for zz-secret-folder"))
    conn, pool, drive, _ = _build_poll_mocks([], {}, {})
    drive.list_changes_since = AsyncMock(side_effect=error)
    breaker = DriveCircuitBreaker(failure_threshold=3)

    with caplog.at_level(logging.DEBUG):
        for _ in range(3):
            result, alert = await _run_public_poll(pool, drive, breaker)

    expected = f"Drive error {status} ({reason})"
    assert result == {"status": "error", "error": expected}
    assert breaker.state == "open"
    alert.assert_called_once()
    alert_msg = alert.call_args.args[0]
    assert expected in alert_msg
    assert "zz-secret-folder" not in alert_msg
    formatted = [logging.Formatter().format(record) for record in caplog.records]
    assert all("zz-secret-folder" not in line for line in formatted)


@pytest.mark.asyncio
async def test_an_unreadable_answer_about_a_folder_skips_that_file_only():
    stored: dict[str, str] = {}
    conn, pool, drive, inserted_files = _build_poll_mocks(
        [_poll_change("zz-file-1", parent="zz-nested"), _poll_change("zz-file-2")],
        {"zz-nested": [None]},
        stored,
    )
    result = await _run_poll(pool, drive)

    assert result["skipped"] == 1
    assert inserted_files == ["zz-file-2"]
    assert len(_cursor_writes(conn)) == 1


@pytest.mark.asyncio
async def test_the_poll_log_never_holds_the_name_of_a_client_file(caplog):
    change = _poll_change("zz-file-1")
    change["file"]["name"] = "zz-person-name scan.pdf"
    _, pool, drive, inserted_files = _build_poll_mocks([change], {}, {})
    with caplog.at_level(logging.DEBUG):
        await _run_poll(pool, drive)

    assert inserted_files == ["zz-file-1"]
    lines = [logging.Formatter().format(record) for record in caplog.records]
    assert any("new file for client" in line for line in lines)
    assert all("zz-person-name" not in line for line in lines)


def test_a_database_error_is_told_by_its_kind_only():
    error = asyncpg.UniqueViolationError("Failing row contains (zz-person-name scan.pdf)")
    assert drive_error_text(error) == "Database error UniqueViolationError"
    assert drive_error_text(TimeoutError("synthetic timeout")) == "synthetic timeout"


@pytest.mark.asyncio
async def test_a_folder_name_the_database_cannot_take_costs_one_file_not_the_poll(caplog):
    conn, pool, drive, inserted_files = _build_poll_mocks(
        [_poll_change("zz-file-1", parent="zz-nested"), _poll_change("zz-file-2")],
        {"zz-nested": [metadata("zz-nested", "zz-long-name " * 5, "zz-profile")] * 3},
        {},
    )
    result = await _run_poll(pool, drive)

    assert result["skipped"] == 1
    assert inserted_files == ["zz-file-2"]
    assert len(_cursor_writes(conn)) == 1
    assert "skipped a file of client 42" in caplog.text
    assert "zz-long-name" not in caplog.text and "zz-nested" not in caplog.text


@pytest.mark.asyncio
async def test_a_failed_summary_request_names_neither_the_folder_nor_the_row(caplog):
    from backend.services.crm import drive_poll_service as service

    pool = MagicMock()
    pool.acquire.side_effect = asyncpg.UniqueViolationError("Failing row contains (zz-person)")
    counters: dict[str, int] = {}
    await service._enqueue_guardian_client(pool, 42, enqueued_by="test", counters=counters)
    await service._enqueue_guardian_company_folder(
        pool, "zz-secret-folder", enqueued_by="test", counters=counters
    )

    assert counters == {"error": 2}
    assert caplog.text.count("Database error UniqueViolationError") == 2
    assert "zz-person" not in caplog.text and "zz-secret-folder" not in caplog.text
