"""A Drive id is checked before it enters the path of a Drive URL.

The Team Drive managers build ".../drive/v3/files/{file_id}" and
".../permissions/{permission_id}" themselves. An id that is not one path
segment is refused before a token is asked for and before any request, and the
URL is built from the value the check returned.
"""

from __future__ import annotations

import inspect
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.integrations.drive import drive_operations, drive_permissions
from backend.services.integrations.drive.drive_operations import DriveOperationsManager
from backend.services.integrations.drive.drive_permissions import DrivePermissionsManager

USER = "staff@example.com"
FILE_ID = "1AbCdEfGhIjK"
PERMISSION_ID = "0123456789k"
FILES = "https://www.googleapis.com/drive/v3/files"
VERBS = ("get", "post", "patch", "delete")

_NOT_ONE_SEGMENT = [
    "../about",
    "abc/permissions",
    "abc?alt=media",
    "abc#frag",
    "abc%2Fpermissions",
    "a b",
    "abc.def",
    "abc\n",
    "a" * 257,
    "",
    None,
    12,
]

# Every call that puts a file id in a Drive URL path: the manager, the method,
# its other arguments, the verb of the request and what follows the file id.
_FILE_ID_CALLS = [
    (DriveOperationsManager, "get_file_metadata", {}, "get", ""),
    (DriveOperationsManager, "get_item_scope", {}, "get", ""),
    (DriveOperationsManager, "delete_file", {}, "patch", ""),
    (DriveOperationsManager, "delete_file", {"permanent": True}, "delete", ""),
    (DriveOperationsManager, "move_file", {"new_parent_id": "NEWPARENT"}, "patch", ""),
    (DriveOperationsManager, "copy_file", {}, "post", "/copy"),
    (DrivePermissionsManager, "list_permissions", {}, "get", "/permissions"),
    (
        DrivePermissionsManager,
        "add_permission",
        {"request": {"email": "reader@example.com", "role": "reader"}},
        "post",
        "/permissions",
    ),
    (
        DrivePermissionsManager,
        "update_permission",
        {"permission_id": PERMISSION_ID, "request": {"role": "writer"}},
        "patch",
        f"/permissions/{PERMISSION_ID}",
    ),
    (
        DrivePermissionsManager,
        "remove_permission",
        {"permission_id": PERMISSION_ID},
        "delete",
        f"/permissions/{PERMISSION_ID}",
    ),
]
_CALL_IDS = [
    f"{cls.__name__}.{method}{'+' + '+'.join(kw) if kw else ''}"
    for cls, method, kw, _, _ in _FILE_ID_CALLS
]


def _response() -> MagicMock:
    response = MagicMock()
    response.status_code = 200
    response.raise_for_status = MagicMock()
    response.json = MagicMock(return_value={"parents": ["OLDPARENT"]})
    return response


def _wired(cls: type) -> tuple[Any, MagicMock, MagicMock]:
    auth = MagicMock()
    auth.get_access_token = AsyncMock(return_value="tok-123")
    http = MagicMock()
    for verb in VERBS:
        setattr(http, verb, AsyncMock(return_value=_response()))
    # The @drive_operation decorator logs through the manager's audit object.
    return cls(auth_manager=auth, http_client=http, audit=MagicMock()), auth, http


def _nothing_left(auth: MagicMock, http: MagicMock) -> None:
    auth.get_access_token.assert_not_awaited()
    for verb in VERBS:
        getattr(http, verb).assert_not_awaited()


@pytest.mark.parametrize("bad", _NOT_ONE_SEGMENT)
@pytest.mark.parametrize(
    ("cls", "method", "kwargs"), [call[:3] for call in _FILE_ID_CALLS], ids=_CALL_IDS
)
async def test_a_file_id_that_is_not_one_segment_asks_for_no_token_and_sends_nothing(
    cls, method, kwargs, bad
):
    manager, auth, http = _wired(cls)
    with pytest.raises(ValueError, match="Malformed Drive id"):
        await getattr(manager, method)(USER, bad, **kwargs)
    _nothing_left(auth, http)


@pytest.mark.parametrize("bad", _NOT_ONE_SEGMENT)
@pytest.mark.parametrize(
    ("method", "kwargs"),
    [("update_permission", {"request": {"role": "writer"}}), ("remove_permission", {})],
)
async def test_a_permission_id_that_is_not_one_segment_asks_for_no_token_and_sends_nothing(
    method, kwargs, bad
):
    manager, auth, http = _wired(DrivePermissionsManager)
    with pytest.raises(ValueError, match="Malformed Drive id"):
        await getattr(manager, method)(USER, FILE_ID, permission_id=bad, **kwargs)
    _nothing_left(auth, http)


@pytest.mark.parametrize("good", [FILE_ID, "root", "0B_x-9", "A" * 256])
@pytest.mark.parametrize(("cls", "method", "kwargs", "verb", "tail"), _FILE_ID_CALLS, ids=_CALL_IDS)
async def test_an_id_of_one_segment_reaches_drive_unchanged(cls, method, kwargs, verb, tail, good):
    manager, _, http = _wired(cls)
    await getattr(manager, method)(USER, good, **kwargs)
    assert getattr(http, verb).call_args.args[0] == f"{FILES}/{good}{tail}"


@pytest.mark.parametrize("good", [PERMISSION_ID, "anyoneWithLink", "anyone"])
async def test_a_permission_id_of_one_segment_reaches_drive_unchanged(good):
    manager, _, http = _wired(DrivePermissionsManager)
    await manager.update_permission(USER, FILE_ID, good, {"role": "writer"})
    await manager.remove_permission(USER, FILE_ID, good)
    expected = f"{FILES}/{FILE_ID}/permissions/{good}"
    assert http.patch.call_args.args[0] == expected
    assert http.delete.call_args.args[0] == expected


async def test_move_file_reads_the_parents_of_the_checked_id():
    manager, _, http = _wired(DriveOperationsManager)
    await manager.move_file(USER, FILE_ID, new_parent_id="NEWPARENT")
    assert http.get.call_args.args[0] == f"{FILES}/{FILE_ID}"
    assert http.patch.call_args.kwargs["params"]["removeParents"] == "OLDPARENT"


def test_each_url_is_built_from_the_value_the_check_returned():
    """A check whose result is dropped still refuses, but nothing ties the URL to
    it, and a new URL site has to be counted here before it ships."""
    operations = inspect.getsource(drive_operations)
    assert operations.count("        file_id = _drive_id_segment(file_id)\n") == 5
    assert operations.count("            folder_id = _drive_id_segment(folder_id)\n") == 1
    assert operations.count("_drive_id_segment(") == 6
    assert operations.count("' in parents") == 1
    assert operations.count("/drive/v3/files/{file_id}") == 6
    assert operations.count("/drive/v3/files/{") == 6

    permissions = inspect.getsource(drive_permissions)
    assert permissions.count("        file_id = _drive_id_segment(file_id)\n") == 4
    assert permissions.count("        permission_id = _drive_id_segment(permission_id)\n") == 2
    assert permissions.count("_drive_id_segment(") == 6
    assert permissions.count("/drive/v3/files/{file_id}/permissions") == 4
    assert permissions.count("/drive/v3/files/{") == 4
    assert permissions.count("/permissions/{permission_id}") == 2
    assert permissions.count("/permissions/{") == 2
