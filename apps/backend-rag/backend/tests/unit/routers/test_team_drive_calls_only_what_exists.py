"""Every Team Drive call names a method that exists.

TeamDriveService delegated download_file, get_folder_path, upload_file,
create_folder, create_doc and rename_file to DriveOperationsManager, which
never had them (they were left behind when the old service was split into
managers), and the router called create_google_doc, which the facade never
had. Each call raised AttributeError: six routes answered 500, the write
check said no to everyone without the wildcard, and the listing of a folder
never learnt its name. The route tests replace the service with fakes, so
nothing saw it. These tests read the real sources and the real classes.
"""

from __future__ import annotations

import ast
import inspect
from typing import Any

import pytest

from backend.app.routers import admin_drive_setup, team_drive
from backend.services.integrations import team_drive_service
from backend.services.integrations.drive.drive_auth import DriveAuthManager
from backend.services.integrations.drive.drive_operations import DriveOperationsManager
from backend.services.integrations.drive.drive_permissions import DrivePermissionsManager
from backend.services.integrations.team_drive_service import TeamDriveService

_MANAGERS = {
    "auth": DriveAuthManager,
    "operations": DriveOperationsManager,
    "permissions": DrivePermissionsManager,
}


def _attribute_calls(source: str, owner: str) -> set[str]:
    """Names called as `<owner>.<name>(...)`, where owner is a bare name."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == owner
        ):
            found.add(node.func.attr)
    return found


def _manager_calls(source: str) -> set[tuple[str, str]]:
    """(manager, name) for each call written `self.<manager>.<name>(...)`."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Attribute)
            and isinstance(node.func.value.value, ast.Name)
            and node.func.value.value.id == "self"
            and node.func.value.attr in _MANAGERS
        ):
            found.add((node.func.value.attr, node.func.attr))
    return found


def _missing_on_facade(source: str) -> set[str]:
    return {
        name for name in _attribute_calls(source, "drive") if not hasattr(TeamDriveService, name)
    }


def _missing_on_managers(source: str) -> set[tuple[str, str]]:
    return {
        (manager, name)
        for manager, name in _manager_calls(source)
        if not hasattr(_MANAGERS[manager], name)
    }


def test_the_checks_see_a_call_to_a_method_that_does_not_exist() -> None:
    router_like = "async def route(drive):\n    return await drive.create_google_doc(name='x')\n"
    facade_like = (
        "class F:\n"
        "    async def f(self):\n"
        "        return await self.operations.get_folder_path(user_email='a', folder_id='b')\n"
    )

    assert _missing_on_facade(router_like) == {"create_google_doc"}
    assert _missing_on_managers(facade_like) == {("operations", "get_folder_path")}


def test_the_checks_pass_a_call_to_a_method_that_exists() -> None:
    router_like = "async def route(drive):\n    return await drive.list_files(user_email='a')\n"
    facade_like = (
        "class F:\n"
        "    async def f(self):\n"
        "        return await self.permissions.list_permissions(user_email='a', file_id='b')\n"
    )

    assert _missing_on_facade(router_like) == set()
    assert _missing_on_managers(facade_like) == set()


@pytest.mark.parametrize("module", [team_drive, admin_drive_setup], ids=lambda m: m.__name__)
def test_every_drive_call_of_the_routers_exists_on_the_facade(module: Any) -> None:
    source = inspect.getsource(module)

    assert _attribute_calls(source, "drive"), "the check found no drive call to look at"
    assert _missing_on_facade(source) == set()


def test_every_delegation_of_the_facade_exists_on_its_manager() -> None:
    source = inspect.getsource(team_drive_service)

    assert {manager for manager, _ in _manager_calls(source)} == set(_MANAGERS)
    assert _missing_on_managers(source) == set()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("allowed", "can_see_all", "expected"),
    [
        (["*"], True, True),
        (["BOARD", "SETUP TEAM", "_Shared"], False, False),
    ],
)
async def test_write_permission_is_the_wildcard_and_reads_no_drive(
    monkeypatch: pytest.MonkeyPatch,
    allowed: list[str],
    can_see_all: bool,
    expected: bool,
) -> None:
    calls: list[tuple[Any, ...]] = []

    async def fake_allowed(*args: Any, **kwargs: Any) -> tuple[list[str], bool]:
        calls.append((args, kwargs))
        return allowed, can_see_all

    monkeypatch.setattr(team_drive, "get_user_allowed_folders", fake_allowed)
    pool = object()

    assert await team_drive.check_write_permission("member@example.com", pool) is expected
    assert calls == [(("member@example.com", pool), {})]
    assert list(inspect.signature(team_drive.check_write_permission).parameters) == [
        "user_email",
        "pool",
    ]


class _ListOnlyDrive:
    """A drive that answers list_files and fails the test on any other call."""

    def __init__(self, files: list[dict[str, Any]]) -> None:
        self._files = files

    async def list_files(self, **kwargs: Any) -> dict[str, Any]:
        return {"files": list(self._files), "next_page_token": None}

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"list_files called drive.{name}")


def _item(name: str, kind: str) -> dict[str, Any]:
    return {"id": f"id-{name}", "name": name, "type": kind, "mimeType": "x/y", "size": 0}


@pytest.mark.asyncio
async def test_a_member_listing_a_folder_gets_the_rules_without_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[Any, ...]] = []

    async def fake_allowed(*args: Any, **kwargs: Any) -> tuple[list[str], bool]:
        calls.append((args, kwargs))
        return ["SETUP TEAM"], False

    monkeypatch.setattr(team_drive, "get_user_allowed_folders", fake_allowed)
    drive = _ListOnlyDrive(
        [_item("SETUP TEAM", "folder"), _item("Members", "folder"), _item("a.pdf", "file")]
    )
    pool = object()

    result = await team_drive.list_files(
        current_user={"email": "member@example.com", "role": "member"},
        drive=drive,
        pool=pool,
        folder_id="folder-1",
        page_size=50,
        page_token=None,
        q=None,
    )

    assert [f.name for f in result.files] == ["SETUP TEAM", "a.pdf"]
    assert calls == [(("member@example.com", pool), {})]
