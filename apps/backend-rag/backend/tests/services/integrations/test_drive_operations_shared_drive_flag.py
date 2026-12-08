"""Move and the permanent delete reach Shared Drive items; copy, metadata and trash reach
them only on request (shared_drive=True, set by the router); move and copy answer a shaped item.

Drive answers 404 to files.get/update/copy/delete on a Shared Drive item unless the
request carries supportsAllDrives=true, and move/copy used to hand Drive's raw JSON
(no "type") to a router that builds FileItem(**result) from it. Trash carries the flag
only with shared_drive=True, which the router sets for the Board alone: every team member
may trash a My Drive item (#8767), and the flag would widen that to every Shared Drive item.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.integrations.drive.drive_operations import DriveOperationsManager

pytestmark = pytest.mark.asyncio

FILE_ID = "1AbCdEfGhIjK"
USER = "staff@example.com"


def _resp(json_body: dict[str, Any] | None = None) -> MagicMock:
    r = MagicMock()
    r.raise_for_status = MagicMock()
    r.json = MagicMock(return_value=json_body or {})
    return r


def _manager() -> tuple[DriveOperationsManager, MagicMock]:
    auth = MagicMock()
    auth.get_access_token = AsyncMock(return_value="tok-123")
    http = MagicMock()
    http.get = AsyncMock(
        return_value=_resp(
            {"id": FILE_ID, "name": "a.pdf", "mimeType": "application/pdf", "parents": ["OLD"]}
        )
    )
    http.delete = AsyncMock(return_value=_resp({}))
    http.patch = AsyncMock(
        return_value=_resp(
            {"id": FILE_ID, "name": "a.pdf", "mimeType": "application/pdf", "size": "12"}
        )
    )
    http.post = AsyncMock(
        return_value=_resp({"id": "COPY", "name": "b.pdf", "mimeType": "application/pdf"})
    )
    return DriveOperationsManager(auth_manager=auth, http_client=http, audit=MagicMock()), http


def _all_requests(http: MagicMock) -> list[Any]:
    return [
        call
        for verb in ("get", "delete", "patch", "post")
        for call in getattr(http, verb).call_args_list
    ]


def _assert_every_request_flagged(http: MagicMock, expected: int) -> None:
    calls = _all_requests(http)
    assert len(calls) == expected
    for call in calls:
        assert call.kwargs["params"]["supportsAllDrives"] is True


async def test_get_file_metadata_sends_supports_all_drives_for_a_shared_drive_item():
    mgr, http = _manager()
    await mgr.get_file_metadata(USER, FILE_ID, shared_drive=True)
    _assert_every_request_flagged(http, 1)


async def test_get_file_metadata_without_the_shared_drive_flag_sends_none():
    mgr, http = _manager()
    await mgr.get_file_metadata(USER, FILE_ID)
    assert "supportsAllDrives" not in http.get.call_args.kwargs["params"]


async def test_copy_without_the_shared_drive_flag_sends_none():
    mgr, http = _manager()
    await mgr.copy_file(USER, FILE_ID)
    assert "supportsAllDrives" not in http.post.call_args.kwargs["params"]


async def test_trash_keeps_its_reach_without_the_flag():
    mgr, http = _manager()
    await mgr.delete_file(USER, FILE_ID, permanent=False)
    calls = _all_requests(http)
    assert len(calls) == 1
    assert http.patch.await_count == 1
    assert "supportsAllDrives" not in calls[0].kwargs["params"]


async def test_trash_on_a_shared_drive_sends_supports_all_drives():
    mgr, http = _manager()
    await mgr.delete_file(USER, FILE_ID, permanent=False, shared_drive=True)
    _assert_every_request_flagged(http, 1)
    assert http.patch.await_count == 1


async def test_get_item_scope_reads_parents_and_drive_id_with_the_flag():
    mgr, http = _manager()
    await mgr.get_item_scope(USER, FILE_ID)
    _assert_every_request_flagged(http, 1)
    fields = http.get.call_args.kwargs["params"]["fields"]
    assert "parents" in fields and "driveId" in fields


async def test_permanent_delete_sends_supports_all_drives():
    mgr, http = _manager()
    await mgr.delete_file(USER, FILE_ID, permanent=True)
    _assert_every_request_flagged(http, 1)
    assert http.delete.await_count == 1


async def test_move_without_old_parent_flags_both_the_lookup_and_the_patch():
    mgr, http = _manager()
    await mgr.move_file(USER, FILE_ID, new_parent_id="NEW")
    _assert_every_request_flagged(http, 2)


async def test_move_with_old_parent_flags_the_patch():
    mgr, http = _manager()
    await mgr.move_file(USER, FILE_ID, new_parent_id="NEW", old_parent_id="OLD")
    _assert_every_request_flagged(http, 1)


async def test_copy_sends_supports_all_drives_for_a_shared_drive_item():
    mgr, http = _manager()
    await mgr.copy_file(USER, FILE_ID, new_name="b.pdf", parent_folder_id="DEST", shared_drive=True)
    _assert_every_request_flagged(http, 1)


async def test_move_returns_a_normalised_item():
    mgr, _ = _manager()
    out = await mgr.move_file(USER, FILE_ID, new_parent_id="NEW", old_parent_id="OLD")
    assert out["type"] == "file"
    assert out["size"] == 12
    assert {"id", "name", "mimeType"} <= out.keys()


async def test_copy_returns_a_normalised_item_with_default_size():
    mgr, _ = _manager()
    out = await mgr.copy_file(USER, FILE_ID)
    assert out["type"] == "file"
    assert out["size"] == 0


async def test_move_and_copy_ask_drive_for_the_size():
    mgr, http = _manager()
    await mgr.move_file(USER, FILE_ID, new_parent_id="NEW", old_parent_id="OLD")
    await mgr.copy_file(USER, FILE_ID)
    for call in (http.patch.call_args, http.post.call_args):
        fields = [f.strip() for f in call.kwargs["params"]["fields"].split(",")]
        assert {"id", "name", "mimeType", "size"} <= set(fields)
