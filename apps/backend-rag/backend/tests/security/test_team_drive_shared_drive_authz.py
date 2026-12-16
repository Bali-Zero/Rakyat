"""Shared Drive items on /api/drive: trash, copy and metadata (owner decision 2026-12-08).

- Trash of a Shared Drive item: Board only (403 for anyone else, never 500). A
  member still trashes a My Drive item (#8767).
- Copy and metadata of a Shared Drive item: a caller who is not exempt reaches an
  item only if the listing would show them the path to it, level by level and
  top-down, under today's rules (get_user_allowed_folders with no context_folder).
  Exempt: the admin role, a wildcard rule and the Board. The rules are read for
  real here, through a fake pool, and fail closed.
- Whether the rules themselves are too wide is the owner's open row of 2026-12-05.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.app.routers.team_drive as team_drive
from backend.app.dependencies import get_current_user, get_database_pool

FOLDER = "application/vnd.google-apps.folder"
PDF = "application/pdf"


def _node(id_: str, name: str, parent: str | None, mime: str = FOLDER) -> dict[str, Any]:
    node: dict[str, Any] = {"id": id_, "name": name, "mimeType": mime, "driveId": "SD"}
    if parent:
        node["parents"] = [parent]
    return node


def _tree() -> dict[str, dict[str, Any]]:
    nodes = [
        _node("SD", "Shared Drive Root", None),
        _node("LEGAL", "Legal", "SD"),
        _node("CLIENTA", "Legal Client A", "LEGAL"),
        _node("LEGAL_FILE", "in.pdf", "CLIENTA", PDF),
        # the listing hides this inner folder by name (it matches no rule), so its files too
        _node("CLIENTB", "Client B", "LEGAL"),
        _node("CLIENTB_FILE", "b.pdf", "CLIENTB", PDF),
        _node("FIN", "Finance", "SD"),
        # inner names that collide with SHARED_FOLDERS under a department the caller cannot see
        _node("FIN_TPL", "Templates", "FIN"),
        _node("FIN_FILE", "payroll.xlsx", "FIN_TPL", PDF),
        _node("HR", "HR", "SD"),
        _node("HR_LEGAL", "Legal Agreements", "HR"),
        _node("HR_FILE", "contract.pdf", "HR_LEGAL", PDF),
        _node("ROOT_FILE", "readme.pdf", "SD", PDF),
        _node("BOARDDIR", "BOARD", "SD"),
        _node("BOARD_FILE", "minutes.pdf", "BOARDDIR", PDF),
        {"id": "MY", "name": "my.pdf", "mimeType": PDF, "parents": ["MYROOT"]},
        {"id": "ORPHAN", "name": "o.pdf", "mimeType": PDF, "driveId": "SD", "parents": ["GONE"]},
        {"id": "LOOSE", "name": "l.pdf", "mimeType": PDF, "driveId": "SD"},
    ]
    tree = {n["id"]: n for n in nodes}
    parent = "LEGAL"
    for i in range(1, 12):  # a chain of folders, all allowed by name, under Legal
        tree[f"N{i}"] = _node(f"N{i}", "Legal", parent)
        parent = f"N{i}"
    # MAX_PARENT_WALK ancestors are read, the Shared Drive root included: a file under
    # 11 folders (LEGAL and N1..N10) is reachable, one under 12 is not
    tree["AT_CAP"] = _node("AT_CAP", "f.pdf", "N10", PDF)
    tree["PAST_CAP"] = _node("PAST_CAP", "f.pdf", "N11", PDF)
    # Drive metadata that lacks a mimeType (absent or empty) on an item under an allowed chain
    for id_, mime in (("NOMIME", None), ("EMPTYMIME", "")):
        tree[id_] = _node(id_, "Legal", "CLIENTA", PDF)
        if mime is None:
            del tree[id_]["mimeType"]
        else:
            tree[id_]["mimeType"] = mime
    return tree


class _Conn:
    def __init__(self, db: _Db) -> None:
        self.db = db

    async def fetchrow(self, _query: str, *_args: Any) -> dict[str, Any] | None:
        if self.db.fail:
            raise RuntimeError("database unavailable")
        return self.db.user

    async def fetch(self, _query: str, *args: Any) -> list[dict[str, Any]]:
        if self.db.fail:
            raise RuntimeError("database unavailable")
        assert args[2] is None  # the context_folder rules stay inactive
        return self.db.rules


class _Acquire:
    def __init__(self, db: _Db) -> None:
        self.db = db

    async def __aenter__(self) -> _Conn:
        return _Conn(self.db)

    async def __aexit__(self, *_exc: Any) -> None:
        return None


class _Db:
    """A fake pool: the real get_user_allowed_folders runs against it."""

    def __init__(self) -> None:
        self.fail = False
        self.user: dict[str, Any] | None = {
            "department": "setup",
            "full_name": "Member Example",
            "role_name": "Setup",
            "can_see_all": False,
        }
        # a department rule and the seeded role '*' rule (BALI ZERO)
        self.rules: list[dict[str, Any]] = [
            {"allowed_folders": ["Legal"], "priority": 10},
            {"allowed_folders": ["BALI ZERO"], "priority": 1},
        ]

    def acquire(self) -> _Acquire:
        return _Acquire(self)


class _Drive:
    def __init__(self, tree: dict[str, dict[str, Any]]) -> None:
        self.tree = tree
        self.calls: list[str] = []
        self.scope_calls = 0
        self.shared_drive_flag: list[bool] = []
        self.delete_kwargs: dict[str, Any] = {}

    def is_configured(self) -> bool:
        return True

    async def get_item_scope(self, user_email: str, file_id: str) -> dict[str, Any]:
        self.scope_calls += 1
        if file_id not in self.tree:
            raise RuntimeError("404")
        return dict(self.tree[file_id])

    async def get_file_metadata(
        self, user_email: str, file_id: str, shared_drive: bool = False
    ) -> dict[str, Any]:
        self.calls.append("metadata")
        self.shared_drive_flag.append(shared_drive)
        return {"id": file_id, "name": "n", "type": "file", "mimeType": PDF}

    async def copy_file(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append("copy")
        self.shared_drive_flag.append(kwargs.get("shared_drive"))
        return {"id": "C1", "name": "c", "type": "file", "mimeType": PDF}

    async def delete_file(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append("delete" if kwargs.get("permanent") else "trash")
        self.delete_kwargs = kwargs
        return {}


async def _noop(*_a: Any, **_k: Any) -> None:
    return None


@pytest.fixture
def harness(monkeypatch):
    drive = _Drive(_tree())
    db = _Db()
    state: dict[str, Any] = {
        "user": {"email": "member@example.com", "role": "Consultant"},
        "board": False,
        "super": False,
    }

    async def _is_board(_e: str, _p: Any) -> bool:
        return state["board"]

    monkeypatch.setattr(team_drive, "check_is_board", _is_board)
    monkeypatch.setattr(team_drive, "is_super_admin", lambda _u: state["super"])
    monkeypatch.setattr(team_drive, "invalidate_cache", _noop)
    app = FastAPI()
    app.include_router(team_drive.router)
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    app.dependency_overrides[get_database_pool] = lambda: db
    app.dependency_overrides[team_drive.get_drive] = lambda: drive
    return TestClient(app), drive, state, db


GET = "/api/drive/files/{}"
COPY = "/api/drive/files/{}/copy"


def _reach(client: TestClient, kind: str, item: str) -> int:
    if kind == "get":
        return client.get(GET.format(item)).status_code
    return client.post(COPY.format(item), json={}).status_code


# --- trash -----------------------------------------------------------------


def test_board_trash_on_a_shared_drive_item_carries_the_flag(harness) -> None:
    client, drive, state, _ = harness
    state["board"] = True
    assert client.delete("/api/drive/files/LEGAL_FILE").status_code == 200
    assert drive.calls == ["trash"]
    assert drive.delete_kwargs["shared_drive"] is True


def test_super_admin_trash_on_a_shared_drive_item_is_allowed(harness) -> None:
    client, drive, state, _ = harness
    state["super"] = True
    assert client.delete("/api/drive/files/FIN_FILE").status_code == 200
    assert drive.delete_kwargs["shared_drive"] is True


def test_member_trash_on_a_shared_drive_item_is_403_not_500(harness) -> None:
    client, drive, _, _ = harness
    r = client.delete("/api/drive/files/LEGAL_FILE")
    assert r.status_code == 403
    assert "Board" in r.json()["detail"]
    assert drive.calls == []


def test_admin_role_that_is_not_board_cannot_trash_on_a_shared_drive(harness) -> None:
    client, drive, state, _ = harness
    state["user"] = {"email": "a@example.com", "role": "admin"}
    assert client.delete("/api/drive/files/LEGAL_FILE").status_code == 403
    assert drive.calls == []


def test_member_trash_on_a_my_drive_item_is_unchanged(harness) -> None:
    client, drive, _, _ = harness
    assert client.delete("/api/drive/files/MY").status_code == 200
    assert drive.calls == ["trash"]
    assert drive.delete_kwargs["shared_drive"] is False


def test_member_trash_with_an_unreadable_location_fails_closed(harness) -> None:
    client, drive, _, _ = harness
    assert client.delete("/api/drive/files/NOPE").status_code == 403
    assert drive.calls == []


# --- copy and metadata: the listing's visibility, top-down -------------------


@pytest.mark.parametrize("kind", ["get", "copy"])
@pytest.mark.parametrize("item", ["LEGAL_FILE", "ROOT_FILE", "CLIENTA", "LEGAL", "AT_CAP"])
def test_what_the_listing_would_show_is_reachable(harness, kind, item) -> None:
    client, drive, _, _ = harness
    assert _reach(client, kind, item) == 200
    assert drive.shared_drive_flag == [True]


@pytest.mark.parametrize("kind", ["get", "copy"])
@pytest.mark.parametrize("item", ["NOMIME", "EMPTYMIME"])
def test_an_item_without_a_mime_type_fails_closed(harness, kind, item) -> None:
    # Its own name is "Legal" (allowed) under an allowed chain; with no mimeType we cannot
    # tell a file from a folder, so it is not assumed a file: 403, no Drive operation.
    client, drive, _, _ = harness
    assert _reach(client, kind, item) == 403
    assert drive.calls == []


@pytest.mark.parametrize("kind", ["get", "copy"])
@pytest.mark.parametrize(
    "item", ["FIN_FILE", "FIN", "HR_FILE", "HR", "CLIENTB", "CLIENTB_FILE", "PAST_CAP"]
)
def test_what_the_listing_would_hide_is_403(harness, kind, item) -> None:
    # FIN_FILE: "Templates" (a SHARED_FOLDERS name) under the hidden Finance;
    # HR_FILE: "Legal Agreements" under the hidden HR; an inner name never
    # overrides an enclosing folder the listing hides. FIN and HR: the item
    # is itself a folder on the chain. CLIENTB: the listing hides an inner folder
    # whose name matches no rule, at every level. PAST_CAP: more than 12 hops.
    client, drive, _, _ = harness
    assert _reach(client, kind, item) == 403
    assert drive.calls == []


def test_the_shared_drive_root_is_answered_as_the_listing_answers_it(harness) -> None:
    client, drive, _, _ = harness
    # The listing never filters the root and lists its children; nothing hides it.
    assert client.get(GET.format("SD")).status_code == 200


@pytest.mark.parametrize("kind", ["get", "copy"])
@pytest.mark.parametrize("item", ["ORPHAN", "LOOSE", "NOPE"])
def test_unresolvable_parents_fail_closed(harness, kind, item) -> None:
    client, drive, _, _ = harness
    assert _reach(client, kind, item) == 403
    assert drive.calls == []


def test_the_walk_is_bounded(harness) -> None:
    client, drive, _, _ = harness
    assert client.get(GET.format("PAST_CAP")).status_code == 403
    assert drive.scope_calls == 1 + team_drive.MAX_PARENT_WALK


def test_a_name_the_rules_allow_for_everyone_is_reachable_as_listed(harness) -> None:
    # SHARED_FOLDERS (BOARD, ...) are visible to every member in the listing, so
    # reachable here too: the width of the rules is the owner's row of 2026-12-05.
    client, _, _, _ = harness
    assert client.get(GET.format("BOARD_FILE")).status_code == 200


def test_a_my_drive_item_is_left_as_it_was_and_carries_no_flag(harness) -> None:
    client, drive, _, _ = harness
    assert client.get(GET.format("MY")).status_code == 200
    assert client.post(COPY.format("MY"), json={}).status_code == 200
    assert drive.shared_drive_flag == [False, False]


# --- the rules are read strictly ---------------------------------------------


def test_a_database_error_fails_closed_with_503(harness) -> None:
    client, drive, _, db = harness
    db.fail = True
    assert client.get(GET.format("LEGAL_FILE")).status_code == 503
    assert client.post(COPY.format("ROOT_FILE"), json={}).status_code == 503
    assert drive.calls == [] and drive.scope_calls == 0


def test_an_unknown_user_fails_closed_with_403(harness) -> None:
    client, drive, _, db = harness
    db.user = None
    assert client.get(GET.format("BOARD_FILE")).status_code == 403
    assert client.post(COPY.format("BOARD_FILE"), json={}).status_code == 403
    assert drive.calls == [] and drive.scope_calls == 0


def test_the_listing_keeps_its_shared_folders_fallback() -> None:
    import asyncio

    db = _Db()
    db.fail = True
    allowed, can_see_all = asyncio.run(team_drive.get_user_allowed_folders("m@example.com", db))
    assert allowed == team_drive.SHARED_FOLDERS and can_see_all is False


# --- exemptions: one predicate for the whole router --------------------------


@pytest.mark.parametrize("kind", ["get", "copy"])
def test_admin_role_is_exempt_without_a_drive_lookup(harness, kind) -> None:
    client, drive, state, _ = harness
    state["user"] = {"email": "a@example.com", "role": "admin"}
    assert _reach(client, kind, "FIN_FILE") == 200
    assert drive.scope_calls == 0 and drive.shared_drive_flag == [True]


@pytest.mark.parametrize("kind", ["get", "copy"])
def test_a_wildcard_rule_is_exempt(harness, kind) -> None:
    client, drive, _, db = harness
    db.rules = [{"allowed_folders": ["*"], "priority": 99}]
    assert _reach(client, kind, "FIN_FILE") == 200
    assert drive.scope_calls == 0


@pytest.mark.parametrize("kind", ["get", "copy"])
@pytest.mark.parametrize("who", ["board", "super"])
def test_the_board_reads_and_copies_what_it_may_trash(harness, kind, who) -> None:
    client, drive, state, db = harness
    state[who] = True
    db.user = None  # no rule lookup at all for the Board
    assert _reach(client, kind, "FIN_FILE") == 200
    assert drive.scope_calls == 0 and drive.shared_drive_flag == [True]


def test_copy_into_a_parent_still_needs_the_wildcard(harness) -> None:
    client, drive, _, _ = harness
    r = client.post(COPY.format("LEGAL_FILE"), json={"parent_id": "LEGAL"})
    assert r.status_code == 403
    assert drive.calls == []
