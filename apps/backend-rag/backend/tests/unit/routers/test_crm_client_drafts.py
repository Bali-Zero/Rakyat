"""Unit and request-level tests for CRM client outbound drafts queue (Wave 2A — Legge 5)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import jwt
import pytest
from fastapi import FastAPI, Request
from pydantic import ValidationError

from backend.app.dependencies import get_database_pool
from backend.app.routers import crm_client_drafts as mod
from backend.app.setup.router_manifest import ROUTER_MANIFEST, routers_for_group
from backend.db.migration_base import split_migration_sql


def _addr(user: str, domain: str = "example.test") -> str:
    return user + "@" + domain


class _FakeTx:
    async def __aenter__(self) -> _FakeTx:
        return self

    async def __aexit__(self, *_args: Any) -> bool:
        return False


class _FakeDraftsDB:
    """In-memory asyncpg connection simulating clients, practices, and drafts."""

    def __init__(self) -> None:
        now = datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)
        self.clients: dict[int, dict[str, Any]] = {
            101: {
                "id": 101,
                "last_interaction_date": None,
                "deleted_at": None,
            },
            102: {
                "id": 102,
                "last_interaction_date": None,
                "deleted_at": None,
            },
        }
        self.practices: dict[int, dict[str, Any]] = {
            501: {"id": 501, "client_id": 101, "updated_at": now},
            502: {"id": 502, "client_id": 102, "updated_at": now},
        }
        self.drafts: dict[int, dict[str, Any]] = {}
        self.next_draft_id = 1
        self.activity_log: list[tuple[Any, ...]] = []

    def transaction(self) -> _FakeTx:
        return _FakeTx()

    async def fetchval(self, sql: str, *args: Any) -> Any:
        if "FROM clients WHERE id = $1" in sql:
            cid = int(args[0])
            c = self.clients.get(cid)
            return cid if c and c["deleted_at"] is None else None
        if "SELECT client_id FROM practices WHERE id = $1" in sql:
            p = self.practices.get(int(args[0]))
            return p["client_id"] if p else None
        raise AssertionError(f"Unexpected fetchval SQL: {sql}")

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        if "FROM client_outbound_drafts" in sql:
            cid = int(args[0])
            rows = [dict(r) for r in self.drafts.values() if r["client_id"] == cid]
            if "'needs_reconciliation'" in sql and "AND status IN (" in sql:
                rows = [
                    r
                    for r in rows
                    if r["status"]
                    in (
                        "pending_review",
                        "send_failed",
                        "needs_reconciliation",
                        "queued",
                        "approved_sending",
                    )
                ]
            elif "AND status = $2" in sql:
                rows = [r for r in rows if r["status"] == args[1]]
            return rows
        raise AssertionError(f"Unexpected fetch SQL: {sql}")

    async def fetchrow(self, sql: str, *args: Any) -> dict[str, Any] | None:
        now = datetime.now(tz=timezone.utc)
        if "INSERT INTO client_outbound_drafts" in sql:
            has_marker = "ON CONFLICT (client_id, dedup_marker)" in sql
            cid = int(args[0])
            if has_marker:
                marker = args[6]
                for existing in self.drafts.values():
                    if existing["client_id"] == cid and existing["dedup_marker"] == marker:
                        return None
                row = {
                    "id": self.next_draft_id,
                    "client_id": cid,
                    "practice_id": args[1],
                    "channel": args[2],
                    "language": args[3],
                    "subject": args[4],
                    "body": args[5],
                    "dedup_marker": marker,
                    "owner_team": args[7],
                    "assigned_backup_email": args[8],
                    "status": "pending_review",
                    "attempt_token": None,
                    "created_by": args[9],
                    "approved_by": None,
                    "approved_at": None,
                    "sent_at": None,
                    "send_error": None,
                    "external_message_id": None,
                    "created_at": now,
                    "updated_at": now,
                }
            else:
                row = {
                    "id": self.next_draft_id,
                    "client_id": cid,
                    "practice_id": args[1],
                    "channel": args[2],
                    "language": args[3],
                    "subject": args[4],
                    "body": args[5],
                    "dedup_marker": None,
                    "owner_team": args[6],
                    "assigned_backup_email": args[7],
                    "status": "pending_review",
                    "attempt_token": None,
                    "created_by": args[8],
                    "approved_by": None,
                    "approved_at": None,
                    "sent_at": None,
                    "send_error": None,
                    "external_message_id": None,
                    "created_at": now,
                    "updated_at": now,
                }
            self.drafts[self.next_draft_id] = row
            self.next_draft_id += 1
            return dict(row)

        if "FROM client_outbound_drafts" in sql and "dedup_marker = $2" in sql:
            cid, marker = int(args[0]), args[1]
            for r in self.drafts.values():
                if r["client_id"] == cid and r["dedup_marker"] == marker:
                    return dict(r)
            return None

        if "FROM client_outbound_drafts" in sql and "WHERE id = $1 AND client_id = $2" in sql:
            did, cid = int(args[0]), int(args[1])
            r = self.drafts.get(did)
            return dict(r) if r and r["client_id"] == cid else None

        if "UPDATE client_outbound_drafts" in sql:
            did = int(args[0])
            r = self.drafts[did]
            if "SET language = $3" in sql:
                r["language"], r["subject"], r["body"] = args[2], args[3], args[4]
            elif "SET status = 'dismissed'" in sql:
                r["status"] = "dismissed"
                r["approved_by"] = args[2]
                r["attempt_token"] = None
            else:
                raise AssertionError(f"Unhandled draft UPDATE fetchrow SQL: {sql}")
            r["updated_at"] = now
            return dict(r)

        raise AssertionError(f"Unexpected fetchrow SQL: {sql}")

    async def execute(self, sql: str, *args: Any) -> None:
        if "INSERT INTO activity_log" in sql:
            self.activity_log.append(args)
            return
        raise AssertionError(f"Unexpected execute SQL: {sql}")


def _make_pool(db: _FakeDraftsDB) -> MagicMock:
    pool = MagicMock()
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=db)
    cm.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=cm)
    return pool


def test_router_manifest_and_migration_463_rollback_contract() -> None:
    names = [spec.name for spec in ROUTER_MANIFEST]
    assert "crm_client_drafts" in names
    for group in ("api", "rag"):
        group_names = [spec.name for spec in routers_for_group(group)]
        assert "crm_client_drafts" in group_names

    mig_path = (
        Path(__file__).resolve().parents[3] / "db/migrations_v2/463_client_outbound_drafts.sql"
    )
    sql = mig_path.read_text(encoding="utf-8")
    up_sql, down_sql = split_migration_sql(sql)
    assert "CREATE TABLE public.client_outbound_drafts" in up_sql
    assert "'queued'" in up_sql
    assert "'needs_reconciliation'" in up_sql
    assert "attempt_token TEXT NULL" in up_sql
    assert "nuzantara_readonly" in up_sql
    assert down_sql is not None
    assert "DROP TABLE IF EXISTS public.client_outbound_drafts" in down_sql


def test_payload_validation_rules() -> None:
    d_wa = mod.ClientDraftCreate(
        practice_id=501,
        channel="whatsapp",
        language="en",
        body="Quick follow-up on your visa renewal documents.",
        dedup_marker="[naga:dedup:worker-open-practice:501]",
        owner_team="visa",
        created_by="naga-ops-worker",
    )
    assert d_wa.dedup_marker == "[naga:dedup:worker-open-practice:501]"

    d_worker = mod.ClientDraftCreate(
        channel="whatsapp",
        body="Follow-up draft.",
        dedup_marker="[naga:worker:open:practice:501]",
    )
    assert d_worker.dedup_marker == "[naga:worker:open:practice:501]"

    with pytest.raises(ValidationError):
        mod.ClientDraftCreate(channel="email", body="Missing subject")

    with pytest.raises(ValidationError):
        mod.ClientDraftCreate(channel="whatsapp", body="Bad marker", dedup_marker="not-a-marker")


@pytest.mark.asyncio
async def test_request_level_real_get_current_user_legge5_idempotency_and_crud() -> None:
    """Exercise REAL get_current_user across middleware state & Bearer JWT + dedup + CRUD."""
    db = _FakeDraftsDB()
    pool = _make_pool(db)
    signing_key = "k" * 40

    app = FastAPI()
    app.include_router(mod.router)
    app.dependency_overrides[get_database_pool] = lambda: pool

    injected_user: dict[str, Any] = {}

    @app.middleware("http")
    async def _attach_middleware_state(request: Request, call_next: Any) -> Any:
        if injected_user:
            request.state.user = dict(injected_user)
            request.state.auth_type = injected_user.get("auth_method", "unknown")
        return await call_next(request)

    baseline_practice_ts = db.practices[501]["updated_at"]

    with (
        patch("backend.app.routers.crm_client_drafts.verify_client_access", new=AsyncMock()),
        patch("backend.app.core.config.settings.jwt_secret_key", signing_key),
        patch("backend.app.deps.auth.is_session_revoked_sync", return_value=False),
    ):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Service key (admin_key) CAN create idempotent pending_review drafts without bumping timestamps
            injected_user.clear()
            injected_user.update(
                {
                    "role": "admin",
                    "email": _addr("admin", "internal"),
                    "auth_method": "admin_key",
                    "user_id": "admin",
                }
            )
            payload = {
                "practice_id": 501,
                "channel": "email",
                "language": "en",
                "subject": "Sponsor letter needed",
                "body": "Please send your signed sponsor letter.",
                "dedup_marker": "[naga:dedup:worker-open-practice:501]",
                "owner_team": "visa",
                "created_by": "naga-ops-worker",
            }
            c1 = await client.post("/api/crm/clients/101/drafts", json=payload)
            assert c1.status_code == 200
            draft_id = c1.json()["id"]
            assert c1.json()["deduped"] is False
            assert c1.json()["status"] == "pending_review"
            assert db.clients[101]["last_interaction_date"] is None
            assert db.practices[501]["updated_at"] == baseline_practice_ts

            # Replay with same dedup_marker returns same id with deduped=True
            c2 = await client.post("/api/crm/clients/101/drafts", json=payload)
            assert c2.status_code == 200
            assert c2.json()["id"] == draft_id
            assert c2.json()["deduped"] is True

            # Practice mismatch rejected with 422
            bad_prac = await client.post(
                "/api/crm/clients/101/drafts",
                json={**payload, "practice_id": 502, "dedup_marker": "[naga:dedup:other:502]"},
            )
            assert bad_prac.status_code == 422

            # Service key MUST receive 403 on PATCH and dismiss (Legge 5!)
            assert (
                await client.patch(
                    f"/api/crm/clients/101/drafts/{draft_id}", json={"body": "Forbidden edit"}
                )
            ).status_code == 403
            assert (
                await client.post(f"/api/crm/clients/101/drafts/{draft_id}/dismiss")
            ).status_code == 403

            # 2. Portal client role via jwt_cookie MUST also receive 403
            injected_user.clear()
            injected_user.update(
                {
                    "role": "client",
                    "email": _addr("client101"),
                    "auth_method": "jwt_cookie",
                    "user_id": "client-101",
                }
            )
            assert (
                await client.patch(
                    f"/api/crm/clients/101/drafts/{draft_id}", json={"body": "Client edit"}
                )
            ).status_code == 403
            assert (
                await client.post(f"/api/crm/clients/101/drafts/{draft_id}/dismiss")
            ).status_code == 403

            # 3. Real human staff via jwt_cookie CAN list & edit
            injected_user.clear()
            injected_user.update(
                {
                    "role": "team",
                    "email": _addr("advisor.visa"),
                    "auth_method": "jwt_cookie",
                    "user_id": "tm-uuid-42",
                }
            )
            listed = await client.get("/api/crm/clients/101/drafts?status=actionable")
            assert listed.status_code == 200
            assert listed.json()["count"] == 1

            edit_resp = await client.patch(
                f"/api/crm/clients/101/drafts/{draft_id}",
                json={"body": "Edited via real jwt_cookie session."},
            )
            assert edit_resp.status_code == 200
            assert edit_resp.json()["body"] == "Edited via real jwt_cookie session."

            # 4. Real human staff via Authorization: Bearer JWT CAN dismiss
            injected_user.clear()
            bearer = jwt.encode(
                {
                    "email": _addr("advisor.visa"),
                    "user_id": "tm-uuid-42",
                    "role": "team",
                    "type": "access",
                    "exp": int(datetime.now(timezone.utc).timestamp()) + 3600,
                },
                signing_key,
                algorithm="HS256",
            )
            dismiss_resp = await client.post(
                f"/api/crm/clients/101/drafts/{draft_id}/dismiss",
                headers={"Authorization": f"Bearer {bearer}"},
            )
            assert dismiss_resp.status_code == 200
            assert dismiss_resp.json()["status"] == "dismissed"

            # Dismissed draft cannot be edited (409)
            edit_after_dismiss = await client.patch(
                f"/api/crm/clients/101/drafts/{draft_id}",
                headers={"Authorization": f"Bearer {bearer}"},
                json={"body": "Too late"},
            )
            assert edit_after_dismiss.status_code == 409
