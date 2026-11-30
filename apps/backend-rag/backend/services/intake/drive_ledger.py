"""Record and verify a name-free Drive changes ledger; move its cursor by CAS only."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.services.intake.drive_adapter import _CURSOR_KEY, _failure_summary, _parse_cursor

logger = logging.getLogger(__name__)
FIELDS = (
    "nextPageToken,newStartPageToken,changes(fileId,removed,time,file(mimeType,parents,trashed))"
)


def _now():
    return datetime.now(UTC).isoformat()


def _create(path: Path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if stat.S_IMODE(path.parent.stat().st_mode) != 0o700:
        raise ValueError("ledger directory must have mode 0700")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.fchmod(fd, 0o600)
    return os.fdopen(fd, "wb")


def _line(obj):
    return (json.dumps(obj, separators=(",", ":")) + "\n").encode()


async def _cursor(pool):
    async with pool.acquire() as conn:
        return await conn.fetchval("SELECT value FROM system_settings WHERE key = $1", _CURSOR_KEY)


async def record(pool, drive, scope, path: Path):
    raw = await _cursor(pool)
    token, held = _parse_cursor(raw)
    if not token or not scope:
        raise ValueError("cursor and scope required")
    digest = hashlib.sha256()
    pages = changes = 0
    seen = set()
    with _create(path) as out:

        def write(obj: dict[str, Any]) -> None:
            line = _line(obj)
            out.write(line)
            digest.update(line)

        write({"kind": "header", "t0": token, "held": held, "scope": scope, "started_at": _now()})
        while True:
            if token in seen:
                raise ValueError("repeated page token")
            seen.add(token)
            for attempt in range(4):
                try:
                    request = drive.service.changes().list(
                        pageToken=token,
                        fields=FIELDS,
                        supportsAllDrives=True,
                        includeItemsFromAllDrives=True,
                        pageSize=1000,
                    )
                    page = await asyncio.to_thread(request.execute)
                    break
                except Exception as exc:
                    logger.warning(
                        "page fetch failed token=%s attempt=%d (%s)",
                        token,
                        attempt + 1,
                        _failure_summary(exc),
                    )
                    if attempt == 3:
                        raise
                    await asyncio.sleep(2**attempt)
            nxt = page.get("nextPageToken") or None
            end = page.get("newStartPageToken") if not nxt else None
            if not isinstance(nxt or end, str) or not (nxt or end):
                raise ValueError("missing continuation token")
            write(
                {
                    "kind": "page",
                    "page": pages,
                    "page_token": token,
                    "next_token": nxt,
                    "end_token": end,
                }
            )
            for change in page.get("changes", []):
                file = change.get("file") or {}
                write(
                    {
                        "kind": "change",
                        "page": pages,
                        "page_token": token,
                        "file_id": change.get("fileId"),
                        "removed": bool(change.get("removed")),
                        "trashed": bool(file.get("trashed")),
                        "mime": file.get("mimeType"),
                        "parents": file.get("parents", []),
                        "time": change.get("time"),
                    }
                )
                changes += 1
            pages += 1
            if not nxt:
                out.write(
                    _line(
                        {
                            "kind": "footer",
                            "t1": end,
                            "pages": pages,
                            "changes": changes,
                            "body_sha256": digest.hexdigest(),
                        }
                    )
                )
                break
            token = nxt
    logger.info("ledger recorded pages=%d changes=%d", pages, changes)
    return {"pages": pages, "changes": changes, "t1": end}


def verify(path: Path) -> dict[str, Any]:
    digest = hashlib.sha256()
    header = footer = None
    pages = count = removed = native = 0
    ids = set()
    expected = current = None
    seen = set()
    with path.open("rb") as source:
        for line in source:
            if not line.endswith(b"\n") or footer is not None:
                raise ValueError("invalid ledger framing")
            obj = json.loads(line)
            if not isinstance(obj, dict):
                raise ValueError("invalid ledger line")
            kind = obj.get("kind")
            if kind == "footer":
                footer = obj
                continue
            digest.update(line)
            if header is None:
                if kind != "header" or not isinstance(obj.get("t0"), str) or not obj["t0"]:
                    raise ValueError("invalid header")
                header, expected = obj, obj["t0"]
            elif kind == "page":
                token, nxt, end = (
                    obj.get("page_token"),
                    obj.get("next_token") or None,
                    obj.get("end_token"),
                )
                if (
                    expected is None
                    or token != expected
                    or token in seen
                    or obj.get("page") != pages
                    or (nxt is None) == (end is None)
                    or not isinstance(nxt or end, str)
                    or not (nxt or end)
                ):
                    raise ValueError("invalid page chain")
                seen.add(token)
                current, expected = token, nxt
                last_end = end
                pages += 1
            elif kind == "change":
                if (
                    current is None
                    or obj.get("page") != pages - 1
                    or obj.get("page_token") != current
                ):
                    raise ValueError("invalid change page")
                if type(obj.get("removed")) is not bool or type(obj.get("trashed")) is not bool:
                    raise ValueError("invalid change flags")
                fid, mime = obj.get("file_id"), obj.get("mime")
                if (fid is not None and not isinstance(fid, str)) or (
                    mime is not None and not isinstance(mime, str)
                ):
                    raise ValueError("invalid change fields")
                if fid:
                    ids.add(fid)
                count += 1
                if obj["removed"] or obj["trashed"]:
                    removed += 1
                elif mime and mime.startswith("application/vnd.google-apps"):
                    native += 1
            else:
                raise ValueError("invalid ledger line")
    if (
        header is None
        or footer is None
        or not pages
        or expected is not None
        or footer.get("t1") != last_end
        or footer.get("pages") != pages
        or footer.get("changes") != count
        or footer.get("body_sha256") != digest.hexdigest()
    ):
        raise ValueError("incomplete ledger")
    return {
        "header": header,
        "footer": footer,
        "counts": {
            "changes": count,
            "unique_file_ids": len(ids),
            "removed_trashed": removed,
            "google_native": native,
            "others": count - removed - native,
        },
    }


async def _cas(pool, expected, value, previous=None):
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "UPDATE system_settings SET value = $1, updated_at = now() "
            "WHERE key = $2 AND value::jsonb->>'token' = $3 "
            "AND ($4::text IS NULL OR value::text = $4) RETURNING value",
            value,
            _CURSOR_KEY,
            expected,
            previous,
        )


async def skip(pool, path: Path, *, apply=False):
    ledger = verify(path)
    t0, t1 = ledger["header"]["t0"], ledger["footer"]["t1"]
    previous = await _cursor(pool)
    if _parse_cursor(previous)[0] != t0:
        raise ValueError("cursor moved")
    if apply:
        receipt = Path(str(path) + ".skip.json")
        out = _create(receipt)
        try:
            with out:
                out.write(
                    _line(
                        {
                            "previous": previous,
                            "t0": t0,
                            "t1": t1,
                            "time": _now(),
                            "body_sha256": ledger["footer"]["body_sha256"],
                        }
                    )
                )
                out.flush()
                os.fsync(out.fileno())
        except BaseException:
            receipt.unlink(missing_ok=True)
            raise
        # Keep the receipt on an ambiguous DB error: the update may have committed.
        result = await _cas(pool, t0, json.dumps({"token": t1}), previous)
        if result is None:
            receipt.unlink()
            raise ValueError("cursor moved")
    return {"apply": apply, "from_token": t0, "to_token": t1}


async def restore(pool, path: Path, *, apply=False, force=False):
    ledger = verify(path)
    receipt = json.loads(Path(str(path) + ".skip.json").read_text())
    t0, t1 = ledger["header"]["t0"], ledger["footer"]["t1"]
    if not isinstance(receipt, dict) or not all(
        isinstance(receipt.get(key), str) and receipt[key]
        for key in ("previous", "t0", "t1", "time", "body_sha256")
    ):
        raise ValueError("invalid receipt")
    previous = receipt["previous"]
    if (
        receipt.get("t0") != t0
        or receipt.get("t1") != t1
        or receipt.get("body_sha256") != ledger["footer"]["body_sha256"]
        or _parse_cursor(previous)[0] != t0
    ):
        raise ValueError("invalid receipt")
    current = await _cursor(pool)
    token = _parse_cursor(current)[0]
    if not token or (token != t1 and not force):
        raise ValueError("cursor moved")
    if apply and await _cas(pool, token, previous, current) is None:
        raise ValueError("cursor moved")
    return {"apply": apply, "from_token": token, "to_token": t0}
