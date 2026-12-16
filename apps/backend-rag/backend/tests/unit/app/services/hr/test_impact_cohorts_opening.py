"""Opening confirmation of the sign-up measure. The date rule stays strict for everything else."""

from __future__ import annotations

import json
from datetime import date

import pytest

from backend.app.services.hr.impact_cohorts import parse

LAUNCH = date(2026, 12, 15)
MONTH = "2026-12"
CODES = {"completion": "SIGNUPS0001", "usage": "PORTAL00001", "speed": "SPEED000001"}


def entry(metric, approved, **extra):
    base = {
        "benefit": CODES[metric],
        "approved": approved,
        "max_age_hours": 48,
        "minimum": 10,
        "baseline": "2026-10-15",
    }
    if metric == "usage":
        base["service"] = "example"
    if metric == "speed":
        base.pop("baseline")
        base.update(baseline="2026-10-15", workflow="journey", engine="server", steps=3)
    return base | extra


def raw(**metrics):
    return json.dumps({MONTH: metrics})


def test_completion_needs_no_service_and_may_be_agreed_beforehand():
    got = parse(raw(completion=entry("completion", "2026-12-10")), LAUNCH)
    assert got[MONTH]["completion"].service is None


def test_completion_may_still_name_a_service():
    got = parse(raw(completion=entry("completion", "2026-12-10", service="example")), LAUNCH)
    assert got[MONTH]["completion"].service == "example"


def test_other_measures_still_need_their_service_or_none():
    with pytest.raises(ValueError):
        parse(raw(usage=dict(entry("usage", "2026-12-10"), service=None)), LAUNCH)
    with pytest.raises(ValueError):
        parse(raw(speed=entry("speed", "2026-12-10", service="example")), LAUNCH)


@pytest.mark.parametrize("approved", ["2026-12-16"])
def test_opening_completion_needs_its_own_confirmation(approved):
    late = raw(completion=entry("completion", approved))
    with pytest.raises(ValueError):
        parse(late, LAUNCH)
    with pytest.raises(ValueError):
        parse(late, LAUNCH, confirm_usage=lambda c: True)
    assert parse(late, LAUNCH, confirm_completion=lambda c: True)[MONTH]["completion"]
    with pytest.raises(ValueError):
        parse(late, LAUNCH, confirm_completion=lambda c: False)


@pytest.mark.parametrize("approved", ["2026-12-15", "2026-12-17", "2026-12-18", "20261216"])
def test_opening_completion_is_only_the_second_day(approved):
    with pytest.raises(ValueError):
        parse(
            raw(completion=entry("completion", approved)), LAUNCH, confirm_completion=lambda c: True
        )


def test_each_confirmation_is_consumed_by_its_own_measure_only():
    both = raw(usage=entry("usage", "2026-12-16"), completion=entry("completion", "2026-12-16"))
    with pytest.raises(ValueError):
        parse(both, LAUNCH, confirm_usage=lambda c: True)
    with pytest.raises(ValueError):
        parse(both, LAUNCH, confirm_completion=lambda c: True)
    got = parse(both, LAUNCH, confirm_usage=lambda c: True, confirm_completion=lambda c: True)
    assert set(got[MONTH]) == {"usage", "completion"}


def test_a_confirmation_without_a_late_measure_blocks_the_pilot():
    early = raw(completion=entry("completion", "2026-12-10"))
    with pytest.raises(ValueError):
        parse(early, LAUNCH, confirm_completion=lambda c: True)


def test_no_other_measure_gains_the_opening_exception():
    with pytest.raises(ValueError):
        parse(
            raw(speed=entry("speed", "2026-12-16")),
            LAUNCH,
            confirm_usage=lambda c: True,
            confirm_completion=lambda c: True,
        )


def test_opening_exception_needs_a_partial_launch_month():
    with pytest.raises(ValueError):
        parse(
            json.dumps({"2027-01": {"completion": entry("completion", "2027-01-02")}}),
            date(2027, 1, 1),
            confirm_completion=lambda c: True,
        )
