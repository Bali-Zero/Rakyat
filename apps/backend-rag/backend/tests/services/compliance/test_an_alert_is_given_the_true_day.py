"""An open alert with a day that is not true is corrected, and nothing is sent for it."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.compliance.alerts_engine import AlertsEngine
from backend.services.compliance.predictive_engine import ComplianceForecast

pytestmark = pytest.mark.asyncio

END = date.today() + timedelta(days=120)


def _forecast() -> ComplianceForecast:
    today = date.today()
    return ComplianceForecast(
        client_id=1,
        client_name="Person One",
        assigned_to=None,
        document_type="visa",
        current_visa_type="C1",
        expiry_date=END,
        days_until_expiry=120,
        matched_rule_id="visa_c1",
        processing_days=14,
        lead_time_start=today,
        recommended_action_by=today,
        days_until_action=100,
        estimated_revenue_idr=None,
        renewal_pricing_key=None,
        priority_score=0.5,
        urgency_level="info",
        required_docs=[],
        has_active_renewal_practice=False,
        notes="",
    )


async def _run(
    stored_day: date, corrected: object, *, refreshed: object = None
) -> tuple[list, object, AsyncMock, AsyncMock]:
    stored = SimpleNamespace(
        alert_id="alert_stored", severity="info", deadline=stored_day, upgrade_count=0
    )
    dispatcher = AsyncMock()
    engine = AlertsEngine(MagicMock(), pricing=MagicMock(), dispatcher=dispatcher)
    engine._repo = AsyncMock()
    engine._repo.find_active_by_dedup_key.side_effect = (
        [stored, refreshed] if refreshed is not None else [stored, stored]
    )
    # A later day asks for a replacement first: the stored deadline has not passed.
    engine._repo.replace_passed.return_value = None
    engine._repo.correct_deadline.return_value = corrected
    return await engine.generate_alerts([_forecast()]), stored, engine._repo, dispatcher


@pytest.mark.parametrize("days_off", [-30, 30], ids=["stored-earlier", "stored-later"])
async def test_another_day_corrects_the_alert_and_sends_nothing(days_off: int) -> None:
    corrected = SimpleNamespace(alert_id="alert_stored")

    alerts, _, repo, dispatcher = await _run(END + timedelta(days=days_off), corrected)

    assert alerts == [corrected]
    repo.correct_deadline.assert_awaited_once()
    assert repo.correct_deadline.await_args.args == ("alert_stored",)
    written = repo.correct_deadline.await_args.kwargs
    assert written["stored"] == END + timedelta(days=days_off)
    assert written["stored_severity"] == "info"
    assert written["stored_upgrade_count"] == 0
    assert (written["deadline"], written["days_until"], written["severity"]) == (END, 120, "info")
    repo.insert.assert_not_awaited()
    repo.promote.assert_not_awaited()
    dispatcher.dispatch.assert_not_awaited()


async def test_the_same_day_leaves_the_alert_untouched() -> None:
    alerts, stored, repo, dispatcher = await _run(END, None)

    assert alerts == [stored]
    repo.correct_deadline.assert_not_awaited()
    dispatcher.dispatch.assert_not_awaited()


async def test_a_refused_correction_returns_the_fresh_active_alert() -> None:
    promoted = SimpleNamespace(
        alert_id="alert_stored", severity="critical", deadline=END + timedelta(days=30)
    )
    alerts, _, repo, dispatcher = await _run(END + timedelta(days=30), None, refreshed=promoted)

    assert alerts == [promoted]
    assert repo.find_active_by_dedup_key.await_count == 2
    dispatcher.dispatch.assert_not_awaited()


async def test_an_alert_closed_meanwhile_is_answered_as_it_was_read() -> None:
    alerts, stored, repo, dispatcher = await _run(END + timedelta(days=30), None)

    assert alerts == [stored]
    repo.correct_deadline.assert_awaited_once()
    repo.insert.assert_not_awaited()
    dispatcher.dispatch.assert_not_awaited()


async def test_an_alert_whose_texts_cannot_be_written_keeps_its_day(monkeypatch) -> None:
    monkeypatch.setattr(AlertsEngine, "_render", lambda *_: None)
    alerts, stored, repo, _ = await _run(END + timedelta(days=30), None)

    assert alerts == [stored]
    repo.correct_deadline.assert_not_awaited()
