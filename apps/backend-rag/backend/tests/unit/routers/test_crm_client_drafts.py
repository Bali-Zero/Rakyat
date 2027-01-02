"""Unit and request-level tests for CRM client outbound drafts router (Wave 2 — Legge 5)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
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
from backend.services.crm.client_messages import FACTS_SQL
from backend.services.integrations.zoho_oauth_service import OwnMailbox


def _addr(user: str, domain: str = "example.test") -> str:
    return user + "@" + domain


def _synthetic_phone(suffix: str) -> str:
    return "+" + "62" + " " + "800" + "-" + "0000" + "-" + suffix


def connected_zoho(email: str = _addr("advisor.visa"), state: str = "ready") -> MagicMock:
    """The mail service of a person whose own mailbox is in this state."""
    service = MagicMock()
    service.oauth_service.own_mailbox_state = AsyncMock(return_value=state)
    service.oauth_service.own_mailbox = AsyncMock(
        return_value=OwnMailbox(email=email, account_id="42", access_token="token")
    )
    service.oauth_service.can_connect = MagicMock(return_value=True)
    return service


class _FakeTx:
    async def __aenter__(self) -> _FakeTx:
        return self

    async def __aexit__(self, *_args: Any) -> bool:
        return False


class _FakeDraftsDB:
    """In-memory asyncpg connection simulating clients, practices, drafts, and meta_inbox."""

    def __init__(self) -> None:
        now = datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)
        self.clients: dict[int, dict[str, Any]] = {
            101: {
                "id": 101,
                "email": _addr("client101"),
                "whatsapp": _synthetic_phone("0101"),
                "phone": _synthetic_phone("0101"),
                "notes": "Baseline onboarding note.",
                "last_interaction_date": None,
                "deleted_at": None,
            },
            102: {
                "id": 102,
                "email": "",
                "whatsapp": _synthetic_phone("0102"),
                "phone": None,
                "notes": "",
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
        self.wa_threads: dict[str, int] = {}
        self.wa_messages: list[dict[str, Any]] = []
        self.wa_outbox: list[dict[str, Any]] = []
        self.activity_log: list[tuple[Any, ...]] = []
        self.fail_activity_log: bool = False
        self.fail_next_finalizations: int = 0
        self.facts: dict[int, dict[str, Any]] = {}
        self.staff: list[str] = []
        #: What somebody else does to the draft just before the last look at the claim.
        self.before_renewal: Callable[[dict[str, Any]], None] | None = None

    def transaction(self) -> _FakeTx:
        return _FakeTx()

    async def fetchval(self, sql: str, *args: Any) -> Any:
        if "SELECT COALESCE(notes, '')" in sql and "FROM clients" in sql:
            c = self.clients.get(int(args[0]))
            return (c["notes"] or "") if c and c["deleted_at"] is None else ""
        if "FROM clients WHERE id = $1" in sql:
            cid = int(args[0])
            c = self.clients.get(cid)
            return cid if c and c["deleted_at"] is None else None
        if "SELECT client_id FROM practices WHERE id = $1" in sql:
            p = self.practices.get(int(args[0]))
            return p["client_id"] if p else None
        raise AssertionError(f"Unexpected fetchval SQL: {sql}")

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        if sql == FACTS_SQL:
            facts = self.facts.get(int(args[0]))
            return [facts] if facts else []
        if "FROM team_members" in sql:
            return [{"email": email, "name": "Rio"} for email in self.staff]
        if "SELECT id" in sql and "status IN ('queued', 'approved_sending')" in sql:
            cid = int(args[0])
            return [
                {"id": r["id"]}
                for r in self.drafts.values()
                if r["client_id"] == cid and r["status"] in ("queued", "approved_sending")
            ]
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
            if "RETURNING id\n" in sql:
                if self.before_renewal is not None:
                    self.before_renewal(r)
                held = r["status"] == "approved_sending" and r["attempt_token"] == args[2]
                r["approved_at"] = now if held else r["approved_at"]
                return {"id": did} if held else None
            # Enforce fencing predicate when present!
            if "AND status = 'approved_sending'" in sql and "AND attempt_token = $" in sql:
                if self.fail_next_finalizations > 0:
                    self.fail_next_finalizations -= 1
                    raise ConnectionError("simulated DB finalization disconnect")
                expected_token = args[-1]
                if r["status"] != "approved_sending" or r.get("attempt_token") != expected_token:
                    return None
            if "SET language = $3" in sql:
                r["language"], r["subject"], r["body"] = args[2], args[3], args[4]
            elif "SET status = 'dismissed'" in sql:
                r["status"] = "dismissed"
                r["approved_by"] = args[2]
                r["attempt_token"] = None
            elif "approved_by = NULL" in sql:
                r["status"] = args[2]
                r["approved_by"] = None
                r["approved_at"] = None
                r["send_error"] = args[3]
                r["attempt_token"] = None
            elif "SET status = 'needs_reconciliation'" in sql:
                r["status"] = "needs_reconciliation"
                r["send_error"] = "stale_claim_verify_zoho_sent_before_retry"
                r["attempt_token"] = None
            elif "SET status = 'sent'" in sql and "manual_reconciled_sent" in sql:
                r["status"] = "sent"
                r["sent_at"] = r["sent_at"] or now
                r["external_message_id"] = r["external_message_id"] or "manual_reconciled_sent"
                r["send_error"] = None
                r["approved_by"] = args[2]
                r["approved_at"] = r["approved_at"] or now
                r["attempt_token"] = None
            elif "SET status = 'sent'" in sql and "manual_wa_confirmed" in sql:
                r["status"] = "sent"
                r["subject"] = args[2]
                r["body"] = args[3]
                r["approved_by"] = args[4]
                r["approved_at"] = now
                r["sent_at"] = now
                r["external_message_id"] = "manual_wa_confirmed"
                r["send_error"] = None
                r["attempt_token"] = None
            elif "SET status = 'sent'" in sql and "external_message_id = $6" in sql:
                r["status"] = "sent"
                r["subject"] = args[2]
                r["body"] = args[3]
                r["approved_by"] = args[4]
                r["approved_at"] = now
                r["sent_at"] = now
                r["external_message_id"] = args[5]
                r["send_error"] = None
                r["attempt_token"] = None
            elif "SET status = 'sent'" in sql:
                r["status"] = "sent"
                r["sent_at"] = r["sent_at"] or now
                if len(args) > 2 and args[2] is not None:
                    r["external_message_id"] = args[2]
                r["send_error"] = None
                r["attempt_token"] = None
            elif "SET status = 'queued'" in sql:
                r["status"] = "queued"
                r["external_message_id"] = args[2]
                r["send_error"] = None
                r["attempt_token"] = None
            elif "SET status = 'send_failed'" in sql:
                r["status"] = "send_failed"
                r["attempt_token"] = None
                if "external_message_id = $3" in sql:
                    r["external_message_id"] = args[2]
                    r["send_error"] = args[3]
                elif "send_error = $3" in sql:
                    r["send_error"] = args[2]
                elif "stale_claim_recovered_no_wa_message" in sql:
                    r["send_error"] = "stale_claim_recovered_no_wa_message"
                elif "stale_claim_recovered_note_not_found" in sql:
                    r["send_error"] = "stale_claim_recovered_note_not_found"
            elif "SET status = $3" in sql and "external_message_id = $7" in sql:
                r["status"] = args[2]
                r["subject"] = args[3]
                r["body"] = args[4]
                r["approved_by"] = args[5]
                r["approved_at"] = now
                if args[2] == "sent":
                    r["sent_at"] = r["sent_at"] or now
                r["external_message_id"] = args[6]
                r["send_error"] = None
                r["attempt_token"] = None
            elif "SET status = $3" in sql:
                r["status"] = args[2]
                if args[3] is not None:
                    r["external_message_id"] = args[3]
                r["send_error"] = args[4]
                r["channel"] = args[5] or r["channel"]
                r["attempt_token"] = None
            else:
                raise AssertionError(f"Unhandled draft UPDATE fetchrow SQL: {sql}")
            r["updated_at"] = now
            return dict(r)

        if "SELECT id, email, whatsapp, phone" in sql:
            c = self.clients.get(int(args[0]))
            return dict(c) if c and c["deleted_at"] is None else None

        if "FROM meta_inbox_threads" in sql:
            candidates = list(args[0])
            for cand in candidates:
                if cand in self.wa_threads:
                    return {"thread_id": self.wa_threads[cand]}
            return None

        if "SELECT id, status, error FROM meta_inbox_messages WHERE id = $1" in sql:
            mid = int(args[0])
            for m in self.wa_messages:
                if m["id"] == mid:
                    return dict(m)
            return None

        if "idempotency_key LIKE $2" in sql and "FROM meta_inbox_messages" in sql:
            exact = args[0]
            prefix = str(args[1]).rstrip("%")
            matches = [
                m
                for m in self.wa_messages
                if m["idempotency_key"] == exact or str(m["idempotency_key"]).startswith(prefix)
            ]
            if not matches:
                return None
            latest = max(matches, key=lambda m: m["id"])
            return dict(latest)

        if "SELECT id, status FROM meta_inbox_messages" in sql:
            tid, idem = int(args[0]), args[1]
            for m in self.wa_messages:
                if m["thread_id"] == tid and m["idempotency_key"] == idem:
                    return dict(m)
            return None

        if "INSERT INTO meta_inbox_messages" in sql:
            tid, body, idem = int(args[0]), args[1], args[2]
            for m in self.wa_messages:
                if m["thread_id"] == tid and m["idempotency_key"] == idem:
                    return None
            mid = len(self.wa_messages) + 1000
            self.wa_messages.append(
                {
                    "id": mid,
                    "thread_id": tid,
                    "body": body,
                    "status": "queued",
                    "error": None,
                    "idempotency_key": idem,
                }
            )
            return {"id": mid, "status": "queued"}

        raise AssertionError(f"Unexpected fetchrow SQL: {sql}")

    async def execute(self, sql: str, *args: Any) -> None:
        now = datetime.now(tz=timezone.utc)
        if "INSERT INTO activity_log" in sql:
            if self.fail_activity_log:
                raise RuntimeError("simulated activity_log failure")
            self.activity_log.append(args)
            return
        if "SET status = 'approved_sending'" in sql:
            r = self.drafts[int(args[0])]
            r["status"] = "approved_sending"
            if "channel = 'email'" in sql:
                r["channel"] = "email"
            r["subject"] = args[2]
            r["body"] = args[3]
            r["approved_by"] = args[4]
            r["attempt_token"] = args[5]
            r["approved_at"] = now
            r["send_error"] = None
            return
        if "UPDATE meta_inbox_threads SET human_handling = true" in sql:
            return
        if "INSERT INTO wa_outbox" in sql:
            self.wa_outbox.append({"thread_id": args[0], "message_id": args[1]})
            return
        if "SET notes = CASE" in sql:
            c = self.clients[int(args[0])]
            cur = c["notes"] or ""
            c["notes"] = f"{cur.rstrip()}\n{args[1]}" if cur.strip() else args[1]
            return
        if "SET last_interaction_date = NOW()" in sql:
            self.clients[int(args[0])]["last_interaction_date"] = now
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
    entries = [e for e in ROUTER_MANIFEST if e.name == "crm_client_drafts"]
    assert len(entries) == 1
    assert "crm_client_drafts" in {e.name for e in routers_for_group("api")}
    assert "crm_client_drafts" in {e.name for e in routers_for_group("rag")}

    mig = (
        Path(__file__).resolve().parents[3]
        / "db"
        / "migrations_v2"
        / "463_client_outbound_drafts.sql"
    )
    forward, rollback = split_migration_sql(mig.read_text(encoding="utf-8"))
    assert "CREATE TABLE public.client_outbound_drafts" in forward
    assert "'queued'" in forward
    assert rollback is not None and "DROP TABLE IF EXISTS public.client_outbound_drafts" in rollback


def test_draft_payload_validation_enforces_subject_and_marker_format() -> None:
    with pytest.raises(ValidationError, match="subject is required"):
        mod.ClientDraftCreate(channel="email", body="Hello client")
    with pytest.raises(ValidationError, match="dedup_marker"):
        mod.ClientDraftCreate(channel="whatsapp", body="Hi", dedup_marker="bad-marker")
    with pytest.raises(ValidationError, match="NUL"):
        mod.ClientDraftCreate(channel="whatsapp", body="Hi\x00there")
    ok = mod.ClientDraftCreate(
        channel="whatsapp",
        language="id",
        body="Halo, mohon kirim dokumen paspor.",
        dedup_marker="[naga:worker:open:practice:501:waiting_documents]",
        owner_team="visa",
        assigned_backup_email=_addr("backup.visa"),
        created_by="naga-ops-worker",
    )
    assert ok.dedup_marker == "[naga:worker:open:practice:501:waiting_documents]"
    ok_wave1a = mod.ClientDraftCreate(
        channel="whatsapp",
        language="en",
        body="Quick reminder regarding your pending documents.",
        dedup_marker="[naga:dedup:worker-open-practice:501:waiting_documents]",
        owner_team="visa",
        created_by="naga-ops-worker",
    )
    assert ok_wave1a.dedup_marker == "[naga:dedup:worker-open-practice:501:waiting_documents]"


@pytest.mark.asyncio
async def test_request_level_real_get_current_user_legge5_and_staff_sessions() -> None:
    """Exercise the REAL get_current_user dependency across middleware state & Bearer JWT."""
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

    fake_zoho = connected_zoho()
    fake_zoho.send_email = AsyncMock(return_value={"message_id": "zoho-req-1"})

    with (
        patch("backend.app.routers.crm_client_drafts.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_client_drafts.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_client_drafts._get_zoho_email_service", return_value=fake_zoho
        ),
        patch("backend.app.core.config.settings.jwt_secret_key", signing_key),
        patch("backend.app.deps.auth.is_session_revoked_sync", return_value=False),
    ):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. X-Debug-Key (admin_key) via HybridAuthMiddleware state -> can create draft, 403 on edit/dismiss/send
            injected_user.clear()
            injected_user.update(
                {
                    "role": "admin",
                    "email": _addr("admin", "internal"),
                    "auth_method": "admin_key",
                    "user_id": "admin",
                }
            )
            c_resp = await client.post(
                "/api/crm/clients/101/drafts",
                json={
                    "practice_id": 501,
                    "channel": "email",
                    "language": "en",
                    "subject": "Sponsor letter needed",
                    "body": "Please send your signed sponsor letter.",
                    "dedup_marker": "[naga:dedup:worker-open-practice:501]",
                    "owner_team": "visa",
                    "created_by": "naga-ops-worker",
                },
            )
            assert c_resp.status_code == 200
            draft_id = c_resp.json()["id"]
            assert c_resp.json()["deduped"] is False

            # Service key MUST receive 403 on approve-send, PATCH, and dismiss!
            assert (
                await client.post(f"/api/crm/clients/101/drafts/{draft_id}/approve-send", json={})
            ).status_code == 403
            assert (
                await client.patch(f"/api/crm/clients/101/drafts/{draft_id}", json={"body": "Nope"})
            ).status_code == 403
            assert (
                await client.post(f"/api/crm/clients/101/drafts/{draft_id}/dismiss")
            ).status_code == 403

            # 2. All non-human service auth methods (api_key, internal_key) and portal roles
            #    (client, partner) MUST also receive 403 on approve-send, PATCH, and dismiss!
            for forbidden_identity in (
                {
                    "role": "admin",
                    "email": _addr("svc.bot", "internal"),
                    "auth_method": "api_key",
                    "user_id": "svc-api",
                },
                {
                    "role": "admin",
                    "email": _addr("svc.internal", "internal"),
                    "auth_method": "internal_key",
                    "user_id": "svc-int",
                },
                {
                    "role": "client",
                    "email": _addr("client101"),
                    "auth_method": "jwt_cookie",
                    "user_id": "client-101",
                },
                {
                    "role": "partner",
                    "email": _addr("partner101"),
                    "auth_method": "jwt_cookie",
                    "user_id": "partner-101",
                },
            ):
                injected_user.clear()
                injected_user.update(forbidden_identity)
                assert (
                    await client.post(
                        f"/api/crm/clients/101/drafts/{draft_id}/approve-send", json={}
                    )
                ).status_code == 403
                assert (
                    await client.patch(
                        f"/api/crm/clients/101/drafts/{draft_id}", json={"body": "Forbidden"}
                    )
                ).status_code == 403
                assert (
                    await client.post(f"/api/crm/clients/101/drafts/{draft_id}/dismiss")
                ).status_code == 403

            # 3. Real human staff via jwt_cookie (HybridAuthMiddleware state) CAN edit!
            injected_user.clear()
            injected_user.update(
                {
                    "role": "team",
                    "email": _addr("advisor.visa"),
                    "auth_method": "jwt_cookie",
                    "user_id": "tm-uuid-42",
                }
            )
            edit_resp = await client.patch(
                f"/api/crm/clients/101/drafts/{draft_id}",
                json={"body": "Edited via real jwt_cookie session."},
            )
            assert edit_resp.status_code == 200
            assert edit_resp.json()["body"] == "Edited via real jwt_cookie session."

            # 4. Real human staff via Authorization: Bearer JWT (Priority 2 fallback) CAN approve-send!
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
            send_resp = await client.post(
                f"/api/crm/clients/101/drafts/{draft_id}/approve-send",
                headers={"Authorization": f"Bearer {bearer}"},
                json={},
            )
            assert send_resp.status_code == 200
            assert send_resp.json()["status"] == "sent"
            assert send_resp.json()["external_message_id"] == "zoho-req-1"


@pytest.mark.asyncio
async def test_whatsapp_queued_reconciliation_manual_priority_and_claim_recovery() -> None:
    db = _FakeDraftsDB()
    pool = _make_pool(db)
    human_jwt = {
        "role": "team",
        "email": _addr("advisor.visa"),
        "auth_method": "jwt_header",
        "user_id": "tm-uuid-42",
    }

    with (
        patch("backend.app.routers.crm_client_drafts.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_client_drafts.invalidate_cache", new=AsyncMock()),
    ):
        # 1. Manual WhatsApp confirmation takes priority EVEN when 24h thread is open (zero duplicate outbox!)
        wa_digits = "62" + "800" + "0000" + "0101"
        db.wa_threads[wa_digits] = 77
        wa_manual = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="whatsapp", body="Already sent manually", created_by="naga-ops-worker"
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        res_manual = await mod.approve_and_send_client_draft(
            payload=mod.ClientDraftApproveSendRequest(confirm_manual_whatsapp=True),
            client_id=101,
            draft_id=wa_manual.id,
            db_pool=pool,
            current_user=human_jwt,
        )
        assert res_manual.status == "sent"
        assert res_manual.external_message_id == "manual_wa_confirmed"
        assert len(db.wa_outbox) == 0, (
            "Manual confirmation must NEVER enqueue a duplicate outbox row"
        )

        # 2. Open 24h WA enqueue records status='queued' (NOT prematurely 'sent', no last_interaction_date bump)
        db.clients[101]["last_interaction_date"] = None
        wa_q = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="whatsapp", body="Queued via outbox", created_by="naga-ops-worker"
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        queued = await mod.approve_and_send_client_draft(
            payload=mod.ClientDraftApproveSendRequest(),
            client_id=101,
            draft_id=wa_q.id,
            db_pool=pool,
            current_user=human_jwt,
        )
        assert queued.status == "queued"
        assert queued.sent_at is None
        assert db.clients[101]["last_interaction_date"] is None
        assert len(db.wa_outbox) == 1

        # Outbox worker marks message failed -> list_client_drafts reconciles draft to send_failed!
        db.wa_messages[0]["status"] = "failed"
        db.wa_messages[0]["error"] = "meta_window_expired"
        listed_fail = await mod.list_client_drafts(
            client_id=101, status="actionable", limit=25, db_pool=pool, current_user=human_jwt
        )
        found_fail = next(d for d in listed_fail.drafts if d.id == wa_q.id)
        assert found_fail.status == "send_failed"
        assert found_fail.send_error == "meta_window_expired"

        # Outbox worker marks message delivered -> stale approved_sending / queued reconciles to sent!
        db.drafts[wa_q.id]["status"] = "queued"
        db.wa_messages[0]["status"] = "sent"
        listed_ok = await mod.list_client_drafts(
            client_id=101, status="all", limit=25, db_pool=pool, current_user=human_jwt
        )
        found_ok = next(d for d in listed_ok.drafts if d.id == wa_q.id)
        assert found_ok.status == "sent"
        assert db.clients[101]["last_interaction_date"] is not None

        # 3. Cancellation (BaseException) during Zoho I/O recovers to needs_reconciliation (fail-closed!)
        cancelling_zoho = connected_zoho()
        cancelling_zoho.send_email = AsyncMock(side_effect=asyncio.CancelledError())
        em_cancel = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="email", subject="Cancel test", body="Body", created_by="naga-ops-worker"
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        with (
            patch(
                "backend.app.routers.crm_client_drafts._get_zoho_email_service",
                return_value=cancelling_zoho,
            ),
            pytest.raises(asyncio.CancelledError),
        ):
            await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(),
                client_id=101,
                draft_id=em_cancel.id,
                db_pool=pool,
                current_user=human_jwt,
            )
        assert db.drafts[em_cancel.id]["status"] == "needs_reconciliation"
        assert "CancelledError" in (db.drafts[em_cancel.id]["send_error"] or "")

        # Plain retry on needs_reconciliation MUST be blocked with 409 (no silent resend!)
        with pytest.raises(mod.HTTPException) as blocked_exc:
            await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(),
                client_id=101,
                draft_id=em_cancel.id,
                db_pool=pool,
                current_user=human_jwt,
            )
        assert blocked_exc.value.status_code == 409
        assert blocked_exc.value.detail == "email_delivery_uncertain_verify_sent_first"

        # 4. Phase 3 activity_log failure MUST NOT strand a completed email send in approved_sending!
        ok_zoho = connected_zoho()
        ok_zoho.send_email = AsyncMock(return_value={"message_id": "zoho-ok-99"})
        db.fail_activity_log = True
        with patch(
            "backend.app.routers.crm_client_drafts._get_zoho_email_service",
            return_value=ok_zoho,
        ):
            recovered = await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(force_retry_after_reconciliation=True),
                client_id=101,
                draft_id=em_cancel.id,
                db_pool=pool,
                current_user=human_jwt,
            )
        db.fail_activity_log = False
        assert recovered.status == "sent"
        assert recovered.external_message_id == "zoho-ok-99"

        # 5. Stale approved_sending (>5 min) reconciles from target evidence without resending!
        stale_note = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="note", body="Already appended before crash", created_by="naga-ops-worker"
            ),
            client_id=102,
            db_pool=pool,
            current_user=human_jwt,
        )
        db.drafts[stale_note.id]["status"] = "approved_sending"
        db.drafts[stale_note.id]["approved_at"] = datetime.now(tz=timezone.utc) - timedelta(
            minutes=10
        )
        db.clients[102]["notes"] = (
            f"[Draft #{stale_note.id} approved | 2026-12-07] Already appended"
        )
        reconciled_list = await mod.list_client_drafts(
            client_id=102, status="all", limit=25, db_pool=pool, current_user=human_jwt
        )
        assert next(d for d in reconciled_list.drafts if d.id == stale_note.id).status == "sent"

        stale_email = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="email",
                subject="Stale email",
                body="Check sent folder",
                created_by="naga-ops-worker",
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        db.drafts[stale_email.id]["status"] = "approved_sending"
        db.drafts[stale_email.id]["attempt_token"] = "stale-tok-1"
        db.drafts[stale_email.id]["approved_at"] = datetime.now(tz=timezone.utc) - timedelta(
            minutes=10
        )
        reconciled_em = await mod.list_client_drafts(
            client_id=101, status="actionable", limit=25, db_pool=pool, current_user=human_jwt
        )
        found_em = next(d for d in reconciled_em.drafts if d.id == stale_email.id)
        assert found_em.status == "needs_reconciliation"
        assert db.drafts[stale_email.id]["attempt_token"] is None
        assert "verify_zoho_sent" in (found_em.send_error or "")


@pytest.mark.asyncio
async def test_fenced_email_reconciliation_and_whatsapp_latest_retry_dedup() -> None:
    """Prove all 3 Round-2 backend invariants:
    1. Post-Zoho DB finalization failure retries once; if DB stays down, stale reconciliation
       transitions to non-auto-retryable needs_reconciliation (zero duplicate email send).
    2. Slow in-flight email worker is fenced by attempt_token and cannot overwrite newer state.
    3. WhatsApp retry checks the LATEST meta_inbox_messages attempt (never duplicates a queued retry).
    """
    db = _FakeDraftsDB()
    pool = _make_pool(db)
    human_jwt = {
        "role": "team",
        "email": _addr("advisor.visa"),
        "auth_method": "jwt_header",
        "user_id": "tm-uuid-42",
    }

    with (
        patch("backend.app.routers.crm_client_drafts.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_client_drafts.invalidate_cache", new=AsyncMock()),
    ):
        # --- Probe 1: Post-Zoho DB finalization failure -> transient retry succeeds; total outage blocks auto-resend ---
        em1 = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="email",
                subject="Transient blip",
                body="Body 1",
                created_by="naga-ops-worker",
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        zoho1 = connected_zoho()
        zoho1.send_email = AsyncMock(return_value={"message_id": "zoho-blip-1"})
        db.fail_next_finalizations = 1  # Fails attempt 1, succeeds on attempt 2!
        with patch(
            "backend.app.routers.crm_client_drafts._get_zoho_email_service",
            return_value=zoho1,
        ):
            res1 = await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(),
                client_id=101,
                draft_id=em1.id,
                db_pool=pool,
                current_user=human_jwt,
            )
        assert res1.status == "sent"
        assert res1.external_message_id == "zoho-blip-1"
        assert zoho1.send_email.await_count == 1

        # Now inject total finalization outage (2 failures) after Zoho succeeds:
        em2 = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="email", subject="Outage test", body="Body 2", created_by="naga-ops-worker"
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        zoho2 = connected_zoho()
        zoho2.send_email = AsyncMock(return_value={"message_id": "zoho-outage-2"})
        db.fail_next_finalizations = 2
        with (
            patch(
                "backend.app.routers.crm_client_drafts._get_zoho_email_service",
                return_value=zoho2,
            ),
            pytest.raises(mod.HTTPException) as fin_exc,
        ):
            await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(),
                client_id=101,
                draft_id=em2.id,
                db_pool=pool,
                current_user=human_jwt,
            )
        assert fin_exc.value.status_code == 503
        assert db.drafts[em2.id]["status"] == "approved_sending"

        # Even after claim ages >5m, stale reconciliation produces needs_reconciliation -> plain approve MUST 409!
        db.drafts[em2.id]["approved_at"] = datetime.now(tz=timezone.utc) - timedelta(minutes=10)
        with (
            patch(
                "backend.app.routers.crm_client_drafts._get_zoho_email_service",
                return_value=zoho2,
            ),
            pytest.raises(mod.HTTPException) as rec_exc,
        ):
            await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(),
                client_id=101,
                draft_id=em2.id,
                db_pool=pool,
                current_user=human_jwt,
            )
        assert rec_exc.value.status_code == 409
        assert rec_exc.value.detail == "email_delivery_uncertain_verify_sent_first"
        assert zoho2.send_email.await_count == 1, "Must NEVER auto-resend uncertain email!"

        # Operator checks Zoho Sent folder and clicks Mark Sent Manually -> sent without calling Zoho again!
        with patch(
            "backend.app.routers.crm_client_drafts._get_zoho_email_service",
            return_value=zoho2,
        ):
            manual_resolved = await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(confirm_manual_sent=True),
                client_id=101,
                draft_id=em2.id,
                db_pool=pool,
                current_user=human_jwt,
            )
        assert manual_resolved.status == "sent"
        assert zoho2.send_email.await_count == 1

        # --- Probe 2: Active slow email worker is fenced by attempt_token ---
        em3 = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="email", subject="Fence race", body="Body 3", created_by="naga-ops-worker"
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        gate_started = asyncio.Event()
        release_slow = asyncio.Event()

        async def _slow_zoho(**_kwargs: Any) -> dict[str, str]:
            gate_started.set()
            await release_slow.wait()
            return {"message_id": "zoho-late-worker"}

        zoho_slow = connected_zoho()
        zoho_slow.send_email = AsyncMock(side_effect=_slow_zoho)
        with patch(
            "backend.app.routers.crm_client_drafts._get_zoho_email_service",
            return_value=zoho_slow,
        ):
            slow_task = asyncio.create_task(
                mod.approve_and_send_client_draft(
                    payload=mod.ClientDraftApproveSendRequest(),
                    client_id=101,
                    draft_id=em3.id,
                    db_pool=pool,
                    current_user=human_jwt,
                )
            )
            await gate_started.wait()
            # Simulate claim aging >5 min and being reconciled & dismissed while slow worker is still in Zoho
            db.drafts[em3.id]["approved_at"] = datetime.now(tz=timezone.utc) - timedelta(minutes=10)
            await mod.list_client_drafts(
                client_id=101, status="actionable", limit=25, db_pool=pool, current_user=human_jwt
            )
            assert db.drafts[em3.id]["status"] == "needs_reconciliation"
            assert db.drafts[em3.id]["attempt_token"] is None
            await mod.dismiss_client_draft(
                client_id=101, draft_id=em3.id, db_pool=pool, current_user=human_jwt
            )
            assert db.drafts[em3.id]["status"] == "dismissed"

            # Now release slow worker: its late finalizer MUST be fenced (409) and NOT overwrite 'dismissed'!
            release_slow.set()
            with pytest.raises(mod.HTTPException) as fence_exc:
                await slow_task
            assert fence_exc.value.status_code == 409
            assert fence_exc.value.detail == "draft_claim_superseded_verify_zoho_sent"
            assert db.drafts[em3.id]["status"] == "dismissed"

        # --- Probe 3: WhatsApp retry reconciles LATEST attempt (zero duplicate queued retry!) ---
        wa_digits = "62" + "800" + "0000" + "0101"
        db.wa_threads[wa_digits] = 88
        wa_retry = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="whatsapp", body="Retry dedup test", created_by="naga-ops-worker"
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        # First attempt enqueued (msg 1000), then fails:
        first_q = await mod.approve_and_send_client_draft(
            payload=mod.ClientDraftApproveSendRequest(),
            client_id=101,
            draft_id=wa_retry.id,
            db_pool=pool,
            current_user=human_jwt,
        )
        assert first_q.status == "queued"
        db.wa_messages[-1]["status"] = "failed"
        db.wa_messages[-1]["error"] = "temporary_meta_500"
        await mod.list_client_drafts(
            client_id=101, status="actionable", limit=25, db_pool=pool, current_user=human_jwt
        )
        assert db.drafts[wa_retry.id]["status"] == "send_failed"

        # Second attempt creates deterministic retry key draft:{id}:r{failed_id} (msg 1001):
        second_q = await mod.approve_and_send_client_draft(
            payload=mod.ClientDraftApproveSendRequest(),
            client_id=101,
            draft_id=wa_retry.id,
            db_pool=pool,
            current_user=human_jwt,
        )
        assert second_q.status == "queued"
        retry_msg_count = len(db.wa_messages)
        retry_msg_id = db.wa_messages[-1]["id"]
        assert db.wa_messages[-1]["idempotency_key"] == f"draft:{wa_retry.id}:r{retry_msg_id - 1}"

        # Simulate draft somehow flipped back to send_failed while msg 1001 is STILL queued:
        db.drafts[wa_retry.id]["status"] = "send_failed"
        reattached = await mod.approve_and_send_client_draft(
            payload=mod.ClientDraftApproveSendRequest(),
            client_id=101,
            draft_id=wa_retry.id,
            db_pool=pool,
            current_user=human_jwt,
        )
        assert reattached.status == "queued"
        assert reattached.external_message_id == f"wa_msg:{retry_msg_id}"
        assert len(db.wa_messages) == retry_msg_count, (
            "Must NEVER create a duplicate queued retry when latest attempt is already queued!"
        )

        # --- Probe 4: Strict Zoho failure classification (pre-dispatch vs ambiguous send_email) ---
        # 4a. Proven pre-dispatch non-delivery (Zoho OAuth not connected) -> send_failed (retryable),
        #     send_email NEVER invoked!
        em_disconnected = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="email",
                subject="Disconnected Zoho",
                body="Pre-dispatch test",
                created_by="naga-ops-worker",
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        zoho_disconnected = connected_zoho(state="missing")
        zoho_disconnected.send_email = AsyncMock(return_value={"message_id": "should-not-run"})
        with (
            patch(
                "backend.app.routers.crm_client_drafts._get_zoho_email_service",
                return_value=zoho_disconnected,
            ),
            pytest.raises(mod.HTTPException) as pre_exc,
        ):
            await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(),
                client_id=101,
                draft_id=em_disconnected.id,
                db_pool=pool,
                current_user=human_jwt,
            )
        assert pre_exc.value.status_code == 400
        assert db.drafts[em_disconnected.id]["status"] == "send_failed"
        assert db.drafts[em_disconnected.id]["send_error"] == "zoho_mail_not_connected"
        assert zoho_disconnected.send_email.await_count == 0

        # Once staff connects Zoho, retrying send_failed succeeds cleanly!
        zoho_disconnected.oauth_service.own_mailbox_state = AsyncMock(return_value="ready")
        with patch(
            "backend.app.routers.crm_client_drafts._get_zoho_email_service",
            return_value=zoho_disconnected,
        ):
            sent_after_connect = await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(),
                client_id=101,
                draft_id=em_disconnected.id,
                db_pool=pool,
                current_user=human_jwt,
            )
        assert sent_after_connect.status == "sent"
        assert zoho_disconnected.send_email.await_count == 1

        # 4b. Ambiguous ValueError (e.g. JSONDecodeError / non-dict response AFTER HTTP 200)
        #     and TimeoutError from send_email() MUST transition to needs_reconciliation (NEVER send_failed!)
        #     so an ordinary retry CANNOT trigger a second provider delivery!
        for exc_instance in (
            ValueError("Unexpected response format from Zoho Mail API"),
            TimeoutError("read timed out after Zoho accepted POST /messages"),
        ):
            em_ambig = await mod.create_client_draft(
                payload=mod.ClientDraftCreate(
                    channel="email",
                    subject=f"Ambiguous {type(exc_instance).__name__}",
                    body="Do not double-send",
                    created_by="naga-ops-worker",
                ),
                client_id=101,
                db_pool=pool,
                current_user=human_jwt,
            )
            zoho_ambig = connected_zoho()
            zoho_ambig.send_email = AsyncMock(side_effect=exc_instance)
            with (
                patch(
                    "backend.app.routers.crm_client_drafts._get_zoho_email_service",
                    return_value=zoho_ambig,
                ),
                pytest.raises(mod.HTTPException) as ambig_exc,
            ):
                await mod.approve_and_send_client_draft(
                    payload=mod.ClientDraftApproveSendRequest(),
                    client_id=101,
                    draft_id=em_ambig.id,
                    db_pool=pool,
                    current_user=human_jwt,
                )
            assert ambig_exc.value.status_code == 502
            assert ambig_exc.value.detail == "email_delivery_uncertain_verify_sent_first"
            assert db.drafts[em_ambig.id]["status"] == "needs_reconciliation"
            assert db.drafts[em_ambig.id]["attempt_token"] is None
            assert zoho_ambig.send_email.await_count == 1

            # Ordinary retry MUST be blocked with 409 — ZERO second provider delivery!
            with (
                patch(
                    "backend.app.routers.crm_client_drafts._get_zoho_email_service",
                    return_value=zoho_ambig,
                ),
                pytest.raises(mod.HTTPException) as retry_blocked,
            ):
                await mod.approve_and_send_client_draft(
                    payload=mod.ClientDraftApproveSendRequest(),
                    client_id=101,
                    draft_id=em_ambig.id,
                    db_pool=pool,
                    current_user=human_jwt,
                )
            assert retry_blocked.value.status_code == 409
            assert retry_blocked.value.detail == "email_delivery_uncertain_verify_sent_first"
            assert zoho_ambig.send_email.await_count == 1

        # --- Probe 5: Fenced failure handlers return 409 when claim was superseded ---
        for mode in ("preflight_error", "preflight_disconnected", "send_error"):
            em_fenced = await mod.create_client_draft(
                payload=mod.ClientDraftCreate(
                    channel="email",
                    subject=f"Fenced failure {mode}",
                    body="Race test",
                    created_by="naga-ops-worker",
                ),
                client_id=101,
                db_pool=pool,
                current_user=human_jwt,
            )
            zoho_fenced = connected_zoho()

            async def _supersede_claim_in_flight(target_id: int = em_fenced.id) -> None:
                db.drafts[target_id]["status"] = "dismissed"
                db.drafts[target_id]["attempt_token"] = None

            if mode == "preflight_error":

                async def _preflight_boom(_uid: str, _email: str) -> str:
                    await _supersede_claim_in_flight()
                    raise RuntimeError("oauth_store_unavailable")

                zoho_fenced.oauth_service.own_mailbox_state = _preflight_boom
                zoho_fenced.send_email = AsyncMock(return_value={"message_id": "unused"})
            elif mode == "preflight_disconnected":

                async def _preflight_disc(_uid: str, _email: str) -> str:
                    await _supersede_claim_in_flight()
                    return "missing"

                zoho_fenced.oauth_service.own_mailbox_state = _preflight_disc
                zoho_fenced.send_email = AsyncMock(return_value={"message_id": "unused"})
            else:

                async def _send_boom(**_kwargs: Any) -> dict[str, Any]:
                    await _supersede_claim_in_flight()
                    raise TimeoutError("zoho_timeout_after_superseded")

                zoho_fenced.send_email = _send_boom

            with (
                patch(
                    "backend.app.routers.crm_client_drafts._get_zoho_email_service",
                    return_value=zoho_fenced,
                ),
                pytest.raises(mod.HTTPException) as fenced_fail_exc,
            ):
                await mod.approve_and_send_client_draft(
                    payload=mod.ClientDraftApproveSendRequest(),
                    client_id=101,
                    draft_id=em_fenced.id,
                    db_pool=pool,
                    current_user=human_jwt,
                )
            assert fenced_fail_exc.value.status_code == 409, f"Expected 409 for {mode}"
            assert fenced_fail_exc.value.detail == "draft_claim_superseded_verify_zoho_sent"
            assert db.drafts[em_fenced.id]["status"] == "dismissed"

        # --- Probe 6: confirm_manual_sent=True outside needs_reconciliation returns 409 (zero Zoho send!) ---
        em_stale_click = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="email",
                subject="Stale manual-sent click",
                body="Must never send via Zoho on confirm_manual_sent",
                created_by="naga-ops-worker",
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        zoho_guard = MagicMock()
        zoho_guard.send_email = AsyncMock(return_value={"message_id": "must-never-fire"})
        with (
            patch(
                "backend.app.routers.crm_client_drafts._get_zoho_email_service",
                return_value=zoho_guard,
            ),
            pytest.raises(mod.HTTPException) as manual_guard_exc,
        ):
            await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(confirm_manual_sent=True),
                client_id=101,
                draft_id=em_stale_click.id,
                db_pool=pool,
                current_user=human_jwt,
            )
        assert manual_guard_exc.value.status_code == 409
        assert manual_guard_exc.value.detail == "confirm_manual_sent_requires_needs_reconciliation"
        assert zoho_guard.send_email.await_count == 0
