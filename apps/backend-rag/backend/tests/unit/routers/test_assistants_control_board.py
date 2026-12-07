"""Unit and request-level ASGI tests for Assistants Heartbeat Substrate (Wave 3A-1)."""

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
from backend.app.routers import assistants_control_board as mod
from backend.app.setup.router_manifest import ROUTER_MANIFEST, routers_for_group
from backend.app.utils.cookie_auth import JWT_COOKIE_NAME
from backend.db.migration_base import split_migration_sql
from backend.middleware.hybrid_auth import HybridAuthMiddleware


def _addr(user: str, domain: str = "example.test") -> str:
    return user + "@" + domain


class _FakeHeartbeatDB:
    """In-memory asyncpg connection simulating assistant_heartbeats composite PK UPSERT."""

    def __init__(self) -> None:
        self.heartbeats: dict[tuple[str, str, str], dict[str, Any]] = {}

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


def _make_pool(db: _FakeHeartbeatDB) -> MagicMock:
    pool = MagicMock()
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=db)
    cm.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=cm)
    return pool


def test_manifest_and_migration_464_contract() -> None:
    names = [spec.name for spec in ROUTER_MANIFEST]
    assert "assistants_control_board" in names
    for group in ("api", "rag"):
        assert "assistants_control_board" in [spec.name for spec in routers_for_group(group)]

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
        last_outcome="3 regulatory deltas queued 2026-12-08",
        actions_count=3,
        queue_depth=1,
        meta_json={"run_ms": 420, "dry_run": False, "sha": "aaaa111"},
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

    # Unknown / arbitrary metadata keys MUST be rejected (strict telemetry allowlist)
    with pytest.raises(ValidationError):
        mod.AssistantHeartbeatUpsert(
            assistant_id="arbitrary-meta",
            display_name="Arbitrary Meta",
            engine="kimi_claw",
            security_boundary="athena:team",
            host="Mini",
            status="healthy",
            meta_json={"client_name": "Synthetic Name"},
        )

    # Out-of-bounds / mistyped numeric or boolean meta_json values MUST be rejected
    oversize_int = 10**15
    ten_digit_str = "1" * 10
    for bad_meta in (
        {"run_ms": oversize_int},
        {"run_ms": -1},
        {"run_ms": True},
        {"run_ms": 12.5},
        {"dry_run": "yes"},
        {"dry_run": 1},
        {"worker_version": "v" * 81},
        {"sha": ten_digit_str},
    ):
        with pytest.raises(ValidationError):
            mod.AssistantHeartbeatUpsert(
                assistant_id="bad-typed-meta",
                display_name="Typed Meta Guard",
                engine="kimi_claw",
                security_boundary="athena:team",
                host="Mini",
                status="healthy",
                meta_json=bad_meta,
            )

    # PII / personal identifiers / secrets in last_outcome, display_name, or meta_json MUST be rejected
    synthetic_email = _addr("person.synthetic", "example.test")
    synthetic_phone = "+99" + " 555-010-2030"
    synthetic_nine_digit = "00" + "1" * 7
    synthetic_nik = "9" * 16
    synthetic_passport_upper = "ZZ" + "1" * 7
    synthetic_passport_lower = "zz" + "1" * 7
    synthetic_jwt = "eyJ" + "hbGciOiJIUzI1NiJ9.payload"
    for bad_outcome in (
        f"notified {synthetic_email}",
        f"dialed {synthetic_phone}",
        f"dialed {synthetic_nine_digit}",
        f"nik {synthetic_nik}",
        f"doc {synthetic_passport_upper}",
        f"doc {synthetic_passport_lower}",
        f"auth {synthetic_jwt}",
    ):
        with pytest.raises(ValidationError):
            mod.AssistantHeartbeatUpsert(
                assistant_id="pii-guard-test",
                display_name="Guard Test",
                engine="local_worker",
                security_boundary="naga:ops",
                host="Mini",
                status="acted",
                last_outcome=bad_outcome,
            )

    with pytest.raises(ValidationError):
        mod.AssistantHeartbeatUpsert(
            assistant_id="pii-meta-val",
            display_name="Guard Test",
            engine="local_worker",
            security_boundary="naga:ops",
            host="Mini",
            status="acted",
            meta_json={"branch": synthetic_email},
        )

    with pytest.raises(ValidationError):
        mod.AssistantHeartbeatUpsert(
            assistant_id="pii-display",
            display_name=f"Worker {synthetic_email}",
            engine="local_worker",
            security_boundary="naga:ops",
            host="Mini",
            status="acted",
        )


@pytest.mark.asyncio
async def test_request_level_composite_heartbeats_and_boundary_isolation() -> None:
    """Exercise REAL get_current_user across composite PK and credential-to-boundary isolation."""
    db = _FakeHeartbeatDB()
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
            # 1. Portal roles, api_key, plain team, and unscoped internal_key MUST receive 403!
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
                {
                    "role": "team",
                    "email": _addr("ops.member"),
                    "auth_method": "jwt_cookie",
                    "user_id": "tm-10",
                },
                {
                    "role": "admin",
                    "email": _addr("wa.mirror", "internal"),
                    "auth_method": "internal_key",
                    "user_id": "wa-mirror-internal",
                },
            ):
                injected_user.clear()
                injected_user.update(forbidden)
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

            # 2. Boundary-scoped internal_key writes ONLY to its authorized boundary (cross-boundary -> 403!)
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
            assert len(db.heartbeats) == 3

            # 4. Non-PII / strict telemetry enforcement at HTTP layer: rejects with 422 before UPSERT!
            before_count = len(db.heartbeats)
            for bad_payload in (
                {
                    "assistant_id": "pii-http-1",
                    "display_name": "Naga Ops Worker",
                    "engine": "local_worker",
                    "security_boundary": "naga:ops",
                    "host": "Mini-Pro2",
                    "status": "acted",
                    "last_outcome": f"emailed {_addr('client.synthetic')}",
                },
                {
                    "assistant_id": "pii-http-2",
                    "display_name": "Naga Ops Worker",
                    "engine": "local_worker",
                    "security_boundary": "naga:ops",
                    "host": "Mini-Pro2",
                    "status": "acted",
                    "meta_json": {"client_name": "Synthetic Client"},
                },
                {
                    "assistant_id": "pii-http-3",
                    "display_name": "Naga Ops Worker",
                    "engine": "local_worker",
                    "security_boundary": "naga:ops",
                    "host": "Mini-Pro2",
                    "status": "acted",
                    "meta_json": {"run_ms": 10**15},
                },
                {
                    "assistant_id": "pii-http-4",
                    "display_name": "Naga Ops Worker",
                    "engine": "local_worker",
                    "security_boundary": "naga:ops",
                    "host": "Mini-Pro2",
                    "status": "acted",
                    "last_outcome": "call " + "00" + "1" * 7,
                },
                {
                    "assistant_id": "pii-http-5",
                    "display_name": "Naga Ops Worker",
                    "engine": "local_worker",
                    "security_boundary": "naga:ops",
                    "host": "Mini-Pro2",
                    "status": "acted",
                    "last_outcome": "doc " + "zz" + "1" * 7,
                },
            ):
                rej = await client.post("/api/assistants/heartbeat", json=bad_payload)
                assert rej.status_code == 422
            assert len(db.heartbeats) == before_count


@pytest.mark.asyncio
async def test_real_hybrid_auth_middleware_preserves_jwt_boundary_restrictions() -> None:
    """Regression test: real HybridAuthMiddleware (header + cookie JWT) and get_current_user
    fallback MUST preserve allowed_boundaries / assistant_boundary so scoped admin JWTs
    and malformed boundary claims fail closed with 403.
    """
    db = _FakeHeartbeatDB()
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
            assert (
                await client.post(
                    "/api/assistants/heartbeat",
                    headers={"Authorization": f"Bearer {scoped_admin_jwt}"},
                    json=finance_body,
                )
            ).status_code == 403
            assert (
                await client.post(
                    "/api/assistants/heartbeat",
                    headers={"Authorization": f"Bearer {scoped_admin_jwt}"},
                    json=naga_body,
                )
            ).status_code == 200

            # 2. Cookie JWT through REAL HybridAuthMiddleware
            assert (
                await client.post(
                    "/api/assistants/heartbeat",
                    cookies={JWT_COOKIE_NAME: scoped_admin_jwt},
                    json=finance_body,
                )
            ).status_code == 403
            assert (
                await client.post(
                    "/api/assistants/heartbeat",
                    cookies={JWT_COOKIE_NAME: scoped_admin_jwt},
                    json=naga_body,
                )
            ).status_code == 200

            # 3. Malformed/partial boundary claims fail closed (403 even on naga:ops!)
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

        # 4. Priority-2 get_current_user fallback (no HybridAuthMiddleware)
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
