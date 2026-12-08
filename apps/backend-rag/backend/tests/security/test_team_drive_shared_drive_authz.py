"""Shared Drive items on /api/drive: trash, copy and metadata (owner decision 2026-12-08).

- Trash of a Shared Drive item: Board only (403 for anyone else, never 500).
  A member still trashes a My Drive item (#8767).
- Copy and metadata of a Shared Drive item: only when the caller's folder rules
  (those that name no context_folder, as in the listing) allow a folder the item
  sits in; the ancestors are read from Drive; unresolvable parents fail closed.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.app.routers.team_drive as team_drive
from backend.app.dependencies import get_current_user, get_database_pool

# A Shared Drive "D1": root -> Legal -> Client X -> file; root -> Finance -> other
TREE: dict[str, dict[str, Any]] = {
    "ROOT": {"id": "ROOT", "name": "Shared", "driveId": "ROOT"},
    "LEGAL": {"id": "LEGAL", "name": "Legal", "parents": ["ROOT"], "driveId": "ROOT"},
    "CLIENTX": {"id": "CLIENTX", "name": "Client X", "parents": ["LEGAL"], "driveId": "ROOT"},
    "IN": {"id": "IN", "name": "in.pdf", "parents": ["CLIENTX"], "driveId": "ROOT"},
    "FIN": {"id": "FIN", "name": "Finance", "parents": ["ROOT"], "driveId": "ROOT"},
    "OUT": {"id": "OUT", "name": "out.pdf", "parents": ["FIN"], "driveId": "ROOT"},
    "ORPHAN": {"id": "ORPHAN", "name": "o.pdf", "parents": ["GONE"], "driveId": "ROOT"},
    "MY": {"id": "MY", "name": "my.pdf", "parents": ["MYROOT"]},
    "DEEP": {"id": "DEEP", "name": "deep.pdf", "parents": ["D5"], "driveId": "ROOT"},
}
for _i in range(5, 0, -1):  # a chain D5 -> D4 -> ... -> D0 -> LEGAL, longer than the cap
    TREE[f"D{_i}"] = {
        "id": f"D{_i}",
        "name": f"Deep{_i}",
        "parents": [f"D{_i - 1}" if _i > 1 else "D0"],
        "driveId": "ROOT",
    }
TREE["D0"] = {"id": "D0", "name": "Deep0", "parents": ["X1"], "driveId": "ROOT"}
for _i in range(1, 8):
    TREE[f"X{_i}"] = {
        "id": f"X{_i}",
        "name": f"Mid{_i}",
        "parents": [f"X{_i + 1}" if _i < 7 else "LEGAL"],
        "driveId": "ROOT",
    }


class _Drive:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.scope_calls = 0
        self.delete_kwargs: dict[str, Any] = {}

    def is_configured(self) -> bool:
        return True

    async def get_item_scope(self, user_email: str, file_id: str) -> dict[str, Any]:
        self.scope_calls += 1
        if file_id not in TREE:
            raise RuntimeError("404")
        return dict(TREE[file_id])

    async def get_file_metadata(self, user_email: str, file_id: str) -> dict[str, Any]:
        self.calls.append("metadata")
        return {"id": file_id, "name": "n", "type": "file", "mimeType": "application/pdf"}

    async def copy_file(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append("copy")
        return {"id": "C1", "name": "c", "type": "file", "mimeType": "application/pdf"}

    async def delete_file(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append("trash" if not kwargs.get("permanent") else "delete")
        self.delete_kwargs = kwargs
        return {}


async def _noop(*_a: Any, **_k: Any) -> None:
    return None


@pytest.fixture
def harness(monkeypatch):
    drive = _Drive()
    state: dict[str, Any] = {
        "user": {"email": "member@example.com", "role": "Consultant"},
        "board": False,
        "allowed": (["Legal"], False),
    }

    async def _is_board(_e: str, _p: Any) -> bool:
        return state["board"]

    async def _allowed(_e: str, _p: Any, context_folder: str | None = None):
        assert context_folder is None  # the context rules stay inactive
        return state["allowed"]

    monkeypatch.setattr(team_drive, "check_is_board", _is_board)
    monkeypatch.setattr(team_drive, "is_super_admin", lambda _u: False)
    monkeypatch.setattr(team_drive, "get_user_allowed_folders", _allowed)
    monkeypatch.setattr(team_drive, "invalidate_cache", _noop)
    app = FastAPI()
    app.include_router(team_drive.router)
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    app.dependency_overrides[get_database_pool] = lambda: object()
    app.dependency_overrides[team_drive.get_drive] = lambda: drive
    return TestClient(app), drive, state


# --- trash -----------------------------------------------------------------


def test_board_trash_on_a_shared_drive_item_carries_the_flag(harness) -> None:
    client, drive, state = harness
    state["board"] = True
    assert client.delete("/api/drive/files/IN").status_code == 200
    assert drive.calls == ["trash"]
    assert drive.delete_kwargs["shared_drive"] is True


def test_member_trash_on_a_shared_drive_item_is_403_not_500(harness) -> None:
    client, drive, _ = harness
    r = client.delete("/api/drive/files/IN")
    assert r.status_code == 403
    assert "Board" in r.json()["detail"]
    assert drive.calls == []


def test_member_trash_on_a_my_drive_item_is_unchanged(harness) -> None:
    client, drive, _ = harness
    assert client.delete("/api/drive/files/MY").status_code == 200
    assert drive.calls == ["trash"]
    assert drive.delete_kwargs["shared_drive"] is False


def test_member_trash_with_an_unreadable_location_fails_closed(harness) -> None:
    client, drive, _ = harness
    assert client.delete("/api/drive/files/NOPE").status_code == 403
    assert drive.calls == []


# --- copy and metadata -----------------------------------------------------


def test_member_inside_an_allowed_folder_copies_and_reads(harness) -> None:
    client, drive, _ = harness
    assert client.get("/api/drive/files/IN").status_code == 200
    assert client.post("/api/drive/files/IN/copy", json={}).status_code == 200
    assert drive.calls == ["metadata", "copy"]


def test_member_outside_the_allowed_folders_is_403(harness) -> None:
    client, drive, _ = harness
    assert client.get("/api/drive/files/OUT").status_code == 403
    assert client.post("/api/drive/files/OUT/copy", json={}).status_code == 403
    assert drive.calls == []


def test_unresolvable_parents_fail_closed(harness) -> None:
    client, drive, _ = harness
    assert client.get("/api/drive/files/ORPHAN").status_code == 403
    assert client.post("/api/drive/files/ORPHAN/copy", json={}).status_code == 403
    assert client.get("/api/drive/files/NOPE").status_code == 403
    assert drive.calls == []


def test_the_parent_walk_is_capped(harness) -> None:
    client, drive, _ = harness
    # LEGAL is allowed but sits 9 ancestors above DEEP: past the cap, refused.
    assert client.get("/api/drive/files/DEEP").status_code == 403
    assert drive.scope_calls == 1 + team_drive.MAX_PARENT_WALK


def test_a_my_drive_item_is_not_folder_checked(harness) -> None:
    client, drive, _ = harness
    assert client.get("/api/drive/files/MY").status_code == 200
    assert client.post("/api/drive/files/MY/copy", json={}).status_code == 200


def test_admin_and_wildcard_bypass_without_a_drive_lookup(harness) -> None:
    client, drive, state = harness
    state["user"] = {"email": "a@example.com", "role": "admin"}
    assert client.get("/api/drive/files/OUT").status_code == 200
    state["user"] = {"email": "w@example.com", "role": "Consultant"}
    state["allowed"] = (["*"], True)
    assert client.post("/api/drive/files/OUT/copy", json={}).status_code == 200
    assert drive.scope_calls == 0


def test_copy_into_a_parent_still_needs_the_wildcard(harness) -> None:
    client, drive, _ = harness
    r = client.post("/api/drive/files/IN/copy", json={"parent_id": "LEGAL"})
    assert r.status_code == 403
    assert drive.calls == []
