"""Guilt + innocence tests for the WABA subscription guardian.

The guardian re-arms unconditionally (the subscription state is not readable
with our token) and warns on inbound silence. Failure scenarios covered:
Meta rejects the POST, network flaps, missing config, deaf channel, and the
alert-dedup latch that keeps a long silence from spamming every 6h cycle.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from backend.services.misc.whatsapp_subscription_guardian import (
    PHONE_HEALTH_FIELDS,
    WhatsAppSubscriptionGuardian,
)


@pytest.fixture(autouse=True)
def _no_phone_id_from_the_environment(monkeypatch):
    # The phone read is opt-in per test: a WHATSAPP_PHONE_NUMBER_ID in the
    # runner's environment must not turn on real GETs in the other tests.
    monkeypatch.delenv("WHATSAPP_PHONE_NUMBER_ID", raising=False)


def _guardian(**kwargs) -> WhatsAppSubscriptionGuardian:
    defaults = {
        "waba_id": "8400001000",
        "access_token": "test-token",
        "alert_service": None,
        "db_pool": None,
    }
    defaults.update(kwargs)
    return WhatsAppSubscriptionGuardian(**defaults)


def _mock_response(status_code: int = 200, body: dict | None = None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = body if body is not None else {"success": True}
    return resp


class TestRearm:
    @pytest.mark.asyncio
    async def test_success_first_attempt(self):
        g = _guardian()
        g._client = MagicMock(is_closed=False)
        g._client.post = AsyncMock(return_value=_mock_response())

        result = await g.rearm()

        assert result["ok"] is True
        assert result["attempts"] == 1
        called_url = g._client.post.call_args[0][0]
        assert called_url.endswith("/8400001000/subscribed_apps")

    @pytest.mark.asyncio
    async def test_meta_rejection_is_terminal_no_retry(self):
        # A 400 with an error body is a token/permission problem — retrying
        # cannot fix it and would just hammer Meta.
        g = _guardian()
        g._client = MagicMock(is_closed=False)
        g._client.post = AsyncMock(
            return_value=_mock_response(
                400, {"error": {"code": 190, "type": "OAuthException", "message": "bad token"}}
            )
        )

        result = await g.rearm()

        assert result["ok"] is False
        assert g._client.post.await_count == 1
        assert "code=190" in result["detail"]

    @pytest.mark.asyncio
    async def test_network_flap_retries_then_succeeds(self, monkeypatch):
        # Scar family #8: one flap must not fail the cycle.
        monkeypatch.setattr(
            "backend.services.misc.whatsapp_subscription_guardian.REARM_BACKOFF_SECONDS",
            0.0,
        )
        g = _guardian()
        g._client = MagicMock(is_closed=False)
        g._client.post = AsyncMock(
            side_effect=[httpx.ConnectError("boom"), _mock_response()]
        )

        result = await g.rearm()

        assert result["ok"] is True
        assert result["attempts"] == 2

    @pytest.mark.asyncio
    async def test_network_dead_exhausts_attempts(self, monkeypatch):
        monkeypatch.setattr(
            "backend.services.misc.whatsapp_subscription_guardian.REARM_BACKOFF_SECONDS",
            0.0,
        )
        g = _guardian()
        g._client = MagicMock(is_closed=False)
        g._client.post = AsyncMock(side_effect=httpx.ConnectError("down"))

        result = await g.rearm()

        assert result["ok"] is False
        assert result["attempts"] == 3
        assert "network" in result["detail"]

    @pytest.mark.asyncio
    async def test_missing_config_short_circuits(self):
        g = _guardian(waba_id=None, access_token=None)

        result = await g.rearm()

        assert result == {"ok": False, "attempts": 0, "detail": "config_missing"}


class TestDeafness:
    def _pool_returning(self, last_inbound):
        pool = MagicMock()
        pool.fetchrow = AsyncMock(return_value={"last_inbound": last_inbound})
        return pool

    @pytest.mark.asyncio
    async def test_fresh_inbound_is_innocent(self):
        recent = datetime.now(tz=timezone.utc) - timedelta(hours=1)
        g = _guardian(db_pool=self._pool_returning(recent))

        result = await g.check_deafness()

        assert result["deaf"] is False

    @pytest.mark.asyncio
    async def test_stale_inbound_is_deaf(self):
        stale = datetime.now(tz=timezone.utc) - timedelta(hours=100)
        g = _guardian(db_pool=self._pool_returning(stale))

        result = await g.check_deafness()

        assert result["deaf"] is True

    @pytest.mark.asyncio
    async def test_no_db_pool_degrades_gracefully(self):
        g = _guardian(db_pool=None)

        result = await g.check_deafness()

        assert result == {"deaf": False, "detail": "no_db_pool"}

    @pytest.mark.asyncio
    async def test_query_failure_never_kills_cycle(self):
        pool = MagicMock()
        pool.fetchrow = AsyncMock(side_effect=RuntimeError("db down"))
        g = _guardian(db_pool=pool)

        result = await g.check_deafness()

        assert result["deaf"] is False
        assert "query_failed" in result["detail"]


class TestCycleAlerts:
    def _alerting_guardian(self, **kwargs):
        alert_service = MagicMock()
        alert_service.send_alert = AsyncMock()
        g = _guardian(alert_service=alert_service, **kwargs)
        return g, alert_service

    @pytest.mark.asyncio
    async def test_healthy_cycle_sends_no_alert(self):
        recent = datetime.now(tz=timezone.utc) - timedelta(hours=1)
        pool = MagicMock()
        pool.fetchrow = AsyncMock(return_value={"last_inbound": recent})
        g, alerts = self._alerting_guardian(db_pool=pool)
        g._client = MagicMock(is_closed=False)
        g._client.post = AsyncMock(return_value=_mock_response())

        result = await g.run_cycle()

        assert result["rearm"]["ok"] is True
        alerts.send_alert.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_rearm_failure_alerts_critical(self, monkeypatch):
        monkeypatch.setattr(
            "backend.services.misc.whatsapp_subscription_guardian.REARM_BACKOFF_SECONDS",
            0.0,
        )
        g, alerts = self._alerting_guardian()
        g._client = MagicMock(is_closed=False)
        g._client.post = AsyncMock(side_effect=httpx.ConnectError("down"))

        await g.run_cycle()

        assert alerts.send_alert.await_count == 1
        kwargs = alerts.send_alert.await_args.kwargs
        assert "FAILED" in kwargs["title"]
        assert kwargs["level"].value == "critical"

    @pytest.mark.asyncio
    async def test_deafness_alerts_once_then_latches(self):
        stale = datetime.now(tz=timezone.utc) - timedelta(hours=100)
        pool = MagicMock()
        pool.fetchrow = AsyncMock(return_value={"last_inbound": stale})
        g, alerts = self._alerting_guardian(db_pool=pool)
        g._client = MagicMock(is_closed=False)
        g._client.post = AsyncMock(return_value=_mock_response())

        await g.run_cycle()
        await g.run_cycle()  # second cycle inside the re-alert window

        deaf_alerts = [
            c for c in alerts.send_alert.await_args_list if "silence" in c.kwargs["title"]
        ]
        assert len(deaf_alerts) == 1

    @pytest.mark.asyncio
    async def test_recovery_resets_deafness_latch(self):
        stale = datetime.now(tz=timezone.utc) - timedelta(hours=100)
        recent = datetime.now(tz=timezone.utc) - timedelta(hours=1)
        pool = MagicMock()
        pool.fetchrow = AsyncMock(
            side_effect=[
                {"last_inbound": stale},
                {"last_inbound": recent},
                {"last_inbound": stale},
            ]
        )
        g, alerts = self._alerting_guardian(db_pool=pool)
        g._client = MagicMock(is_closed=False)
        g._client.post = AsyncMock(return_value=_mock_response())

        await g.run_cycle()  # deaf → alert
        await g.run_cycle()  # recovered → latch reset
        await g.run_cycle()  # deaf again → alert again

        deaf_alerts = [
            c for c in alerts.send_alert.await_args_list if "silence" in c.kwargs["title"]
        ]
        assert len(deaf_alerts) == 2

    @pytest.mark.asyncio
    async def test_config_missing_alerts_once_per_lifetime(self):
        g, alerts = self._alerting_guardian(waba_id=None, access_token=None)

        await g.run_cycle()
        await g.run_cycle()

        config_alerts = [
            c
            for c in alerts.send_alert.await_args_list
            if "misconfigured" in c.kwargs["title"]
        ]
        assert len(config_alerts) == 1


PHONE_ID = "1100002000"


def _phone_guardian(**kwargs):
    g = _guardian(phone_number_id=PHONE_ID, **kwargs)
    g._client = MagicMock(is_closed=False)
    g._client.post = AsyncMock(return_value=_mock_response())
    return g


def _phone_body(status="CONNECTED", quality="GREEN"):
    return {
        "status": status,
        "quality_rating": quality,
        "code_verification_status": "VERIFIED",
        "platform_type": "CLOUD_API",
        "id": PHONE_ID,
    }


class TestPhoneHealth:
    @pytest.mark.asyncio
    async def test_connected_green_number_is_healthy_and_read_only(self):
        g = _phone_guardian()
        g._client.get = AsyncMock(return_value=_mock_response(200, _phone_body()))

        result = await g.check_phone_health()

        assert result["ok"] is True
        assert result["healthy"] is True
        assert result["status"] == "CONNECTED"
        call = g._client.get.await_args
        assert call.args[0].endswith(f"/{PHONE_ID}")
        assert call.kwargs["params"] == {"fields": PHONE_HEALTH_FIELDS}
        assert call.kwargs["headers"] == {"Authorization": "Bearer test-token"}
        g._client.post.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status", ["DISCONNECTED", "FLAGGED", "RESTRICTED", "BANNED", "PENDING"])
    async def test_a_number_that_is_not_connected_is_unhealthy(self, status):
        g = _phone_guardian()
        g._client.get = AsyncMock(return_value=_mock_response(200, _phone_body(status=status)))

        result = await g.check_phone_health()

        assert (result["ok"], result["healthy"]) == (True, False)
        assert f"status={status}" in result["detail"]

    @pytest.mark.asyncio
    async def test_connected_with_red_quality_is_unhealthy(self):
        g = _phone_guardian()
        g._client.get = AsyncMock(return_value=_mock_response(200, _phone_body(quality="RED")))

        result = await g.check_phone_health()

        assert (result["ok"], result["healthy"]) == (True, False)
        assert "quality_rating=RED" in result["detail"]

    @pytest.mark.asyncio
    async def test_yellow_quality_alone_stays_healthy(self):
        g = _phone_guardian()
        g._client.get = AsyncMock(return_value=_mock_response(200, _phone_body(quality="YELLOW")))

        result = await g.check_phone_health()

        assert result["healthy"] is True

    @pytest.mark.asyncio
    async def test_graph_error_is_unreadable_not_unhealthy(self):
        g = _phone_guardian()
        g._client.get = AsyncMock(
            return_value=_mock_response(
                400, {"error": {"code": 100, "type": "OAuthException", "message": "nonexisting field"}}
            )
        )

        result = await g.check_phone_health()

        assert (result["ok"], result["healthy"]) == (False, None)
        assert "code=100" in result["detail"]

    @pytest.mark.asyncio
    async def test_status_not_returned_is_unknown(self):
        g = _phone_guardian()
        g._client.get = AsyncMock(return_value=_mock_response(200, {"quality_rating": "GREEN"}))

        result = await g.check_phone_health()

        assert (result["ok"], result["healthy"], result["detail"]) == (True, None, "status not returned")

    @pytest.mark.asyncio
    async def test_network_flap_retries_once(self, monkeypatch):
        monkeypatch.setattr(
            "backend.services.misc.whatsapp_subscription_guardian.REARM_BACKOFF_SECONDS", 0.0
        )
        g = _phone_guardian()
        g._client.get = AsyncMock(
            side_effect=[httpx.ConnectError("boom"), _mock_response(200, _phone_body())]
        )

        result = await g.check_phone_health()

        assert result["healthy"] is True
        assert g._client.get.await_count == 2

    @pytest.mark.asyncio
    async def test_network_dead_is_unreadable(self, monkeypatch):
        monkeypatch.setattr(
            "backend.services.misc.whatsapp_subscription_guardian.REARM_BACKOFF_SECONDS", 0.0
        )
        g = _phone_guardian()
        g._client.get = AsyncMock(side_effect=httpx.ConnectError("down"))

        result = await g.check_phone_health()

        assert (result["ok"], result["healthy"]) == (False, None)
        assert result["detail"].startswith("network")

    @pytest.mark.asyncio
    async def test_unexpected_exception_never_escapes(self):
        g = _phone_guardian()
        g._client.get = AsyncMock(side_effect=RuntimeError("surprise"))

        result = await g.check_phone_health()

        assert result == {"ok": False, "healthy": None, "detail": "error: RuntimeError"}

    @pytest.mark.asyncio
    async def test_missing_phone_id_short_circuits_without_a_request(self):
        g = _guardian()
        g._client = MagicMock(is_closed=False)
        g._client.get = AsyncMock()

        result = await g.check_phone_health()

        assert result == {"ok": False, "healthy": None, "detail": "config_missing"}
        g._client.get.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_phone_id_comes_from_the_environment(self, monkeypatch):
        monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "4400001000")

        assert _guardian().phone_number_id == "4400001000"


class TestTokenNeverLeaks:
    """Round-1 gate finding (2026-12-09): an httpx error's text can quote the
    request's Authorization header, and the detail is logged and persisted."""

    LEAKY = httpx.LocalProtocolError("Illegal header value b'Bearer test-token\\n'")

    @pytest.mark.asyncio
    async def test_phone_network_error_detail_carries_the_class_only(self, monkeypatch):
        monkeypatch.setattr(
            "backend.services.misc.whatsapp_subscription_guardian.REARM_BACKOFF_SECONDS", 0.0
        )
        g = _phone_guardian()
        g._client.get = AsyncMock(side_effect=self.LEAKY)

        result = await g.check_phone_health()

        assert result == {"ok": False, "healthy": None, "detail": "network: LocalProtocolError"}

    @pytest.mark.asyncio
    async def test_rearm_network_error_detail_carries_the_class_only(self, monkeypatch):
        monkeypatch.setattr(
            "backend.services.misc.whatsapp_subscription_guardian.REARM_BACKOFF_SECONDS", 0.0
        )
        g = _guardian()
        g._client = MagicMock(is_closed=False)
        g._client.post = AsyncMock(side_effect=self.LEAKY)

        result = await g.rearm()

        assert result["detail"] == "network: LocalProtocolError"

    @pytest.mark.asyncio
    async def test_the_persisted_verdict_never_holds_the_token(self, monkeypatch, caplog):
        monkeypatch.setattr(
            "backend.services.misc.whatsapp_subscription_guardian.REARM_BACKOFF_SECONDS", 0.0
        )
        pool = MagicMock()
        pool.fetchrow = AsyncMock(
            return_value={"last_inbound": datetime.now(tz=timezone.utc) - timedelta(hours=1)}
        )
        pool.execute = AsyncMock()
        g = _phone_guardian(db_pool=pool)
        g._client.post = AsyncMock(side_effect=self.LEAKY)
        g._client.get = AsyncMock(side_effect=self.LEAKY)

        await g.run_cycle()

        _sql, payload = pool.execute.await_args.args
        assert "test-token" not in payload
        assert "test-token" not in caplog.text


class TestPathologicalResponses:
    @pytest.mark.asyncio
    async def test_malformed_json_is_unreadable_not_status_missing(self):
        g = _phone_guardian()
        resp = MagicMock(status_code=200)
        resp.json.side_effect = ValueError("Expecting value")
        g._client.get = AsyncMock(return_value=resp)

        result = await g.check_phone_health()

        assert (result["ok"], result["healthy"]) == (False, None)
        assert result["detail"] == "http=200 unparseable response"

    @pytest.mark.asyncio
    async def test_a_json_array_is_unreadable(self):
        g = _phone_guardian()
        g._client.get = AsyncMock(return_value=_mock_response(200, None))
        g._client.get.return_value.json.return_value = [1, 2]

        result = await g.check_phone_health()

        assert result["detail"] == "http=200 response is not a JSON object"

    @pytest.mark.asyncio
    async def test_a_body_too_deep_to_parse_never_stops_the_verdict_from_persisting(self):
        pool = MagicMock()
        pool.fetchrow = AsyncMock(
            return_value={"last_inbound": datetime.now(tz=timezone.utc) - timedelta(hours=1)}
        )
        pool.execute = AsyncMock()
        g = _phone_guardian(db_pool=pool)
        resp = MagicMock(status_code=200)
        resp.json.side_effect = RecursionError("maximum recursion depth exceeded")
        g._client.get = AsyncMock(return_value=resp)

        result = await g.run_cycle()

        assert result["phone"] == {"ok": False, "healthy": None, "detail": "error: RecursionError"}
        pool.execute.assert_awaited_once()


class TestPhoneHealthInTheCycle:
    def _cycle_guardian(self, bodies):
        alert_service = MagicMock()
        alert_service.send_alert = AsyncMock()
        pool = MagicMock()
        pool.fetchrow = AsyncMock(
            return_value={"last_inbound": datetime.now(tz=timezone.utc) - timedelta(hours=1)}
        )
        pool.execute = AsyncMock()
        g = _phone_guardian(alert_service=alert_service, db_pool=pool)
        g._client.get = AsyncMock(side_effect=[_mock_response(200, b) for b in bodies])
        return g, alert_service, pool

    @pytest.mark.asyncio
    async def test_unhealthy_number_alerts_critical_once_then_latches(self):
        g, alerts, _ = self._cycle_guardian([_phone_body("FLAGGED"), _phone_body("FLAGGED")])

        await g.run_cycle()
        await g.run_cycle()

        phone_alerts = [
            c for c in alerts.send_alert.await_args_list if "number unhealthy" in c.kwargs["title"]
        ]
        assert len(phone_alerts) == 1
        assert phone_alerts[0].kwargs["level"].value == "critical"
        assert "status=FLAGGED" in phone_alerts[0].kwargs["message"]

    @pytest.mark.asyncio
    async def test_healthy_reading_resets_the_latch(self):
        g, alerts, _ = self._cycle_guardian(
            [_phone_body("FLAGGED"), _phone_body(), _phone_body("FLAGGED")]
        )

        await g.run_cycle()
        await g.run_cycle()
        await g.run_cycle()

        phone_alerts = [
            c for c in alerts.send_alert.await_args_list if "number unhealthy" in c.kwargs["title"]
        ]
        assert len(phone_alerts) == 2

    @pytest.mark.asyncio
    async def test_healthy_number_sends_no_alert(self):
        g, alerts, _ = self._cycle_guardian([_phone_body()])

        await g.run_cycle()

        alerts.send_alert.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_the_reading_is_persisted_for_the_pro_sentinel_without_the_token(self):
        g, _, pool = self._cycle_guardian([_phone_body("RESTRICTED")])

        await g.run_cycle()

        import json as _json

        _sql, payload = pool.execute.await_args.args
        stored = _json.loads(payload)
        assert stored["phone"]["ok"] is True
        assert stored["phone"]["healthy"] is False
        assert stored["phone"]["status"] == "RESTRICTED"
        assert "test-token" not in payload


class TestLiveLoopStarter:
    """The scheduler registration alone is an unarmed arm (W81: the
    AutonomousScheduler is disabled in prod) — the live path is the loop."""

    @pytest.mark.asyncio
    async def test_starts_named_task(self):
        from backend.services.misc.whatsapp_subscription_guardian import (
            start_whatsapp_subscription_guardian_task,
        )

        task = start_whatsapp_subscription_guardian_task(interval_seconds=21600)

        assert task is not None
        assert task.get_name() == "wa_subscription_guardian"
        task.cancel()

    @pytest.mark.asyncio
    async def test_kill_switch_returns_none(self, monkeypatch):
        from backend.services.misc.whatsapp_subscription_guardian import (
            start_whatsapp_subscription_guardian_task,
        )

        monkeypatch.setenv("WA_SUBSCRIPTION_GUARDIAN_ENABLED", "false")

        assert start_whatsapp_subscription_guardian_task() is None

    @pytest.mark.asyncio
    async def test_loop_respects_leader_lock(self, monkeypatch):
        from backend.services.misc import whatsapp_subscription_guardian as mod

        cycles = []

        class FakeGuardian:
            async def run_cycle(self):
                cycles.append(1)

        async def no_sleep(_):
            if len(cycles) >= 1 or no_sleep.calls >= 3:
                raise asyncio.CancelledError
            no_sleep.calls += 1

        no_sleep.calls = 0
        monkeypatch.setattr(mod.asyncio, "sleep", no_sleep)
        monkeypatch.setattr(
            "backend.services.misc.autonomous_scheduler._acquire_task_lock",
            AsyncMock(return_value=True),
        )

        with pytest.raises(asyncio.CancelledError):
            await mod._guardian_loop(FakeGuardian(), 21600)

        assert cycles == [1]

    @pytest.mark.asyncio
    async def test_loop_skips_cycle_when_lock_denied(self, monkeypatch):
        from backend.services.misc import whatsapp_subscription_guardian as mod

        cycles = []

        class FakeGuardian:
            async def run_cycle(self):
                cycles.append(1)

        async def no_sleep(_):
            if no_sleep.calls >= 2:
                raise asyncio.CancelledError
            no_sleep.calls += 1

        no_sleep.calls = 0
        monkeypatch.setattr(mod.asyncio, "sleep", no_sleep)
        monkeypatch.setattr(
            "backend.services.misc.autonomous_scheduler._acquire_task_lock",
            AsyncMock(return_value=False),
        )

        with pytest.raises(asyncio.CancelledError):
            await mod._guardian_loop(FakeGuardian(), 21600)

        assert cycles == []


class TestStatePersistence:
    """Telegram is a view nobody may read (economia-notifiche) — the cycle
    verdict must land in system_settings as durable disk-state."""

    @pytest.mark.asyncio
    async def test_cycle_persists_verdict_to_system_settings(self):
        recent = datetime.now(tz=timezone.utc) - timedelta(hours=1)
        pool = MagicMock()
        pool.fetchrow = AsyncMock(return_value={"last_inbound": recent})
        pool.execute = AsyncMock()
        g = _guardian(db_pool=pool)
        g._client = MagicMock(is_closed=False)
        g._client.post = AsyncMock(return_value=_mock_response())

        await g.run_cycle()

        sql, payload = pool.execute.await_args.args
        assert "wa_subscription_guardian_last" in sql
        import json as _json

        stored = _json.loads(payload)
        assert stored["rearm"]["ok"] is True
        assert stored["deafness"]["deaf"] is False

    @pytest.mark.asyncio
    async def test_persist_failure_never_kills_cycle(self):
        recent = datetime.now(tz=timezone.utc) - timedelta(hours=1)
        pool = MagicMock()
        pool.fetchrow = AsyncMock(return_value={"last_inbound": recent})
        pool.execute = AsyncMock(side_effect=RuntimeError("db down"))
        g = _guardian(db_pool=pool)
        g._client = MagicMock(is_closed=False)
        g._client.post = AsyncMock(return_value=_mock_response())

        result = await g.run_cycle()

        assert result["rearm"]["ok"] is True

    @pytest.mark.asyncio
    async def test_no_pool_skips_persistence(self):
        g = _guardian(db_pool=None)
        g._client = MagicMock(is_closed=False)
        g._client.post = AsyncMock(return_value=_mock_response())

        result = await g.run_cycle()

        assert result["rearm"]["ok"] is True
