"""PostgreSQL integration tests for Migration 467 and Dux Command Deck endpoints."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import asyncpg
import httpx
import pytest
from fastapi import FastAPI, Request

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import assistants_control_board as mod
from backend.db.migration_base import split_migration_sql

pytestmark = pytest.mark.integration

_MIGRATION_467 = (
    Path(__file__).resolve().parents[2] / "db" / "migrations_v2" / "467_dux_command_deck.sql"
)


def _addr(user: str, domain: str = "balizero.test") -> str:
    return user + "@" + domain


_STRICT_LOCAL_PG_DSN_RE = re.compile(
    r"^postgresql?://"
    r"(?:(?P<user>[A-Za-z0-9_.-]+)(?::(?P<cred>[A-Za-z0-9_.-]+))?@)?"
    r"(?P<host>localhost|127\.0\.0\.1|\[::1\])"
    r"(?::(?P<port>[0-9]{1,5}))?"
    r"/(?P<database>test|[A-Za-z0-9_]+_test(?:_gw[0-9]+|_[0-9]+)?)\Z"
)


def _build_dsn(
    host: str,
    db: str,
    *,
    user: str | None = None,
    cred: str | None = None,
    port: int | None = None,
    scheme: str = "postgresql",
    suffix: str = "",
) -> str:
    auth = ""
    if user is not None:
        auth = f"{user}:{cred}@" if cred is not None else f"{user}@"
    port_part = f":{port}" if port is not None else ""
    return f"{scheme}://{auth}{host}{port_part}/{db}{suffix}"


def _pg_conn_kwargs() -> dict[str, Any]:
    raw_dsn = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL") or ""
    if not raw_dsn:
        if os.environ.get("CI") == "true":
            pytest.fail("Postgres DSN must be set in CI")
        pytest.skip("No Postgres DSN configured in local thin-client environment")
    match = _STRICT_LOCAL_PG_DSN_RE.fullmatch(raw_dsn)
    if match is None:
        raise RuntimeError("Refusing to run Dux PG integration test against non-isolated DSN")
    port = int(match.group("port")) if match.group("port") is not None else 5432
    if not (1 <= port <= 65535):
        raise RuntimeError(f"Refusing to run Dux PG integration test with invalid port {port}")
    raw_host = match.group("host")
    host = "::1" if raw_host == "[::1]" else raw_host
    kwargs: dict[str, Any] = {
        "host": host,
        "port": port,
        "database": match.group("database"),
    }
    if match.group("user") is not None:
        kwargs["user"] = match.group("user")
    if match.group("cred") is not None:
        kwargs["password"] = match.group("cred")
    return kwargs


def test_pg_dsn_allowlist_rejects_prod_and_remote_targets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    for unsafe_dsn in (
        _build_dsn("localhost", "nuzantara_rag", user="role", cred="val", port=5432),
        _build_dsn("localhost", "nuzantara_dev", user="role", cred="val", port=5432),
        _build_dsn("localhost", "nuzantara_prod", user="role", cred="val", port=5432),
        _build_dsn("localhost", "postgres", user="role", cred="val", port=5432),
        _build_dsn("prod.internal", "nuzantara_test", user="role", cred="val", port=5432),
        _build_dsn("remote.invalid,ignored@localhost", "nuzantara_test", user="test", cred="syn"),
        _build_dsn("remote.invalid,localhost", "nuzantara_test", user="test", port=5432),
        _build_dsn(
            "localhost", "nuzantara_test", user="test", port=5432, suffix="?host=remote.invalid"
        ),
        _build_dsn("localhost", "nuzantara_test", user="test", port=5432, suffix="#frag"),
        _build_dsn("local" + chr(9) + "host", "nuzantara_test"),
        _build_dsn("local" + chr(10) + "host", "nuzantara_test"),
        _build_dsn("local" + chr(13) + "host", "nuzantara_test"),
        _build_dsn("local host", "nuzantara_test"),
        chr(9) + _build_dsn("localhost", "nuzantara_test", port=5432),
        _build_dsn("localhost", "nuzantara_test", port=5432) + chr(10),
        _build_dsn("localhost", "nuzantara_test", port=5432) + chr(13),
        " " + _build_dsn("localhost", "nuzantara_test", port=5432),
        _build_dsn("localhost", "nuzantara_test", port=5432) + " ",
        _build_dsn("localhost", "nuzantara_test", user="test", cred="syn" + chr(127)),
        _build_dsn("localhost", "nuzantara_test", user="test", cred="syn" + chr(133)),
        _build_dsn("localhost;remote.invalid", "nuzantara_test"),
        _build_dsn("local%68ost", "nuzantara_test"),
        _build_dsn("localhost", "nuzantara_test", port=0),
        _build_dsn("localhost", "nuzantara_test", port=65536),
        "   ",
        _build_dsn("localhost", "nuzantara_test", scheme="http", port=5432),
    ):
        monkeypatch.setenv("DATABASE_URL", unsafe_dsn)
        with pytest.raises(RuntimeError):
            _pg_conn_kwargs()

    for safe_dsn, expected_host, expected_db in (
        (
            _build_dsn("localhost", "nuzantara_test", user="test", cred="syn", port=5432),
            "localhost",
            "nuzantara_test",
        ),
        (
            _build_dsn("localhost", "nuzantara_test_gw3", user="test", port=5432),
            "localhost",
            "nuzantara_test_gw3",
        ),
        (
            _build_dsn("127.0.0.1", "dux_m467_proof_test_1234", user="nuzantara", port=5432),
            "127.0.0.1",
            "dux_m467_proof_test_1234",
        ),
        (
            _build_dsn("[::1]", "nuzantara_test", user="nuzantara", port=5432),
            "::1",
            "nuzantara_test",
        ),
    ):
        monkeypatch.setenv("DATABASE_URL", safe_dsn)
        cfg = _pg_conn_kwargs()
        assert cfg["host"] == expected_host
        assert cfg["database"] == expected_db


@pytest.mark.asyncio
async def test_connect_pool_passes_explicit_kwargs_only(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    sentinel_pool = object()

    async def _fake_create_pool(*args: Any, **kwargs: Any) -> Any:
        captured.append((args, kwargs))
        return sentinel_pool

    monkeypatch.setenv(
        "TEST_DATABASE_URL", _build_dsn("localhost", "nuzantara_test", user="nuzantara", port=5432)
    )
    monkeypatch.setattr(asyncpg, "create_pool", _fake_create_pool)
    pool = await _connect_pool_or_skip()
    assert pool is sentinel_pool
    assert len(captured) == 1
    args, kwargs = captured[0]
    assert args == ()
    assert kwargs == {
        "host": "localhost",
        "port": 5432,
        "database": "nuzantara_test",
        "user": "nuzantara",
        "min_size": 2,
        "max_size": 4,
        "timeout": 5,
    }


_ENSURE_READONLY_ROLE_SQL = """
DO $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('dux_test_nuzantara_readonly_role'));
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        BEGIN
            CREATE ROLE nuzantara_readonly NOLOGIN;
        EXCEPTION WHEN duplicate_object OR unique_violation OR insufficient_privilege THEN
            NULL;
        END;
    END IF;
END $$;
"""


async def _ensure_readonly_role(conn: asyncpg.Connection) -> bool:
    await conn.execute(_ENSURE_READONLY_ROLE_SQL)
    return bool(
        await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly')"
        )
    )


def test_ensure_readonly_role_sql_handles_unique_violation() -> None:
    assert "pg_advisory_xact_lock" in _ENSURE_READONLY_ROLE_SQL
    assert "duplicate_object" in _ENSURE_READONLY_ROLE_SQL
    assert "unique_violation" in _ENSURE_READONLY_ROLE_SQL
    assert "insufficient_privilege" in _ENSURE_READONLY_ROLE_SQL


async def _connect_pool_or_skip() -> asyncpg.Pool:
    conn_kwargs = _pg_conn_kwargs()
    try:
        return await asyncpg.create_pool(**conn_kwargs, min_size=2, max_size=4, timeout=5)
    except Exception as exc:
        if os.environ.get("CI") == "true":
            raise
        pytest.skip(f"Disposable Postgres unavailable locally: {exc}")


def _payload_hash(card: dict[str, Any]) -> str:
    canonical = {
        "signal_key": str(card["signal_key"]),
        "tier": str(card["tier"]),
        "target_boundary": str(card["target_boundary"]),
        "title": str(card["title"]),
        "recommended_action": str(card["recommended_action"]),
        "evidence_keys": sorted(str(x) for x in card["evidence_keys"]),
        "tainted": bool(card["tainted"]),
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _make_card(title: str = "Naga review backlog: 50 drafts") -> dict[str, Any]:
    card: dict[str, Any] = {
        "card_id": "dux-2026-12-08-pgproof00001",
        "utc_day": "2026-12-08",
        "created_at": "2026-12-08T16:34:40+00:00",
        "signal_key": "naga_drafts_backlog",
        "tier": "discretionary",
        "target_boundary": "naga:ops",
        "title": title,
        "recommended_action": "Review pending_review drafts in /clients",
        "reason": "Actionable draft count exceeded shadow threshold",
        "evidence_keys": ["drafts:total=50", "drafts:oldest_h=17"],
        "tainted": False,
        "brain_family": "gpt-6.1-sol",
        "shadow_only": True,
        "touched_by_general": False,
        "write_calls": 0,
    }
    card["payload_hash"] = _payload_hash(card)
    return card


def _build_pg_app(pool: asyncpg.Pool, user: dict[str, Any]) -> FastAPI:
    app = FastAPI()
    app.include_router(mod.router)
    app.dependency_overrides[get_database_pool] = lambda: pool

    async def _current_user(request: Request) -> dict[str, Any]:
        request.state.user = user
        return user

    app.dependency_overrides[get_current_user] = _current_user
    return app


@pytest.mark.asyncio
async def test_migration_467_idempotency_constraints_readonly_and_rollback_pg() -> None:
    pool = await _connect_pool_or_skip()
    up_sql, down_sql = split_migration_sql(_MIGRATION_467.read_text(encoding="utf-8"))
    assert down_sql is not None
    try:
        async with pool.acquire() as conn:
            has_ro = await _ensure_readonly_role(conn)
            can_create_role = bool(
                await conn.fetchval(
                    "SELECT rolsuper OR rolcreaterole FROM pg_roles WHERE rolname = current_user"
                )
            )
            if can_create_role:
                assert has_ro is True

            # Re-applying forward SQL twice must succeed idempotently
            await conn.execute(up_sql)
            await conn.execute(up_sql)

            if has_ro:
                assert await conn.fetchval(
                    "SELECT has_table_privilege('nuzantara_readonly', 'public.dux_decision_cards', 'SELECT')"
                )
                assert await conn.fetchval(
                    "SELECT has_table_privilege('nuzantara_readonly', 'public.dux_daily_briefs', 'SELECT')"
                )

            # Enforce Legge-5 CHECK constraints at PostgreSQL level
            valid_hash = "a" * 64
            for col_values in (
                (False, False, 0, "dux-2026-12-08-badflag01"),
                (True, True, 0, "dux-2026-12-08-badflag02"),
                (True, False, 1, "dux-2026-12-08-badflag03"),
            ):
                shadow_only, touched, writes, bad_id = col_values
                with pytest.raises(asyncpg.CheckViolationError):
                    await conn.execute(
                        """
                        INSERT INTO public.dux_decision_cards (
                            card_id, utc_day, created_at, signal_key, tier, target_boundary,
                            title, recommended_action, reason, evidence_keys, tainted,
                            payload_hash, brain_family, shadow_only, touched_by_general, write_calls
                        ) VALUES (
                            $1, $2, $3, 'sig', 'discretionary', 'naga:ops',
                            'title', 'action', 'reason', '[]'::jsonb, FALSE,
                            $4, 'gpt-6.1-sol', $5, $6, $7
                        )
                        """,
                        bad_id,
                        date(2026, 12, 8),
                        datetime(2026, 12, 8, 16, 0, tzinfo=timezone.utc),
                        valid_hash,
                        shadow_only,
                        touched,
                        writes,
                    )

            # Rollback must drop both tables cleanly, and re-apply must restore tables + grants
            try:
                await conn.execute(down_sql)
                assert (
                    await conn.fetchval("SELECT to_regclass('public.dux_decision_cards')") is None
                )
                assert await conn.fetchval("SELECT to_regclass('public.dux_daily_briefs')") is None
            finally:
                await conn.execute(up_sql)
            assert (
                await conn.fetchval("SELECT to_regclass('public.dux_decision_cards')") is not None
            )
            assert await conn.fetchval("SELECT to_regclass('public.dux_daily_briefs')") is not None
            if has_ro:
                assert await conn.fetchval(
                    "SELECT has_table_privilege('nuzantara_readonly', 'public.dux_decision_cards', 'SELECT')"
                )
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_ensure_readonly_role_concurrent_safe_pg() -> None:
    pool = await _connect_pool_or_skip()
    try:
        async with pool.acquire() as c1, pool.acquire() as c2:
            res1, res2 = await asyncio.gather(
                _ensure_readonly_role(c1),
                _ensure_readonly_role(c2),
            )
            can_create_role = bool(
                await c1.fetchval(
                    "SELECT rolsuper OR rolcreaterole FROM pg_roles WHERE rolname = current_user"
                )
            )
            if can_create_role:
                assert res1 is True and res2 is True
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_dux_router_on_conflict_preserves_and_resets_all_rating_fields_pg() -> None:
    pool = await _connect_pool_or_skip()
    up_sql, _ = split_migration_sql(_MIGRATION_467.read_text(encoding="utf-8"))
    admin_email = _addr("zero-ops")
    admin_user = {
        "auth_method": "jwt_header",
        "user_id": "42",
        "email": admin_email,
        "role": "admin",
    }
    try:
        async with pool.acquire() as conn:
            await conn.execute(up_sql)
            await conn.execute(
                "DELETE FROM public.dux_decision_cards WHERE card_id = $1",
                "dux-2026-12-08-pgproof00001",
            )
            await conn.execute(
                "DELETE FROM public.dux_daily_briefs WHERE wita_day = $1",
                date(2026, 12, 9),
            )

        app = _build_pg_app(pool, admin_user)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            card_v1 = _make_card()
            r1 = await client.post(
                "/api/assistants/dux/sync",
                json={
                    "cards": [card_v1],
                    "daily_brief": {
                        "wita_day": "2026-12-09",
                        "generated_at": "2026-12-08T16:34:40+00:00",
                        "brain_family": "gpt-6.1-sol",
                        "status": "degraded",
                        "pro_ok": True,
                        "pro_disk_free_gib": 45.0,
                        "pro_load_1m": 2.5,
                        "summary_markdown": "# Dux Daily Risk & Command Brief — 2026-12-09 00:34 WITA",
                        "write_calls": 0,
                    },
                },
            )
            assert r1.status_code == 200
            assert r1.json() == {"cards_synced": 1, "brief_synced": True, "ratings": {}}

            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    UPDATE public.dux_decision_cards
                    SET owner_feedback = 'useful',
                        owner_feedback_note = 'Verified on real asyncpg',
                        rated_by = $2,
                        rated_at = NOW(),
                        updated_at = NOW()
                    WHERE card_id = $1
                    """,
                    "dux-2026-12-08-pgproof00001",
                    admin_email,
                )
                before_row = await conn.fetchrow(
                    """
                    SELECT owner_feedback, owner_feedback_note, rated_by, rated_at
                    FROM public.dux_decision_cards
                    WHERE card_id = $1
                    """,
                    "dux-2026-12-08-pgproof00001",
                )
            assert before_row is not None
            assert before_row["owner_feedback"] == "useful"
            assert before_row["owner_feedback_note"] == "Verified on real asyncpg"
            assert before_row["rated_by"] == admin_email
            assert before_row["rated_at"] is not None

            # Re-sync with identical payload_hash MUST preserve all 4 rating fields
            same_r = await client.post("/api/assistants/dux/sync", json={"cards": [card_v1]})
            assert same_r.status_code == 200
            assert same_r.json()["ratings"]["dux-2026-12-08-pgproof00001"] == "useful"

            async with pool.acquire() as conn:
                preserved_row = await conn.fetchrow(
                    """
                    SELECT owner_feedback, owner_feedback_note, rated_by, rated_at
                    FROM public.dux_decision_cards
                    WHERE card_id = $1
                    """,
                    "dux-2026-12-08-pgproof00001",
                )
            assert preserved_row == before_row

            # Re-sync with changed payload_hash MUST reset all 4 rating fields to NULL
            card_v2 = _make_card(title="Naga review backlog: 72 drafts")
            changed_r = await client.post("/api/assistants/dux/sync", json={"cards": [card_v2]})
            assert changed_r.status_code == 200
            assert "dux-2026-12-08-pgproof00001" not in changed_r.json()["ratings"]

            async with pool.acquire() as conn:
                reset_row = await conn.fetchrow(
                    """
                    SELECT owner_feedback, owner_feedback_note, rated_by, rated_at
                    FROM public.dux_decision_cards
                    WHERE card_id = $1
                    """,
                    "dux-2026-12-08-pgproof00001",
                )
            assert reset_row is not None
            assert reset_row["owner_feedback"] is None
            assert reset_row["owner_feedback_note"] is None
            assert reset_row["rated_by"] is None
            assert reset_row["rated_at"] is None

            deck_r = await client.get("/api/assistants/dux/deck?feedback=unrated")
            assert deck_r.status_code == 200
            ids = [c["card_id"] for c in deck_r.json()["cards"]]
            assert "dux-2026-12-08-pgproof00001" in ids
    finally:
        async with pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM public.dux_decision_cards WHERE card_id = $1",
                "dux-2026-12-08-pgproof00001",
            )
            await conn.execute(
                "DELETE FROM public.dux_daily_briefs WHERE wita_day = $1",
                date(2026, 12, 9),
            )
        await pool.close()
