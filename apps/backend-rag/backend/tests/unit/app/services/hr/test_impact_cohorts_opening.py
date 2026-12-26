"""Opening confirmation of the sign-up measure. The date rule stays strict for everything else."""

from __future__ import annotations

import json
from datetime import date

import pytest

from backend.app.services.hr.impact_cohorts import parse

LAUNCH = date(2026, 12, 15)
MONTH = "2026-12"
CODES = {
    "completion": "SIGNUPS0001",
    "usage": "PORTAL00001",
    "speed": "SPEED000001",
    "invitations": "INVITES001",
    "passports": "PASSPORT01",
}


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


def _entry(metric, approved):
    if metric == "workflows":
        return {"benefit": CODES[metric], "approved": approved, "max_age_hours": 48, "minimum": 18}
    return entry(metric, approved, baseline="2026-11-28")


CODES.update(workflows="WORKFLOW001", contacts="CONTACTS001", replies="REPLIES0001")
PAIR = ("workflows", "contacts", "replies")


@pytest.mark.parametrize("metric", PAIR)
def test_workflows_and_contacts_may_be_agreed_beforehand(metric):
    assert parse(raw(**{metric: _entry(metric, "2026-12-10")}), LAUNCH)[MONTH][metric]


@pytest.mark.parametrize("metric", PAIR)
def test_opening_workflows_and_contacts_need_their_own_confirmation(metric):
    late = raw(**{metric: _entry(metric, "2026-12-16")})
    own = f"confirm_{metric}"
    with pytest.raises(ValueError):
        parse(late, LAUNCH)
    for other in tuple(f"confirm_{m}" for m in ("usage", "completion", *PAIR)):
        if other != own:
            with pytest.raises(ValueError):
                parse(late, LAUNCH, **{other: lambda c: True})
    with pytest.raises(ValueError):
        parse(late, LAUNCH, **{own: lambda c: False})
    assert parse(late, LAUNCH, **{own: lambda c: True})[MONTH][metric]


@pytest.mark.parametrize("metric", PAIR)
@pytest.mark.parametrize("approved", ["2026-12-15", "2026-12-17", "2026-12-18", "20261216"])
def test_opening_workflows_and_contacts_are_only_the_second_day(metric, approved):
    everything = {f"confirm_{m}": (lambda c: True) for m in ("usage", "completion", *PAIR)}
    with pytest.raises(ValueError):
        parse(raw(**{metric: _entry(metric, approved)}), LAUNCH, **everything)


def test_all_four_opening_measures_each_consume_their_own_confirmation():
    four = raw(
        usage=entry("usage", "2026-12-16"),
        completion=entry("completion", "2026-12-16"),
        workflows=_entry("workflows", "2026-12-16"),
        contacts=_entry("contacts", "2026-12-16"),
    )
    names = ("usage", "completion", "workflows", "contacts")
    for missing in names:
        given = {f"confirm_{m}": (lambda c: True) for m in names if m != missing}
        with pytest.raises(ValueError):
            parse(four, LAUNCH, **given)
    full = {f"confirm_{m}": (lambda c: True) for m in names}
    assert set(parse(four, LAUNCH, **full)[MONTH]) == set(names)


@pytest.mark.parametrize("metric", ["speed", "time", "reporting", "duplicates", "leads"])
def test_every_other_measure_keeps_the_strict_date_rule(metric):
    payload = {
        "speed": entry("speed", "2026-12-16"),
        "time": {
            "benefit": "OTHER000001",
            "approved": "2026-12-16",
            "max_age_hours": 48,
            "minimum": 5,
            "baseline": "2026-10-15",
        },
        "reporting": {
            "benefit": "OTHER000002",
            "approved": "2026-12-16",
            "max_age_hours": 48,
            "minimum": 5,
        },
        "duplicates": {
            "benefit": "OTHER000003",
            "approved": "2026-12-16",
            "max_age_hours": 48,
            "minimum": 5,
            "baseline": "2026-10-15",
        },
        "leads": {
            "benefit": "OTHER000004",
            "approved": "2026-12-16",
            "max_age_hours": 48,
            "minimum": 5,
            "baseline": "2026-10-15",
            "service": "example",
            "article": "a",
            "journey": "j",
        },
    }[metric]
    everything = {f"confirm_{m}": (lambda c: True) for m in ("usage", "completion", *PAIR)}
    with pytest.raises(ValueError):
        parse(raw(**{metric: payload}), LAUNCH, **everything)


def test_current_production_shape_stays_valid_with_two_confirmations_present_and_two_absent():
    shape = raw(
        usage=entry("usage", "2026-12-16"),
        completion=entry("completion", "2026-12-16"),
        workflows=_entry("workflows", "2026-12-10"),
        contacts=_entry("contacts", "2026-12-10"),
    )
    got = parse(shape, LAUNCH, confirm_usage=lambda c: True, confirm_completion=lambda c: True)
    assert set(got[MONTH]) == {"usage", "completion", "workflows", "contacts"}
    only = raw(completion=entry("completion", "2026-12-16"))
    assert parse(only, LAUNCH, confirm_completion=lambda c: True)[MONTH]["completion"]


@pytest.mark.parametrize("metric", PAIR)
def test_a_confirmation_without_its_late_workflows_or_contacts_cohort_blocks(metric):
    early = raw(**{metric: _entry(metric, "2026-12-10")})
    with pytest.raises(ValueError):
        parse(early, LAUNCH, **{f"confirm_{metric}": lambda c: True})


def test_replies_join_the_other_opening_measures_without_loosening_any():
    five = raw(
        usage=entry("usage", "2026-12-16"),
        completion=entry("completion", "2026-12-16"),
        workflows=_entry("workflows", "2026-12-16"),
        contacts=_entry("contacts", "2026-12-16"),
        replies=_entry("replies", "2026-12-16"),
    )
    names = ("usage", "completion", *PAIR)
    for missing in names:
        given = {f"confirm_{m}": (lambda c: True) for m in names if m != missing}
        with pytest.raises(ValueError):
            parse(five, LAUNCH, **given)
    full = {f"confirm_{m}": (lambda c: True) for m in names}
    assert set(parse(five, LAUNCH, **full)[MONTH]) == set(names)


def test_replies_need_a_baseline():
    bare = _entry("replies", "2026-12-10")
    bare.pop("baseline")
    with pytest.raises(ValueError):
        parse(raw(replies=bare), LAUNCH)


def test_invitations_take_the_opening_exception_with_their_own_confirmation_only():
    late = raw(invitations=entry("invitations", "2026-12-16", baseline="2026-11-28"))
    with pytest.raises(ValueError):
        parse(late, LAUNCH)
    for other in ("confirm_usage", "confirm_completion", "confirm_replies"):
        with pytest.raises(ValueError):
            parse(late, LAUNCH, **{other: lambda c: True})
    assert parse(late, LAUNCH, confirm_invitations=lambda c: True)[MONTH]["invitations"]
    with pytest.raises(ValueError):
        parse(late, LAUNCH, confirm_invitations=lambda c: False)
    # Like sign-ups it needs no service, and a service is refused.
    with pytest.raises(ValueError):
        parse(raw(invitations=entry("invitations", "2026-12-10", service="example")), LAUNCH)


def test_passports_take_the_opening_exception_with_their_own_confirmation_only():
    late = raw(passports=entry("passports", "2026-12-16", baseline="2026-11-28"))
    with pytest.raises(ValueError):
        parse(late, LAUNCH)
    for other in ("confirm_usage", "confirm_invitations", "confirm_replies"):
        with pytest.raises(ValueError):
            parse(late, LAUNCH, **{other: lambda c: True})
    assert parse(late, LAUNCH, confirm_passports=lambda c: True)[MONTH]["passports"]
    with pytest.raises(ValueError):
        parse(late, LAUNCH, confirm_passports=lambda c: False)
    with pytest.raises(ValueError):
        parse(raw(passports=entry("passports", "2026-12-10", service="example")), LAUNCH)


def test_a_passports_confirmation_binds_all_three_numbers(monkeypatch):
    from backend.app.services.hr import impact
    from backend.app.services.hr.impact_rules import VERSION

    cohort = entry("passports", "2026-12-16", baseline="2026-11-28", minimum=20)
    ids = ["owner-1", "member-1"]

    def configured(goal, confirmation):
        monkeypatch.setenv("KITA_IMPACT_START", "2026-12-15")
        monkeypatch.setenv("KITA_IMPACT_TARGETS", json.dumps({MONTH: {"passports": goal}}))
        monkeypatch.setenv("KITA_IMPACT_COHORTS", json.dumps({MONTH: {"passports": cohort}}))
        monkeypatch.setenv("KITA_IMPACT_PASSPORTS_CONFIRMATION", confirmation)
        monkeypatch.setattr(impact, "today", lambda: date(2026, 12, 16))
        return impact._configuration(ids, "50000", False)

    from backend.app.services.hr.impact_cohorts import Cohort

    agreed = [0, 7000, 9000]
    seal = impact.digest(
        [
            "opening-passports-v1",
            VERSION,
            ids,
            50000,
            "2026-12-15",
            agreed,
            Cohort(**cohort).model_dump(),
        ]
    )
    assert configured(agreed, seal) is not None
    assert configured([0, 7000, 9500], seal) is None
    assert configured([0, 7500, 9000], seal) is None
