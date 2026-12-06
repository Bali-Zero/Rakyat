"""File the retired HR tree into the person folders (STAFF_CARD.md C13).

    PYTHONUSERBASE=/home/nuzantara/.local python backend/scripts/file_retired_hr_tree.py --retired FOLDER_ID \
        [--move FILE=MEMBER:personal|other ...] [--trash FILE ...] [--trash-tree] [--apply]

The old tree "DOKUMEN KARYAWAN" is retired: the HR document door files into ONE folder per person,
the one tagged `nz_hr_member`. What is still in the old tree is listed (check mode, the default)
and filed by the operator, one explicit pair at a time. The job NEVER guesses a person: a file moves
only where --move says, because My HR shows a person's whole folder and a wrong pair would show one
colleague's papers to another.

Validation covers every argument before the first write (all or nothing): FILE is a non-folder item
met by the walk of the retired tree (by ancestry, not by name); MEMBER has exactly one live folder
tagged for it and that folder is outside the retired tree; the destination subfolder (personal:
"01 Dokumen Pribadi", other: "04 Lainnya") exists under it exactly once (never created here); a FILE
is named once across --move and --trash. --apply runs one at a time (a transaction-scoped advisory
lock; a second run is busy), moves with one files.update addParents/removeParents (the id is kept,
nothing is copied) under the door's member advisory lock after re-reading the folder tag and the
file's parent, and trashes (recoverable, never a delete). --trash-tree then re-walks and trashes the
retired ROOT only when no live non-folder file is left at any depth.

Output: stdout only; nothing goes through the logger. Exit 0, or 1 on any problem, a failed write or
a refused --trash-tree.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
from collections.abc import Callable
from typing import Any

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
if __name__ == "__main__":
    for _dir in (_ROOT, os.path.join(_ROOT, "backend")):
        if _dir not in sys.path:
            sys.path.insert(0, _dir)

from backend.app.services.hr import hr_documents as hd
from backend.app.services.hr.hr_service import (
    _LOCK_ERRORS,
    CARD_EDIT_LOCK_TIMEOUT_MS,
)

SECTIONS = {"personal": hd.PERSONAL_FOLDER, "other": "04 Lainnya"}
MAX_ITEMS = 5000
MAX_DEPTH = 12
_UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f]+")
_DRIVE_ID = re.compile(r"[A-Za-z0-9_-]{10,200}")
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtext('hr_docs_folder:'||$1))"
# One --apply run at a time: held, in its own transaction, for the whole run.
_JOB_LOCK_SQL = "SELECT pg_try_advisory_xact_lock(hashtext('hr_docs_retired_job'))"


class Fail(Exception):
    pass


def printable(text: str) -> str:
    """Drive names are untrusted text: control characters (a newline, an escape sequence) never
    reach the operator's terminal, so a name cannot forge an output line."""
    return _UNSAFE.sub(" ", text)


async def walk(drive: Any, root: str) -> dict[str, dict[str, Any]]:
    """Every live item under root (root excluded), by id: name, mime, parent, path (folder names
    from the root, "." for the root itself). A truncated listing or a runaway tree raises."""
    items: dict[str, dict[str, Any]] = {}
    queue = [(root, ".", 0)]
    while queue:
        parent, path, depth = queue.pop(0)
        if depth >= MAX_DEPTH:
            raise Fail("tree deeper than the walk bound")
        children, truncated = await drive.list_folder_items(parent)
        if truncated:
            raise Fail("a folder listing was truncated")
        for child in children:
            cid = str(child["id"])
            if cid in items or cid == root:
                continue
            name = str(child.get("name") or "")
            mime = str(child.get("mimeType") or "")
            items[cid] = {"id": cid, "name": name, "mime": mime, "parent": parent, "path": path}
            if len(items) > MAX_ITEMS:
                raise Fail("tree larger than the walk bound")
            if mime == hd.FOLDER_MIME:
                queue.append((cid, name if path == "." else f"{path}/{name}", depth + 1))
    return items


def live_files(items: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return [i for i in items.values() if i["mime"] != hd.FOLDER_MIME]


async def validate(
    drive: Any,
    root: str,
    items: dict[str, dict[str, Any]],
    moves: list[tuple[str, str, str]],
    trashes: list[str],
) -> tuple[list[str], list[dict[str, Any]]]:
    """(problems, plans); a plan is the move to make: file, member, folder, subfolder, label."""
    problems: list[str] = []
    plans: list[dict[str, Any]] = []
    named: list[str] = [f for f, _, _ in moves] + list(trashes)
    for fid in sorted({f for f in named if named.count(f) > 1}):
        problems.append(f"duplicate file {fid}")
    for fid in dict.fromkeys(named):
        item = items.get(fid)
        if item is None:
            problems.append(f"file {fid} is not inside the retired tree")
        elif item["mime"] == hd.FOLDER_MIME:
            problems.append(f"file {fid} is a folder")
    for fid, member, section in moves:
        item = items.get(fid)
        if item is None or item["mime"] == hd.FOLDER_MIME or named.count(fid) > 1:
            continue
        sub_name = SECTIONS.get(section)
        if sub_name is None:
            problems.append(f"move {fid}: unknown section {section}")
            continue
        try:
            folders = await drive.find_folders_by_app_property(hd.MEMBER_PROP, member, strict=True)
        except Exception:
            problems.append(f"move {fid}: Drive lookup of member {member} failed")
            continue
        if len(folders) != 1:
            problems.append(f"move {fid}: member {member} has {len(folders)} tagged folders")
            continue
        folder = folders[0]
        folder_id = str(folder["id"])
        if folder_id == root or folder_id in items:
            problems.append(f"move {fid}: member {member} folder is inside the retired tree")
            continue
        try:
            kids, truncated = await drive.list_folder_items(folder_id)
        except Exception:
            problems.append(f"move {fid}: member {member} folder could not be listed")
            continue
        # Every live child with that name counts, as find_folder does: a same-named shortcut or
        # file next to (or instead of) the folder is a refusal, not something to skip.
        subs = [k for k in kids if k.get("name") == sub_name]
        if truncated or len(subs) != 1:
            problems.append(f"move {fid}: member {member} has {len(subs)} folders {sub_name}")
            continue
        if subs[0].get("mimeType") != hd.FOLDER_MIME:
            problems.append(f"move {fid}: member {member} {sub_name} is not a folder")
            continue
        label = f"{folder.get('name', '')}/{sub_name}"
        plans.append(
            {
                "file": fid,
                "member": member,
                "folder": folder_id,
                "sub": str(subs[0]["id"]),
                "sub_name": sub_name,
                "label": label,
            }
        )
    return problems, plans


async def apply_move(pool: Any, drive: Any, plan: dict[str, Any], item: dict[str, Any]) -> None:
    """Under the door's member lock: the folder is still the member's one tagged folder and the
    file still sits where the walk found it, then one files.update moves it."""
    try:
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute(f"SET LOCAL lock_timeout = {int(CARD_EDIT_LOCK_TIMEOUT_MS)}")
            await conn.execute(_LOCK_SQL, plan["member"])
            found = await drive.find_folders_by_app_property(
                hd.MEMBER_PROP, plan["member"], strict=True
            )
            if [str(f["id"]) for f in found] != [plan["folder"]]:
                raise Fail(f"member {plan['member']} folder changed")
            sub = await drive.get_file_metadata(plan["sub"])
            if (
                sub.get("mimeType") != hd.FOLDER_MIME
                or sub.get("trashed")
                or sub.get("name") != plan["sub_name"]
                or sub.get("parents") != [plan["folder"]]
            ):
                raise Fail(f"member {plan['member']} destination folder changed")
            meta = await drive.get_file_metadata(plan["file"])
            if meta.get("trashed") or meta.get("parents") != [item["parent"]]:
                raise Fail(f"file {plan['file']} moved since the walk")
            await drive.move_file(plan["file"], item["parent"], plan["sub"])
    except Fail:
        raise
    except _LOCK_ERRORS:
        raise Fail(f"member {plan['member']} lock timeout") from None
    except Exception:
        raise Fail(f"move {plan['file']} failed") from None


async def run(
    pool: Any,
    drive: Any,
    *,
    retired: str,
    moves: list[tuple[str, str, str]],
    trashes: list[str],
    trash_tree: bool,
    apply: bool,
    out: Callable[[str], None],
) -> int:
    emit = out

    def out(line: str) -> None:
        emit(printable(line))

    try:
        meta = await drive.get_file_metadata(retired)
    except Exception:
        out("problem: the retired folder could not be read")
        return 1
    if meta.get("mimeType") != hd.FOLDER_MIME or meta.get("trashed"):
        out("problem: the retired id is not a live folder")
        return 1
    try:
        items = await walk(drive, retired)
    except Fail as exc:
        out(f"problem: {exc}")
        return 1
    except Exception:
        out("problem: the retired tree could not be walked")
        return 1
    for item in items.values():
        out(f"{item['id']} {item['mime']} {item['path']} {item['name']}")
    out(f"live files: {len(live_files(items))}")
    problems, plans = await validate(drive, retired, items, moves, trashes)
    for plan in plans:
        item = items[plan["file"]]
        out(f"move {plan['file']} {item['name']} : {item['path']} -> {plan['label']}")
    for fid in dict.fromkeys(trashes):
        if fid in items and items[fid]["mime"] != hd.FOLDER_MIME:
            out(f"trash {fid} {items[fid]['name']} : {items[fid]['path']}")
    if problems:
        for problem in problems:
            out(f"problem: {problem}")
        return 1
    if not apply:
        return 0
    try:
        async with pool.acquire() as guard, guard.transaction():
            if not await guard.fetchval(_JOB_LOCK_SQL):
                out("failed: busy")
                return 1
            return await _write(pool, drive, retired, items, plans, trashes, trash_tree, out)
    except Fail as exc:
        out(f"failed: {exc}")
        return 1
    except Exception:
        out("failed: db_error")
        return 1


async def _write(
    pool: Any,
    drive: Any,
    retired: str,
    items: dict[str, dict[str, Any]],
    plans: list[dict[str, Any]],
    trashes: list[str],
    trash_tree: bool,
    out: Callable[[str], None],
) -> int:
    for plan in plans:
        await apply_move(pool, drive, plan, items[plan["file"]])
        out(f"moved {plan['file']}")
    for fid in dict.fromkeys(trashes):
        try:
            meta = await drive.get_file_metadata(fid)
        except Exception:
            raise Fail(f"trash {fid} failed") from None
        if meta.get("trashed") or meta.get("parents") != [items[fid]["parent"]]:
            raise Fail(f"file {fid} moved since the walk")
        try:
            await drive.trash_file(fid)
        except Exception:
            raise Fail(f"trash {fid} failed") from None
        out(f"trashed {fid}")
    if not trash_tree:
        return 0
    try:
        left = live_files(await walk(drive, retired))
    except Exception:
        raise Fail("the retired tree could not be re-walked") from None
    if left:
        out(f"refused: {len(left)} live files remain in the retired tree")
        for item in left:
            out(f"{item['id']} {item['mime']} {item['path']} {item['name']}")
        return 1
    try:
        await drive.trash_file(retired)
    except Exception:
        raise Fail("trash of the retired root failed") from None
    out(f"trashed {retired}")
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="file_retired_hr_tree.py")
    parser.add_argument("--retired", required=True)
    parser.add_argument("--move", action="append", default=[], metavar="FILE=MEMBER:SECTION")
    parser.add_argument("--trash", action="append", default=[], metavar="FILE")
    parser.add_argument("--trash-tree", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if not _DRIVE_ID.fullmatch(args.retired):
        parser.error("--retired is not a Drive id")
    moves: list[tuple[str, str, str]] = []
    for value in args.move:
        fid, sep, rest = value.partition("=")
        member, sep2, section = rest.rpartition(":")
        if not sep or not sep2 or not member or not _DRIVE_ID.fullmatch(fid):
            parser.error("--move takes FILE=MEMBER:SECTION")
        moves.append((fid, member, section))
    for fid in args.trash:
        if not _DRIVE_ID.fullmatch(fid):
            parser.error("--trash takes a Drive id")
    args.moves = moves
    return args


async def _main(argv: list[str]) -> int:
    args = parse_args(argv)
    pool = None
    if args.apply:
        from backend.app.core.config import settings
        from backend.app.core.database import DatabasePoolPolicy, create_database_pool

        pool = await create_database_pool(
            dsn=settings.database_url,
            policy=DatabasePoolPolicy(
                min_size=1, max_size=2, command_timeout=60, max_inactive_connection_lifetime=300
            ),
        )
    try:
        drive = await hd.get_hr_drive_service()
        return await run(
            pool,
            drive,
            retired=args.retired,
            moves=args.moves,
            trashes=args.trash,
            trash_tree=args.trash_tree,
            apply=args.apply,
            out=print,
        )
    finally:
        if pool is not None:
            await pool.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(_main(sys.argv[1:])))
