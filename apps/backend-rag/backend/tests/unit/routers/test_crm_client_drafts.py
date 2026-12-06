"""Unit tests for CRM client outbound drafts router (Wave 2 — Legge 5)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from backend.app.routers import crm_client_drafts as mod
from backend.app.setup.router_manifest import ROUTER_MANIFEST, routers_for_group


def _addr(user: str, domain: str = "example.test") -> str:
    return user + "@" + domain


def _synthetic_phone(suffix: str) -> str:
    return "+" + "62" + " " + "800" + "-" + "0000" + "-" + suffix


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
            if "AND status IN ('pending_review', 'send_failed')" in sql:
                rows = [r for r in rows if r["status"] in ("pending_review", "send_failed")]
            elif "AND status = $2" in sql:
                rows = [r for r in rows if r["status"] == args[1]]
            return rows
        raise AssertionError(f"Unexpected fetch SQL: {sql}")

    async def fetchrow(self, sql: str, *args: Any) -> dict[str, Any] | None:
        now = datetime(2026, 12, 7, 2, 10, tzinfo=timezone.utc)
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

        if "UPDATE client_outbound_drafts" in sql and "SET language = $3" in sql:
            did = int(args[0])
            r = self.drafts[did]
            r["language"], r["subject"], r["body"] = args[2], args[3], args[4]
            r["updated_at"] = now
            return dict(r)

        if "UPDATE client_outbound_drafts" in sql and "SET status = 'dismissed'" in sql:
            did = int(args[0])
            r = self.drafts[did]
            r["status"] = "dismissed"
            r["approved_by"] = args[2]
            r["updated_at"] = now
            return dict(r)

        if "UPDATE client_outbound_drafts" in sql and "SET status = 'sent'" in sql:
            did = int(args[0])
            r = self.drafts[did]
            r["status"] = "sent"
            r["sent_at"] = now
            r["external_message_id"] = args[2]
            r["send_error"] = None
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

        if "INSERT INTO meta_inbox_messages" in sql:
            tid, body, idem = int(args[0]), args[1], args[2]
            for m in self.wa_messages:
                if m["thread_id"] == tid and m["idempotency_key"] == idem:
                    return None
            mid = len(self.wa_messages) + 1000
            self.wa_messages.append(
                {"id": mid, "thread_id": tid, "body": body, "idempotency_key": idem}
            )
            return {"id": mid}

        raise AssertionError(f"Unexpected fetchrow SQL: {sql}")

    async def execute(self, sql: str, *args: Any) -> None:
        now = datetime(2026, 12, 7, 2, 10, tzinfo=timezone.utc)
        if "INSERT INTO activity_log" in sql:
            self.activity_log.append(args)
            return
        if "SET status = 'approved_sending'" in sql:
            r = self.drafts[int(args[0])]
            r["status"] = "approved_sending"
            r["subject"] = args[2]
            r["body"] = args[3]
            r["approved_by"] = args[4]
            r["approved_at"] = now
            r["send_error"] = None
            return
        if "SET status = 'send_failed'" in sql:
            r = self.drafts[int(args[0])]
            r["status"] = "send_failed"
            r["send_error"] = args[2] if len(args) > 2 else "zoho_oauth_or_validation_error"
            return
        if "SET status = 'pending_review'" in sql:
            r = self.drafts[int(args[0])]
            r["status"] = "pending_review"
            r["approved_by"] = None
            r["approved_at"] = None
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


def test_router_manifest_registers_crm_client_drafts_on_both_groups() -> None:
    entries = [e for e in ROUTER_MANIFEST if e.name == "crm_client_drafts"]
    assert len(entries) == 1
    assert "crm_client_drafts" in {e.name for e in routers_for_group("api")}
    assert "crm_client_drafts" in {e.name for e in routers_for_group("rag")}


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
async def test_service_key_can_queue_idempotent_draft_but_legge5_blocks_approve_edit_dismiss() -> (
    None
):
    db = _FakeDraftsDB()
    pool = _make_pool(db)
    service_users = [
        {
            "role": "admin",
            "email": _addr("admin", "internal"),
            "auth_method": "admin_key",
            "user_id": "admin",
        },
        {"role": "admin", "email": _addr("svc"), "auth_method": "api_key", "user_id": "svc-1"},
        {
            "role": "internal",
            "email": _addr("internal"),
            "auth_method": "internal_key",
            "user_id": "wa-mirror-internal",
        },
    ]

    payload = mod.ClientDraftCreate(
        practice_id=501,
        channel="email",
        language="en",
        subject="Missing sponsor letter for KITAS renewal",
        body="Hello, please upload your signed sponsor letter.",
        dedup_marker="[naga:worker:open:practice:501:waiting_documents]",
        owner_team="visa",
        assigned_backup_email=_addr("backup.visa"),
        created_by="naga-ops-worker",
    )

    with patch("backend.app.routers.crm_client_drafts.verify_client_access", new=AsyncMock()):
        d1 = await mod.create_client_draft(
            payload=payload, client_id=101, db_pool=pool, current_user=service_users[0]
        )
        assert d1.status == "pending_review"
        assert d1.deduped is False
        assert db.clients[101]["last_interaction_date"] is None

        d2 = await mod.create_client_draft(
            payload=payload, client_id=101, db_pool=pool, current_user=service_users[0]
        )
        assert d2.id == d1.id and d2.deduped is True

        bad_practice = mod.ClientDraftCreate(
            practice_id=502, channel="whatsapp", body="Wrong client practice"
        )
        with pytest.raises(HTTPException) as exc_bad:
            await mod.create_client_draft(
                payload=bad_practice, client_id=101, db_pool=pool, current_user=service_users[0]
            )
        assert exc_bad.value.status_code == 422

        for svc_user in service_users:
            with pytest.raises(HTTPException) as exc_send:
                await mod.approve_and_send_client_draft(
                    payload=mod.ClientDraftApproveSendRequest(),
                    client_id=101,
                    draft_id=d1.id,
                    db_pool=pool,
                    current_user=svc_user,
                )
            assert exc_send.value.status_code == 403

            with pytest.raises(HTTPException) as exc_edit:
                await mod.update_client_draft(
                    payload=mod.ClientDraftUpdate(body="Tampered"),
                    client_id=101,
                    draft_id=d1.id,
                    db_pool=pool,
                    current_user=svc_user,
                )
            assert exc_edit.value.status_code == 403

            with pytest.raises(HTTPException) as exc_dis:
                await mod.dismiss_client_draft(
                    client_id=101,
                    draft_id=d1.id,
                    db_pool=pool,
                    current_user=svc_user,
                )
            assert exc_dis.value.status_code == 403


@pytest.mark.asyncio
async def test_human_approve_send_email_whatsapp_note_and_double_send_guard() -> None:
    db = _FakeDraftsDB()
    pool = _make_pool(db)
    human_jwt = {
        "role": "team",
        "email": _addr("advisor.visa"),
        "auth_method": "jwt_header",
        "user_id": "tm-uuid-42",
    }
    human_cookie = {
        "role": "admin",
        "email": _addr("lead.ops"),
        "auth_method": "jwt_cookie",
        "user_id": "tm-uuid-99",
    }

    fake_zoho = MagicMock()
    fake_zoho.send_email = AsyncMock(return_value={"message_id": "zoho-msg-777"})

    with (
        patch("backend.app.routers.crm_client_drafts.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_client_drafts.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_client_drafts._get_zoho_email_service", return_value=fake_zoho
        ),
    ):
        em = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                practice_id=501,
                channel="email",
                subject="Sponsor letter needed",
                body="Original body",
                dedup_marker="[naga:worker:open:practice:501:email]",
                created_by="naga-ops-worker",
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        edited = await mod.update_client_draft(
            payload=mod.ClientDraftUpdate(body="Updated human body"),
            client_id=101,
            draft_id=em.id,
            db_pool=pool,
            current_user=human_jwt,
        )
        assert edited.body == "Updated human body"

        sent = await mod.approve_and_send_client_draft(
            payload=mod.ClientDraftApproveSendRequest(),
            client_id=101,
            draft_id=em.id,
            db_pool=pool,
            current_user=human_jwt,
        )
        assert sent.status == "sent"
        assert sent.external_message_id == "zoho-msg-777"
        assert db.clients[101]["last_interaction_date"] is not None
        fake_zoho.send_email.assert_awaited_once_with(
            user_id="tm-uuid-42",
            to=[_addr("client101")],
            subject="Sponsor letter needed",
            content="Updated human body",
            is_html=False,
        )

        with pytest.raises(HTTPException) as exc_dup:
            await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(),
                client_id=101,
                draft_id=em.id,
                db_pool=pool,
                current_user=human_jwt,
            )
        assert exc_dup.value.status_code == 409
        assert fake_zoho.send_email.await_count == 1

        fake_zoho.send_email = AsyncMock(side_effect=ValueError("Zoho not connected"))
        em_fail = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="email", subject="Retry test", body="Body", created_by="naga-ops-worker"
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        with pytest.raises(HTTPException) as exc_zoho:
            await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(),
                client_id=101,
                draft_id=em_fail.id,
                db_pool=pool,
                current_user=human_jwt,
            )
        assert exc_zoho.value.status_code == 400
        assert db.drafts[em_fail.id]["status"] == "send_failed"

        wa = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="whatsapp",
                language="en",
                body="Hi, quick reminder on your invoice.",
                dedup_marker="[naga:worker:open:practice:501:wa]",
                created_by="naga-ops-worker",
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_cookie,
        )
        with pytest.raises(HTTPException) as exc_closed:
            await mod.approve_and_send_client_draft(
                payload=mod.ClientDraftApproveSendRequest(confirm_manual_whatsapp=False),
                client_id=101,
                draft_id=wa.id,
                db_pool=pool,
                current_user=human_cookie,
            )
        assert exc_closed.value.status_code == 409
        assert exc_closed.value.detail == "whatsapp_24h_window_closed"
        assert db.drafts[wa.id]["status"] == "pending_review"

        wa_digits = "62" + "800" + "0000" + "0101"
        db.wa_threads[wa_digits] = 77
        wa_sent = await mod.approve_and_send_client_draft(
            payload=mod.ClientDraftApproveSendRequest(),
            client_id=101,
            draft_id=wa.id,
            db_pool=pool,
            current_user=human_cookie,
        )
        assert wa_sent.status == "sent"
        assert wa_sent.external_message_id == "wa_msg:1000"
        assert len(db.wa_outbox) == 1 and db.wa_outbox[0]["thread_id"] == 77

        wa2 = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="whatsapp", body="Manual WA follow-up", created_by="naga-ops-worker"
            ),
            client_id=102,
            db_pool=pool,
            current_user=human_cookie,
        )
        wa2_sent = await mod.approve_and_send_client_draft(
            payload=mod.ClientDraftApproveSendRequest(confirm_manual_whatsapp=True),
            client_id=102,
            draft_id=wa2.id,
            db_pool=pool,
            current_user=human_cookie,
        )
        assert wa2_sent.status == "sent" and wa2_sent.external_message_id == "manual_wa_confirmed"

        db.clients[102]["last_interaction_date"] = None
        note_d = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="note",
                body="Internal team follow-up note",
                dedup_marker="[naga:worker:open:client:102:note]",
                created_by="naga-ops-worker",
            ),
            client_id=102,
            db_pool=pool,
            current_user=human_jwt,
        )
        note_sent = await mod.approve_and_send_client_draft(
            payload=mod.ClientDraftApproveSendRequest(),
            client_id=102,
            draft_id=note_d.id,
            db_pool=pool,
            current_user=human_jwt,
        )
        assert note_sent.status == "sent"
        assert "[naga:worker:open:client:102:note]" in db.clients[102]["notes"]
        assert db.clients[102]["last_interaction_date"] is None

        dis_d = await mod.create_client_draft(
            payload=mod.ClientDraftCreate(
                channel="whatsapp", body="Dismiss me", created_by="naga-ops-worker"
            ),
            client_id=101,
            db_pool=pool,
            current_user=human_jwt,
        )
        dismissed = await mod.dismiss_client_draft(
            client_id=101, draft_id=dis_d.id, db_pool=pool, current_user=human_jwt
        )
        assert dismissed.status == "dismissed"

        listed = await mod.list_client_drafts(
            client_id=101, status="all", limit=25, db_pool=pool, current_user=human_jwt
        )
        assert listed.count == 4
