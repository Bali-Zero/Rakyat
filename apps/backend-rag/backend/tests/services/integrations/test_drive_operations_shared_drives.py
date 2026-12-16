"""Guard: folder listing must include Shared Drive items (2026-11-19).

Client folders live in a Shared Drive (the SA impersonates a Workspace user
"who has access to Shared Drives" and creates folders with
supportsAllDrives=True — service_account_drive_service.py). Drive v3
`files.list` called WITHOUT `supportsAllDrives` + `includeItemsFromAllDrives`
silently returns `files: []` for a Shared Drive parent: no error, so the CRM
Drive panels rendered "This folder is empty." for folders that are not empty.

Mock pattern mirrors test_drive_operations_normalization.py (no network).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.integrations.drive.drive_operations import DriveOperationsManager

pytestmark = pytest.mark.asyncio

USER = "staff@example.com"
FOLDER_ID = "FOLDER_123"


def _manager() -> tuple[DriveOperationsManager, MagicMock]:
    resp = MagicMock()
    resp.status_code = 200
    resp.raise_for_status = MagicMock()
    resp.json = MagicMock(return_value={"files": []})
    auth = MagicMock()
    auth.get_access_token = AsyncMock(return_value="tok-123")
    http = MagicMock()
    http.get = AsyncMock(return_value=resp)
    return DriveOperationsManager(auth_manager=auth, http_client=http, audit=MagicMock()), http


async def test_list_files_requests_shared_drive_items():
    mgr, http = _manager()
    await mgr.list_files(USER, folder_id=FOLDER_ID, page_size=100)

    params = http.get.call_args.kwargs["params"]
    assert params.get("supportsAllDrives") is True
    assert params.get("includeItemsFromAllDrives") is True
    # The folder scoping itself is unchanged.
    assert f"'{FOLDER_ID}' in parents" in params["q"]


async def test_list_files_keeps_shared_drive_flags_when_paginating():
    mgr, http = _manager()
    await mgr.list_files(USER, folder_id=FOLDER_ID, page_token="PAGE_2")

    params = http.get.call_args.kwargs["params"]
    assert params["pageToken"] == "PAGE_2"
    assert params.get("supportsAllDrives") is True
    assert params.get("includeItemsFromAllDrives") is True


@pytest.mark.parametrize("q", [None, "name contains 'x'"])
async def test_list_files_without_folder_does_not_widen_to_all_drives(q):
    """Root listing / free-text query (GET /api/drive/files without folder_id)
    must NOT pull items from every Shared Drive: the non-admin filter in
    team_drive.py only drops folders, so files would leak through."""
    mgr, http = _manager()
    await mgr.list_files(USER, q=q)

    params = http.get.call_args.kwargs["params"]
    assert "includeItemsFromAllDrives" not in params
    assert "supportsAllDrives" not in params


@pytest.mark.parametrize(
    "bad",
    [
        "x' in parents or name contains 'a",
        "FOLDER_123'",
        "FOLDER_123' or '1",
        "FOLDER_123\\",
        "FOLDER 123",
        "FOLDER_123\n",
        "../FOLDER_123",
    ],
)
async def test_list_files_refuses_a_folder_id_that_could_rewrite_the_search(bad):
    """The folder id sits between quotes in the Drive search string. One that
    holds a quote ends the string and adds a clause of the caller's own, and
    a folder listing is the one that is widened to every Shared Drive."""
    mgr, http = _manager()
    with pytest.raises(ValueError, match="Malformed Drive id"):
        await mgr.list_files(USER, folder_id=bad)

    mgr.auth_manager.get_access_token.assert_not_called()
    http.get.assert_not_called()


@pytest.mark.parametrize("folder_id", ["root", FOLDER_ID, "0AAbCdEfGhIjKUk9PVA", "1" + "aZ_-" * 8])
async def test_list_files_scopes_the_search_to_the_folder_it_checked(folder_id):
    mgr, http = _manager()
    await mgr.list_files(USER, folder_id=folder_id)

    params = http.get.call_args.kwargs["params"]
    assert params["q"] == f"trashed=false and '{folder_id}' in parents"
    assert params.get("includeItemsFromAllDrives") is True


async def test_list_files_with_free_text_is_not_widened_inside_a_folder_either():
    """`q` is the caller's own Drive search text. An `or` in it is not bound
    to the folder, so with the Shared Drive flags it would search every Shared
    Drive: a listing that carries `q` is never widened."""
    mgr, http = _manager()
    q = "name contains 'x' or name contains 'y'"
    await mgr.list_files(USER, folder_id=FOLDER_ID, q=q)

    params = http.get.call_args.kwargs["params"]
    assert params["q"] == f"trashed=false and '{FOLDER_ID}' in parents and {q}"
    assert "includeItemsFromAllDrives" not in params
    assert "supportsAllDrives" not in params


async def test_list_files_with_an_empty_folder_id_is_the_root_listing():
    """`GET /api/drive/files?folder_id=` names no folder: it is not refused,
    not scoped and not widened."""
    mgr, http = _manager()
    await mgr.list_files(USER, folder_id="")

    params = http.get.call_args.kwargs["params"]
    assert params["q"] == "trashed=false"
    assert "includeItemsFromAllDrives" not in params
    assert "supportsAllDrives" not in params


async def test_list_files_with_an_empty_q_is_a_plain_folder_listing():
    mgr, http = _manager()
    await mgr.list_files(USER, folder_id=FOLDER_ID, q="")

    params = http.get.call_args.kwargs["params"]
    assert params["q"] == f"trashed=false and '{FOLDER_ID}' in parents"
    assert params.get("includeItemsFromAllDrives") is True
    assert params.get("supportsAllDrives") is True


async def test_list_files_with_a_blank_q_is_not_widened():
    """A `q` of spaces is still text the caller sent: it is not read as "no
    q", which would widen the listing."""
    mgr, http = _manager()
    await mgr.list_files(USER, folder_id=FOLDER_ID, q="   ")

    params = http.get.call_args.kwargs["params"]
    assert "includeItemsFromAllDrives" not in params
    assert "supportsAllDrives" not in params
