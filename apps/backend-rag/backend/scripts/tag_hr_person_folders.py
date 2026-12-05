"""Point each staff member's `nz_hr_member` tag at their HR person folder (STAFF_CARD.md C13).

    python -I backend/scripts/tag_hr_person_folders.py --root FOLDER_ID [--pair MEMBER=FOLDER ...]
    python -I backend/scripts/tag_hr_person_folders.py --root FOLDER_ID [--pair ...] --apply

The HR document door finds a member's person folder by the appProperty `nz_hr_member`, a global
lookup that must return exactly one folder. This job puts that tag on the person folder HR keeps
under `--root` (the HR staff tree) and takes it off every other folder of the member (a retired
tree), so the door writes where HR files.

Which folder: DERIVED from the card's verified papers (each verified file's parent is a subfolder,
that subfolder's parent is the person folder, and every verified paper must agree), or given by the
operator with `--pair` for a card with no verified paper. A pair that contradicts the derived
folder is `conflict`. The target must be a live folder under `--root` (at most four levels down),
not tagged for another member, and no other card's target (`shared`).

Dry-run by default: Drive and the database are only read. `--apply`, per member, holds the door's
member advisory lock while it tags the target first, then untags the others, then re-reads the tag
(exactly the target, or `verify_failed`). Tagging before untagging means a run cut in the middle
leaves two tags, which the door refuses (502), never zero, which would make it create a folder.
appProperties are this app's own: nothing else of a folder changes, nothing is moved, shared or
trashed.

Output: one JSON line per card, `{"member", "outcome", "folder", "untag"}`, then
`{"summary": {outcome: count}}`; ids and codes only, never a name, a title or a stored value.
Exit 0, or 1 when any card ended in an error outcome.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import sys
from collections import Counter
from collections.abc import Callable
from typing import Any

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
if __name__ == "__main__":
    for _dir in (_ROOT, os.path.join(_ROOT, "backend")):
        if _dir not in sys.path:
            sys.path.insert(0, _dir)

from backend.app.services.hr import hr_documents as hd
from backend.app.services.hr.hr_card_models import project_documents
from backend.app.services.hr.hr_service import (
    _LOCK_ERRORS,
    CARD_EDIT_LOCK_TIMEOUT_MS,
)

OK = frozenset({"tagged", "would_tag", "in_place", "no_target"})
ERRORS = frozenset(
    {
        "conflict",
        "not_folder",
        "outside_root",
        "taken",
        "shared",
        "unknown_member",
        "drive_error",
        "lock_timeout",
        "db_error",
        "verify_failed",
    }
)
MAX_DEPTH = 4
_DRIVE_ID = re.compile(r"[A-Za-z0-9_-]{10,200}")
_CARDS_SQL = (
    "SELECT team_member_id::text AS m, profile::text AS p FROM hr_employees"
    " WHERE jsonb_typeof(profile) = 'object' ORDER BY team_member_id"
)
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtext('hr_docs_folder:'||$1))"


class Fail(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def record(member: str, outcome: str, folder: str | None = None, untag=()) -> dict[str, Any]:
    return {"member": member, "outcome": outcome, "folder": folder, "untag": list(untag)}


def verified_files(profile_text: str) -> list[str]:
    """The card's verified file ids (the door's own projection), sorted, no duplicates."""
    docs = project_documents(json.loads(profile_text))
    return sorted({d["file_id"] for d in docs.values() if d["file_id"]})


async def _meta(drive: Any, file_id: str, **kw: Any) -> dict[str, Any]:
    try:
        meta = await drive.get_file_metadata(file_id, **kw)
    except Exception:
        raise Fail("drive_error") from None
    if not isinstance(meta, dict):
        raise Fail("drive_error")
    return meta


def _one_parent(meta: dict[str, Any]) -> str | None:
    parents = meta.get("parents")
    if isinstance(parents, list) and len(parents) == 1 and isinstance(parents[0], str):
        return parents[0]
    return None


async def derive(drive: Any, file_ids: list[str]) -> str | None:
    """The ONE folder holding the subfolders of all these files; None when there are no files."""
    persons: set[str] = set()
    for fid in file_ids:
        sub = _one_parent(await _meta(drive, fid))
        if sub is None:
            raise Fail("conflict")
        sub_meta = await _meta(drive, sub)
        person = _one_parent(sub_meta)
        if sub_meta.get("mimeType") != hd.FOLDER_MIME or person is None:
            raise Fail("conflict")
        persons.add(person)
    if len(persons) > 1:
        raise Fail("conflict")
    return persons.pop() if persons else None


async def check_target(drive: Any, folder_id: str, member_id: str, root: str) -> None:
    """A live folder, not tagged for another member, with --root among its ancestors."""
    meta = await _meta(drive, folder_id, app_properties=True)
    if meta.get("mimeType") != hd.FOLDER_MIME or meta.get("trashed") is not False:
        raise Fail("not_folder")
    props = meta.get("appProperties")
    tag = props.get(hd.MEMBER_PROP) if isinstance(props, dict) else None
    if tag is not None and tag != member_id:
        raise Fail("taken")
    current = meta
    for _ in range(MAX_DEPTH):
        if root in (current.get("parents") or []):
            return
        parent = _one_parent(current)
        if parent is None:
            break
        current = await _meta(drive, parent)
    raise Fail("outside_root")


async def tagged(drive: Any, member_id: str) -> list[str]:
    try:
        found = await drive.find_folders_by_app_property(hd.MEMBER_PROP, member_id, strict=True)
    except Exception:
        raise Fail("drive_error") from None
    return sorted(str(f["id"]) for f in found)


async def plan_one(pool: Any, drive: Any, member_id: str, target: str) -> dict[str, Any]:
    current = await tagged(drive, member_id)
    untag = [f for f in current if f != target]
    outcome = "in_place" if current == [target] else "would_tag"
    return record(member_id, outcome, target, untag)


async def apply_one(pool: Any, drive: Any, member_id: str, target: str) -> dict[str, Any]:
    try:
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute(f"SET LOCAL lock_timeout = {int(CARD_EDIT_LOCK_TIMEOUT_MS)}")
            await conn.execute(_LOCK_SQL, member_id)
            current = await tagged(drive, member_id)
            if current == [target]:
                return record(member_id, "in_place", target)
            untag = [f for f in current if f != target]
            try:
                if target not in current:
                    await drive.set_app_properties(target, {hd.MEMBER_PROP: member_id})
                for old in untag:
                    await drive.set_app_properties(old, {hd.MEMBER_PROP: None})
            except Exception:
                raise Fail("drive_error") from None
            after = await tagged(drive, member_id)
            outcome = "tagged" if after == [target] else "verify_failed"
            return record(member_id, outcome, target, untag)
    except Fail:
        raise
    except _LOCK_ERRORS:
        raise Fail("lock_timeout") from None
    except Exception:
        raise Fail("db_error") from None


async def run(
    pool: Any,
    drive: Any,
    *,
    root: str,
    pairs: dict[str, str],
    apply: bool,
    out: Callable[[dict[str, Any]], None],
) -> int:
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(_CARDS_SQL)
    except Exception:
        out({"failed": "db_error"})
        return 1
    cards = {str(r["m"]): str(r["p"]) for r in rows}
    results: dict[str, dict[str, Any]] = {
        m: record(m, "unknown_member", f) for m, f in pairs.items() if m not in cards
    }
    targets: dict[str, str] = {}
    for member_id, profile in cards.items():
        pair = pairs.get(member_id)
        try:
            derived = await derive(drive, verified_files(profile))
            if pair is not None and derived is not None and pair != derived:
                raise Fail("conflict")
            target = pair or derived
            if target is None:
                results[member_id] = record(member_id, "no_target")
                continue
            await check_target(drive, target, member_id, root)
            targets[member_id] = target
        except Fail as exc:
            results[member_id] = record(member_id, exc.code, pair)
    claims = Counter(targets.values())
    step = apply_one if apply else plan_one
    for member_id, target in targets.items():
        if claims[target] > 1:
            results[member_id] = record(member_id, "shared", target)
            continue
        try:
            results[member_id] = await step(pool, drive, member_id, target)
        except Fail as exc:
            results[member_id] = record(member_id, exc.code, target)
    for member_id in sorted(results):
        out(results[member_id])
    summary = Counter(r["outcome"] for r in results.values())
    out({"summary": dict(sorted(summary.items()))})
    return 1 if any(outcome in ERRORS for outcome in summary) else 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="tag_hr_person_folders.py")
    parser.add_argument("--root", required=True)
    parser.add_argument("--pair", action="append", default=[], metavar="MEMBER=FOLDER")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if not _DRIVE_ID.fullmatch(args.root):
        parser.error("--root is not a Drive id")
    pairs: dict[str, str] = {}
    for value in args.pair:
        member_id, sep, folder_id = value.partition("=")
        if not sep or not member_id or member_id in pairs or not _DRIVE_ID.fullmatch(folder_id):
            parser.error("--pair takes MEMBER=FOLDER, a Drive id, once per member")
        pairs[member_id] = folder_id
    args.pairs = pairs
    return args


def _print(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, sort_keys=True) + "\n")
    sys.stdout.flush()


async def _main(argv: list[str]) -> int:
    args = parse_args(argv)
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
            pool, drive, root=args.root, pairs=args.pairs, apply=args.apply, out=_print
        )
    finally:
        await pool.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    sys.exit(asyncio.run(_main(sys.argv[1:])))
