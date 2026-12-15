"""be-crm-h38: durable bounded list of Drive files skipped after a permanent 403."""

import json
from typing import Any
from unittest.mock import AsyncMock

import pytest

from backend.services.crm.drive_poll_forbidden import (
    FORBIDDEN_KEY,
    MAX_ENTRIES,
    merge_forbidden,
    read_forbidden_files,
    record_forbidden_file,
)

T1 = "2026-12-16T10:00:00+00:00"
T2 = "2026-12-16T10:05:00+00:00"


def _merge(entries: list[dict[str, Any]], file_id: str, now_iso: str, **kwargs: Any):
    return merge_forbidden(
        entries,
        file_id=file_id,
        folder_id=kwargs.pop("folder_id", "zz-folder"),
        client_id=kwargs.pop("client_id", 42),
        reason=kwargs.pop("reason", "forbidden"),
        now_iso=now_iso,
        **kwargs,
    )


def test_merge_new_file_appends_entry():
    state = _merge([], "zz-file-1", T1)
    assert state == {
        "files": [
            {
                "file_id": "zz-file-1",
                "folder_id": "zz-folder",
                "client_id": 42,
                "reason": "forbidden",
                "first_seen": T1,
                "last_seen": T1,
                "times": 1,
            }
        ],
        "dropped": 0,
    }


def test_merge_same_file_twice_keeps_one_entry_and_updates_times_and_last_seen():
    first = _merge([], "zz-file-1", T1)
    second = _merge(
        first["files"],
        "zz-file-1",
        T2,
        reason="insufficientFilePermissions",
        dropped=first["dropped"],
    )
    assert second["dropped"] == 0
    assert len(second["files"]) == 1
    entry = second["files"][0]
    assert entry["file_id"] == "zz-file-1"
    assert entry["first_seen"] == T1
    assert entry["last_seen"] == T2
    assert entry["times"] == 2
    assert entry["reason"] == "insufficientFilePermissions"


def test_merge_two_files_keeps_two_entries():
    first = _merge([], "zz-file-1", T1)
    second = _merge(first["files"], "zz-file-2", T2)
    assert {e["file_id"] for e in second["files"]} == {"zz-file-1", "zz-file-2"}
    assert second["dropped"] == 0


def test_merge_201_files_keeps_newest_200_and_counts_dropped():
    entries: list[dict[str, Any]] = []
    dropped = 0
    for i in range(MAX_ENTRIES + 1):
        state = _merge(
            entries,
            f"zz-file-{i:03d}",
            f"2026-12-16T10:{i // 60:02d}:{i % 60:02d}+00:00",
            dropped=dropped,
        )
        entries = state["files"]
        dropped = state["dropped"]
    assert len(entries) == MAX_ENTRIES
    assert dropped == 1
    ids = {e["file_id"] for e in entries}
    assert "zz-file-000" not in ids
    assert "zz-file-200" in ids


def test_merge_known_file_at_cap_never_changes_dropped():
    entries = [
        {
            "file_id": f"zz-file-{i:03d}",
            "folder_id": "zz-folder",
            "client_id": 42,
            "reason": "forbidden",
            "first_seen": T1,
            "last_seen": f"2026-12-16T10:00:{i:02d}+00:00",
            "times": 1,
        }
        for i in range(MAX_ENTRIES)
    ]
    state = _merge(entries, "zz-file-000", T2, dropped=3)
    assert len(state["files"]) == MAX_ENTRIES
    assert state["dropped"] == 3
    known = next(e for e in state["files"] if e["file_id"] == "zz-file-000")
    assert known["times"] == 2
    assert known["last_seen"] == T2


def test_merge_does_not_mutate_input_entries():
    first = _merge([], "zz-file-1", T1)
    snapshot = json.loads(json.dumps(first["files"]))
    _merge(first["files"], "zz-file-1", T2)
    assert first["files"] == snapshot


class _Tx:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    async def __aenter__(self) -> "_Tx":
        self.events.append("tx_enter")
        return self

    async def __aexit__(self, *_args: Any) -> bool:
        self.events.append("tx_exit")
        return False


@pytest.mark.asyncio
@pytest.mark.parametrize("stored", [None, "[]", "not json", "{}", '{"files": "bad"}'])
async def test_record_forbidden_file_runs_upsert_and_locked_merge_in_transaction(stored):
    events: list[str] = []
    writes: list[tuple[str, str]] = []

    async def execute(sql, *args):
        events.append(f"execute:{sql.split()[0]}")
        if "INSERT INTO system_settings" in sql:
            assert "ON CONFLICT (key) DO NOTHING" in sql
            assert args == (FORBIDDEN_KEY,)
        elif "UPDATE system_settings SET value = $2" in sql:
            assert args[0] == FORBIDDEN_KEY
            writes.append((args[0], args[1]))
        else:
            raise AssertionError(sql)

    async def fetchval(sql, *args):
        events.append("fetchval")
        assert "SELECT value FROM system_settings WHERE key = $1 FOR UPDATE" in sql
        assert args == (FORBIDDEN_KEY,)
        return stored

    conn = AsyncMock()
    conn.transaction = lambda: _Tx(events)
    conn.execute.side_effect = execute
    conn.fetchval.side_effect = fetchval

    await record_forbidden_file(
        conn,
        file_id="zz-file-1",
        folder_id="zz-folder",
        client_id=42,
        reason="forbidden",
    )

    assert events == ["tx_enter", "execute:INSERT", "fetchval", "execute:UPDATE", "tx_exit"]
    assert len(writes) == 1
    state = json.loads(writes[0][1])
    assert state["dropped"] == 0
    assert [e["file_id"] for e in state["files"]] == ["zz-file-1"]


@pytest.mark.asyncio
async def test_read_forbidden_files_returns_stored_state_newest_first():
    stored = {
        "files": [
            {
                "file_id": "zz-old",
                "folder_id": "zz-folder",
                "client_id": 42,
                "reason": "forbidden",
                "first_seen": T1,
                "last_seen": T1,
                "times": 1,
            },
            {
                "file_id": "zz-new",
                "folder_id": "zz-folder",
                "client_id": 42,
                "reason": "forbidden",
                "first_seen": T1,
                "last_seen": T2,
                "times": 1,
            },
        ],
        "dropped": 4,
    }
    conn = AsyncMock()
    conn.fetchval.return_value = json.dumps(stored)
    state = await read_forbidden_files(conn)
    assert state["dropped"] == 4
    assert [e["file_id"] for e in state["files"]] == ["zz-new", "zz-old"]


@pytest.mark.asyncio
@pytest.mark.parametrize("raw", [None, "[]", "not json", '{"files": [], "dropped": -1}'])
async def test_read_forbidden_files_wrong_shape_counts_as_empty(raw):
    conn = AsyncMock()
    conn.fetchval.return_value = raw
    assert await read_forbidden_files(conn) == {"files": [], "dropped": 0}
