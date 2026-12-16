"""A Drive id is checked before it is written into a Drive search string.

ServiceAccountDriveService.get_folder_structure, find_folder and find_file put an
id between quotes into the `q` of a Drive files.list. An id that is not one Drive
id (a quote, a space, " or ", a non-string) is refused with ValueError before the
first Drive call, as GoogleDriveService does, and the query is built from the value
the check returned.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import MagicMock

import pytest

from backend.services.integrations.service_account_drive_service import (
    ServiceAccountDriveService,
)

GOOD_ID = "1AbC_folder-id"

_BAD_IDS = [
    "x' or 'a'='a",
    "a'b",
    'a"b',
    "a b",
    "a' or name contains 'z",
    " or ",
    "abc/def",
    "",
    None,
    12,
]


def _service() -> tuple[ServiceAccountDriveService, MagicMock]:
    svc = object.__new__(ServiceAccountDriveService)
    drive = MagicMock()
    drive.files.return_value.get.return_value.execute.return_value = {
        "id": GOOD_ID,
        "name": "Root",
    }
    drive.files.return_value.list.return_value.execute.return_value = {"files": []}
    svc.service = drive
    return svc, drive


def _call(svc: ServiceAccountDriveService, method: str, bad: Any) -> Any:
    if method == "get_folder_structure":
        return asyncio.run(svc.get_folder_structure(bad))
    if method == "find_folder":
        return asyncio.run(svc.find_folder("Name", bad))
    return asyncio.run(svc.find_file("Name", bad))


_METHODS = ["get_folder_structure", "find_folder", "find_file"]


@pytest.mark.parametrize("method", _METHODS)
@pytest.mark.parametrize("bad", _BAD_IDS)
def test_a_malformed_id_raises_before_any_drive_call(method: str, bad: Any) -> None:
    svc, drive = _service()
    with pytest.raises(ValueError, match="Malformed Drive id"):
        _call(svc, method, bad)
    assert drive.mock_calls == []


@pytest.mark.parametrize("method", _METHODS)
def test_a_malformed_id_is_not_echoed_in_the_error(method: str) -> None:
    svc, _ = _service()
    with pytest.raises(ValueError) as exc:
        _call(svc, method, "x' or 'secret-marker'='a")
    assert "secret-marker" not in str(exc.value)


def _queries(drive: MagicMock) -> list[str]:
    return [c.kwargs["q"] for c in drive.files.return_value.list.call_args_list]


def test_get_folder_structure_queries_carry_the_id_unchanged() -> None:
    svc, drive = _service()
    out = asyncio.run(svc.get_folder_structure(GOOD_ID))
    assert out["root_id"] == GOOD_ID
    assert drive.files.return_value.get.call_args.kwargs["fileId"] == GOOD_ID
    queries = _queries(drive)
    assert len(queries) == 2
    assert all(q.startswith(f"'{GOOD_ID}' in parents and ") for q in queries)


def test_find_folder_query_carries_the_id_unchanged() -> None:
    svc, drive = _service()
    assert asyncio.run(svc.find_folder("It's a name", GOOD_ID)) is None
    assert _queries(drive) == [
        f"name = 'It\\'s a name' and '{GOOD_ID}' in parents and trashed = false"
    ]


def test_find_file_query_carries_the_id_unchanged() -> None:
    svc, drive = _service()
    assert asyncio.run(svc.find_file("a.pdf", GOOD_ID)) is None
    assert _queries(drive) == [
        "name = 'a.pdf' and mimeType != 'application/vnd.google-apps.folder' "
        f"and '{GOOD_ID}' in parents and trashed = false"
    ]


def test_the_root_alias_is_still_a_valid_parent() -> None:
    svc, drive = _service()
    asyncio.run(svc.find_folder("Name", "root"))
    assert "'root' in parents" in _queries(drive)[0]
