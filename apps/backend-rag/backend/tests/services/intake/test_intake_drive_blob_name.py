"""A Drive blob leaf fits the filesystem without changing names that already fit."""

import errno
import os
import re
from pathlib import Path
from typing import Any

import pytest

from backend.services.intake import drive_adapter as da
from backend.tests.services.intake.test_intake_drive_drain_cursor import CursorPool, FeedDrive, Io

FILE_ID = "synthetic_id_12345678901234567890"
LONG_NAME = "A" * 230 + ".xlsx"


def _old_path(file_id: str, name: str) -> Path:
    safe_name = name.replace("/", "_") if name else file_id
    return da._BLOB_ROOT / file_id[:2] / f"{file_id}__{safe_name}"


@pytest.mark.parametrize("name", ["short.txt", "A" * (255 - len(FILE_ID) - 2), "é" * 40])
def test_fitting_names_keep_the_old_path(name: str) -> None:
    assert da._local_blob_path(FILE_ID, name) == _old_path(FILE_ID, name)


def test_long_name_is_bounded_deterministic_and_keeps_extension() -> None:
    path = da._local_blob_path(FILE_ID, LONG_NAME)
    assert len(os.fsencode(path.name)) <= 255
    assert path.name.startswith(FILE_ID + "__") and path.name.endswith(".xlsx")
    assert path == da._local_blob_path(FILE_ID, LONG_NAME)


@pytest.mark.parametrize("character", ["é", "中", "😀"])
def test_long_unicode_names_end_on_a_character_boundary(character: str) -> None:
    leaf = da._local_blob_path(FILE_ID, character * 300 + ".txt").name
    assert len(os.fsencode(leaf)) <= 255
    assert os.fsencode(leaf).decode("utf-8") == leaf and "�" not in leaf


def test_three_byte_character_with_partial_head_budget() -> None:
    file_id = "i" * 20
    budget = 255 - len(os.fsencode(f"{file_id}__~12345678.txt"))
    assert budget % 3 != 0
    leaf = da._local_blob_path(file_id, "中" * 300 + ".txt").name
    assert len(os.fsencode(leaf)) <= 255
    assert os.fsencode(leaf).decode("utf-8") == leaf


@pytest.mark.parametrize("character", ["\udc80", "\ud800"])
def test_surrogates_in_long_names_are_bounded(character: str) -> None:
    leaf = da._local_blob_path(FILE_ID, "a" * 260 + character + ".pdf").name
    assert len(os.fsencode(leaf)) <= 255


@pytest.mark.parametrize("length", [200, 240, 250, 300])
@pytest.mark.parametrize("suffix", [".pdf", "." + "x" * 15])
def test_long_ids_are_bounded_and_deterministic(length: int, suffix: str) -> None:
    file_id, name = "i" * length, "n" * 300 + suffix
    path = da._local_blob_path(file_id, name)
    assert len(os.fsencode(path.name)) <= 255
    assert path == da._local_blob_path(file_id, name)


def test_hostile_input_grid_is_bounded_and_deterministic() -> None:
    for id_length in range(1, 302, 23):
        for name_length in range(0, 601, 73):
            for char in ("a", "é", "中", "😀"):
                for suffix in ("", ".pdf"):
                    file_id = "i" * id_length
                    name = char * name_length + suffix
                    path = da._local_blob_path(file_id, name)
                    assert len(os.fsencode(path.name)) <= 255
                    assert path == da._local_blob_path(file_id, name)


def test_long_names_with_shared_prefix_remain_distinct() -> None:
    assert da._local_blob_path(FILE_ID, "A" * 300 + "X") != da._local_blob_path(
        FILE_ID, "A" * 300 + "Y"
    )


@pytest.mark.parametrize("suffix", [".a b", "." + "x" * 16])
def test_unsuitable_suffix_is_not_preserved(suffix: str) -> None:
    leaf = da._local_blob_path(FILE_ID, "A" * 300 + suffix).name
    assert len(os.fsencode(leaf)) <= 255
    assert re.search(r"~[0-9a-f]{8}$", leaf)


def test_real_filesystem_accepts_bounded_leaf_and_rejects_old_leaf(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(da, "_BLOB_ROOT", tmp_path)
    dest = da._local_blob_path(FILE_ID, LONG_NAME)
    dest.parent.mkdir(parents=True)
    with pytest.raises(OSError) as raised:
        _old_path(FILE_ID, LONG_NAME).stat()
    assert raised.value.errno == errno.ENAMETOOLONG
    da._write_atomically(dest, b"synthetic")
    assert dest.read_bytes() == b"synthetic"


def test_stage_name_is_independent_of_leaf(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    dest = tmp_path / "synthetic-leaf.txt"
    replace = os.replace
    stages: list[Path] = []

    def record_stage(src: Any, target: Any) -> None:
        stages.append(Path(src))
        replace(src, target)

    monkeypatch.setattr(da.os, "replace", record_stage)
    da._write_atomically(dest, b"synthetic")
    assert len(stages) == 1 and stages[0].parent == dest.parent
    assert re.fullmatch(r"\.stage-[0-9a-f]{16}\.part", stages[0].name)
    assert len(os.fsencode(stages[0].name)) == 28 and dest.name not in stages[0].name


@pytest.mark.asyncio
async def test_drain_enqueues_long_and_normal_names_and_advances_cursor(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("INTAKE_DRIVE_SCOPE_FOLDER_ID", "SCOPE")
    monkeypatch.setattr(da, "_free_bytes", lambda: 10**15)
    monkeypatch.setattr(da, "_BLOB_ROOT", tmp_path)
    io = Io(monkeypatch)

    async def download(service: Any, file_id: str, dest: Path) -> int:
        dest.parent.mkdir(parents=True, exist_ok=True)
        da._write_atomically(dest, b"synthetic")
        return 9

    monkeypatch.setattr(da, "_download_file", download)
    names = ["short.txt", LONG_NAME, "other.txt", "next.txt"]
    changes = []
    for i, name in enumerate(names):
        file_id = f"synthetic_file_id_{i:04d}"
        changes.append(
            {
                "fileId": file_id,
                "file": {
                    "id": file_id,
                    "name": name,
                    "mimeType": "application/pdf",
                    "parents": ["SCOPE"],
                },
            }
        )
    pool, feed = CursorPool(), FeedDrive(changes)
    counters = await da.drain_drive(pool, drive_service=feed, limit=3, max_pages=1)
    assert (counters["changes"], counters["enqueued_new"], counters["errors"]) == (3, 3, 0)
    assert io.seen == [f"drive:synthetic_file_id_{i:04d}" for i in range(3)]
    assert io.paths["drive:synthetic_file_id_0001"] == LONG_NAME
    assert pool.stored() == {"token": "c3"}


def test_failure_summary_reports_errno_without_message() -> None:
    summary = da._failure_summary(OSError(errno.ENAMETOOLONG, "<a file name>"))
    assert f"errno={errno.ENAMETOOLONG}" in summary and "ENAMETOOLONG" in summary
    assert "<a file name>" not in summary


def test_failure_summary_ignores_non_integer_errno() -> None:
    summary = da._failure_summary(OSError("text that must not appear", "a-file.pdf"))
    assert "text that must not appear" not in summary
    assert "a-file.pdf" not in summary
    assert "errno=" not in summary


def test_failure_summary_subclass_errno_has_fixed_position() -> None:
    summary = da._failure_summary(FileNotFoundError(errno.ENOENT, "x"))
    assert summary == "FileNotFoundError errno=2 (ENOENT)"
