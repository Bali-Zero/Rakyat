"""Durable bounded register of Drive files skipped after a permanent 403 refusal."""

import json
from datetime import UTC, datetime
from typing import Any

FORBIDDEN_KEY = "drive_poll_forbidden_files"
MAX_ENTRIES = 200


def _decode_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str) or not raw:
        return {"files": [], "dropped": 0}
    try:
        decoded = json.loads(raw)
    except ValueError:
        return {"files": [], "dropped": 0}
    if not isinstance(decoded, dict):
        return {"files": [], "dropped": 0}
    files = decoded.get("files")
    dropped = decoded.get("dropped")
    if (
        not isinstance(files, list)
        or not isinstance(dropped, int)
        or isinstance(dropped, bool)
        or dropped < 0
    ):
        return {"files": [], "dropped": 0}
    entries = [dict(entry) for entry in files if isinstance(entry, dict)]
    entries.sort(key=lambda entry: str(entry.get("last_seen") or ""), reverse=True)
    return {"files": entries, "dropped": dropped}


def merge_forbidden(
    entries: list[dict[str, Any]],
    *,
    file_id: str,
    folder_id: str | None,
    client_id: int | None,
    reason: str,
    now_iso: str,
    dropped: int = 0,
) -> dict[str, Any]:
    """Merge one refused file by Drive file id and cap the list at MAX_ENTRIES."""
    updated = [dict(entry) for entry in entries]
    for entry in updated:
        if entry.get("file_id") == file_id:
            entry["folder_id"] = folder_id
            entry["client_id"] = client_id
            entry["last_seen"] = now_iso
            entry["reason"] = reason
            entry["times"] = int(entry.get("times") or 0) + 1
            break
    else:
        updated.append(
            {
                "file_id": file_id,
                "folder_id": folder_id,
                "client_id": client_id,
                "reason": reason,
                "first_seen": now_iso,
                "last_seen": now_iso,
                "times": 1,
            }
        )
    updated.sort(key=lambda entry: str(entry.get("last_seen") or ""), reverse=True)
    removed = max(0, len(updated) - MAX_ENTRIES)
    return {"files": updated[:MAX_ENTRIES], "dropped": dropped + removed}


async def record_forbidden_file(
    conn: Any,
    *,
    file_id: str,
    folder_id: str | None,
    client_id: int | None,
    reason: str,
) -> None:
    """Record or refresh one permanently refused Drive file under a row lock."""
    now_iso = datetime.now(UTC).isoformat()
    async with conn.transaction():
        await conn.execute(
            """INSERT INTO system_settings (key, value, updated_at)
               VALUES ($1, '[]', NOW()) ON CONFLICT (key) DO NOTHING""",
            FORBIDDEN_KEY,
        )
        raw = await conn.fetchval(
            "SELECT value FROM system_settings WHERE key = $1 FOR UPDATE",
            FORBIDDEN_KEY,
        )
        current = _decode_state(raw)
        state = merge_forbidden(
            current["files"],
            file_id=file_id,
            folder_id=folder_id,
            client_id=client_id,
            reason=reason,
            now_iso=now_iso,
            dropped=current["dropped"],
        )
        await conn.execute(
            "UPDATE system_settings SET value = $2, updated_at = NOW() WHERE key = $1",
            FORBIDDEN_KEY,
            json.dumps(state),
        )


async def forget_forbidden_file(conn: Any, *, file_id: str) -> None:
    """Drop a refused file once it is registered; read first and lock only when present."""
    current = await read_forbidden_files(conn)
    if not any(entry.get("file_id") == file_id for entry in current["files"]):
        return
    async with conn.transaction():
        raw = await conn.fetchval(
            "SELECT value FROM system_settings WHERE key = $1 FOR UPDATE",
            FORBIDDEN_KEY,
        )
        locked = _decode_state(raw)
        remaining = [entry for entry in locked["files"] if entry.get("file_id") != file_id]
        if len(remaining) == len(locked["files"]):
            return
        await conn.execute(
            "UPDATE system_settings SET value = $2, updated_at = NOW() WHERE key = $1",
            FORBIDDEN_KEY,
            json.dumps({"files": remaining, "dropped": locked["dropped"]}),
        )


async def read_forbidden_files(conn: Any) -> dict[str, Any]:
    """Read the refused-file register (``{"files": [...], "dropped": int}``)."""
    raw = await conn.fetchval(
        "SELECT value FROM system_settings WHERE key = $1",
        FORBIDDEN_KEY,
    )
    return _decode_state(raw)
