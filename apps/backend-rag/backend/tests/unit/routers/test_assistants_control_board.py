"""Unit and request-level ASGI tests for Assistants Control Board & Read-Only Finance Queue (Wave 3A)."""

from __future__ import annotations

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
from backend.app.routers import assistants_control_board as mod
from backend.app.setup.router_manifest import ROUTER_MANIFEST, routers_for_group
from backend.app.utils.cookie_auth import JWT_COOKIE_NAME
from backend.db.migration_base import split_migration_sql
from backend.middleware.hybrid_auth import HybridAuthMiddleware


def _addr(user: str, domain: str = "example.test") -> str:
    return user + "@" + domain


class _FakeControlBoardDB:
    """In-memory asyncpg connection simulating heartbeats, drafts, practices, and bank_transactions."""

    def __init__(self) -> None:
        now = datetime.now(tz=timezone.utc)
        self.heartbeats: dict[tuple[str, str, str], dict[str, Any]] = {}
        self.drafts: list[dict[str, Any]] = [
            {
                "id": 11,
                "client_id": 101,
                "client_name": "Synthetic Client A",
                "practice_id": 501,
                "channel": "whatsapp",
                "language": "en",
                "owner_team": "visa",
                "status": "pending_review",
                "created_by": "naga-ops-worker",
                "created_at": now,
            },
            {
                "id": 12,
                "client_id": 102,
                "client_name": "Synthetic Client B",
                "practice_id": 502,
                "channel": "email",
                "language": "it",
                "owner_team": "accounting",
                "status": "needs_reconciliation",
                "created_by": "naga-ops-worker",
                "created_at": now - timedelta(minutes=15),
            },
        ]
        self.unpaid_practices: list[dict[str, Any]] = [
            {
                "practice_id": 502,
                "client_id": 102,
                "client_name": "Synthetic Client B",
                "practice_type": "KITAS E33",
                "status": "sending_invoice",
                "payment_status": "unpaid",
                "quoted_price_idr": 15000000.0,
                "paid_amount_idr": 0.0,
                "assigned_to": "accounting-staff",
                "updated_at": now - timedelta(days=3),
                "has_active_draft": True,
            }
        ]
        self.bank_txns: list[dict[str, Any]] = [
            {
                "id": 9001,
                "txn_date": now.date(),
                "direction": "credit",
                "amount_idr": 15000000,
                "bank_account_id": "bca-main",
                "description": "INCOMING TRANSFER REF 502",
                "reconciled_status": "unmatched",
            },
            {
                "id": 9002,
                "txn_date": now.date(),
                "direction": "debit",
                "amount_idr": 2500000,
                "bank_account_id": "bca-main",
                "description": "PNBP FILING FEE",
                "reconciled_status": "unmatched",
            },
        ]

    async def fetchval(self, sql: str, *_args: Any) -> Any:
        if "FROM practices p" in sql and "COUNT(*)" in sql:
            return len(self.unpaid_practices)
        raise AssertionError(f"Unexpected fetchval SQL: {sql}")

    async def fetchrow(self, sql: str, *args: Any) -> dict[str, Any] | None:
        now = datetime.now(tz=timezone.utc)
        if "INSERT INTO assistant_heartbeats" in sql:
            boundary, engine, aid = str(args[0]), str(args[1]), str(args[2])
            key = (boundary, engine, aid)
            existing = self.heartbeats.get(key)
            row = {
                "security_boundary": boundary,
                "engine": engine,
                "assistant_id": aid,
                "display_name": args[3],
                "host": args[4],
                "status": args[5],
                "last_run_at": now,
                "last_outcome": args[6],
                "actions_count": args[7],
                "queue_depth": args[8],
                "meta_json": args[9],
                "created_at": existing["created_at"] if existing else now,
                "updated_at": now,
            }
            self.heartbeats[key] = row
            return dict(row)
        raise AssertionError(f"Unexpected fetchrow SQL: {sql}")

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        if "FROM assistant_heartbeats" in sql:
            return [dict(r) for r in self.heartbeats.values()]
        if "SELECT status, COUNT(*) AS cnt" in sql and "FROM client_outbound_drafts" in sql:
            counts: dict[str, int] = {}
            for d in self.drafts:
                counts[d["status"]] = counts.get(d["status"], 0) + 1
            return [{"status": k, "cnt": v} for k, v in counts.items()]
        if "COALESCE(owner_team, 'unassigned')" in sql:
            counts = {}
            for d in self.drafts:
                team = d["owner_team"] or "unassigned"
                counts[team] = counts.get(team, 0) + 1
            return [{"team_key": k, "cnt": v} for k, v in counts.items()]
        if "FROM practices p" in sql and "has_active_draft" in sql:
            limit = int(args[0])
            return [dict(p) for p in self.unpaid_practices[:limit]]
        if "FROM client_outbound_drafts d" in sql:
            limit = int(args[0])
            return [dict(d) for d in self.drafts[:limit]]
        if "FROM bank_transactions" in sql and "GROUP BY direction" in sql:
            grouped: dict[str, list[int]] = {}
            for t in self.bank_txns:
                if t["reconciled_status"] == "unmatched":
                    grouped.setdefault(t["direction"], []).append(int(t["amount_idr"]))
            return [
                {"direction": k, "cnt": len(v), "total_idr": sum(v)} for k, v in grouped.items()
            ]
        if "FROM bank_transactions" in sql and "reconciled_status = 'unmatched'" in sql:
            rows = [dict(t) for t in self.bank_txns if t["reconciled_status"] == "unmatched"]
            if "AND direction = $1" in sql:
                rows = [r for r in rows if r["direction"] == args[0]]
                return rows[: int(args[1])]
            return rows[: int(args[0])]
        raise AssertionError(f"Unexpected fetch SQL: {sql}")


def _make_pool(db: _FakeControlBoardDB) -> MagicMock:
    pool = MagicMock()
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=db)
    cm.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=cm)
    return pool


def test_manifest_migration_464_and_readonly_route_surface() -> None:
    names = [spec.name for spec in ROUTER_MANIFEST]
    assert "assistants_control_board" in names
    for group in ("api", "rag"):
        assert "assistants_control_board" in [spec.name for spec in routers_for_group(group)]

    # Verify Legge 5: /finance-queue exposes GET ONLY (zero mutating finance routes!)
    finance_methods = {
        method
        for route in mod.router.routes
        if "finance" in getattr(route, "path", "")
        for method in getattr(route, "methods", set())
    }
    assert finance_methods == {"GET"}

    mig_path = (
        Path(__file__).resolve().parents[3] / "db/migrations_v2/464_assistant_control_board.sql"
    )
    sql = mig_path.read_text(encoding="utf-8")
    up_sql, down_sql = split_migration_sql(sql)
    assert "CREATE TABLE public.assistant_heartbeats" in up_sql
    assert "PRIMARY KEY (security_boundary, engine, assistant_id)" in up_sql
    assert "'grokbot'" in up_sql and "'kimi_claw'" in up_sql and "'remote_antigravity'" in up_sql
    assert "nuzantara_readonly" in up_sql
    assert down_sql is not None
    assert "DROP TABLE IF EXISTS public.assistant_heartbeats" in down_sql


def test_heartbeat_payload_validation() -> None:
    ok = mod.AssistantHeartbeatUpsert(
        assistant_id="hermes-grok-pulse",
        display_name="Hermes GrokBot Pulse",
        engine="grokbot",
        security_boundary="hermes:growth",
        host="Mini-Pro2",
        status="acted",
        last_outcome="3 regulatory deltas queued",
        actions_count=3,
        queue_depth=1,
        meta_json={"run_ms": 420, "dry_run": False},
    )
    assert ok.assistant_id == "hermes-grok-pulse"

    with pytest.raises(ValidationError):
        mod.AssistantHeartbeatUpsert(
            assistant_id="bad id with spaces",
            display_name="Bad",
            engine="grokbot",
            security_boundary="hermes:growth",
            host="Mini",
            status="healthy",
        )

    with pytest.raises(ValidationError):
        mod.AssistantHeartbeatUpsert(
            assistant_id="oversize-meta",
            display_name="Oversize",
            engine="kimi_claw",
            security_boundary="athena:team",
            host="Mini",
            status="healthy",
            meta_json={f"k{i}": "x" * 200 for i in range(15)},
        )


@pytest.mark.asyncio
async def test_request_level_composite_heartbeats_boundary_isolation_and_readonly_queues() -> None:
    """Exercise REAL get_current_user across composite PK, boundary isolation, control board & finance queue."""
    db = _FakeControlBoardDB()
    pool = _make_pool(db)
    app = FastAPI()
    app.include_router(mod.router)
    app.dependency_overrides[get_database_pool] = lambda: pool

    injected_user: dict[str, Any] = {}

    @app.middleware("http")
    async def _attach_user(request: Request, call_next: Any) -> Any:
        if injected_user:
            request.state.user = dict(injected_user)
            request.state.auth_type = injected_user.get("auth_method", "unknown")
        return await call_next(request)

    with patch("backend.app.deps.auth.is_session_revoked_sync", return_value=False):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Portal roles & api_key MUST receive 403 everywhere!
            for forbidden in (
                {
                    "role": "client",
                    "email": _addr("client101"),
                    "auth_method": "jwt_cookie",
                    "user_id": "client-101",
                },
                {
                    "role": "partner",
                    "email": _addr("partner1"),
                    "auth_method": "jwt_cookie",
                    "user_id": "partner-1",
                },
                {
                    "role": "admin",
                    "email": _addr("svc.api", "internal"),
                    "auth_method": "api_key",
                    "user_id": "svc-api",
                },
            ):
                injected_user.clear()
                injected_user.update(forbidden)
                assert (await client.get("/api/assistants/control-board")).status_code == 403
                assert (await client.get("/api/assistants/finance-queue")).status_code == 403
                assert (
                    await client.post(
                        "/api/assistants/heartbeat",
                        json={
                            "assistant_id": "naga-worker",
                            "display_name": "Naga Worker",
                            "engine": "local_worker",
                            "security_boundary": "naga:ops",
                            "host": "Mini",
                            "status": "healthy",
                        },
                    )
                ).status_code == 403

            # 2. Boundary-scoped internal_key can write ONLY to its authorized boundary (cross-boundary -> 403!)
            injected_user.clear()
            injected_user.update(
                {
                    "role": "admin",
                    "email": _addr("naga.svc", "internal"),
                    "auth_method": "internal_key",
                    "user_id": "svc-naga",
                    "allowed_boundaries": ["naga:ops"],
                }
            )
            cross = await client.post(
                "/api/assistants/heartbeat",
                json={
                    "assistant_id": "finance-probe",
                    "display_name": "Finance Probe",
                    "engine": "remote_antigravity",
                    "security_boundary": "finance:ops",
                    "host": "Mini",
                    "status": "healthy",
                },
            )
            assert cross.status_code == 403

            own = await client.post(
                "/api/assistants/heartbeat",
                json={
                    "assistant_id": "naga-ops-worker",
                    "display_name": "Naga Ops Worker",
                    "engine": "local_worker",
                    "security_boundary": "naga:ops",
                    "host": "Mini-Pro2",
                    "status": "acted",
                    "last_outcome": "5 drafts queued",
                    "actions_count": 5,
                    "queue_depth": 2,
                },
            )
            assert own.status_code == 200
            assert own.json()["engine"] == "local_worker"

            # 3. Fleet admin_key writes two DISTINCT engines inside narsil:eng without clobbering (composite PK!)
            injected_user.clear()
            injected_user.update(
                {
                    "role": "admin",
                    "email": _addr("admin", "internal"),
                    "auth_method": "admin_key",
                    "user_id": "admin",
                }
            )
            hb_dot = await client.post(
                "/api/assistants/heartbeat",
                json={
                    "assistant_id": "narsil-main",
                    "display_name": "Narsil DOT OpenAI",
                    "engine": "dot_openai",
                    "security_boundary": "narsil:eng",
                    "host": "Pro",
                    "status": "healthy",
                },
            )
            hb_agy = await client.post(
                "/api/assistants/heartbeat",
                json={
                    "assistant_id": "narsil-main",
                    "display_name": "Narsil Remote Antigravity",
                    "engine": "remote_antigravity",
                    "security_boundary": "narsil:eng",
                    "host": "Pro",
                    "status": "acted",
                    "actions_count": 2,
                },
            )
            assert hb_dot.status_code == 200
            assert hb_agy.status_code == 200
            assert (
                len(db.heartbeats) == 3
            )  # naga local_worker + narsil dot_openai + narsil remote_antigravity

            # 4. Human staff JWT reads unified control board + read-only finance queue!
            injected_user.clear()
            injected_user.update(
                {
                    "role": "team",
                    "email": _addr("ops.lead"),
                    "auth_method": "jwt_cookie",
                    "user_id": "tm-uuid-9",
                }
            )
            board = await client.get("/api/assistants/control-board")
            assert board.status_code == 200
            bj = board.json()
            assert len(bj["boundaries"]) == 6
            narsil_b = next(b for b in bj["boundaries"] if b["security_boundary"] == "narsil:eng")
            assert len(narsil_b["workers"]) == 2
            assert {w["engine"] for w in narsil_b["workers"]} == {
                "dot_openai",
                "remote_antigravity",
            }
            assert bj["drafts_summary"]["total_actionable"] == 2
            assert bj["drafts_summary"]["by_status"]["needs_reconciliation"] == 1
            assert bj["finance_summary"]["read_only"] is True
            assert bj["finance_summary"]["unpaid_practices_count"] == 1
            assert bj["finance_summary"]["unmatched_credit_count"] == 1
            assert bj["finance_summary"]["unmatched_debit_count"] == 1

            # Finance queue credit-only filter
            fq = await client.get("/api/assistants/finance-queue?direction=credit")
            assert fq.status_code == 200
            fj = fq.json()
            assert fj["read_only"] is True
            assert len(fj["unpaid_practices"]) == 1
            assert fj["unpaid_practices"][0]["has_active_draft"] is True
            assert len(fj["unmatched_transactions"]) == 1
            assert fj["unmatched_transactions"][0]["direction"] == "credit"


@pytest.mark.asyncio
async def test_real_hybrid_auth_middleware_preserves_jwt_boundary_restrictions() -> None:
    """Regression test: real HybridAuthMiddleware (header + cookie JWT) and get_current_user
    fallback MUST preserve allowed_boundaries / assistant_boundary so scoped admin JWTs
    cannot bypass boundary isolation with 200.
    """
    db = _FakeControlBoardDB()
    pool = _make_pool(db)
    signing_key = "k" * 40

    app = FastAPI()
    app.add_middleware(HybridAuthMiddleware)
    app.include_router(mod.router)
    app.dependency_overrides[get_database_pool] = lambda: pool

    exp_ts = int(datetime.now(tz=timezone.utc).timestamp()) + 3600
    scoped_admin_jwt = jwt.encode(
        {
            "sub": "tm-admin-1",
            "user_id": "tm-admin-1",
            "email": _addr("fleet.admin"),
            "role": "admin",
            "type": "access",
            "allowed_boundaries": ["naga:ops"],
            "exp": exp_ts,
        },
        signing_key,
        algorithm="HS256",
    )
    finance_body = {
        "assistant_id": "finance-probe",
        "display_name": "Finance Probe",
        "engine": "remote_antigravity",
        "security_boundary": "finance:ops",
        "host": "Mini",
        "status": "healthy",
    }
    naga_body = {
        "assistant_id": "naga-scoped",
        "display_name": "Naga Scoped",
        "engine": "dot_openai",
        "security_boundary": "naga:ops",
        "host": "Mini",
        "status": "healthy",
    }

    with (
        patch("backend.app.core.config.settings.jwt_secret_key", signing_key),
        patch("backend.app.core.config.settings.csrf_enabled", False),
        patch(
            "backend.middleware.hybrid_auth.is_session_revoked", new=AsyncMock(return_value=False)
        ),
        patch("backend.app.deps.auth.is_session_revoked_sync", return_value=False),
    ):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Header Bearer JWT through REAL HybridAuthMiddleware
            r_hdr_cross = await client.post(
                "/api/assistants/heartbeat",
                headers={"Authorization": f"Bearer {scoped_admin_jwt}"},
                json=finance_body,
            )
            assert r_hdr_cross.status_code == 403

            r_hdr_own = await client.post(
                "/api/assistants/heartbeat",
                headers={"Authorization": f"Bearer {scoped_admin_jwt}"},
                json=naga_body,
            )
            assert r_hdr_own.status_code == 200

            # 2. Cookie JWT through REAL HybridAuthMiddleware
            r_ck_cross = await client.post(
                "/api/assistants/heartbeat",
                cookies={JWT_COOKIE_NAME: scoped_admin_jwt},
                json=finance_body,
            )
            assert r_ck_cross.status_code == 403

            r_ck_own = await client.post(
                "/api/assistants/heartbeat",
                cookies={JWT_COOKIE_NAME: scoped_admin_jwt},
                json=naga_body,
            )
            assert r_ck_own.status_code == 200

            # 3. Malformed/partial boundary claims fail closed (403 even on naga:ops!)
            #    across Bearer, Cookie, and Priority-2 fallback!
            bad_claim_payloads: tuple[dict[str, Any], ...] = (
                {"allowed_boundaries": "naga:ops"},
                {"allowed_boundaries": ["naga:ops", 123]},
                {"allowed_boundaries": ["naga:ops", ""]},
                {"allowed_boundaries": ["naga:ops"], "assistant_boundary": ""},
                {"allowed_boundaries": ["naga:ops"], "assistant_boundary": "finance:ops"},
                {"assistant_boundary": ""},
            )
            for idx, extra_claims in enumerate(bad_claim_payloads):
                bad_tok = jwt.encode(
                    {
                        "sub": f"tm-admin-bad-{idx}",
                        "user_id": f"tm-admin-bad-{idx}",
                        "email": _addr(f"fleet.bad{idx}"),
                        "role": "admin",
                        "type": "access",
                        "exp": exp_ts,
                        **extra_claims,
                    },
                    signing_key,
                    algorithm="HS256",
                )
                assert (
                    await client.post(
                        "/api/assistants/heartbeat",
                        headers={"Authorization": f"Bearer {bad_tok}"},
                        json=naga_body,
                    )
                ).status_code == 403, f"Bearer failed to reject {extra_claims}"
                assert (
                    await client.post(
                        "/api/assistants/heartbeat",
                        cookies={JWT_COOKIE_NAME: bad_tok},
                        json=naga_body,
                    )
                ).status_code == 403, f"Cookie failed to reject {extra_claims}"

        # 4. Priority-2 get_current_user fallback (no HybridAuthMiddleware) also preserves & validates claims
        bare_app = FastAPI()
        bare_app.include_router(mod.router)
        bare_app.dependency_overrides[get_database_pool] = lambda: pool
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=bare_app), base_url="http://test"
        ) as bare_client:
            assert (
                await bare_client.post(
                    "/api/assistants/heartbeat",
                    headers={"Authorization": f"Bearer {scoped_admin_jwt}"},
                    json=finance_body,
                )
            ).status_code == 403
            assert (
                await bare_client.post(
                    "/api/assistants/heartbeat",
                    headers={"Authorization": f"Bearer {scoped_admin_jwt}"},
                    json=naga_body,
                )
            ).status_code == 200
            for idx, extra_claims in enumerate(bad_claim_payloads):
                bad_tok = jwt.encode(
                    {
                        "sub": f"tm-admin-bare-{idx}",
                        "user_id": f"tm-admin-bare-{idx}",
                        "email": _addr(f"fleet.bare{idx}"),
                        "role": "admin",
                        "type": "access",
                        "exp": exp_ts,
                        **extra_claims,
                    },
                    signing_key,
                    algorithm="HS256",
                )
                assert (
                    await bare_client.post(
                        "/api/assistants/heartbeat",
                        headers={"Authorization": f"Bearer {bad_tok}"},
                        json=naga_body,
                    )
                ).status_code == 403, f"Priority-2 fallback failed to reject {extra_claims}"
