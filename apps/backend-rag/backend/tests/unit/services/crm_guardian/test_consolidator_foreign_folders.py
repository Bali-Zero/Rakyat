"""Consolidation leaves out a folder that is the main folder of another client.

The plan names a canonical folder and satellites. A folder that the clients table
gives to a different client is never moved, emptied or sent to the dumpster, by the
real run or the dry run. Synthetic ids only.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from backend.services.crm_guardian import consolidator
from backend.services.crm_guardian.base import (
    GuardianAction,
    GuardianConfig,
    GuardianEvent,
    GuardianRunContext,
)

FOLDER_MIME = "application/vnd.google-apps.folder"
CLIENT_ID = 9001
OTHER_CLIENT_ID = 9002
CANONICAL_ID = "canonical-1"
MISC_ID = "misc-1"


class _Env:
    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}
        self.events: list[GuardianEvent] = []
        self.moves: list[str] = []
        self.dumpster_moves: list[str] = []
        self.listed: list[str] = []
        self.resolved: list[str] = []
        self.executed: list[str] = []
        # folder id -> client id that has it as main folder (the clients table)
        self.owners: dict[str, int] = {}
        # per call of the ownership query: extra owners that appear from that call on
        self.owners_appearing_at: dict[int, dict[str, int]] = {}
        self.fetch_calls = 0
        self.conn = SimpleNamespace(fetch=self.fetch, fetchval=self.fetchval, execute=self.execute)

    async def fetch(self, sql: str, ids: list[str], client_id: int) -> list[dict]:
        self.fetch_calls += 1
        for call, extra in self.owners_appearing_at.items():
            if self.fetch_calls >= call:
                self.owners.update(extra)
        rows = []
        for folder_id, owner in self.owners.items():
            if folder_id not in ids:
                continue
            if "id <> $2" in sql and owner == client_id:
                continue
            rows.append({"google_drive_folder_id": folder_id})
        return rows

    async def fetchval(self, sql: str, *args: Any) -> str:
        return CANONICAL_ID

    async def execute(self, sql: str, *args: Any) -> None:
        self.executed.append(sql)

    def add_folder(self, folder_id: str) -> None:
        self.nodes[folder_id] = {
            "id": folder_id,
            "name": folder_id,
            "mimeType": FOLDER_MIME,
            "parents": ["root"],
        }

    def add_file(self, file_id: str, parent_id: str) -> None:
        self.nodes[file_id] = {
            "id": file_id,
            "name": f"{file_id}.pdf",
            "mimeType": "application/pdf",
            "parents": [parent_id],
        }

    def list_children(self, drive: Any, folder_id: str) -> list[dict]:
        self.listed.append(folder_id)
        return [dict(n) for n in self.nodes.values() if folder_id in n["parents"]]

    def move(self, drive: Any, file_id: str, new_parent: str, old_parent: str, name: Any = None):
        self.moves.append(file_id)
        self.nodes[file_id]["parents"] = [new_parent]
        return {}

    def to_dumpster(self, drive: Any, file_id: str, label: str | None = None) -> dict:
        self.dumpster_moves.append(file_id)
        return {}

    async def record_event(self, conn: Any, event: GuardianEvent) -> None:
        self.events.append(event)

    async def resolve_folder(self, conn, drive, name, parent_id, cached_id=None):
        self.resolved.append(name)
        return {"id": cached_id or MISC_ID, "name": name, "parents": [parent_id]}, False

    def skips(self) -> list[GuardianEvent]:
        return [e for e in self.events if e.action == GuardianAction.SKIP]


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> _Env:
    fake = _Env()
    monkeypatch.setattr(consolidator, "_drive_list_children", fake.list_children)
    monkeypatch.setattr(consolidator, "_drive_move", fake.move)
    monkeypatch.setattr(consolidator, "_drive_move_to_dumpster", fake.to_dumpster)
    monkeypatch.setattr(consolidator, "record_event", fake.record_event)
    monkeypatch.setattr(consolidator, "_guardian_resolve_folder", fake.resolve_folder)
    return fake


def _plan(*satellites: str, canonical: str | None = CANONICAL_ID) -> dict:
    return {
        "client_id": CLIENT_ID,
        "full_name": "Synthetic Person",
        "canonical_folder_id": canonical,
        "canonical_misc_folder_id": MISC_ID if canonical else None,
        "satellites": [{"id": s, "name": s, "parent_id": "root"} for s in satellites],
    }


def _ctx(dry: bool = False) -> GuardianRunContext:
    return GuardianRunContext(config=GuardianConfig(dry_run=dry))


def _sat(env: _Env, sat_id: str, file_id: str) -> None:
    env.add_folder(sat_id)
    env.add_file(file_id, sat_id)


async def _run(env: _Env, plan: dict, dry: bool = False) -> dict:
    return await consolidator.apply_consolidation_for_client(
        env.conn, SimpleNamespace(), plan, _ctx(dry)
    )


async def test_satellite_owned_by_another_client_is_left_alone(env: _Env) -> None:
    _sat(env, "sat-foreign", "f1")
    env.owners["sat-foreign"] = OTHER_CLIENT_ID

    result = await _run(env, _plan("sat-foreign"))

    assert env.moves == []
    assert env.dumpster_moves == []
    assert "sat-foreign" not in env.listed
    assert result["foreign_folders_skipped"] == 1
    [skip] = env.skips()
    assert skip.target_id == "sat-foreign"
    assert skip.status == "skipped"
    assert skip.notes == consolidator.FOREIGN_FOLDER_NOTES
    assert str(OTHER_CLIENT_ID) not in (skip.notes or "")


async def test_satellite_owned_by_the_same_client_is_still_consolidated(env: _Env) -> None:
    _sat(env, "sat-own", "f1")
    env.owners["sat-own"] = CLIENT_ID

    result = await _run(env, _plan("sat-own"))

    assert env.moves == ["f1"]
    assert env.dumpster_moves == ["sat-own"]
    assert result["foreign_folders_skipped"] == 0
    assert env.skips() == []


async def test_satellite_owned_by_nobody_is_still_consolidated(env: _Env) -> None:
    _sat(env, "sat-free", "f1")

    await _run(env, _plan("sat-free"))

    assert env.moves == ["f1"]
    assert env.dumpster_moves == ["sat-free"]
    assert env.skips() == []


async def test_only_the_free_satellite_of_a_mixed_plan_is_consolidated(env: _Env) -> None:
    _sat(env, "sat-foreign", "f1")
    _sat(env, "sat-free", "f2")
    env.owners["sat-foreign"] = OTHER_CLIENT_ID

    result = await _run(env, _plan("sat-foreign", "sat-free"))

    assert env.moves == ["f2"]
    assert env.dumpster_moves == ["sat-free"]
    assert [s.target_id for s in env.skips()] == ["sat-foreign"]
    assert result["files_moved"] == 1
    assert result["folders_trashed"] == 1


async def test_dry_run_takes_the_same_decision_and_calls_no_drive(env: _Env) -> None:
    _sat(env, "sat-foreign", "f1")
    _sat(env, "sat-free", "f2")
    env.owners["sat-foreign"] = OTHER_CLIENT_ID

    result = await _run(env, _plan("sat-foreign", "sat-free"), dry=True)

    assert env.moves == [] and env.dumpster_moves == [] and env.executed == []
    assert [s.target_id for s in env.skips()] == ["sat-foreign"]
    assert env.skips()[0].dry_run is True
    dry_files = [e.target_id for e in env.events if e.action == GuardianAction.MOVE_FILE]
    assert dry_files == ["f2"]
    assert result["foreign_folders_skipped"] == 1


@pytest.mark.parametrize("dry", [False, True])
async def test_canonical_owned_by_another_client_drops_the_whole_plan(env: _Env, dry: bool) -> None:
    _sat(env, "sat-free", "f1")
    env.owners[CANONICAL_ID] = OTHER_CLIENT_ID

    result = await _run(env, _plan("sat-free"), dry=dry)

    assert env.moves == [] and env.dumpster_moves == []
    assert env.listed == [] and env.resolved == [] and env.executed == []
    assert [e.action for e in env.events] == [GuardianAction.SKIP]
    assert env.events[0].target_id == CANONICAL_ID
    assert env.events[0].notes == consolidator.FOREIGN_CANONICAL_NOTES
    assert result["files_moved"] == 0


async def test_owner_that_appears_before_the_move_is_caught_by_the_second_check(env: _Env) -> None:
    _sat(env, "sat-late", "f1")
    _sat(env, "sat-free", "f2")
    # the first query sees nobody, the second one (right before the moves) sees an owner
    env.owners_appearing_at[2] = {"sat-late": OTHER_CLIENT_ID}

    result = await _run(env, _plan("sat-late", "sat-free"))

    assert env.fetch_calls == 2
    assert env.moves == ["f2"]
    assert env.dumpster_moves == ["sat-free"]
    assert [s.target_id for s in env.skips()] == ["sat-late"]
    assert result["foreign_folders_skipped"] == 1


async def test_dry_run_asks_the_ownership_question_once(env: _Env) -> None:
    _sat(env, "sat-free", "f1")

    await _run(env, _plan("sat-free"), dry=True)

    assert env.fetch_calls == 1


class _Provisioned:
    def __init__(self) -> None:
        self.calls: list[int] = []

    async def __call__(self, drive, client_id, full_name, parent_id, *, conn):
        self.calls.append(client_id)
        return {"root_id": CANONICAL_ID, "root_name": "n", "subfolders": {"04_Archive": MISC_ID}}


async def test_provisioning_path_skips_a_foreign_satellite_and_provisions_for_the_rest(
    env: _Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    provision = _Provisioned()
    monkeypatch.setattr(consolidator, "provision_canonical_folder", provision)
    _sat(env, "sat-foreign", "f1")
    _sat(env, "sat-free", "f2")
    env.owners["sat-foreign"] = OTHER_CLIENT_ID

    result = await consolidator.apply_provision_and_consolidate(
        env.conn, SimpleNamespace(), _plan("sat-foreign", "sat-free", canonical=None), _ctx()
    )

    assert provision.calls == [CLIENT_ID]
    assert env.moves == ["f2"]
    assert [s.target_id for s in env.skips()] == ["sat-foreign"]
    assert result["foreign_folders_skipped"] == 1


async def test_provisioning_path_with_only_foreign_satellites_creates_nothing(
    env: _Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    provision = _Provisioned()
    monkeypatch.setattr(consolidator, "provision_canonical_folder", provision)
    _sat(env, "sat-foreign", "f1")
    env.owners["sat-foreign"] = OTHER_CLIENT_ID

    result = await consolidator.apply_provision_and_consolidate(
        env.conn, SimpleNamespace(), _plan("sat-foreign", canonical=None), _ctx()
    )

    assert provision.calls == []
    assert env.moves == [] and env.executed == []
    assert result["foreign_folders_skipped"] == 1


async def test_provisioning_dry_run_with_only_foreign_satellites_records_only_the_skip(
    env: _Env,
) -> None:
    _sat(env, "sat-foreign", "f1")
    env.owners["sat-foreign"] = OTHER_CLIENT_ID

    await consolidator.apply_provision_and_consolidate(
        env.conn, SimpleNamespace(), _plan("sat-foreign", canonical=None), _ctx(dry=True)
    )

    assert [e.action for e in env.events] == [GuardianAction.SKIP]
