"""consolidator._drive_list_children writes the folder id into a Drive search
string: a malformed id is refused before Drive is asked."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.services.crm_guardian import consolidator


class _Files:
    def __init__(self):
        self.calls: list[dict] = []

    def list(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(execute=lambda: {"files": [{"id": "child-1", "name": "a"}]})


class _Drive:
    def __init__(self):
        self.resource = _Files()

    def files(self):
        return self.resource


@pytest.mark.parametrize(
    "bad", ["x' in parents or name contains '", "folder 123", "folder123\n", "../root", "", None]
)
def test_a_malformed_folder_id_asks_drive_nothing(bad):
    drive = _Drive()

    with pytest.raises(ValueError, match="Malformed Drive id"):
        consolidator._drive_list_children(drive, bad)

    assert drive.resource.calls == []


def test_a_wellformed_folder_id_is_the_one_in_the_search_string():
    drive = _Drive()

    assert consolidator._drive_list_children(drive, "Folder_Id-123") == [
        {"id": "child-1", "name": "a"}
    ]
    assert drive.resource.calls[0]["q"] == "'Folder_Id-123' in parents and trashed = false"
