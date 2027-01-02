"""Verify /api/channels/{name}/health endpoint structure for Sprint 1.B Cell-side bridge.

Spec ref: docs/superpowers/specs/2026-05-01-post-agentic-injection-design.md §3.3.5
"""

from fastapi.testclient import TestClient


def _build_app_with_db_pool(db_pool=None):
    """Build minimal FastAPI app with channel_health router only.

    Avoids importing a process entrypoint (heavy startup deps).
    """
    from fastapi import FastAPI

    from backend.app.dependencies import get_optional_database_pool
    from backend.app.routers import channel_health

    app = FastAPI()
    app.include_router(channel_health.router)
    app.dependency_overrides[get_optional_database_pool] = lambda: db_pool
    return app


def _fake_pool(pending: int = 5, last_ts: float | None = 12345.0, *, available=True):
    """Build a fake db_pool that returns the given queue depth."""

    class FakePool:
        def acquire(self):
            class _Cm:
                async def __aenter__(self_inner):
                    class _Conn:
                        async def fetchval(self_c, sql, **kwargs):
                            assert "wa_broker_gauge" in sql and "wa_outbox" in sql
                            if isinstance(available, Exception):
                                raise available
                            return available

                        async def fetchrow(self_c, sql, *args):
                            return {"pending": pending, "last_ts": last_ts}

                    return _Conn()

                async def __aexit__(self_inner, *exc):
                    return False

            return _Cm()

    return FakePool()


def test_channel_health_returns_correct_schema_for_known_channels():
    """Endpoint returns the heartbeat schema for each of the 4 known channels."""
    app = _build_app_with_db_pool(db_pool=_fake_pool(pending=5))
    client = TestClient(app)

    for name in ("whatsapp", "telegram", "instagram", "web"):
        r = client.get(f"/api/channels/{name}/health")
        assert r.status_code == 200, f"{name} returned {r.status_code}"
        body = r.json()
        assert body["channel"] == name
        assert body["status"] in {"ok", "degraded", "fail"}
        assert isinstance(body["ts"], (int, float))
        assert isinstance(body["queue_depth"], int)
        assert "last_event_seen_at" in body  # may be null
        assert isinstance(body["metadata"], dict)


def test_channel_health_unknown_channel_returns_404():
    """Unknown channel name → 404 (whitelist of 4 known names)."""
    app = _build_app_with_db_pool(db_pool=None)
    client = TestClient(app)

    r = client.get("/api/channels/unknown_channel/health")
    assert r.status_code == 404


def test_channel_health_missing_pool_cannot_confirm_whatsapp():
    app = _build_app_with_db_pool(db_pool=None)
    client = TestClient(app)

    r = client.get("/api/channels/whatsapp/health")
    assert r.status_code == 200
    body = r.json()
    assert body["queue_depth"] == 0
    assert body["status"] == "fail"
    assert body["last_event_seen_at"] is None
    assert client.get("/api/channels/web/health").json()["status"] == "ok"


def test_whatsapp_cannot_be_green_from_an_empty_webhook_queue_alone():
    for available in (False, None, TimeoutError()):
        pool = _fake_pool(pending=0, available=available)
        client = TestClient(_build_app_with_db_pool(pool))
        result = client.get("/api/channels/whatsapp/health")
        assert result.status_code == 200
        assert result.json()["status"] == "fail"
        assert result.json()["queue_depth"] == 0
        assert client.get("/api/channels/instagram/health").json()["status"] == "ok"


def test_whatsapp_still_observes_queue_depth_with_healthy_replies():
    for count, status in [(0, "ok"), (21, "degraded"), (101, "fail")]:
        client = TestClient(_build_app_with_db_pool(_fake_pool(pending=count)))
        body = client.get("/api/channels/whatsapp/health").json()
        assert body["status"] == status
        assert body["metadata"] == {
            "thresholds": {"ok": 20, "degraded": 100},
            "window_minutes": 60,
        }


def test_channel_health_classifies_status_by_queue_depth():
    """Verify thresholds: <=20 ok, 21-100 degraded, >100 fail."""
    test_cases = [
        (0, "ok"),
        (20, "ok"),
        (21, "degraded"),
        (100, "degraded"),
        (101, "fail"),
        (5000, "fail"),
    ]

    for pending_count, expected_status in test_cases:
        app = _build_app_with_db_pool(db_pool=_fake_pool(pending=pending_count))
        client = TestClient(app)
        r = client.get("/api/channels/telegram/health")
        body = r.json()
        assert body["status"] == expected_status, (
            f"queue_depth={pending_count} → expected {expected_status}, got {body['status']}"
        )


def test_quote_self_check_is_opt_in_for_whatsapp_only(monkeypatch):
    from backend.services.integrations import wa_price_evidence

    client = TestClient(_build_app_with_db_pool(_fake_pool()))
    probe = "/api/channels/whatsapp/health?quote_check=true"
    assert client.get(probe).json()["metadata"]["quote_check"] is True
    assert "quote_check" not in client.get("/api/channels/whatsapp/health").json()["metadata"]
    assert (
        "quote_check"
        not in client.get("/api/channels/web/health?quote_check=true").json()["metadata"]
    )
    # A broken guard that admits everything must not pass the controls.
    monkeypatch.setattr(wa_price_evidence, "check_answer", lambda *_: True)
    wa_price_evidence.quote_self_check.cache_clear()
    try:
        assert client.get(probe).json()["metadata"]["quote_check"] is False
    finally:
        wa_price_evidence.quote_self_check.cache_clear()


def test_requirement_control_has_no_default_or_other_channel_payload():
    client = TestClient(_build_app_with_db_pool(_fake_pool()))
    route = "/api/channels/whatsapp/health"
    assert "requirement_check" not in client.get(route).json()["metadata"]
    assert client.get(route + "?quote_check=true").json()["metadata"]["requirement_check"] is True
    assert (
        "requirement_check"
        not in client.get("/api/channels/web/health?quote_check=true").json()["metadata"]
    )
