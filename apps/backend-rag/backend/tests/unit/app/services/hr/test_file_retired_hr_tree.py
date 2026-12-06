"""The retired HR tree job (backend/scripts/file_retired_hr_tree.py, STAFF_CARD.md C13) with a fake
Drive and a fake pool. Synthetic ids only."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

import pytest

from backend.app.services.hr import hr_documents as hd
from backend.scripts import file_retired_hr_tree as job

FOLDER = hd.FOLDER_MIME
RET = "retiredRoot01"
A, B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
HR = "hrKaryawan01"


class Drive:
    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}
        self.writes: list[tuple[str, ...]] = []
        self.truncated: set[str] = set()
        self.lookups = 0
        self.on_lookup = None  # called with the lookup count, after it is counted
        self.on_trash = None  # called with the id just trashed
        self.on_meta = None  # called with the id about to be read
        self.fail_list = False

    def add(self, fid, parent, name, *, folder=False, tag=None, mime="application/pdf"):
        self.items[fid] = {
            "id": fid,
            "name": name,
            "mimeType": FOLDER if folder else mime,
            "parents": [parent] if parent else [],
            "trashed": False,
            "tag": tag,
        }

    async def get_file_metadata(self, file_id, **kw):
        if self.on_meta:
            self.on_meta(file_id)
        if file_id not in self.items:
            raise RuntimeError("404")
        return dict(self.items[file_id])

    async def list_folder_items(self, parent_id, limit=500):
        if self.fail_list:
            raise RuntimeError("drive down")
        kids = [i for i in self.items.values() if parent_id in i["parents"] and not i["trashed"]]
        return [dict(k) for k in kids], parent_id in self.truncated

    async def find_folders_by_app_property(self, key, value, strict=False):
        assert strict is True  # a person's folder is looked up strictly, never best effort
        self.lookups += 1
        if self.on_lookup:
            self.on_lookup(self.lookups)
        return [
            dict(i)
            for i in self.items.values()
            if i["mimeType"] == FOLDER and not i["trashed"] and i["tag"] == value
        ]

    async def move_file(self, file_id, from_parent_id, to_parent_id):
        self.writes.append(("move", file_id))
        self.items[file_id]["parents"] = [to_parent_id]
        return {}

    async def create_folder(self, *a, **kw):
        self.writes.append(("create", *map(str, a)))
        return {"id": "created"}

    async def trash_file(self, file_id):
        self.writes.append(("trash", file_id))
        self.items[file_id]["trashed"] = True
        if self.on_trash:
            self.on_trash(file_id)


class Conn:
    def __init__(self, pool) -> None:
        self.pool = pool

    async def fetchval(self, sql, *a):
        self.pool.events.append("job_lock")
        return self.pool.free

    async def execute(self, sql, *a):
        if sql.startswith("SET LOCAL lock_timeout"):
            self.pool.events.append("timeout")
        if "hr_docs_folder" in sql:
            self.pool.events.append(f"lock:{a[0]}")

    @asynccontextmanager
    async def transaction(self):
        yield


class Pool:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.free = True

    @asynccontextmanager
    async def acquire(self):
        yield Conn(self)


def world() -> Drive:
    d = Drive()
    d.add(RET, None, "OLD", folder=True)
    d.add("oldA", RET, "Member A", folder=True)
    d.add("oldDeep", "oldA", "Scans", folder=True)
    d.add("fPortrait", "oldA", "portrait.jpg", mime="image/jpeg")
    d.add("fPaper", "oldDeep", "paper.pdf")
    d.add("fProbe", RET, "probe.pdf")
    d.add("fLink", RET, "link", mime="application/vnd.google-apps.shortcut")
    d.add(HR, None, "KARYAWAN", folder=True)
    for m, name in ((A, "Person A"), (B, "Person B")):
        d.add(f"pf{m[0]}", HR, name, folder=True, tag=m)
        d.add(f"pf{m[0]}-01", f"pf{m[0]}", "01 Dokumen Pribadi", folder=True)
        d.add(f"pf{m[0]}-04", f"pf{m[0]}", "04 Lainnya", folder=True)
    return d


async def go(d, pool=None, *, moves=(), trashes=(), trash_tree=False, apply=False):
    lines: list[str] = []
    code = await job.run(
        pool or Pool(),
        d,
        retired=RET,
        moves=list(moves),
        trashes=list(trashes),
        trash_tree=trash_tree,
        apply=apply,
        out=lines.append,
    )
    return code, lines


@pytest.mark.asyncio
async def test_check_mode_lists_and_writes_nothing():
    d = world()
    code, lines = await go(d, moves=[("fPaper", A, "personal")])
    assert code == 0 and d.writes == []
    assert "live files: 4" in lines
    assert "fPaper application/pdf Member A/Scans paper.pdf" in lines
    assert any(
        ln.startswith("move fPaper paper.pdf : Member A/Scans -> Person A/01 Dokumen")
        for ln in lines
    )


@pytest.mark.asyncio
async def test_valid_move_keeps_the_id_and_changes_parents_under_the_member_lock():
    d, pool = world(), Pool()
    code, _ = await go(
        d, pool, moves=[("fPaper", A, "personal"), ("fPortrait", B, "other")], apply=True
    )
    assert code == 0
    assert d.items["fPaper"]["parents"] == ["pf1-01"]
    assert d.items["fPortrait"]["parents"] == ["pf2-04"]
    # the lock wait is bounded first, then the member lock is taken, for each member
    assert pool.events == ["job_lock", "timeout", f"lock:{A}", "timeout", f"lock:{B}"]


@pytest.mark.asyncio
async def test_second_run_is_busy_and_writes_nothing():
    d, pool = world(), Pool()
    pool.free = False
    code, lines = await go(d, pool, moves=[("fPaper", A, "personal")], apply=True)
    assert code == 1 and d.writes == [] and "failed: busy" in lines


def _bad_cases():
    return {
        "outside": ("fHr", A, "personal"),
        "folder": ("oldDeep", A, "personal"),
        "zero": ("fPaper", "33333333-3333-4333-8333-333333333333", "personal"),
        "section": ("fPaper", A, "nope"),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["outside", "folder", "zero", "section"])
async def test_refusals_write_nothing_even_with_a_valid_pair(case):
    d = world()
    d.add("fHr", HR, "elsewhere.pdf")
    code, lines = await go(d, moves=[("fProbe", A, "personal"), _bad_cases()[case]], apply=True)
    assert code == 1 and d.writes == []
    assert any(ln.startswith("problem:") for ln in lines)


@pytest.mark.asyncio
async def test_member_with_two_tagged_folders_is_refused():
    d = world()
    d.add("pfDup", HR, "Person A again", folder=True, tag=A)
    code, lines = await go(d, moves=[("fPaper", A, "personal")], apply=True)
    assert code == 1 and d.writes == [] and any("2 tagged folders" in ln for ln in lines)


@pytest.mark.asyncio
async def test_member_folder_inside_the_retired_tree_is_refused():
    d = world()
    d.items["pf1"]["parents"] = ["oldA"]
    code, lines = await go(d, moves=[("fPaper", A, "personal")], apply=True)
    assert code == 1 and d.writes == [] and any("inside the retired tree" in ln for ln in lines)


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["personal", "other"])
async def test_missing_or_double_subfolder_is_refused_not_created(missing):
    d = world()
    if missing == "personal":
        del d.items["pf1-01"]
    else:
        d.add("pf1-04b", "pf1", "04 Lainnya", folder=True)
    section = "personal" if missing == "personal" else "other"
    before = set(d.items)
    code, lines = await go(d, moves=[("fPaper", A, section)], apply=True)
    assert code == 1 and d.writes == [] and set(d.items) == before
    count, name = (0, "01 Dokumen Pribadi") if missing == "personal" else (2, "04 Lainnya")
    assert f"problem: move fPaper: member {A} has {count} folders {name}" in lines


@pytest.mark.asyncio
async def test_duplicate_file_refused_across_move_and_trash():
    d = world()
    code, lines = await go(d, moves=[("fPaper", A, "personal"), ("fPaper", B, "other")], apply=True)
    code2, _ = await go(d, moves=[("fPaper", A, "personal")], trashes=["fPaper"], apply=True)
    assert code == 1 and code2 == 1 and d.writes == []
    assert any("duplicate" in ln for ln in lines)


@pytest.mark.asyncio
async def test_trash_refuses_outside_and_trashes_inside_without_deleting():
    d = world()
    d.add("fHr", HR, "elsewhere.pdf")
    code, _ = await go(d, trashes=["fProbe", "fHr"], apply=True)
    assert code == 1 and d.writes == []
    code, _ = await go(d, trashes=["fProbe"], apply=True)
    assert code == 0 and d.writes == [("trash", "fProbe")] and d.items["fProbe"]["trashed"]


@pytest.mark.asyncio
async def test_trash_tree_refuses_while_a_live_file_remains():
    d = world()
    code, lines = await go(d, trashes=["fProbe"], trash_tree=True, apply=True)
    assert code == 1 and not d.items[RET]["trashed"]
    assert any(ln.startswith("refused:") for ln in lines)


@pytest.mark.asyncio
async def test_trash_tree_trashes_the_root_when_only_folders_remain():
    d = world()
    code, _ = await go(
        d,
        moves=[("fPaper", A, "personal"), ("fPortrait", B, "other")],
        trashes=["fProbe", "fLink"],
        trash_tree=True,
        apply=True,
    )
    assert code == 0 and d.items[RET]["trashed"] and ("trash", RET) in d.writes


@pytest.mark.asyncio
async def test_trash_tree_without_apply_writes_nothing():
    d = world()
    code, _ = await go(d, trash_tree=True)
    assert code == 0 and d.writes == []


@pytest.mark.asyncio
async def test_a_file_that_moved_since_the_walk_is_not_moved():
    d, pool = world(), Pool()
    orig = d.get_file_metadata

    async def late(fid, **kw):
        if fid == "fPaper":
            d.items["fPaper"]["parents"] = ["fProbeDir"]
        return await orig(fid, **kw)

    d.get_file_metadata = late  # type: ignore[method-assign]
    code, lines = await go(d, pool, moves=[("fPaper", A, "personal")], apply=True)
    assert code == 1 and d.writes == [] and any("moved since the walk" in ln for ln in lines)


@pytest.mark.asyncio
async def test_member_tag_moved_under_the_lock_is_not_filed_into_the_old_folder():
    d = world()

    def move_tag(n):
        if n == 2:  # the lookup made under the member lock
            d.items["pf1"]["tag"] = None
            d.add("pfNew", HR, "Person A new", folder=True, tag=A)

    d.on_lookup = move_tag
    code, lines = await go(d, moves=[("fPaper", A, "personal")], apply=True)
    assert code == 1 and d.writes == [] and d.items["fPaper"]["parents"] == ["oldDeep"]
    assert any("folder changed" in ln for ln in lines)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["reparented", "renamed", "trashed", "gone"])
async def test_destination_subfolder_changed_under_the_lock_is_not_filed_into(change):
    d = world()

    def hit(fid):
        if fid == "pf1-01":
            sub = d.items["pf1-01"]
            if change == "reparented":
                sub["parents"] = [HR]
            elif change == "renamed":
                sub["name"] = "something else"
            elif change == "trashed":
                sub["trashed"] = True
            else:
                sub["mimeType"] = "application/pdf"

    d.on_meta = hit
    code, lines = await go(d, moves=[("fPaper", A, "personal")], apply=True)
    assert code == 1 and d.writes == [] and d.items["fPaper"]["parents"] == ["oldDeep"]
    assert any("destination folder changed" in ln for ln in lines)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["moved", "trashed"])
async def test_trash_rereads_the_file_and_refuses_one_that_left_its_parent(change):
    d = world()

    def hit(fid):
        if fid == "fProbe":
            if change == "moved":
                d.items["fProbe"]["parents"] = [HR]
            else:
                d.items["fProbe"]["trashed"] = True

    d.on_meta = hit
    code, lines = await go(d, trashes=["fProbe"], apply=True)
    assert code == 1 and d.writes == []
    assert any("moved since the walk" in ln for ln in lines)


@pytest.mark.asyncio
async def test_a_file_landing_after_the_first_walk_stops_trash_tree():
    d = world()
    d.on_trash = lambda fid: d.add("fLate", RET, "late.pdf") if fid == "fLink" else None
    code, lines = await go(
        d,
        moves=[("fPaper", A, "personal"), ("fPortrait", B, "other")],
        trashes=["fProbe", "fLink"],
        trash_tree=True,
        apply=True,
    )
    assert code == 1 and not d.items[RET]["trashed"] and ("trash", RET) not in d.writes
    assert "refused: 1 live files remain in the retired tree" in lines


@pytest.mark.asyncio
async def test_a_drive_error_in_the_trash_tree_rewalk_is_named_not_db_error():
    d = world()

    def down(fid):
        d.fail_list = fid == "fLink"

    d.on_trash = down
    code, lines = await go(
        d,
        moves=[("fPaper", A, "personal"), ("fPortrait", B, "other")],
        trashes=["fProbe", "fLink"],
        trash_tree=True,
        apply=True,
    )
    assert code == 1 and not d.items[RET]["trashed"]
    assert "failed: the retired tree could not be re-walked" in lines
    assert "failed: db_error" not in lines


@pytest.mark.asyncio
async def test_a_truncated_walk_listing_refuses_everything():
    d = world()
    d.truncated = {"oldDeep"}
    code, lines = await go(d, moves=[("fPaper", A, "personal")], apply=True)
    assert code == 1 and d.writes == [] and "problem: a folder listing was truncated" in lines


@pytest.mark.asyncio
async def test_a_truncated_member_folder_listing_refuses_the_move():
    d = world()
    d.truncated = {"pf1"}
    code, lines = await go(d, moves=[("fPaper", A, "personal")], apply=True)
    assert (
        code == 1 and d.writes == [] and any(ln.startswith("problem: move fPaper") for ln in lines)
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("shape", ["instead", "beside"])
async def test_a_same_named_non_folder_makes_the_subfolder_lookup_refuse(shape):
    d = world()
    if shape == "instead":
        del d.items["pf1-01"]
    d.add("pf1-link", "pf1", "01 Dokumen Pribadi", mime="application/vnd.google-apps.shortcut")
    code, lines = await go(d, moves=[("fPaper", A, "personal")], apply=True)
    assert code == 1 and d.writes == []
    assert any(ln.startswith("problem: move fPaper") for ln in lines)


@pytest.mark.asyncio
async def test_drive_names_are_printed_without_control_characters():
    d = world()
    d.add("fEvil", RET, "x.pdf\nmoved FORGED\x1b[31m red")
    d.add("dEvil", RET, "dir\rname", folder=True)
    code, lines = await go(d)
    assert code == 0
    assert not any(ch in ln for ln in lines for ch in "\n\r\x1b")
    assert not any(ln.startswith("moved FORGED") for ln in lines)
    assert any("x.pdf moved FORGED [31m red" in ln for ln in lines)


def test_arguments():
    args = job.parse_args(["--retired", RET, "--move", "fPaper1234=memberX:other", "--trash-tree"])
    assert args.moves == [("fPaper1234", "memberX", "other")] and args.trash_tree
    for bad in (["--retired", "x"], ["--retired", RET, "--move", "nope"]):
        with pytest.raises(SystemExit):
            job.parse_args(bad)
