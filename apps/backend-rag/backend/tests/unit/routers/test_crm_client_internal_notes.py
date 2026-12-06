"""Unit tests for POST /api/crm/clients/{client_id}/internal-notes (atomic, idempotent append)."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from backend.app.routers.crm_clients import (
    ClientInternalNoteAppend,
    ClientUpdate,
    _preserve_appended_note_lines,
    append_client_internal_note,
    update_client,
)

MOD = "backend.app.routers.crm_clients"
ADMIN_USER = {"email": "admin" + "@" + "internal", "role": "admin"}


class _Tx:
    def __init__(self, conn: _FakeConn) -> None:
        self.conn = conn

    async def __aenter__(self) -> _Tx:
        self.conn.in_tx = True
        return self

    async def __aexit__(self, *args: Any) -> bool:
        self.conn.in_tx = False
        for lock in self.conn.held_locks:
            lock.release()
        self.conn.held_locks.clear()
        return False


class _FakeConn:
    def __init__(self, store: dict[int, dict[str, Any]], locks: dict[int, asyncio.Lock]) -> None:
        self.store = store
        self.locks = locks
        self.in_tx = False
        self.held_locks: list[asyncio.Lock] = []
        self.sql_log: list[str] = []
        self.activity_rows: list[tuple[Any, ...]] = []

    def transaction(self) -> _Tx:
        return _Tx(self)

    async def fetchval(self, sql: str, *args: Any) -> Any:
        self.sql_log.append(sql)
        if "SELECT notes FROM clients" in sql and "FOR UPDATE" in sql:
            assert self.in_tx, "FOR UPDATE must run inside a transaction"
            cid = int(args[0])
            lock = self.locks.setdefault(cid, asyncio.Lock())
            await lock.acquire()
            self.held_locks.append(lock)
            rec = self.store.get(cid)
            return rec.get("notes") if rec else None
        return None

    async def fetchrow(self, sql: str, *args: Any) -> dict[str, Any] | None:
        self.sql_log.append(sql)
        if "FOR UPDATE" in sql:
            assert self.in_tx, "FOR UPDATE must run inside a transaction"
            cid = int(args[0])
            lock = self.locks.setdefault(cid, asyncio.Lock())
            await lock.acquire()
            self.held_locks.append(lock)
            rec = self.store.get(cid)
            if rec is None or rec.get("deleted_at") is not None:
                return None
            return dict(rec)
        if "UPDATE clients" in sql and "RETURNING *" in sql:
            cid = int(args[-1])
            self.store[cid]["notes"] = str(args[0])
            return dict(self.store[cid])
        return None

    async def execute(self, sql: str, *args: Any) -> str:
        self.sql_log.append(sql)
        if "INSERT INTO activity_log" in sql:
            self.activity_rows.append(args)
        if "UPDATE clients" in sql:
            assert "last_interaction_date" not in sql
            cid = int(args[0])
            line = str(args[1])
            await asyncio.sleep(0.01)
            cur = (self.store[cid].get("notes") or "").rstrip()
            self.store[cid]["notes"] = f"{cur}\n{line}" if cur else line
        return "OK"


class _FakePool:
    def __init__(self, store: dict[int, dict[str, Any]]) -> None:
        self.store = store
        self.locks: dict[int, asyncio.Lock] = {}
        self.conns: list[_FakeConn] = []

    def acquire(self) -> Any:
        pool = self

        class _Ctx:
            async def __aenter__(self) -> _FakeConn:
                c = _FakeConn(pool.store, pool.locks)
                pool.conns.append(c)
                return c

            async def __aexit__(self, *args: Any) -> bool:
                return False

        return _Ctx()


def test_payload_validation() -> None:
    with pytest.raises(ValidationError):
        ClientInternalNoteAppend(line="No marker here", dedup_marker="[naga:dedup:visa:k1]")
    with pytest.raises(ValidationError):
        ClientInternalNoteAppend(line="Line1\nLine2 [naga:dedup:visa:k1]", dedup_marker="[naga:dedup:visa:k1]")
    # P2 regression: whitespace-padded short marker MUST fail min_length=8 BEFORE trimming bypass
    with pytest.raises(ValidationError):
        ClientInternalNoteAppend(line="Some text x", dedup_marker=(" " * 7) + "x")
    # P2 regression: Unicode line separators (U+2028/U+2029/etc.) rejected in validator and never bisect preservation
    with pytest.raises(ValidationError):
        ClientInternalNoteAppend(
            line="Missing sponsor letter\u2028[naga:dedup:visa:k9]",
            dedup_marker="[naga:dedup:visa:k9]",
        )
    ok = ClientInternalNoteAppend(
        line="[Naga -> VISA] Check docs [naga:dedup:visa:k1]",
        dedup_marker="[naga:dedup:visa:k1]",
    )
    assert ok.dedup_marker in ok.line
    # Helper preserves complete '\n'-delimited marked lines even if text contains U+2028
    preserved = _preserve_appended_note_lines(
        "Onboarding\nMissing sponsor\u2028[naga:dedup:visa:k1]",
        "Onboarding\nCalled client",
    )
    assert "Called client" in preserved
    assert "Missing sponsor\u2028[naga:dedup:visa:k1]" in preserved


@pytest.mark.asyncio
async def test_atomic_append_idempotency_concurrency_and_no_last_interaction_bump() -> None:
    owner_email = "owner" + "@" + "example.test"
    tax_email = "tax" + "@" + "example.test"
    store: dict[int, dict[str, Any]] = {
        101: {
            "id": 101,
            "notes": "Existing onboarding note.",
            "assigned_to": owner_email,
            "tax_consultant": tax_email,
            "deleted_at": None,
        }
    }
    pool = _FakePool(store)

    p1 = ClientInternalNoteAppend(
        line="[Naga -> VISA] Missing docs [naga:dedup:visa:k1]",
        dedup_marker="[naga:dedup:visa:k1]",
    )
    p2 = ClientInternalNoteAppend(
        line="[Naga -> ACCOUNTING] Unpaid invoice [naga:dedup:accounting:k1]",
        dedup_marker="[naga:dedup:accounting:k1]",
    )

    with (
        patch(f"{MOD}.verify_client_access", new=AsyncMock(return_value=None)),
        patch(f"{MOD}.invalidate_cache", new=AsyncMock(return_value=None)) as mock_inv,
    ):
        # Concurrent calls: two identical p1 + one distinct p2 must serialize cleanly via FOR UPDATE!
        r1a, r1b, r2 = await asyncio.gather(
            append_client_internal_note(p1, client_id=101, db_pool=pool, current_user=ADMIN_USER),
            append_client_internal_note(p1, client_id=101, db_pool=pool, current_user=ADMIN_USER),
            append_client_internal_note(p2, client_id=101, db_pool=pool, current_user=ADMIN_USER),
        )
        assert sorted([r1a.appended, r1b.appended]) == [False, True]
        assert sorted([r1a.deduped, r1b.deduped]) == [False, True]
        assert r2.appended is True and r2.deduped is False
        assert r1a.client_assigned_to == owner_email
        assert r1a.tax_consultant == tax_email
        assert mock_inv.await_count == 2  # only invalidated when appended=True

        notes = store[101]["notes"]
        assert notes.startswith("Existing onboarding note.\n")
        assert notes.count("[naga:dedup:visa:k1]") == 1
        assert notes.count("[naga:dedup:accounting:k1]") == 1

        # Retry after timeout/drop is strictly idempotent
        r_retry = await append_client_internal_note(p1, client_id=101, db_pool=pool, current_user=ADMIN_USER)
        assert r_retry.appended is False and r_retry.deduped is True
        assert notes.count("[naga:dedup:visa:k1]") == 1

        # P1 regression: activity_log performed_by MUST NOT contain raw staff email
        all_activity = [row for conn in pool.conns for row in conn.activity_rows]
        assert len(all_activity) == 2
        for act in all_activity:
            assert ADMIN_USER["email"] not in str(act[3])
            assert "@" not in str(act[3])


@pytest.mark.asyncio
async def test_stale_patch_save_preserves_concurrently_appended_internal_notes() -> None:
    """Edit Client form loaded before append MUST NOT erase the appended marked line on save."""
    from datetime import datetime, timezone

    owner_email = "owner" + "@" + "example.test"
    now = datetime.now(tz=timezone.utc)
    store: dict[int, dict[str, Any]] = {
        101: {
            "id": 101,
            "uuid": "00000000-0000-0000-0000-000000000101",
            "full_name": "Example Client",
            "status": "active",
            "client_type": "individual",
            "notes": "Onboarding",
            "assigned_to": owner_email,
            "tax_consultant": None,
            "tags": [],
            "custom_fields": {},
            "created_at": now,
            "updated_at": now,
            "deleted_at": None,
        }
    }
    pool = _FakePool(store)

    # 1. Staff loads form with notes="Onboarding"; meanwhile append commits a marked line
    append_payload = ClientInternalNoteAppend(
        line="[Naga -> VISA] Missing sponsor letter [naga:dedup:visa:k9]",
        dedup_marker="[naga:dedup:visa:k9]",
    )
    with (
        patch(f"{MOD}.verify_client_access", new=AsyncMock(return_value=None)),
        patch(f"{MOD}.invalidate_cache", new=AsyncMock(return_value=None)),
    ):
        res_append = await append_client_internal_note(
            append_payload, client_id=101, db_pool=pool, current_user=ADMIN_USER
        )
        assert res_append.appended is True

        # 2. Staff saves stale form ("Onboarding\nCalled client") via PATCH /{client_id}
        stale_patch = ClientUpdate(notes="Onboarding\nCalled client")
        res_patch = await update_client(
            updates=stale_patch, client_id=101, db_pool=pool, current_user=ADMIN_USER
        )
        assert "Called client" in (res_patch.notes or "")
        assert "[naga:dedup:visa:k9]" in (res_patch.notes or "")
        assert "[naga:dedup:visa:k9]" in store[101]["notes"]


@pytest.mark.asyncio
async def test_append_internal_note_404_when_missing_or_deleted() -> None:
    pool = _FakePool({202: {"id": 202, "notes": "", "assigned_to": None, "tax_consultant": None, "deleted_at": "2026-01-01"}})
    payload = ClientInternalNoteAppend(
        line="[Naga -> OPS] Check [naga:dedup:ops:k2]",
        dedup_marker="[naga:dedup:ops:k2]",
    )
    with patch(f"{MOD}.verify_client_access", new=AsyncMock(return_value=None)):
        with pytest.raises(HTTPException) as exc_info:
            await append_client_internal_note(payload, client_id=202, db_pool=pool, current_user=ADMIN_USER)
        assert exc_info.value.status_code == 404
