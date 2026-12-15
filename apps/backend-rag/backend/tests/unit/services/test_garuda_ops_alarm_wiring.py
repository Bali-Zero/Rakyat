"""The consumer of `OpsAlarm`: the GARUDA drain tick and its real sender.

`test_ops_alarm.py` proves the decision. This file proves it is ARMED: the tick
reads, decides, honours the delivery answer, throttles the read, survives its own
failure and never sends while disarmed. Every transport is a fake.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from datetime import datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from backend.app import main_api
from backend.services.garuda_ops import ops_watch
from backend.services.garuda_ops.ops_alarm import OpsSnapshot
from backend.services.garuda_orders.outbox_consumer import DrainStats
from backend.services.garuda_orders.payment_inbox_watch import QuarantineSnapshot

pytestmark = pytest.mark.asyncio


def test_the_scheduler_source_arms_the_ops_alarm() -> None:
    """RED IF: the scheduler stops constructing, deciding or confirming the alarm."""
    src = inspect.getsource(main_api._run_garuda_outbox_scheduler)
    assert "OpsAlarm()" in src
    assert "ops_alarm.decide(" in src
    assert "ops_alarm.confirm_sent(" in src
    assert "_send_ops_alarm(" in src
    assert "_read_ops_alarm_snapshot(" in src
    assert "_OPS_READ_TOTAL_TIMEOUT_SECONDS" in src


class _Pool:
    def acquire(self, timeout=None):
        class _Ctx:
            async def __aenter__(self):
                return object()

            async def __aexit__(self, *exc):
                return False

        return _Ctx()


async def _drive_ticks(monkeypatch, *, snapshot, sender, ticks=3, step=400.0, drain_calls=None):
    monkeypatch.setenv("GARUDA_OUTBOX_POLL_SECONDS", "5")
    script = [DrainStats(claimed=0) for _ in range(ticks)]
    clock = {"t": 1000.0}
    reads = {"n": 0}

    async def fake_drain(c, handlers, **kw):
        if drain_calls is not None:
            drain_calls.append(1)
        if not script:
            raise asyncio.CancelledError
        return script.pop(0)

    async def fake_count_undrained(c, **kw):
        return {"exhausted": 0}

    async def silent_quarantine(c, **kw):
        return QuarantineSnapshot(recent=0, lifetime=0, reasons=frozenset(), sample=())

    async def fake_read(conn, *, now, **kw):
        reads["n"] += 1
        if isinstance(snapshot, Exception):
            raise snapshot
        return snapshot(now) if callable(snapshot) else snapshot

    async def quiet_freshness(client, text):
        return True

    async def fake_sleep(seconds):
        return None

    def fake_monotonic():
        clock["t"] += step
        return clock["t"]

    monkeypatch.setattr("backend.services.garuda_orders.outbox_consumer.drain_once", fake_drain)
    monkeypatch.setattr(
        "backend.services.garuda_orders.outbox_consumer.count_undrained", fake_count_undrained
    )
    monkeypatch.setattr(
        "backend.services.garuda_orders.payment_inbox_watch.count_quarantined", silent_quarantine
    )
    monkeypatch.setattr(ops_watch, "read_ops_snapshot", fake_read)
    monkeypatch.setattr(main_api, "_send_ops_alarm", sender)
    monkeypatch.setattr(main_api, "_send_freshness_alarm", quiet_freshness)
    monkeypatch.setattr(main_api.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(main_api.time, "monotonic", fake_monotonic)
    app = SimpleNamespace(state=SimpleNamespace(db_pool=_Pool()))
    with pytest.raises(asyncio.CancelledError):
        await main_api._run_garuda_outbox_scheduler(app)
    return reads["n"]


def _lull(now: datetime) -> OpsSnapshot:
    return OpsSnapshot(last_paid_at=now - timedelta(hours=30))


async def test_the_tick_pages_a_lull_once_and_a_delivered_page_suppresses(monkeypatch) -> None:
    sent: list[str] = []

    async def ok(client, text):
        sent.append(text)
        return True

    await _drive_ticks(monkeypatch, snapshot=_lull, sender=ok, ticks=3)
    assert len(sent) == 1
    assert "No paid order for" in sent[0]


async def test_an_undelivered_page_refires_on_the_next_tick(monkeypatch) -> None:
    sent: list[str] = []

    async def failing(client, text):
        sent.append(text)
        return False

    reads = await _drive_ticks(monkeypatch, snapshot=_lull, sender=failing, ticks=3)
    assert len(sent) == 3
    assert reads == 3, "a pending page bypasses the read throttle"


async def test_nothing_is_sent_while_disarmed(monkeypatch) -> None:
    async def never(client, text):
        raise AssertionError("nothing to send")

    await _drive_ticks(monkeypatch, snapshot=OpsSnapshot(last_paid_at=None), sender=never, ticks=3)


async def test_the_read_is_throttled_to_its_own_period(monkeypatch) -> None:
    async def never(client, text):
        raise AssertionError("nothing to send")

    # the fake clock jumps past the 300 s tick every pass, but not past the 1800 s read period
    reads = await _drive_ticks(
        monkeypatch, snapshot=OpsSnapshot(last_paid_at=None), sender=never, ticks=7
    )
    assert 1 <= reads < 7, reads


async def test_a_raising_reader_never_stops_the_drain(monkeypatch, caplog) -> None:
    async def never(client, text):
        raise AssertionError("nothing to send")

    drains: list[int] = []
    await _drive_ticks(
        monkeypatch,
        snapshot=RuntimeError("database fell over"),
        sender=never,
        ticks=3,
        drain_calls=drains,
    )
    assert "ops alarm check failed" in caplog.text
    assert len(drains) == 4  # 3 passes + the cancelling one


async def test_a_raising_sender_never_stops_the_drain(monkeypatch, caplog) -> None:
    async def boom(client, text):
        raise RuntimeError("mail exploded")

    drains: list[int] = []
    await _drive_ticks(monkeypatch, snapshot=_lull, sender=boom, ticks=2, drain_calls=drains)
    assert "ops alarm check failed" in caplog.text
    assert len(drains) == 3


async def test_the_info_line_proves_the_check_ran(monkeypatch, caplog) -> None:
    caplog.set_level(logging.INFO)

    async def ok(client, text):
        return True

    await _drive_ticks(monkeypatch, snapshot=OpsSnapshot(last_paid_at=None), sender=ok, ticks=1)
    lines = [r.getMessage() for r in caplog.records if "GARUDA ops alarm:" in r.getMessage()]
    assert lines and "disarmed (no paid order ever)" in lines[0]


# ---------------------------------------------------------------- the sender


@pytest.mark.parametrize(
    ("api_key", "recipient", "status_code", "body", "boom", "expected", "expect_requests"),
    [
        ("test-nuz-key", "ops-dest-alpha", 200, {"success": True}, None, True, 1),
        ("test-nuz-key", "ops-dest-alpha", 200, {"success": False}, None, False, 1),
        ("test-nuz-key", "ops-dest-alpha", 200, {}, httpx.ConnectError("down"), False, 1),
        ("", "ops-dest-alpha", 200, {"success": True}, None, False, 0),
        ("test-nuz-key", "   ", 200, {"success": True}, None, False, 0),
    ],
)
async def test_the_real_ops_sender_reports_delivery_truthfully(
    monkeypatch, api_key, recipient, status_code, body, boom, expected, expect_requests
) -> None:
    from backend.app.core.config import settings

    monkeypatch.setenv("NUZANTARA_API_KEY", api_key)
    monkeypatch.setenv("ADMIN_NOTIFICATION_EMAIL", recipient)
    monkeypatch.setattr(settings, "admin_notification_email", "")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if boom is not None:
            raise boom
        return httpx.Response(status_code, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        delivered = await main_api._send_ops_alarm(client, "page <a & b>")

    assert delivered is expected
    assert len(seen) == expect_requests
    if expected:
        payload = json.loads(seen[0].read().decode())
        assert payload["to"] == "ops-dest-alpha"
        assert payload["subject"].startswith("[GARUDA] Operational alarm")
        assert "<pre>page &lt;a &amp; b&gt;</pre>" in (
            payload.get("body") or payload.get("html_body") or ""
        )
