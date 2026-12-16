"""The consumer of `FreshnessAlarm`: the GARUDA drain tick, and its real sender.

`test_freshness_alarm.py` proves the decision. This file proves it is ARMED
(superscar #2): the scheduler calls `FreshnessAlarm.decide`, honours the
delivery answer, survives its own failure, and the sender reports delivery
truthfully. Nothing here sends a real message: every transport is a fake.
"""

from __future__ import annotations

import asyncio
import inspect
import json
from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from backend.app import main_api
from backend.services.garuda_flow import freshness as freshness_module
from backend.services.garuda_flow import freshness_report as report_module
from backend.services.garuda_flow.freshness import FreshnessReport, FreshnessVerdict
from backend.services.garuda_orders.outbox_consumer import DrainStats
from backend.services.garuda_orders.payment_inbox_watch import QuarantineSnapshot

pytestmark = pytest.mark.asyncio


def test_the_scheduler_source_arms_the_freshness_alarm() -> None:
    """RED IF: the scheduler stops constructing, deciding or confirming the alarm."""
    src = inspect.getsource(main_api._run_garuda_outbox_scheduler)
    assert "FreshnessAlarm()" in src
    assert "freshness_alarm.decide(" in src
    assert "freshness_alarm.confirm_sent(" in src
    assert "_send_freshness_alarm(" in src
    assert "collect_real_reports()" in src


class _Pool:
    def acquire(self):
        class _Ctx:
            async def __aenter__(self):
                return object()

            async def __aexit__(self, *exc):
                return False

        return _Ctx()


def _pin_other_sources_fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the rule stamp is under test: the list, the catalogue and its two rows are
    real stamps that go stale on their own calendar (2027), so they are held FRESH."""

    def fresh(source):
        return FreshnessReport(
            source=source,
            verdict=FreshnessVerdict.FRESH,
            stamp="2026-12-15",
            age_days=0,
            max_age_days=90,
            detail="pinned",
        )

    monkeypatch.setattr(
        freshness_module,
        "nationality_eligibility_freshness",
        lambda *, today: fresh("nationality_eligibility"),
    )
    monkeypatch.setattr(
        report_module, "price_catalogue_freshness", lambda *, today: fresh("price_catalogue")
    )
    monkeypatch.setattr(
        report_module, "price_freshness_for_case", lambda case, *, today: fresh("price_catalogue")
    )


async def _drive_ticks(monkeypatch, *, day, sender, ticks=2, collect=None):
    """`ticks` periodic ticks on real stamps at civil date `day`, then CancelledError."""
    monkeypatch.setenv("GARUDA_OUTBOX_POLL_SECONDS", "5")
    script = [DrainStats(claimed=0) for _ in range(ticks)]
    clock = {"t": 1000.0}

    async def fake_drain(c, handlers, **kw):
        if not script:
            raise asyncio.CancelledError
        return script.pop(0)

    async def fake_count_undrained(c, **kw):
        return {"exhausted": 0}

    async def silent_quarantine(c, **kw):
        return QuarantineSnapshot(recent=0, lifetime=0, reasons=frozenset(), sample=())

    async def fake_sleep(seconds):
        return None

    def fake_monotonic():
        # Every read steps past the 300 s tick period so each pass is a tick.
        clock["t"] += 400.0
        return clock["t"]

    monkeypatch.setattr("backend.services.garuda_orders.outbox_consumer.drain_once", fake_drain)
    monkeypatch.setattr(
        "backend.services.garuda_orders.outbox_consumer.count_undrained", fake_count_undrained
    )
    monkeypatch.setattr(
        "backend.services.garuda_orders.payment_inbox_watch.count_quarantined", silent_quarantine
    )
    _pin_other_sources_fresh(monkeypatch)
    monkeypatch.setattr(report_module, "garuda_today", lambda: day)
    if collect is not None:
        monkeypatch.setattr(report_module, "collect_real_reports", collect)
    monkeypatch.setattr(main_api, "_send_freshness_alarm", sender)
    monkeypatch.setattr(main_api.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(main_api.time, "monotonic", fake_monotonic)
    app = SimpleNamespace(state=SimpleNamespace(db_pool=_Pool()))
    with pytest.raises(asyncio.CancelledError):
        await main_api._run_garuda_outbox_scheduler(app)


async def test_the_tick_pages_the_rules_stamp_and_a_delivered_page_suppresses(monkeypatch) -> None:
    sent: list[str] = []

    async def ok(client, text):
        sent.append(text)
        return True

    await _drive_ticks(monkeypatch, day=date(2027, 5, 30), sender=ok, ticks=3)
    assert len(sent) == 1, "a delivered page must suppress the next ticks for a day"
    assert "rule_constants" in sent[0]


async def test_an_undelivered_page_refires_on_the_next_tick(monkeypatch) -> None:
    sent: list[str] = []

    async def failing(client, text):
        sent.append(text)
        return False

    await _drive_ticks(monkeypatch, day=date(2027, 5, 30), sender=failing, ticks=3)
    assert len(sent) == 3


async def test_before_the_window_nothing_is_sent(monkeypatch) -> None:
    sent: list[str] = []

    async def ok(client, text):
        sent.append(text)
        return True

    await _drive_ticks(monkeypatch, day=date(2027, 5, 29), sender=ok)
    assert sent == []


async def test_a_failing_freshness_check_never_stops_the_drain(monkeypatch, caplog) -> None:
    def boom():
        raise RuntimeError("catalogue exploded")

    async def never(client, text):
        raise AssertionError("nothing to send")

    # Two ticks complete (the loop only reaches CancelledError after both drains).
    await _drive_ticks(monkeypatch, day=date(2027, 5, 30), sender=never, ticks=2, collect=boom)
    assert "freshness alarm check failed" in caplog.text


async def test_the_daily_info_line_names_the_ages_once_per_day(monkeypatch, caplog) -> None:
    import logging

    caplog.set_level(logging.INFO)

    async def ok(client, text):
        return True

    await _drive_ticks(monkeypatch, day=date(2026, 12, 15), sender=ok, ticks=3)
    lines = [r.getMessage() for r in caplog.records if "GARUDA truth freshness" in r.getMessage()]
    assert len(lines) == 1
    assert "rule_constants=0d/180d" in lines[0]


# ---------------------------------------------------------------- the sender


@pytest.mark.parametrize(
    ("api_key", "recipient", "status_code", "body", "boom", "expected", "expect_requests"),
    [
        ("test-nuz-key", "ops-dest-alpha", 200, {"success": True}, None, True, 1),
        ("test-nuz-key", "ops-dest-alpha", 200, {"success": False}, None, False, 1),
        ("test-nuz-key", "ops-dest-alpha", 500, {}, None, False, 1),
        ("test-nuz-key", "ops-dest-alpha", 200, {}, httpx.ConnectError("down"), False, 1),
        ("", "ops-dest-alpha", 200, {"success": True}, None, False, 0),
        ("test-nuz-key", "   ", 200, {"success": True}, None, False, 0),
    ],
)
async def test_the_real_freshness_sender_reports_delivery_truthfully(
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
        delivered = await main_api._send_freshness_alarm(client, "page <rule_constants & co>")

    assert delivered is expected
    assert len(seen) == expect_requests
    if expected:
        payload = json.loads(seen[0].read().decode())
        assert payload["to"] == "ops-dest-alpha"
        assert payload["subject"] == "[GARUDA] Rules/price freshness alarm"
        body_html = payload.get("body") or payload.get("html_body") or ""
        assert "<pre>page &lt;rule_constants &amp; co&gt;</pre>" in body_html
