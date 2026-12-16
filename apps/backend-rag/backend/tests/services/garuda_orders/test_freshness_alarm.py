"""Guilt AND innocence for `FreshnessAlarm`, against the REAL stamps.

This lives in `garuda_orders`, outside `tests/services/garuda_flow/`, so the
autouse fixture there that forces every freshness check FRESH does not apply:
the point of these tests is the real `RULES_VERIFIED_ON` meeting a moving date.
Only the engine clock (`freshness_report.garuda_today`) is moved.
"""

from __future__ import annotations

from datetime import date

import pytest

from backend.services.garuda_flow import freshness
from backend.services.garuda_flow import freshness_report as report_module
from backend.services.garuda_flow.freshness import FreshnessReport, FreshnessVerdict
from backend.services.garuda_orders.freshness_alarm import (
    FRESHNESS_REALERT_SECONDS,
    PRE_CLIFF_DAYS,
    FreshnessAlarm,
)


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
        freshness,
        "nationality_eligibility_freshness",
        lambda *, today: fresh("nationality_eligibility"),
    )
    monkeypatch.setattr(
        report_module, "price_catalogue_freshness", lambda *, today: fresh("price_catalogue")
    )
    monkeypatch.setattr(
        report_module, "price_freshness_for_case", lambda case, *, today: fresh("price_catalogue")
    )


def _real_reports_on(monkeypatch: pytest.MonkeyPatch, day: date) -> list[FreshnessReport]:
    _pin_other_sources_fresh(monkeypatch)
    monkeypatch.setattr(report_module, "garuda_today", lambda: day)
    return report_module.collect_real_reports()


def _report(stamp, age, max_age=180, verdict=FreshnessVerdict.FRESH, source="rule_constants"):
    return FreshnessReport(
        source=source,
        verdict=verdict,
        stamp=stamp,
        age_days=age,
        max_age_days=max_age,
        detail="test",
    )


def test_the_cliff_constant_is_fourteen_days():
    assert PRE_CLIFF_DAYS == 14
    assert FRESHNESS_REALERT_SECONDS == 86_400.0


# ------------------------------------------------------------------ GUILT


def test_fourteen_days_before_the_real_cliff_the_rules_stamp_pages(monkeypatch):
    """RED IF: the alarm is absent or stops paging 14 days ahead of 2027-06-14."""
    page = FreshnessAlarm().decide(_real_reports_on(monkeypatch, date(2027, 5, 30)), now=0.0)
    assert page is not None
    assert "rule_constants" in page
    assert "14d left" in page
    assert "nationality_eligibility" not in page


def test_the_page_after_the_cliff_says_stale(monkeypatch):
    page = FreshnessAlarm().decide(_real_reports_on(monkeypatch, date(2027, 6, 14)), now=0.0)
    assert page is not None
    assert "rule_constants" in page
    assert "STALE" in page


def test_the_last_fresh_day_still_pages_with_zero_days_left(monkeypatch):
    page = FreshnessAlarm().decide(_real_reports_on(monkeypatch, date(2027, 6, 13)), now=0.0)
    assert page is not None
    assert "0d left" in page


@pytest.mark.parametrize("stamp", [None, "not-a-date", "2026-13-45"])
def test_a_missing_or_unparseable_stamp_pages(stamp):
    report = freshness.check_freshness(
        source="rule_constants",
        stamp_accessor=lambda: stamp,
        max_age_days=180,
        today=date(2026, 12, 15),
    )
    page = FreshnessAlarm().decide([report], now=0.0)
    assert page is not None
    assert "rule_constants" in page
    assert "STALE" in page


def test_a_raising_stamp_accessor_pages():
    def boom():
        raise RuntimeError("no stamp")

    report = freshness.check_freshness(
        source="price_catalogue", stamp_accessor=boom, max_age_days=90, today=date(2026, 12, 15)
    )
    assert FreshnessAlarm().decide([report], now=0.0) is not None


# ------------------------------------------------------------------ INNOCENCE


def test_the_day_before_the_window_opens_is_silent(monkeypatch):
    """RED IF: the alarm pages early (every day, or at the 15-day mark)."""
    assert (
        FreshnessAlarm().decide(_real_reports_on(monkeypatch, date(2027, 5, 29)), now=0.0) is None
    )


def test_today_is_silent(monkeypatch):
    assert (
        FreshnessAlarm().decide(_real_reports_on(monkeypatch, date(2026, 12, 15)), now=0.0) is None
    )


def test_a_fresh_report_far_from_its_cliff_is_silent():
    assert FreshnessAlarm().decide([_report("2026-12-01", 14)], now=0.0) is None


# ------------------------------------------------------------------ STATE


def _due():
    return [_report("2026-12-15", 170)]


def test_an_undelivered_page_refires_on_the_next_tick():
    alarm = FreshnessAlarm()
    assert alarm.decide(_due(), now=0.0) is not None
    # No confirm_sent: the transport failed.
    assert alarm.decide(_due(), now=300.0) is not None


def test_a_delivered_page_suppresses_for_a_day_then_refires():
    alarm = FreshnessAlarm()
    assert alarm.decide(_due(), now=100.0) is not None
    alarm.confirm_sent(100.0)
    assert alarm.decide(_due(), now=100.0 + 300.0) is None
    assert alarm.decide(_due(), now=100.0 + FRESHNESS_REALERT_SECONDS - 1) is None
    assert alarm.decide(_due(), now=100.0 + FRESHNESS_REALERT_SECONDS) is not None


def test_confirm_sent_without_a_page_commits_nothing():
    alarm = FreshnessAlarm()
    alarm.confirm_sent(5.0)
    assert alarm.decide(_due(), now=6.0) is not None


def test_a_silent_decide_does_not_commit_a_stale_pending():
    alarm = FreshnessAlarm()
    assert alarm.decide(_due(), now=0.0) is not None
    assert alarm.decide([_report("2026-12-01", 14)], now=1.0) is None
    alarm.confirm_sent(2.0)  # must not start a window: nothing was delivered
    assert alarm.decide(_due(), now=3.0) is not None


# ------------------------------------------------------------------ PII


def test_the_freshness_page_carries_no_pii(monkeypatch):
    """The page is built only from FreshnessReport fields: names, stamp, ages."""
    page = FreshnessAlarm().decide(_real_reports_on(monkeypatch, date(2027, 6, 14)), now=0.0)
    assert page is not None
    assert "@" not in page
    allowed = {"rule_constants", "nationality_eligibility", "price_catalogue"}
    for line in page.splitlines()[1:]:
        assert line.strip().split(":")[0].split("[")[0] in allowed
