"""Unit and ASGI tests for Dux Command Deck endpoints & Migration 466 (Fase 2)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import FastAPI, Request

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import assistants_control_board as mod
from backend.db.migration_base import split_migration_sql


def _addr(user: str, domain: str = "balizero.test") -> str:
    return user + "@" + domain


def _synthetic_phone() -> str:
    return "+" + "12" + " 345" + " 6789" + "01"


def _card_hash(
    *,
    signal_key: str,
    tier: str = "discretionary",
    target_boundary: str = "naga:ops",
    title: str = "Naga review backlog: 50 drafts",
    recommended_action: str = "Review pending_review drafts in /clients",
    evidence_keys: list[str] | None = None,
    tainted: bool = False,
) -> str:
    canonical = {
        "signal_key": signal_key,
        "tier": tier,
        "target_boundary": target_boundary,
        "title": title,
        "recommended_action": recommended_action,
        "evidence_keys": sorted(str(x) for x in (evidence_keys or [])),
        "tainted": bool(tainted),
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _sample_card_payload(
    card_id: str = "dux-2026-12-08-2ac253eba5b5",
    utc_day: str = "2026-12-08",
    signal_key: str = "naga_drafts_backlog",
    tier: str = "discretionary",
    target_boundary: str = "naga:ops",
) -> dict[str, Any]:
    ev = ["drafts:total=50", "drafts:oldest_h=17"]
    title = "Naga review backlog: 50 drafts"
    action = "Review pending_review drafts in /clients"
    return {
        "card_id": card_id,
        "utc_day": utc_day,
        "created_at": f"{utc_day}T16:34:40+00:00",
        "signal_key": signal_key,
        "tier": tier,
        "target_boundary": target_boundary,
        "title": title,
        "recommended_action": action,
        "reason": "Actionable draft count exceeded shadow threshold",
        "evidence_keys": ev,
        "tainted": False,
        "payload_hash": _card_hash(
            signal_key=signal_key,
            tier=tier,
            target_boundary=target_boundary,
            title=title,
            recommended_action=action,
            evidence_keys=ev,
            tainted=False,
        ),
        "brain_family": "gpt-6.1-sol",
        "shadow_only": True,
        "touched_by_general": False,
        "write_calls": 0,
    }


class _FakeDuxDB:
    def __init__(self) -> None:
        self.cards: dict[str, dict[str, Any]] = {}
        self.briefs: dict[str, dict[str, Any]] = {}

    async def execute(self, sql: str, *args: Any) -> str:
        now = datetime.now(tz=timezone.utc)
        if "INSERT INTO dux_decision_cards" in sql:
            card_id = str(args[0])
            existing = self.cards.get(card_id)
            same_hash = existing is not None and existing["payload_hash"] == args[11]
            row = {
                "card_id": card_id,
                "utc_day": args[1],
                "created_at": args[2],
                "signal_key": args[3],
                "tier": args[4],
                "target_boundary": args[5],
                "title": args[6],
                "recommended_action": args[7],
                "reason": args[8],
                "evidence_keys": json.loads(str(args[9])),
                "tainted": bool(args[10]),
                "payload_hash": args[11],
                "brain_family": args[12],
                "shadow_only": True,
                "touched_by_general": False,
                "write_calls": 0,
                "owner_feedback": existing["owner_feedback"] if same_hash else None,
                "owner_feedback_note": existing["owner_feedback_note"] if same_hash else None,
                "rated_by": existing["rated_by"] if same_hash else None,
                "rated_at": existing["rated_at"] if same_hash else None,
                "updated_at": now,
            }
            self.cards[card_id] = row
            return "INSERT 0 1"
        if "INSERT INTO dux_daily_briefs" in sql:
            wita_day = args[0]
            key = wita_day.isoformat()
            self.briefs[key] = {
                "wita_day": wita_day,
                "generated_at": args[1],
                "brain_family": args[2],
                "status": args[3],
                "pro_ok": args[4],
                "pro_disk_free_gib": args[5],
                "pro_load_1m": args[6],
                "summary_markdown": args[7],
                "write_calls": 0,
                "updated_at": now,
            }
            return "INSERT 0 1"
        raise AssertionError(f"Unexpected SQL in execute: {sql}")

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        if "SELECT card_id, owner_feedback" in sql:
            return [
                {"card_id": cid, "owner_feedback": row["owner_feedback"]}
                for cid, row in self.cards.items()
                if row["owner_feedback"] in ("useful", "noise")
            ]
        if "FROM dux_decision_cards" in sql:
            rows = list(self.cards.values())
            if "WHERE owner_feedback IS NULL" in sql:
                rows = [r for r in rows if r["owner_feedback"] is None]
                limit = int(args[0])
            elif "WHERE owner_feedback = $1" in sql:
                fb = str(args[0])
                rows = [r for r in rows if r["owner_feedback"] == fb]
                limit = int(args[1])
            else:
                limit = int(args[0])
            rows.sort(key=lambda r: (r["created_at"], r["card_id"]), reverse=True)
            return [dict(r) for r in rows[:limit]]
        raise AssertionError(f"Unexpected SQL in fetch: {sql}")

    async def fetchrow(self, sql: str, *args: Any) -> dict[str, Any] | None:
        now = datetime.now(tz=timezone.utc)
        if "FROM dux_daily_briefs" in sql:
            if not self.briefs:
                return None
            latest_key = sorted(self.briefs.keys(), reverse=True)[0]
            return dict(self.briefs[latest_key])
        if "COUNT(*) AS total_cards" in sql:
            rows = list(self.cards.values())
            return {
                "total_cards": len(rows),
                "useful_cards": sum(1 for r in rows if r["owner_feedback"] == "useful"),
                "noise_cards": sum(1 for r in rows if r["owner_feedback"] == "noise"),
                "observed_days": len({r["utc_day"] for r in rows}),
            }
        if "UPDATE dux_decision_cards" in sql:
            card_id = str(args[0])
            row = self.cards.get(card_id)
            if row is None:
                return None
            row["owner_feedback"] = args[1]
            row["owner_feedback_note"] = args[2]
            row["rated_by"] = args[3]
            row["rated_at"] = now if args[1] is not None else None
            row["updated_at"] = now
            return dict(row)
        raise AssertionError(f"Unexpected SQL in fetchrow: {sql}")


def _make_pool(db: _FakeDuxDB) -> MagicMock:
    pool = MagicMock()
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=db)
    cm.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=cm)
    return pool


def _build_app(db: _FakeDuxDB, current_user: dict[str, Any]) -> FastAPI:
    app = FastAPI()
    app.include_router(mod.router)
    pool = _make_pool(db)
    app.dependency_overrides[get_database_pool] = lambda: pool

    async def _user(request: Request) -> dict[str, Any]:
        request.state.user = current_user
        return current_user

    app.dependency_overrides[get_current_user] = _user
    return app


def test_migration_467_contract() -> None:
    mig_path = Path(__file__).resolve().parents[3] / "db/migrations_v2/467_dux_command_deck.sql"
    sql = mig_path.read_text(encoding="utf-8")
    up_sql, down_sql = split_migration_sql(sql)
    assert "CREATE TABLE IF NOT EXISTS public.dux_decision_cards" in up_sql
    assert "CREATE TABLE IF NOT EXISTS public.dux_daily_briefs" in up_sql
    assert "CHECK (shadow_only = TRUE)" in up_sql
    assert "CHECK (touched_by_general = FALSE)" in up_sql
    assert "CHECK (write_calls = 0)" in up_sql
    assert "nuzantara_readonly" in up_sql
    assert down_sql is not None
    assert "DROP TABLE IF EXISTS public.dux_decision_cards" in down_sql


@pytest.mark.asyncio
async def test_dux_sync_and_deck_preserves_or_resets_ratings() -> None:
    db = _FakeDuxDB()
    admin_user = {
        "auth_method": "jwt_header",
        "user_id": "42",
        "email": _addr("zero-ops"),
        "role": "admin",
    }
    app = _build_app(db, admin_user)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        brief_md = (
            "# Dux Daily Risk & Command Brief — 2026-12-09 00:34 WITA\n\n"
            "- **Pro Watchdog:** ok=`True`, free_disk=`45.07` GiB, load_1m=`290.43`\n"
            "- **Drafts:** 50 actionable (hash=`2ac253eba5b5`)\n"
        )
        sync_resp = await client.post(
            "/api/assistants/dux/sync",
            json={
                "cards": [_sample_card_payload()],
                "daily_brief": {
                    "wita_day": "2026-12-09",
                    "generated_at": "2026-12-08T16:34:40+00:00",
                    "brain_family": "gpt-6.1-sol",
                    "status": "degraded",
                    "pro_ok": True,
                    "pro_disk_free_gib": 45.07,
                    "pro_load_1m": 290.43,
                    "summary_markdown": brief_md,
                    "write_calls": 0,
                },
            },
        )
        assert sync_resp.status_code == 200
        assert sync_resp.json() == {"cards_synced": 1, "brief_synced": True, "ratings": {}}

        rate_resp = await client.post(
            "/api/assistants/dux/cards/dux-2026-12-08-2ac253eba5b5/feedback",
            json={"feedback": "useful", "note": "Accurate priority call"},
        )
        assert rate_resp.status_code == 200
        rated_card = rate_resp.json()
        assert rated_card["owner_feedback"] == "useful"
        assert rated_card["rated_by"] == _addr("zero-ops")

        # Re-sync with identical payload_hash must preserve existing rating
        resync_resp = await client.post(
            "/api/assistants/dux/sync",
            json={"cards": [_sample_card_payload()], "daily_brief": None},
        )
        assert resync_resp.status_code == 200
        assert resync_resp.json()["ratings"] == {"dux-2026-12-08-2ac253eba5b5": "useful"}

        # Deck filtering with rated card
        deck_resp = await client.get("/api/assistants/dux/deck?feedback=useful")
        assert deck_resp.status_code == 200
        deck = deck_resp.json()
        assert deck["latest_brief"]["wita_day"] == "2026-12-09"
        assert deck["scorecard"]["useful_cards"] == 1
        assert deck["scorecard"]["useful_ratio"] == 1.0
        assert deck["scorecard"]["threshold_met"] is False  # needs >=7 days & >=10 rated

        unrated_resp = await client.get("/api/assistants/dux/deck?feedback=unrated")
        assert unrated_resp.status_code == 200
        assert unrated_resp.json()["cards"] == []

        # Re-sync of same card_id with a changed payload_hash must invalidate stale rating
        changed_card = _sample_card_payload()
        changed_card["title"] = "Naga review backlog: 65 drafts"
        changed_card["payload_hash"] = _card_hash(
            signal_key=changed_card["signal_key"],
            tier=changed_card["tier"],
            target_boundary=changed_card["target_boundary"],
            title=changed_card["title"],
            recommended_action=changed_card["recommended_action"],
            evidence_keys=changed_card["evidence_keys"],
        )
        changed_sync = await client.post(
            "/api/assistants/dux/sync",
            json={"cards": [changed_card], "daily_brief": None},
        )
        assert changed_sync.status_code == 200
        assert changed_sync.json()["ratings"] == {}
        unrated_after = await client.get("/api/assistants/dux/deck?feedback=unrated")
        assert unrated_after.status_code == 200
        assert len(unrated_after.json()["cards"]) == 1

        # Re-rate noise then clear feedback back to null
        noise_resp = await client.post(
            "/api/assistants/dux/cards/dux-2026-12-08-2ac253eba5b5/feedback",
            json={"feedback": "noise", "note": "False positive"},
        )
        assert noise_resp.status_code == 200
        assert noise_resp.json()["owner_feedback"] == "noise"

        clear_resp = await client.post(
            "/api/assistants/dux/cards/dux-2026-12-08-2ac253eba5b5/feedback",
            json={"feedback": None},
        )
        assert clear_resp.status_code == 200
        assert clear_resp.json()["owner_feedback"] is None
        assert clear_resp.json()["rated_at"] is None


@pytest.mark.asyncio
async def test_dux_threshold_met_when_7_days_10_cards_70_percent() -> None:
    db = _FakeDuxDB()
    admin_user = {"auth_method": "admin_key", "email": "admin", "role": "admin"}
    app = _build_app(db, admin_user)
    cards = [
        _sample_card_payload(
            card_id=f"dux-2026-12-{day:02d}-card{idx}",
            utc_day=f"2026-12-{day:02d}",
            signal_key=f"sig_{idx}",
        )
        for idx, day in enumerate([1, 2, 3, 4, 5, 6, 7, 7, 7, 7], start=1)
    ]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        assert (
            await client.post("/api/assistants/dux/sync", json={"cards": cards})
        ).status_code == 200
        now = datetime.now(tz=timezone.utc)
        for idx, card in enumerate(cards):
            db.cards[card["card_id"]].update(
                {
                    "owner_feedback": "useful" if idx < 7 else "noise",
                    "rated_by": "admin",
                    "rated_at": now,
                }
            )
        deck = (await client.get("/api/assistants/dux/deck")).json()
        sc = deck["scorecard"]
        assert sc["observed_days"] == 7
        assert sc["rated_cards"] == 10
        assert sc["useful_ratio"] == 0.7
        assert sc["threshold_met"] is True


@pytest.mark.asyncio
async def test_dux_rejects_hash_mismatch_nonshadow_pii_and_non_admin() -> None:
    db = _FakeDuxDB()
    admin_user = {"auth_method": "admin_key", "email": "admin", "role": "admin"}
    app = _build_app(db, admin_user)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        tampered = _sample_card_payload()
        tampered["payload_hash"] = "0" * 64
        assert (
            await client.post("/api/assistants/dux/sync", json={"cards": [tampered]})
        ).status_code == 422

        mutating = _sample_card_payload()
        mutating["write_calls"] = 1  # type: ignore[assignment]
        assert (
            await client.post("/api/assistants/dux/sync", json={"cards": [mutating]})
        ).status_code == 422

        pii_card = _sample_card_payload()
        pii_card["title"] = f"Contact {_addr('client', 'example.test')}"
        pii_card["payload_hash"] = _card_hash(
            signal_key=pii_card["signal_key"],
            tier=pii_card["tier"],
            target_boundary=pii_card["target_boundary"],
            title=pii_card["title"],
            recommended_action=pii_card["recommended_action"],
            evidence_keys=pii_card["evidence_keys"],
        )
        assert (
            await client.post("/api/assistants/dux/sync", json={"cards": [pii_card]})
        ).status_code == 422

        assert (
            await client.post(
                "/api/assistants/dux/cards/dux-missing-card/feedback",
                json={"feedback": "useful"},
            )
        ).status_code == 404

        assert (
            await client.post(
                "/api/assistants/dux/cards/dux-2026-12-08-2ac253eba5b5/feedback",
                json={"feedback": "useful", "note": f"Call {_synthetic_phone()}"},
            )
        ).status_code == 422

        # Hyphenated/space-joined/prefix/suffix date-shaped phone bypasses & numeric card_id must all fail 422
        bypass_samples = (
            "+" + "1234" + "-23" + "-45" + "-678",
            "+" + "99" + "-2026-12-08",
            "+" + "99" + " 2026-12-08",
            "+" + "99" + "-2026-12-08 00:34",
            "+" + "12" + " [345]" + " 678" + " 901",
            "Call 1 2026-12-08 00:34",
            "Call 9 (2026-12-08 00:34)",
            "+2026-12-08 00:34",
            "-2026-12-08 00:34",
            "2026-12-08 00",
            "2026-12-08 00:34-9999",
            "2026-12-08 00:34.1234567",
            "hash=`" + "0812" + "3456" + "7890" + "`",
            '"sample user"' + "@" + "example.test",
            "AAA" + "123456",
            "B-" + "1234567",
            "passportb" + "1234567",
            "sk-" + "proj-" + ("a" * 32),
        )
        for bad_reason in bypass_samples:
            bad_card = _sample_card_payload()
            bad_card["reason"] = bad_reason
            bad_card["payload_hash"] = _card_hash(
                signal_key=bad_card["signal_key"],
                tier=bad_card["tier"],
                target_boundary=bad_card["target_boundary"],
                title=bad_card["title"],
                recommended_action=bad_card["recommended_action"],
                evidence_keys=bad_card["evidence_keys"],
            )
            assert (
                await client.post("/api/assistants/dux/sync", json={"cards": [bad_card]})
            ).status_code == 422

        # Positive telemetry shapes (standalone brief header, hash bullets, parenthesized TS, ISO T TS) must pass
        good_brief_md = (
            "# Dux Daily Risk & Command Brief — 2026-12-09 00:34 WITA\n"
            "- **[DISCRETIONARY]** `naga:ops` — Snapshot (2026-12-09 00:34+08:00) "
            "at 2026-12-08T16:34:40.719383+00:00 (hash=`e06e6dc85ae4`, tainted=`False`) "
            "risk-score-threshold-check ok\n"
        )
        ok_brief_resp = await client.post(
            "/api/assistants/dux/sync",
            json={
                "cards": [],
                "daily_brief": {
                    "wita_day": "2026-12-09",
                    "generated_at": "2026-12-08T16:34:40+00:00",
                    "brain_family": "gpt-6.1-sol",
                    "status": "idle",
                    "pro_ok": True,
                    "pro_disk_free_gib": 45.0,
                    "pro_load_1m": 1.5,
                    "summary_markdown": good_brief_md,
                    "write_calls": 0,
                },
            },
        )
        assert ok_brief_resp.status_code == 200

        for bad_card_id in (
            "12" + "3456" + "7890" + "123",
            "dux-2026-12-09-" + "sk-" + "proj-" + ("a" * 32),
            "dux-2026-12-09-passportb" + "1234567",
            "dux-2026-12-09-aaa" + "123456",
        ):
            bad_id_card = _sample_card_payload(card_id=bad_card_id)
            assert (
                await client.post("/api/assistants/dux/sync", json={"cards": [bad_id_card]})
            ).status_code == 422

    # Fail-closed 403 for non-admin staff / internal_key / portal users
    for forbidden_user in (
        {
            "auth_method": "jwt_header",
            "user_id": "9",
            "email": _addr("staff"),
            "role": "consultant",
        },
        {"auth_method": "internal_key", "role": "service", "allowed_boundaries": ["narsil:eng"]},
        {"auth_method": "jwt_header", "user_id": "10", "email": _addr("client"), "role": "client"},
    ):
        app_denied = _build_app(db, forbidden_user)
        t_denied = httpx.ASGITransport(app=app_denied)
        async with httpx.AsyncClient(transport=t_denied, base_url="http://test") as c_denied:
            assert (await c_denied.get("/api/assistants/dux/deck")).status_code == 403
            assert (
                await c_denied.post("/api/assistants/dux/sync", json={"cards": []})
            ).status_code == 403
            assert (
                await c_denied.post(
                    "/api/assistants/dux/cards/dux-2026-12-08-2ac253eba5b5/feedback",
                    json={"feedback": "useful"},
                )
            ).status_code == 403
