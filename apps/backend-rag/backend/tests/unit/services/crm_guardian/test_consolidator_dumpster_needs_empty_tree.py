"""consolidator.apply_consolidation_for_client moves a satellite to _DA_TRASHARE_
only when the move pass completed and the satellite's whole subtree holds no files."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from backend.services.crm_guardian import consolidator
from backend.services.crm_guardian.base import (
    GuardianAction,
    GuardianConfig,
    GuardianEvent,
    GuardianRunContext,
)

FOLDER_MIME = "application/vnd.google-apps.folder"
CANONICAL_ID = "canonical-1"
MISC_ID = "misc-1"
CLIENT_ID = 9001
SUBTREE_SKIP_NOTES = (
    "satellite still holds files in its subtree, or could not be listed - not moved to dumpster"
)
BUDGET_SKIP_NOTES = "op budget reached - satellite not moved to dumpster"


class _FakeDriveEnv:
    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}
        self.events: list[GuardianEvent] = []
        self.moves: list[str] = []
        self.dumpster_moves: list[tuple[str, str | None]] = []
        self.fail_listings: set[str] = set()
        self.fail_moves: dict[str, str] = {}
        self.conn = AsyncMock()
        self.conn.fetchval = AsyncMock(return_value=CANONICAL_ID)
        self.conn.fetch = AsyncMock(return_value=[])  # no folder of another client

    def add_folder(self, folder_id: str, parent_id: str | None = None) -> None:
        self.nodes[folder_id] = {
            "id": folder_id,
            "name": folder_id,
            "mimeType": FOLDER_MIME,
            "parents": [parent_id] if parent_id else [],
        }

    def add_file(self, file_id: str, parent_id: str) -> None:
        self.nodes[file_id] = {
            "id": file_id,
            "name": f"{file_id}.pdf",
            "mimeType": "application/pdf",
            "parents": [parent_id],
        }

    def children_of(self, parent_id: str) -> list[str]:
        return [nid for nid, node in self.nodes.items() if parent_id in node["parents"]]

    def list_children(self, drive: Any, folder_id: str) -> list[dict]:
        if folder_id in self.fail_listings:
            raise RuntimeError(f"listing failed for {folder_id}")
        return [dict(self.nodes[cid]) for cid in self.children_of(folder_id)]

    def move(
        self,
        drive: Any,
        file_id: str,
        new_parent_id: str,
        old_parent_id: str,
        new_name: str | None = None,
    ) -> dict:
        if file_id in self.fail_moves:
            raise RuntimeError(self.fail_moves[file_id])
        self.moves.append(file_id)
        node = self.nodes[file_id]
        node["parents"] = [p for p in node["parents"] if p != old_parent_id] + [new_parent_id]
        if new_name:
            node["name"] = new_name
        return dict(node)

    def move_to_dumpster(self, drive: Any, file_id: str, label: str | None = None) -> dict:
        self.dumpster_moves.append((file_id, label))
        node = self.nodes[file_id]
        node["parents"] = [consolidator.DA_TRASHARE_FOLDER_ID]
        return dict(node)

    async def record_event(self, conn: Any, event: GuardianEvent) -> None:
        self.events.append(event)

    async def resolve_folder(
        self,
        conn: Any,
        drive: Any,
        name: str,
        parent_id: str,
        cached_id: str | None = None,
    ) -> tuple[dict, bool]:
        return {"id": cached_id or MISC_ID, "name": name, "parents": [parent_id]}, False

    def events_for(self, target_id: str, action: GuardianAction) -> list[GuardianEvent]:
        return [e for e in self.events if e.target_id == target_id and e.action == action]


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> _FakeDriveEnv:
    fake = _FakeDriveEnv()
    monkeypatch.setattr(consolidator, "_drive_list_children", fake.list_children)
    monkeypatch.setattr(consolidator, "_drive_move", fake.move)
    monkeypatch.setattr(consolidator, "_drive_move_to_dumpster", fake.move_to_dumpster)
    monkeypatch.setattr(consolidator, "record_event", fake.record_event)
    monkeypatch.setattr(consolidator, "_guardian_resolve_folder", fake.resolve_folder)
    return fake


def _plan_row() -> dict:
    return {
        "client_id": CLIENT_ID,
        "canonical_folder_id": CANONICAL_ID,
        "canonical_misc_folder_id": MISC_ID,
        "satellites": [{"id": "sat-1", "name": "sat-1", "parent_id": "root"}],
    }


def _context(*, dry_run: bool = False, max_ops: int = 500, op_count: int = 0) -> GuardianRunContext:
    return GuardianRunContext(
        config=GuardianConfig(dry_run=dry_run, max_ops_per_client=max_ops),
        op_count=op_count,
    )


def _sat_with_subfolder_file(env: _FakeDriveEnv) -> None:
    env.add_folder("sat-1", "root")
    env.add_file("f1", "sat-1")
    env.add_folder("sub-1", "sat-1")
    env.add_file("f2", "sub-1")


async def test_op_budget_one_leaves_subfolder_file_and_keeps_satellite(env: _FakeDriveEnv) -> None:
    _sat_with_subfolder_file(env)

    result = await consolidator.apply_consolidation_for_client(
        env.conn, SimpleNamespace(), _plan_row(), _context(max_ops=1)
    )

    assert env.moves == ["f1"]
    assert env.children_of("sub-1") == ["f2"]
    assert env.dumpster_moves == []
    assert result["files_moved"] == 1
    assert result["folders_trashed"] == 0
    assert env.events_for("sat-1", GuardianAction.TRASH_FOLDER) == []
    skips = env.events_for("sat-1", GuardianAction.SKIP)
    assert len(skips) == 1
    assert skips[0].target_type == "folder"
    assert skips[0].status == "skipped"
    assert skips[0].notes == BUDGET_SKIP_NOTES


async def test_run_context_at_499_of_500_leaves_subfolder_file_and_keeps_satellite(
    env: _FakeDriveEnv,
) -> None:
    _sat_with_subfolder_file(env)

    result = await consolidator.apply_consolidation_for_client(
        env.conn,
        SimpleNamespace(),
        _plan_row(),
        _context(max_ops=500, op_count=499),
    )

    assert env.moves == ["f1"]
    assert env.children_of("sub-1") == ["f2"]
    assert env.dumpster_moves == []
    assert result["files_moved"] == 1
    assert result["folders_trashed"] == 0
    skips = env.events_for("sat-1", GuardianAction.SKIP)
    assert len(skips) == 1
    assert skips[0].target_type == "folder"
    assert skips[0].status == "skipped"
    assert skips[0].notes == BUDGET_SKIP_NOTES


async def test_subfolder_listing_failure_during_plan_keeps_satellite(env: _FakeDriveEnv) -> None:
    _sat_with_subfolder_file(env)
    env.fail_listings.add("sub-1")

    result = await consolidator.apply_consolidation_for_client(
        env.conn, SimpleNamespace(), _plan_row(), _context()
    )

    assert env.moves == ["f1"]
    assert result["move_ops_planned"] == 1
    assert env.children_of("sub-1") == ["f2"]
    assert env.dumpster_moves == []
    assert result["folders_trashed"] == 0
    assert env.events_for("sat-1", GuardianAction.TRASH_FOLDER) == []
    skips = env.events_for("sat-1", GuardianAction.SKIP)
    assert len(skips) == 1
    assert skips[0].target_type == "folder"
    assert skips[0].status == "skipped"
    assert skips[0].notes == SUBTREE_SKIP_NOTES


async def test_full_budget_moves_all_files_and_trashes_satellite_once(env: _FakeDriveEnv) -> None:
    _sat_with_subfolder_file(env)

    result = await consolidator.apply_consolidation_for_client(
        env.conn, SimpleNamespace(), _plan_row(), _context()
    )

    assert sorted(env.moves) == ["f1", "f2"]
    assert env.children_of("sat-1") == ["sub-1"]
    assert env.children_of("sub-1") == []
    assert env.dumpster_moves == [("sat-1", f"client{CLIENT_ID}")]
    assert result["files_moved"] == 2
    assert result["folders_trashed"] == 1
    assert result["errors"] == 0
    trashes = env.events_for("sat-1", GuardianAction.TRASH_FOLDER)
    assert len(trashes) == 1
    assert trashes[0].status == "success"


async def test_satellite_with_only_empty_subfolders_is_trashed(env: _FakeDriveEnv) -> None:
    _sat_with_subfolder_file(env)
    env.add_folder("sub-empty", "sat-1")
    env.add_folder("sub-nested-empty", "sub-empty")

    result = await consolidator.apply_consolidation_for_client(
        env.conn, SimpleNamespace(), _plan_row(), _context()
    )

    assert env.children_of("sat-1") == ["sub-1", "sub-empty"]
    assert env.children_of("sub-1") == []
    assert env.children_of("sub-empty") == ["sub-nested-empty"]
    assert env.children_of("sub-nested-empty") == []
    assert env.dumpster_moves == [("sat-1", f"client{CLIENT_ID}")]
    assert result["folders_trashed"] == 1
    assert env.events_for("sat-1", GuardianAction.SKIP) == []


async def test_pre_dumpster_listing_failure_keeps_satellite_and_records_skip(
    env: _FakeDriveEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sat_with_subfolder_file(env)
    sat_calls = 0

    def fail_second_sat_listing(drive: Any, folder_id: str) -> list[dict]:
        nonlocal sat_calls
        if folder_id == "sat-1":
            sat_calls += 1
            if sat_calls > 1:
                raise RuntimeError("pre-dumpster listing failed")
        return env.list_children(drive, folder_id)

    monkeypatch.setattr(consolidator, "_drive_list_children", fail_second_sat_listing)

    result = await consolidator.apply_consolidation_for_client(
        env.conn, SimpleNamespace(), _plan_row(), _context()
    )

    assert sorted(env.moves) == ["f1", "f2"]
    assert env.dumpster_moves == []
    assert result["folders_trashed"] == 0
    assert env.events_for("sat-1", GuardianAction.TRASH_FOLDER) == []
    skips = env.events_for("sat-1", GuardianAction.SKIP)
    assert len(skips) == 1
    assert skips[0].target_type == "folder"
    assert skips[0].status == "skipped"
    assert skips[0].notes == SUBTREE_SKIP_NOTES


async def test_dry_run_emits_dry_run_events_and_touches_no_drive_or_db(env: _FakeDriveEnv) -> None:
    _sat_with_subfolder_file(env)
    env.conn.fetchval = AsyncMock(return_value=None)

    result = await consolidator.apply_consolidation_for_client(
        env.conn, SimpleNamespace(), _plan_row(), _context(dry_run=True)
    )

    assert env.moves == []
    assert env.dumpster_moves == []
    env.conn.execute.assert_not_called()
    assert result["dry_run"] is True
    assert result["files_moved"] == 0
    assert result["folders_trashed"] == 0

    moves = [e for e in env.events if e.action == GuardianAction.MOVE_FILE]
    assert [e.target_id for e in moves] == ["f1", "f2"]
    assert all(e.status == "dry_run" and e.dry_run for e in moves)

    trashes = env.events_for("sat-1", GuardianAction.TRASH_FOLDER)
    assert len(trashes) == 1
    assert trashes[0].status == "dry_run"
    assert trashes[0].target_type == "folder"
    assert trashes[0].before_state == {"name": "sat-1", "parent": "root"}

    db_updates = [e for e in env.events if e.action == GuardianAction.UPDATE_DB_FOLDER_ID]
    assert len(db_updates) == 1
    assert db_updates[0].status == "dry_run"


async def test_move_error_still_prevents_dumpster(env: _FakeDriveEnv) -> None:
    _sat_with_subfolder_file(env)
    env.fail_moves["f2"] = "permission denied"

    result = await consolidator.apply_consolidation_for_client(
        env.conn, SimpleNamespace(), _plan_row(), _context()
    )

    assert env.moves == ["f1"]
    assert result["errors"] == 1
    assert result["files_moved"] == 1
    assert result["folders_trashed"] == 0
    assert env.dumpster_moves == []
    assert env.events_for("sat-1", GuardianAction.TRASH_FOLDER) == []
    assert env.events_for("sat-1", GuardianAction.SKIP) == []


def test_satellite_holds_files_root_file(env: _FakeDriveEnv) -> None:
    env.add_folder("sat-1", "root")
    env.add_file("f1", "sat-1")
    assert consolidator._satellite_holds_files(SimpleNamespace(), "sat-1") is True


def test_satellite_holds_files_deep_file(env: _FakeDriveEnv) -> None:
    env.add_folder("sat-1", "root")
    env.add_folder("sub-1", "sat-1")
    env.add_folder("sub-2", "sub-1")
    env.add_file("f2", "sub-2")
    assert consolidator._satellite_holds_files(SimpleNamespace(), "sat-1") is True


def test_satellite_holds_files_only_empty_folders(env: _FakeDriveEnv) -> None:
    env.add_folder("sat-1", "root")
    env.add_folder("sub-1", "sat-1")
    env.add_folder("sub-2", "sub-1")
    assert consolidator._satellite_holds_files(SimpleNamespace(), "sat-1") is False


@pytest.mark.parametrize("bad_folder", ["sat-1", "sub-1"])
def test_satellite_holds_files_listing_error_fails_closed(
    env: _FakeDriveEnv, bad_folder: str
) -> None:
    env.add_folder("sat-1", "root")
    env.add_folder("sub-1", "sat-1")
    env.fail_listings.add(bad_folder)
    assert consolidator._satellite_holds_files(SimpleNamespace(), "sat-1") is True
