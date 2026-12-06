"""File the retired HR tree into the person folders (STAFF_CARD.md C13).

    PYTHONUSERBASE=/home/nuzantara/.local python backend/scripts/file_retired_hr_tree.py --retired FOLDER_ID \
        [--move FILE=MEMBER:personal|other ...] \
        [--move FILE=folder:PERSON_FOLDER:personal|other ...] [--trash FILE ...] [--trash-tree] [--apply]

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
file's parent, and trashes (recoverable, never a delete). A person with no member (a former
employee) is named by folder: `folder:PERSON_FOLDER` is a live, UNTAGGED folder (a tagged one is
refused: name its member) whose single-parent ancestry reaches the HR root with no tagged person
folder on the way, outside the retired tree, with the same subfolder rule; it moves under no member
lock, after the same re-reads. --trash-tree then re-walks and trashes the retired ROOT only when no
live non-folder file is left at any depth. Drive shortcuts OUTSIDE the tree that point at the root
or at a folder INSIDE it would dangle: --trash-tree lists them in check mode and, in --apply,
trashes them (looked up again after the re-walk) before the root; a failure there leaves the root
alone, and a rerun converges once its cause is gone (a shortcut Drive will not let this identity
trash is removed by hand).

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


FOLDER_FORM = "folder:"


async def _sub_folder(
    drive: Any, folder_id: str, sub_name: str
) -> tuple[dict[str, Any] | None, int | str]:
    """The destination subfolder of a person folder: (the one live folder, 1), or (None, why) where
    why is a count of same-named children (0, 2, ...) or a text. Never created."""
    try:
        kids, truncated = await drive.list_folder_items(folder_id)
    except Exception:
        return None, "could not be listed"
    # Every live child with that name counts, as find_folder does: a same-named shortcut or
    # file next to (or instead of) the folder is a refusal, not something to skip.
    subs = [k for k in kids if k.get("name") == sub_name]
    if truncated or len(subs) != 1:
        return None, len(subs)
    if subs[0].get("mimeType") != hd.FOLDER_MIME:
        return None, "not a folder"
    return subs[0], 1


async def _person_folder(
    drive: Any, pid: str, root: str, items: dict[str, dict[str, Any]]
) -> tuple[dict[str, Any] | None, str]:
    """The untagged person folder named by id: (its metadata, "") or (None, the reason). It is a
    live folder, carries no member tag, is outside the retired tree and sits under the HR root."""
    hr_root = (hd.settings.hr_documents_drive_root_id or "").strip()
    if not hr_root:
        return None, "the HR root is not configured"
    try:
        meta = await drive.get_file_metadata(pid, app_properties=True)
    except Exception:
        return None, "could not be read"
    if meta.get("mimeType") != hd.FOLDER_MIME or meta.get("trashed"):
        return None, "is not a live folder"
    if hd.MEMBER_PROP in (meta.get("appProperties") or {}):
        return None, "is tagged: name its member"
    if pid == root or pid in items:
        return None, "is inside the retired tree"
    if pid == hr_root:
        return None, "is the HR root"
    cur = meta
    for _ in range(MAX_DEPTH):
        parents = cur.get("parents") or []
        if len(parents) != 1:
            return None, "has no single parent chain to the HR root"
        parent = str(parents[0])
        if parent == hr_root:
            return meta, ""
        if parent == root or parent in items:
            return None, "is inside the retired tree"
        try:
            cur = await drive.get_file_metadata(parent, app_properties=True)
        except Exception:
            return None, "ancestry could not be read"
        if hd.MEMBER_PROP in (cur.get("appProperties") or {}):
            return None, "is inside a tagged person folder"
    return None, "is not under the HR root"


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
        person_parents: list[str] | None = None
        if member.startswith(FOLDER_FORM):
            pid = member[len(FOLDER_FORM) :]
            folder, why = await _person_folder(drive, pid, root, items)
            if folder is None:
                problems.append(f"move {fid}: person folder {pid} {why}")
                continue
            folder_id = pid
            person_parents = [str(p) for p in folder.get("parents") or []]
        else:
            try:
                folders = await drive.find_folders_by_app_property(
                    hd.MEMBER_PROP, member, strict=True
                )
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
        sub, why = await _sub_folder(drive, folder_id, sub_name)
        if sub is None:
            if isinstance(why, int):
                problems.append(f"move {fid}: member {member} has {why} folders {sub_name}")
            elif why == "not a folder":
                problems.append(f"move {fid}: member {member} {sub_name} is not a folder")
            else:
                problems.append(f"move {fid}: member {member} folder {why}")
            continue
        label = f"{folder.get('name', '')}/{sub_name}"
        plans.append(
            {
                "file": fid,
                "member": member,
                "folder": folder_id,
                "person_parents": person_parents,
                "sub": str(sub["id"]),
                "sub_name": sub_name,
                "label": label,
            }
        )
    return problems, plans


async def _check_destination(drive: Any, plan: dict[str, Any], item: dict[str, Any]) -> None:
    """The destination subfolder is still the live folder validation found, and the file still
    sits where the walk found it. Raises Fail, with no write."""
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


async def apply_move_to_folder(drive: Any, plan: dict[str, Any], item: dict[str, Any]) -> None:
    """The folder form has no member, so no member lock: the person folder is re-read (still a live,
    untagged folder with the parents validation saw), then the same checks and one move."""
    try:
        person = await drive.get_file_metadata(plan["folder"], app_properties=True)
        if (
            person.get("mimeType") != hd.FOLDER_MIME
            or person.get("trashed")
            or hd.MEMBER_PROP in (person.get("appProperties") or {})
            or [str(p) for p in person.get("parents") or []] != plan["person_parents"]
        ):
            raise Fail(f"person folder {plan['folder']} changed")
        await _check_destination(drive, plan, item)
        await drive.move_file(plan["file"], item["parent"], plan["sub"])
    except Fail:
        raise
    except Exception:
        raise Fail(f"move {plan['file']} failed") from None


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
            await _check_destination(drive, plan, item)
            await drive.move_file(plan["file"], item["parent"], plan["sub"])
    except Fail:
        raise
    except _LOCK_ERRORS:
        raise Fail(f"member {plan['member']} lock timeout") from None
    except Exception:
        raise Fail(f"move {plan['file']} failed") from None


async def inbound_shortcuts(
    drive: Any, retired: str, items: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Shortcuts OUTSIDE the tree that point at the retired root or one of its folders: id, name,
    parent, target path. One that sits inside the tree goes with it. Strict: a part is a failure."""
    targets = [(retired, ".")]
    for item in items.values():
        if item["mime"] == hd.FOLDER_MIME:
            path = item["name"] if item["path"] == "." else f"{item['path']}/{item['name']}"
            targets.append((item["id"], path))
    found: dict[str, dict[str, Any]] = {}
    for tid, path in targets:
        for sc in await drive.find_shortcuts_to(tid, strict=True):
            sid = str(sc["id"])
            if sid in items or sid in found:
                continue
            parents = sc.get("parents") or []
            found[sid] = {
                "id": sid,
                "name": str(sc.get("name") or ""),
                "parent": str(parents[0]) if parents else "",
                "path": path,
            }
    return list(found.values())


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
    if trash_tree:
        try:
            shortcuts = await inbound_shortcuts(drive, retired, items)
        except Exception:
            problems.append("the inbound shortcuts could not be looked up")
        else:
            for sc in shortcuts:
                out(f"shortcut {sc['id']} {sc['name']} : {sc['parent']} -> {sc['path']}")
            out(f"inbound shortcuts: {len(shortcuts)}")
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
        if plan.get("person_parents") is not None:
            await apply_move_to_folder(drive, plan, items[plan["file"]])
        else:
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
        walked = await walk(drive, retired)
    except Exception:
        raise Fail("the retired tree could not be re-walked") from None
    left = live_files(walked)
    if left:
        out(f"refused: {len(left)} live files remain in the retired tree")
        for item in left:
            out(f"{item['id']} {item['mime']} {item['path']} {item['name']}")
        return 1
    # A shortcut outside the tree that points into it would dangle: looked up again against the
    # re-walked folders, trashed first; a failure leaves the root alone and a rerun converges.
    try:
        shortcuts = await inbound_shortcuts(drive, retired, walked)
    except Exception:
        raise Fail("the inbound shortcuts could not be looked up") from None
    for sc in shortcuts:
        try:
            await drive.trash_file(sc["id"])
        except Exception:
            raise Fail(f"trash of shortcut {sc['id']} failed") from None
        out(f"trashed shortcut {sc['id']}")
    try:
        await drive.trash_file(retired)
    except Exception:
        raise Fail("trash of the retired root failed") from None
    out(f"trashed {retired}")
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="file_retired_hr_tree.py")
    parser.add_argument("--retired", required=True)
    parser.add_argument(
        "--move", action="append", default=[], metavar="FILE=MEMBER|folder:PERSON_FOLDER:SECTION"
    )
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
            parser.error("--move takes FILE=MEMBER:SECTION or FILE=folder:PERSON_FOLDER:SECTION")
        if member.startswith(FOLDER_FORM) and not _DRIVE_ID.fullmatch(member[len(FOLDER_FORM) :]):
            parser.error("--move folder: takes a Drive id")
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
