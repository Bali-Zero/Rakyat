"""The HR person folder tagging job (backend/scripts/tag_hr_person_folders.py, STAFF_CARD.md C13)
with a fake Drive and a fake pool. Synthetic ids only."""

from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager
from typing import Any

import pytest

from backend.app.services.hr import hr_documents as hd
from backend.scripts import tag_hr_person_folders as job

FOLDER = hd.FOLDER_MIME
ROOT = "rootKaryawan01"
A, B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"


class Drive:
    """Folders and files by id; appProperties set or cleared the way Drive v3 does."""

    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.fail_set_on: str | None = None
        self.ignore_sets = False
        self.strict_flags: list[bool] = []
        self.events: list[str] | None = None

    def add(self, fid: str, parent: str | None, *, folder: bool = True, tag: str | None = None):
        self.items[fid] = {
            "id": fid,
            "mimeType": FOLDER if folder else "application/pdf",
            "parents": [parent] if parent else [],
            "trashed": False,
            "appProperties": {hd.MEMBER_PROP: tag} if tag else {},
        }

    async def get_file_metadata(self, file_id, *, checksums=False, app_properties=False):
        if file_id not in self.items:
            raise RuntimeError("404")
        meta = {k: v for k, v in self.items[file_id].items() if k != "appProperties"}
        if app_properties:
            meta["appProperties"] = dict(self.items[file_id]["appProperties"])
        return meta

    async def find_folders_by_app_property(self, key, value, strict=False):
        self.strict_flags.append(strict)
        return [
            {"id": i["id"], "parents": list(i["parents"])}
            for i in self.items.values()
            if i["mimeType"] == FOLDER and not i["trashed"] and i["appProperties"].get(key) == value
        ]

    async def set_app_properties(self, file_id, props):
        self.calls.append((file_id, dict(props)))
        if self.events is not None:
            self.events.append(f"set:{file_id}")
        if self.fail_set_on == file_id:
            raise RuntimeError("drive says no")
        if self.ignore_sets:
            return {}
        for k, v in props.items():
            if v is None:
                self.items[file_id]["appProperties"].pop(k, None)
            else:
                self.items[file_id]["appProperties"][k] = v
        return {}

    def tagged(self, member: str) -> list[str]:
        return sorted(
            i["id"] for i in self.items.values() if i["appProperties"].get(hd.MEMBER_PROP) == member
        )


def _profile(**slots: str) -> str:
    """A card whose given slots hold VERIFIED ids (value == doc_proof id)."""
    docs = {s: v for s, v in slots.items() if s != "contract"}
    profile: dict[str, Any] = {
        "docs": docs,
        "doc_proof": {s: {"id": v, "by": "x", "at": "t"} for s, v in slots.items()},
    }
    if "contract" in slots:
        profile["contract"] = {"file_id": slots["contract"]}
    return json.dumps(profile)


class Conn:
    def __init__(self, pool: Pool) -> None:
        self.pool = pool
        self.job_lock = False

    async def fetch(self, sql: str) -> list[dict[str, str]]:
        if self.pool.fail_fetch:
            raise RuntimeError("db down")
        return [{"m": m, "p": p} for m, p in self.pool.cards.items()]

    async def fetchval(self, sql: str, *a: Any) -> Any:
        if "hr_docs_tag_job" in sql:
            self.pool.events.append("job_lock")
            self.job_lock = self.pool.job_lock_free
            return self.pool.job_lock_free
        cards = self.pool.cards_at_apply or self.pool.cards
        return cards.get(a[0])

    async def execute(self, sql: str, *a: Any) -> None:
        if "hr_docs_folder" in sql:
            self.pool.locks.append(a[0])
            self.pool.events.append(f"lock:{a[0]}")
            if self.pool.on_member_lock:
                self.pool.on_member_lock(a[0])

    @asynccontextmanager
    async def transaction(self):
        try:
            yield
        finally:
            if self.job_lock:  # a transaction-scoped advisory lock ends with its transaction
                self.pool.events.append("job_unlock")


class Pool:
    def __init__(self, cards: dict[str, str]) -> None:
        self.cards = cards
        self.cards_at_apply: dict[str, str] | None = None
        self.locks: list[str] = []
        self.events: list[str] = []
        self.fail_fetch = False
        self.job_lock_free = True
        self.on_member_lock: Any = None

    @asynccontextmanager
    async def acquire(self):
        yield Conn(self)


def _world() -> tuple[Drive, Pool]:
    """HR's tree under ROOT (entity / person / 01 + 02), A's verified papers in it, and the
    retired tree where both members' old folders still carry the tag."""
    d = Drive()
    d.add("hrParent0001", None)  # the top of the owner's tree: no parent
    d.add(ROOT, "hrParent0001")
    d.add("entity000001", ROOT)
    d.add("personA00001", "entity000001")
    d.add("personB00001", "entity000001")
    d.add("subA01000001", "personA00001")
    d.add("subA02000001", "personA00001")
    d.add("fileKtpA0001", "subA01000001", folder=False)
    d.add("fileKkA00001", "subA01000001", folder=False)
    d.add("fileConA0001", "subA02000001", folder=False)
    d.add("oldRoot00001", "hrParent0001")
    d.add("oldUnit00001", "oldRoot00001")
    d.add("oldA00000001", "oldUnit00001", tag=A)
    d.add("oldB00000001", "oldUnit00001", tag=B)
    cards = {
        A: _profile(ktp="fileKtpA0001", kk="fileKkA00001", contract="fileConA0001"),
        B: _profile(),
    }
    return d, Pool(cards)


async def _run(d: Drive, pool: Pool, *, pairs=None, apply=False) -> tuple[int, dict, dict]:
    lines: list[dict[str, Any]] = []
    code = await job.run(pool, d, root=ROOT, pairs=pairs or {}, apply=apply, out=lines.append)
    by_member = {line["member"]: line for line in lines if "member" in line}
    return code, by_member, lines[-1]


@pytest.mark.asyncio
async def test_the_dry_run_derives_the_folder_from_verified_papers_and_writes_nothing():
    d, pool = _world()
    code, res, last = await _run(d, pool)
    assert code == 0
    assert res[A] == {
        "member": A,
        "outcome": "would_tag",
        "folder": "personA00001",
        "untag": ["oldA00000001"],
    }
    assert res[B] == {"member": B, "outcome": "no_target", "folder": None, "untag": []}
    assert last == {"summary": {"no_target": 1, "would_tag": 1}}
    assert d.calls == [] and pool.locks == [] and pool.events == []


@pytest.mark.asyncio
async def test_apply_tags_hr_folder_first_then_untags_the_old_one_under_the_member_lock():
    d, pool = _world()
    code, res, _ = await _run(d, pool, pairs={B: "personB00001"}, apply=True)
    assert code == 0 and res[A]["outcome"] == res[B]["outcome"] == "tagged"
    assert d.tagged(A) == ["personA00001"] and d.tagged(B) == ["personB00001"]
    assert d.calls[:2] == [
        ("personA00001", {hd.MEMBER_PROP: A}),
        ("oldA00000001", {hd.MEMBER_PROP: None}),
    ]
    assert sorted(pool.locks) == sorted([A, B])
    d.calls.clear()
    code, res, _ = await _run(d, pool, pairs={B: "personB00001"}, apply=True)
    assert code == 0 and res[A]["outcome"] == res[B]["outcome"] == "in_place" and d.calls == []


@pytest.mark.asyncio
async def test_papers_in_two_person_folders_are_a_conflict_and_nothing_is_written():
    d, pool = _world()
    d.items["fileConA0001"]["parents"] = ["subB02000001"]
    d.add("subB02000001", "personB00001")
    code, res, _ = await _run(d, pool, apply=True)
    assert code == 1 and res[A]["outcome"] == "conflict" and d.calls == []


@pytest.mark.asyncio
async def test_a_pair_that_contradicts_the_derived_folder_is_a_conflict():
    d, pool = _world()
    code, res, _ = await _run(d, pool, pairs={A: "personB00001"}, apply=True)
    assert code == 1 and res[A]["outcome"] == "conflict" and d.tagged(A) == ["oldA00000001"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "target,outcome",
    [
        ("oldUnit00001", "outside_root"),  # a folder of the retired tree
        (ROOT, "outside_root"),  # the root itself is nobody's folder
        ("fileKtpA0001", "not_folder"),
        ("missing00001", "drive_error"),
    ],
)
async def test_a_pair_is_checked_before_anything_is_written(target, outcome):
    d, pool = _world()
    code, res, _ = await _run(d, pool, pairs={B: target}, apply=True)
    assert code == 1 and res[B]["outcome"] == outcome
    assert [c for c in d.calls if c[0] == target] == []


@pytest.mark.asyncio
async def test_a_trashed_folder_is_not_a_target():
    d, pool = _world()
    d.items["personB00001"]["trashed"] = True
    code, res, _ = await _run(d, pool, pairs={B: "personB00001"})
    assert code == 1 and res[B]["outcome"] == "not_folder"


@pytest.mark.asyncio
async def test_a_folder_tagged_for_another_member_is_taken():
    d, pool = _world()
    d.items["personB00001"]["appProperties"] = {hd.MEMBER_PROP: A}
    code, res, _ = await _run(d, pool, pairs={B: "personB00001"}, apply=True)
    assert code == 1 and res[B]["outcome"] == "taken" and d.tagged(B) == ["oldB00000001"]


@pytest.mark.asyncio
async def test_one_folder_for_two_members_is_shared_for_both():
    d, pool = _world()
    code, res, _ = await _run(d, pool, pairs={B: "personA00001"}, apply=True)
    assert code == 1 and res[A]["outcome"] == res[B]["outcome"] == "shared" and d.calls == []


@pytest.mark.asyncio
async def test_a_pair_for_a_member_without_a_card_is_reported():
    d, pool = _world()
    code, res, _ = await _run(d, pool, pairs={"no-such-member": "personB00001"})
    assert code == 1 and res["no-such-member"]["outcome"] == "unknown_member"


@pytest.mark.asyncio
async def test_a_drive_error_while_untagging_leaves_two_tags_never_zero():
    d, pool = _world()
    d.fail_set_on = "oldA00000001"
    code, res, _ = await _run(d, pool, apply=True)
    assert code == 1 and res[A]["outcome"] == "drive_error"
    assert d.tagged(A) == ["oldA00000001", "personA00001"]  # the door refuses this: 502


@pytest.mark.asyncio
async def test_a_tag_that_does_not_read_back_is_verify_failed():
    d, pool = _world()
    d.ignore_sets = True
    code, res, _ = await _run(d, pool, apply=True)
    assert code == 1 and res[A]["outcome"] == "verify_failed"


@pytest.mark.asyncio
async def test_a_database_failure_is_one_failed_line():
    d, pool = _world()
    pool.fail_fetch = True
    lines: list[dict[str, Any]] = []
    assert await job.run(pool, d, root=ROOT, pairs={}, apply=True, out=lines.append) == 1
    assert lines == [{"failed": "db_error"}] and d.calls == []


@pytest.mark.asyncio
async def test_an_incomplete_inventory_writes_nothing_at_all():
    """A's papers cannot be read, so nothing proves personA00001 is A's: B's pair to it must not
    be applied (it would hand B the folder holding A's papers)."""
    d, pool = _world()
    del d.items["fileConA0001"]
    code, res, _ = await _run(d, pool, pairs={B: "personA00001"}, apply=True)
    assert code == 1 and res[A]["outcome"] == "drive_error" and res[B]["outcome"] == "held"
    assert d.calls == [] and d.tagged(B) == ["oldB00000001"]


@pytest.mark.asyncio
async def test_a_second_apply_run_is_busy_and_reads_nothing():
    d, pool = _world()
    pool.job_lock_free = False
    lines: list[dict[str, Any]] = []
    assert await job.run(pool, d, root=ROOT, pairs={}, apply=True, out=lines.append) == 1
    assert lines == [{"failed": "busy"}] and d.calls == [] and d.strict_flags == []


@pytest.mark.asyncio
async def test_the_job_lock_comes_first_and_each_write_follows_its_member_lock():
    d, pool = _world()
    d.events = pool.events
    await _run(d, pool, pairs={B: "personB00001"}, apply=True)
    assert pool.events[0] == "job_lock" and pool.events[-1] == "job_unlock"  # held to the end
    assert pool.events.count("job_unlock") == 1 and any(e.startswith("set:") for e in pool.events)
    owner = {"personA00001": A, "oldA00000001": A, "personB00001": B, "oldB00000001": B}
    for i, event in enumerate(pool.events):
        if event.startswith("set:"):
            last_lock = [e for e in pool.events[:i] if e.startswith("lock:")][-1]
            assert last_lock == f"lock:{owner[event[4:]]}"


@pytest.mark.asyncio
async def test_a_card_that_changed_since_the_plan_is_a_conflict_under_the_lock():
    d, pool = _world()
    d.add("subX01000001", "personB00001")
    d.add("fileNewA0001", "subX01000001", folder=False)
    pool.cards_at_apply = {
        A: _profile(ktp="fileNewA0001"),  # a door commit landed a paper elsewhere meanwhile
        B: pool.cards[B],
    }
    code, res, _ = await _run(d, pool, apply=True)
    assert code == 1 and res[A]["outcome"] == "conflict"
    assert [c for c in d.calls if c[0] in ("personA00001", "oldA00000001")] == []


@pytest.mark.asyncio
async def test_a_target_tagged_for_someone_else_since_the_plan_is_taken_under_the_lock():
    d, pool = _world()

    def someone_tags_it(member: str) -> None:
        if member == A:
            d.items["personA00001"]["appProperties"] = {hd.MEMBER_PROP: "someone-else"}

    pool.on_member_lock = someone_tags_it
    code, res, _ = await _run(d, pool, apply=True)
    assert code == 1 and res[A]["outcome"] == "taken" and d.tagged(A) == ["oldA00000001"]


@pytest.mark.asyncio
async def test_a_card_without_a_target_keeps_every_tag_it_has():
    d, pool = _world()
    d.add("deep10000001", ROOT)
    d.add("deep20000001", "deep10000001")
    d.add("deep30000001", "deep20000001")
    d.add("deep40000001", "deep30000001")
    d.add("deep50000001", "deep40000001", tag=B)  # five levels under the root
    code, res, _ = await _run(d, pool, apply=True)
    assert code == 0 and res[B] == {
        "member": B,
        "outcome": "no_target",
        "folder": None,
        "untag": [],
    }
    assert d.tagged(B) == ["deep50000001", "oldB00000001"]
    assert [c for c in d.calls if c[0] in ("deep50000001", "oldB00000001")] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("depth,ok", [(4, True), (5, False)])
async def test_the_root_must_be_at_most_four_levels_up(depth, ok):
    d, pool = _world()
    parent = ROOT
    for level in range(1, depth + 1):
        d.add(f"level{level}000001", parent)
        parent = f"level{level}000001"
    code, res, _ = await _run(d, pool, pairs={B: parent})
    assert res[B]["outcome"] == ("would_tag" if ok else "outside_root")


@pytest.mark.asyncio
async def test_every_tag_lookup_refuses_a_truncated_listing():
    d, pool = _world()
    await _run(d, pool, pairs={B: "personB00001"}, apply=True)
    assert d.strict_flags and all(d.strict_flags)


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--root", "bad id"],
        ["--root", ROOT, "--pair", "x"],
        ["--root", ROOT, "--pair", "m=short"],
        ["--root", ROOT, "--pair", "m=folderId0001", "--pair", "m=folderId0002"],
    ],
)
def test_bad_arguments_are_refused(argv):
    with pytest.raises(SystemExit) as exc:
        job.parse_args(argv)
    assert exc.value.code == 2


def test_arguments():
    args = job.parse_args(["--root", ROOT, "--pair", f"{A}=personA00001", "--apply"])
    assert args.root == ROOT and args.pairs == {A: "personA00001"} and args.apply is True


def test_set_app_properties_sends_only_app_properties_and_a_null_clears_a_key():
    from googleapiclient.discovery import build
    from googleapiclient.http import HttpMockSequence

    from backend.services.integrations.service_account_drive_service import (
        ServiceAccountDriveService,
    )

    http = HttpMockSequence([({"status": "200"}, json.dumps({"id": "f1"}))])
    drive = ServiceAccountDriveService.__new__(ServiceAccountDriveService)
    drive.service = build("drive", "v3", http=http, static_discovery=True)
    import asyncio

    asyncio.run(drive.set_app_properties("f1", {hd.MEMBER_PROP: None}))
    (uri, method, body, _headers) = http.request_sequence[0]
    assert method == "PATCH" and "/files/f1" in uri and "supportsAllDrives=true" in uri
    assert json.loads(body) == {"appProperties": {hd.MEMBER_PROP: None}}


_RUN_LINE = re.compile(r"PYTHONUSERBASE=\S+ python backend/scripts/tag_hr_person_folders\.py")


def test_the_documented_run_line_is_the_one_the_image_runs_and_is_the_same_everywhere():
    """The image keeps its packages under /home/nuzantara/.local; `python -I` drops PYTHONPATH and the user site."""
    from pathlib import Path

    doc = Path(hd.__file__).with_name("STAFF_CARD.md").read_text()
    lines = []
    for text in (job.__doc__ or "", doc):
        assert "python -I backend/scripts/tag_hr_person_folders" not in text
        found = _RUN_LINE.search(text)
        assert found is not None
        lines.append(found.group(0))
    assert (
        lines[0]
        == lines[1]
        == ("PYTHONUSERBASE=/home/nuzantara/.local python backend/scripts/tag_hr_person_folders.py")
    )


_SA = "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService"


def _no_pool(monkeypatch):
    from backend.app.core import database

    async def no_pool(*a, **k):
        raise AssertionError("the pool was opened")

    monkeypatch.setattr(database, "create_database_pool", no_pool)


def _job_logs(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == job.__name__]


@pytest.mark.asyncio
@pytest.mark.parametrize("unset", ["", "  \t"])
async def test_with_no_root_the_job_prints_drive_unavailable_before_opening_the_database(
    monkeypatch, capsys, caplog, unset
):
    from unittest.mock import patch

    monkeypatch.setattr(hd.settings, "hr_documents_drive_root_id", unset)
    _no_pool(monkeypatch)
    with patch(_SA) as built:  # a client that WOULD build: only the root guard may refuse
        assert await job._main(["--root", ROOT]) == 1
    built.assert_not_called()
    lines = capsys.readouterr().out.splitlines()
    assert [json.loads(line) for line in lines] == [{"failed": "drive_unavailable"}]
    assert _job_logs(caplog) == ["hr drive client failed (RuntimeError)"]


@pytest.mark.asyncio
async def test_any_drive_client_failure_is_drive_unavailable_and_logs_the_class_only(
    monkeypatch, capsys, caplog
):
    from unittest.mock import patch

    monkeypatch.setattr(hd.settings, "hr_documents_drive_root_id", ROOT)
    _no_pool(monkeypatch)
    with patch(_SA, side_effect=ValueError("bad key for someone@example.com")):
        assert await job._main(["--root", ROOT]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert [json.loads(line) for line in lines] == [{"failed": "drive_unavailable"}]
    assert _job_logs(caplog) == ["hr drive client failed (ValueError)"]
    assert "example.com" not in caplog.text
