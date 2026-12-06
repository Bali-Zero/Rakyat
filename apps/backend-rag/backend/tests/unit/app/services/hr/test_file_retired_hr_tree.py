"""The retired HR tree job (backend/scripts/file_retired_hr_tree.py, STAFF_CARD.md C13) with a fake
Drive and a fake pool. Synthetic ids only."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import MagicMock

import pytest

from backend.app.services.hr import hr_documents as hd
from backend.scripts import file_retired_hr_tree as job

FOLDER = hd.FOLDER_MIME
SHORTCUT = "application/vnd.google-apps.shortcut"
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
        self.shortcut_calls: list[str] = []
        self.fail_shortcuts = False
        self.fail_trash: set[str] = set()

    def add(
        self, fid, parent, name, *, folder=False, tag=None, mime="application/pdf", target=None
    ):
        self.items[fid] = {
            "id": fid,
            "name": name,
            "mimeType": FOLDER if folder else mime,
            "parents": [parent] if parent else [],
            "trashed": False,
            "tag": tag,
            "target": target,
        }

    async def get_file_metadata(self, file_id, **kw):
        if self.on_meta:
            self.on_meta(file_id)
        if file_id not in self.items:
            raise RuntimeError("404")
        meta = dict(self.items[file_id])
        if kw.get("app_properties"):
            meta["appProperties"] = {hd.MEMBER_PROP: meta["tag"]} if meta["tag"] else {}
        return meta

    async def find_shortcuts_to(self, target_id, strict=False):
        assert strict is True  # a part of the list is a failure, never a result
        self.shortcut_calls.append(target_id)
        if self.fail_shortcuts:
            raise RuntimeError("drive down")
        return [
            {"id": i["id"], "name": i["name"], "parents": list(i["parents"])}
            for i in self.items.values()
            if i["mimeType"] == SHORTCUT and i["target"] == target_id and not i["trashed"]
        ]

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
        if file_id in self.fail_trash:
            raise RuntimeError("drive refused")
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
    d.add("exDir", HR, "_EX", folder=True)
    d.add("pfX", "exDir", "Former Person", folder=True)  # untagged: a former employee
    d.add("pfX-01", "pfX", "01 Dokumen Pribadi", folder=True)
    d.add("pfX-04", "pfX", "04 Lainnya", folder=True)
    for m, name in ((A, "Person A"), (B, "Person B")):
        d.add(f"pf{m[0]}", HR, name, folder=True, tag=m)
        d.add(f"pf{m[0]}-01", f"pf{m[0]}", "01 Dokumen Pribadi", folder=True)
        d.add(f"pf{m[0]}-04", f"pf{m[0]}", "04 Lainnya", folder=True)
    return d


@pytest.fixture(autouse=True)
def _hr_root(monkeypatch):
    monkeypatch.setattr(hd.settings, "hr_documents_drive_root_id", HR)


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


FX = "folder:pfX"


@pytest.mark.asyncio
async def test_folder_form_files_into_an_untagged_person_folder_without_a_member_lock():
    d, pool = world(), Pool()
    code, lines = await go(d, pool, moves=[("fPaper", FX, "personal")], apply=True)
    assert code == 0 and "moved fPaper" in lines
    assert d.items["fPaper"]["parents"] == ["pfX-01"] and d.writes == [("move", "fPaper")]
    assert pool.events == ["job_lock"]  # no member, so no lock: only the job lock
    code, lines = await go(d, moves=[("fPortrait", FX, "other")])
    assert code == 0 and any("-> Former Person/04 Lainnya" in ln for ln in lines)


def _refuse_cases(d):
    d.items["pfTag"] = {**d.items["pfX"], "id": "pfTag", "tag": A}
    d.add("outDir", None, "Elsewhere", folder=True)
    d.add("pfOut", "outDir", "Outside", folder=True)
    d.add("pfOut-01", "pfOut", "01 Dokumen Pribadi", folder=True)
    d.add("pfIn", "oldA", "Inside", folder=True)
    d.add("pfIn-01", "pfIn", "01 Dokumen Pribadi", folder=True)
    d.add("pfTrash", "exDir", "Gone", folder=True)
    d.items["pfTrash"]["trashed"] = True
    d.add("pfFile", "exDir", "not a folder.pdf")
    return {
        "tagged": "folder:pfTag",
        "outside": "folder:pfOut",
        "inside": "folder:pfIn",
        "root": f"folder:{RET}",
        "hrroot": f"folder:{HR}",
        "trashed": "folder:pfTrash",
        "notfolder": "folder:pfFile",
        "unknown": "folder:pfNone",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case", ["tagged", "outside", "inside", "root", "hrroot", "trashed", "notfolder", "unknown"]
)
async def test_folder_form_refusals_write_nothing_even_with_a_valid_pair(case):
    d = world()
    member = _refuse_cases(d)[case]
    code, lines = await go(d, moves=[("fProbe", FX, "personal"), ("fPaper", member, "personal")])
    assert code == 1 and d.writes == []
    assert any(ln.startswith("problem: move fPaper: person folder") for ln in lines)
    if case == "tagged":
        assert any("is tagged: name its member" in ln for ln in lines)
    code, _ = await go(
        d, moves=[("fProbe", FX, "personal"), ("fPaper", member, "personal")], apply=True
    )
    assert code == 1 and d.writes == []


@pytest.mark.asyncio
@pytest.mark.parametrize("root", ["", "   "])
async def test_folder_form_needs_the_hr_root_configured(monkeypatch, root):
    monkeypatch.setattr(hd.settings, "hr_documents_drive_root_id", root)
    d = world()
    code, lines = await go(d, moves=[("fPaper", FX, "personal")], apply=True)
    assert code == 1 and d.writes == []
    assert "problem: move fPaper: person folder pfX the HR root is not configured" in lines


@pytest.mark.asyncio
async def test_folder_form_ancestry_broken_or_too_deep_is_refused():
    d = world()
    d.items["exDir"]["parents"] = []  # the chain ends before the HR root
    code, _ = await go(d, moves=[("fPaper", FX, "personal")])
    assert code == 1
    d = world()
    d.items["exDir"]["parents"] = [HR, "other1"]  # several parents
    code, _ = await go(d, moves=[("fPaper", FX, "personal")])
    assert code == 1
    d = world()
    d.items["exDir"]["parents"] = ["oldA"]  # the chain meets the retired tree
    code, lines = await go(d, moves=[("fPaper", FX, "personal")])
    assert code == 1 and any("inside the retired tree" in ln for ln in lines)
    d = world()
    for n in range(job.MAX_DEPTH + 1):  # a chain longer than the bound
        d.add(f"deep{n}", f"deep{n + 1}" if n < job.MAX_DEPTH else None, f"d{n}", folder=True)
    d.items["pfX"]["parents"] = ["deep0"]
    code, _ = await go(d, moves=[("fPaper", FX, "personal")])
    assert code == 1
    d = world()
    d.on_meta = lambda fid: (_ for _ in ()).throw(RuntimeError("x")) if fid == "exDir" else None
    code, _ = await go(d, moves=[("fPaper", FX, "personal")])
    assert code == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["personal", "other"])
async def test_folder_form_missing_or_double_subfolder_is_refused_not_created(missing):
    d = world()
    if missing == "personal":
        del d.items["pfX-01"]
    else:
        d.add("pfX-04b", "pfX", "04 Lainnya", folder=True)
    before = set(d.items)
    section = "personal" if missing == "personal" else "other"
    code, lines = await go(d, moves=[("fPaper", FX, section)], apply=True)
    assert code == 1 and d.writes == [] and set(d.items) == before
    assert any(ln.startswith("problem: move fPaper") for ln in lines)


def test_folder_form_with_a_bad_id_is_a_parse_error():
    args = job.parse_args(["--retired", RET, "--move", "fPaper1234=folder:pfXperson01:other"])
    assert args.moves == [("fPaper1234", "folder:pfXperson01", "other")]
    for bad in (
        "fPaper1234=folder:x:other",
        "fPaper1234=folder::other",
        "fPaper1234=folder:a b:other",
    ):
        with pytest.raises(SystemExit):
            job.parse_args(["--retired", RET, "--move", bad])


@pytest.mark.asyncio
@pytest.mark.parametrize("race", ["tagged", "moved", "trashed"])
async def test_folder_form_person_folder_changed_before_apply_is_not_filed_into(race):
    d = world()
    reads = []

    def hit(fid):
        if fid == "pfX":
            reads.append(fid)
            if len(reads) == 2:  # the re-read in apply
                if race == "tagged":
                    d.items["pfX"]["tag"] = A
                elif race == "moved":
                    d.items["pfX"]["parents"] = [HR]
                else:
                    d.items["pfX"]["trashed"] = True

    d.on_meta = hit
    code, lines = await go(d, moves=[("fPaper", FX, "personal")], apply=True)
    assert code == 1 and d.writes == [] and d.items["fPaper"]["parents"] == ["oldDeep"]
    assert "failed: person folder pfX changed" in lines


@pytest.mark.asyncio
async def test_folder_form_destination_or_file_changed_before_apply_is_not_moved():
    d = world()
    d.on_meta = lambda fid: d.items["pfX-01"].update(name="renamed") if fid == "pfX-01" else None
    code, lines = await go(d, moves=[("fPaper", FX, "personal")], apply=True)
    assert code == 1 and d.writes == [] and any("destination folder changed" in ln for ln in lines)
    d = world()
    d.on_meta = lambda fid: d.items["fPaper"].update(parents=[HR]) if fid == "fPaper" else None
    code, lines = await go(d, moves=[("fPaper", FX, "personal")], apply=True)
    assert code == 1 and d.writes == [] and any("moved since the walk" in ln for ln in lines)


def shortcut_world() -> Drive:
    d = world()
    d.add("outDir", HR, "Outside", folder=True)
    d.add("scRoot", "pf1-01", "to root", mime=SHORTCUT, target=RET)
    d.add("scSub", "pf2-01", "to sub", mime=SHORTCUT, target="oldDeep")
    d.add("scElse", "pf2-01", "to elsewhere", mime=SHORTCUT, target="outDir")
    d.items["fLink"]["target"] = "oldDeep"  # a shortcut inside the tree goes with it
    return d


@pytest.mark.asyncio
async def test_check_mode_lists_inbound_shortcuts_and_writes_nothing():
    d = shortcut_world()
    code, lines = await go(d, trash_tree=True)
    assert code == 0 and d.writes == []
    assert "shortcut scRoot to root : pf1-01 -> ." in lines
    assert "shortcut scSub to sub : pf2-01 -> Member A/Scans" in lines
    assert "inbound shortcuts: 2" in lines
    assert not any(ln.startswith("shortcut fLink") or "scElse" in ln for ln in lines)
    assert set(d.shortcut_calls) == {RET, "oldA", "oldDeep"}


@pytest.mark.asyncio
async def test_without_trash_tree_shortcuts_are_never_looked_up():
    d = shortcut_world()
    code, lines = await go(d, moves=[("fPaper", A, "personal")], apply=True)
    assert code == 0 and d.shortcut_calls == []
    assert not any(ln.startswith(("shortcut ", "inbound")) for ln in lines)
    code, lines = await go(d)
    assert code == 0 and d.shortcut_calls == []


@pytest.mark.asyncio
async def test_check_mode_lookup_failure_is_a_problem():
    d = shortcut_world()
    d.fail_shortcuts = True
    code, lines = await go(d, trash_tree=True)
    assert code == 1 and d.writes == []
    assert "problem: the inbound shortcuts could not be looked up" in lines


ALL_FILES = {
    "moves": [("fPaper", A, "personal"), ("fPortrait", B, "other")],
    "trashes": ["fProbe", "fLink"],
}


@pytest.mark.asyncio
async def test_apply_trashes_the_shortcuts_before_the_root():
    d = shortcut_world()
    code, lines = await go(d, trash_tree=True, apply=True, **ALL_FILES)
    assert code == 0 and d.items[RET]["trashed"]
    assert d.writes[-3:] == [("trash", "scRoot"), ("trash", "scSub"), ("trash", RET)] or (
        d.writes[-3:] == [("trash", "scSub"), ("trash", "scRoot"), ("trash", RET)]
    )
    assert not d.items["scElse"]["trashed"]
    assert "trashed shortcut scRoot" in lines
    assert "trashed shortcut scSub" in lines


@pytest.mark.asyncio
async def test_apply_looks_the_shortcuts_up_again_after_the_rewalk():
    d = shortcut_world()
    # a shortcut that appears after the check-mode style walk but before the root goes
    d.on_trash = lambda fid: (
        d.add("scLate", "pf1-01", "late", mime=SHORTCUT, target="oldA") if fid == "fLink" else None
    )
    code, _ = await go(d, trash_tree=True, apply=True, **ALL_FILES)
    assert code == 0 and d.items["scLate"]["trashed"] and d.items[RET]["trashed"]


@pytest.mark.asyncio
async def test_apply_looks_the_shortcuts_up_against_the_rewalked_folders():
    d = shortcut_world()

    def change(fid):
        if fid == "fLink":  # after the last file: one folder joins the tree, one leaves it
            d.add("newDir", RET, "New", folder=True)
            d.add("scNew", "pf1-01", "to new", mime=SHORTCUT, target="newDir")
            d.items["oldDeep"]["parents"] = ["outDir"]

    d.on_trash = change
    code, _ = await go(d, trash_tree=True, apply=True, **ALL_FILES)
    assert code == 0 and d.items[RET]["trashed"]
    assert d.items["scNew"]["trashed"]  # its folder joined the tree after the first walk
    assert not d.items["scSub"]["trashed"]  # its folder left the tree: the shortcut still works


@pytest.mark.asyncio
async def test_refused_trash_tree_trashes_no_shortcut():
    d = shortcut_world()
    code, lines = await go(d, trashes=["fProbe"], trash_tree=True, apply=True)
    assert code == 1 and any(ln.startswith("refused:") for ln in lines)
    assert d.writes == [("trash", "fProbe")]
    assert not d.items["scRoot"]["trashed"] and not d.items[RET]["trashed"]


@pytest.mark.asyncio
async def test_apply_lookup_failure_leaves_the_root_and_shortcuts():
    d = shortcut_world()
    d.on_trash = lambda fid: setattr(d, "fail_shortcuts", fid == "fLink")
    # check mode needs the lookup too, so the failure is armed once the trashes have started
    code, lines = await go(d, trash_tree=True, apply=True, **ALL_FILES)
    assert code == 1 and not d.items[RET]["trashed"] and not d.items["scRoot"]["trashed"]
    assert "failed: the inbound shortcuts could not be looked up" in lines


@pytest.mark.asyncio
async def test_apply_shortcut_trash_failure_leaves_the_root_and_a_rerun_converges():
    d = shortcut_world()
    d.fail_trash = {"scSub"}
    code, lines = await go(d, trash_tree=True, apply=True, **ALL_FILES)
    assert code == 1 and not d.items[RET]["trashed"]
    assert "failed: trash of shortcut scSub failed" in lines
    d.fail_trash = set()
    code, _ = await go(d, trash_tree=True, apply=True)
    assert code == 0 and d.items[RET]["trashed"] and d.items["scSub"]["trashed"]


@pytest.mark.asyncio
async def test_folder_form_refuses_the_retired_root_even_when_it_sits_under_the_hr_root():
    d = world()
    d.items[RET]["parents"] = [HR]  # the production layout: the retired tree under the HR root
    d.add("retSub", RET, "01 Dokumen Pribadi", folder=True)
    for apply in (False, True):
        code, lines = await go(d, moves=[("fPaper", f"folder:{RET}", "personal")], apply=apply)
        assert code == 1 and d.writes == []
        assert f"problem: move fPaper: person folder {RET} is inside the retired tree" in lines


@pytest.mark.asyncio
@pytest.mark.parametrize("parent", ["pf1", "pf1-01"])
async def test_folder_form_refuses_a_folder_nested_in_a_tagged_person_folder(parent):
    d = world()
    # inside member A's tagged person folder: directly, or two hops down inside a section
    d.add("nest", parent, "Nested", folder=True)
    d.add("nest-01", "nest", "01 Dokumen Pribadi", folder=True)
    for apply in (False, True):
        code, lines = await go(d, moves=[("fPaper", "folder:nest", "personal")], apply=apply)
        assert code == 1 and d.writes == []
        assert "problem: move fPaper: person folder nest is inside a tagged person folder" in lines


def _svc(pages):
    from backend.services.integrations.service_account_drive_service import (
        ServiceAccountDriveService,
    )

    svc = ServiceAccountDriveService.__new__(ServiceAccountDriveService)
    svc.service = MagicMock()
    lister = svc.service.files.return_value.list
    lister.return_value.execute.side_effect = list(pages)
    return svc, lister


@pytest.mark.asyncio
async def test_find_shortcuts_to_asks_the_live_shortcuts_of_that_target_and_follows_pages():
    pages = [{"files": [{"id": "s1"}], "nextPageToken": "t1"}, {"files": [{"id": "s2"}]}]
    svc, lister = _svc(pages)
    found = await svc.find_shortcuts_to("tar'get", strict=True)
    assert [f["id"] for f in found] == ["s1", "s2"]
    first, second = (c.kwargs for c in lister.call_args_list)
    assert first["q"] == "shortcutDetails.targetId = 'tar\\'get' and trashed = false"
    assert first["fields"] == "nextPageToken, files(id, name, parents, shortcutDetails(targetId))"
    assert first["supportsAllDrives"] is True and first["includeItemsFromAllDrives"] is True
    assert first["pageSize"] == 100 and "pageToken" not in first
    assert second["pageToken"] == "t1"


@pytest.mark.asyncio
async def test_find_shortcuts_to_strict_refuses_a_part_and_loose_returns_it():
    pages = [{"files": [{"id": f"s{i}"}], "nextPageToken": f"t{i}"} for i in range(20)]
    svc, _ = _svc(pages)
    with pytest.raises(RuntimeError):
        await svc.find_shortcuts_to("x", strict=True)
    svc, _ = _svc(pages)
    assert len(await svc.find_shortcuts_to("x")) == 20
