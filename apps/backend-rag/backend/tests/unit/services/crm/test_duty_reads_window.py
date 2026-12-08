"""The duty reads without a database (B3-3): the period arithmetic of 5.1, the window of 5.2 step by step, and the
dates of 5.3 with their conditions. The day is fixed at 2026-12-09 (WITA) unless a case says otherwise. Invented
data only."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from backend.services.compliance.obligations_register import load_catalog, profile_inputs
from backend.services.crm.duty_reads import (
    ClaimFact,
    DecisionFact,
    Window,
    company_is_active,
    current_key,
    dates_for_period,
    duty_window,
    key_le,
    next_key,
    period_label,
    prev_key,
)

TODAY = date(2026, 12, 9)
LONG_AGO = datetime(2026, 1, 1, tzinfo=timezone.utc)
MONTHLY_RULES = [
    "pph21_payment",
    "pph23_26_payment",
    "pph25_installment",
    "spt_masa_pph21",
    "spt_masa_pph23_26",
    "spt_masa_ppn",
]


def at(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, tzinfo=timezone.utc)


def claim(
    key: str, *, cancelled: bool = False, claimer: bool = True, recorded: datetime = LONG_AGO
):
    return ClaimFact(key, cancelled, claimer, recorded)


def decision(id: int, kind: str, key: str, when: datetime) -> DecisionFact:
    return DecisionFact(id, kind, key, when)


def window(
    claims,
    decisions=(),
    *,
    unit: str = "month",
    opens: str = "period_start",
    look_back: int = 3,
    today: date = TODAY,
    fiscal_year_end: str = "12-31",
    active: bool = True,
) -> Window:
    return duty_window(
        unit=unit,
        opens=opens,
        look_back=look_back,
        fiscal_year_end=fiscal_year_end,
        claims=claims,
        decisions=decisions,
        today=today,
        active=active,
    )


# -- 5.1 ---------------------------------------------------------------------------------------------------------


def test_next_and_previous_keys_cross_the_year_boundary() -> None:
    assert (next_key("2026-12"), prev_key("2027-01")) == ("2027-01", "2026-12")
    assert (next_key("2026-Q4"), prev_key("2027-Q1")) == ("2027-Q1", "2026-Q4")
    assert (next_key("FY2026"), prev_key("FY2027")) == ("FY2027", "FY2026")
    assert (next_key("2026-09"), prev_key("2026-10")) == ("2026-10", "2026-09")
    with pytest.raises(ValueError):
        next_key("2026-13")


def test_keys_of_one_unit_compare_in_time_order_and_refuse_a_mixed_pair() -> None:
    assert key_le("2026-09", "2026-10") and not key_le("2026-10", "2026-09")
    assert key_le("2026-Q3", "2026-Q4") and key_le("FY2026", "FY2027")
    with pytest.raises(ValueError):
        key_le("2026-09", "2026-Q3")


def test_the_current_key_of_each_unit() -> None:
    assert current_key(date(2026, 12, 9), "month") == "2026-12"
    quarters = [current_key(date(2026, m, 15), "quarter") for m in range(1, 13)]
    assert quarters == ["2026-Q1"] * 3 + ["2026-Q2"] * 3 + ["2026-Q3"] * 3 + ["2026-Q4"] * 3
    assert current_key(date(2026, 12, 31), "year") == "FY2026"
    assert current_key(date(2026, 1, 1), "year", "12-31") == "FY2026"
    assert current_key(date(2026, 3, 31), "year", "03-31") == "FY2026"
    assert current_key(date(2026, 4, 1), "year", "03-31") == "FY2027"
    assert current_key(date(2026, 12, 9), "year", "03-31") == "FY2027"


def test_the_label_of_a_period() -> None:
    assert period_label("2026-12") == "December 2026"
    assert period_label("2027-01") == "January 2027"
    assert period_label("2026-Q3") == "2026-Q3" and period_label("FY2026") == "FY2026"


def test_a_company_is_active_unless_its_status_says_otherwise() -> None:
    assert company_is_active(None) and company_is_active("active") and company_is_active(" Active ")
    assert not company_is_active("inactive") and not company_is_active("")


# -- 5.2, one step at a time -------------------------------------------------------------------------------------


def test_a_duty_with_no_counted_claim_is_not_carried() -> None:
    assert window([]) == Window(False, (), 0, None, None, None)
    only_ignored = [claim("2026-10", cancelled=True), claim("2026-11", claimer=False)]
    assert window(only_ignored) == Window(False, (), 0, None, None, None)


def test_the_lower_bound_is_after_the_latest_claim_and_a_gap_below_is_not_proposed() -> None:
    w = window([claim("2026-06"), claim("2026-09")])
    assert w.proposed == ("2026-10", "2026-11", "2026-12")
    assert (w.latest_key, w.carried, w.earlier_without_practice) == ("2026-09", True, 0)


def test_the_upper_bound_follows_when_the_duty_opens() -> None:
    assert window([claim("2026-09")], opens="period_end").proposed == ("2026-10", "2026-11")
    quarterly_end = window([claim("2026-Q2")], unit="quarter", opens="period_end", look_back=2)
    assert quarterly_end.proposed == ("2026-Q3",)
    quarterly_start = window([claim("2026-Q2")], unit="quarter", opens="period_start", look_back=2)
    assert quarterly_start.proposed == ("2026-Q3", "2026-Q4")
    annual = window([claim("FY2024")], unit="year", opens="period_end", look_back=1)
    assert annual.proposed == ("FY2025",)
    assert window([claim("FY2025")], unit="year", opens="period_end", look_back=1).proposed == ()


def test_the_cap_keeps_the_latest_and_counts_the_earlier_ones() -> None:
    w = window([claim("2026-05")])
    assert w.proposed == ("2026-10", "2026-11", "2026-12")
    assert w.earlier_without_practice == 4
    assert w.next_due_key == "2026-10"


def test_a_key_held_by_a_cancelled_practice_is_proposed_again() -> None:
    w = window([claim("2026-09"), claim("2026-11", cancelled=True)])
    assert w.proposed == ("2026-10", "2026-11", "2026-12")


def test_a_claim_of_a_type_that_is_not_a_claimer_neither_carries_nor_is_proposed_over() -> None:
    w = window([claim("2026-09"), claim("2026-11", claimer=False)])
    assert w.latest_key == "2026-09"
    assert w.proposed == ("2026-10", "2026-12")
    assert window([claim("2026-11", claimer=False)]).carried is False


def test_not_needed_excludes_its_key_and_a_later_resume_on_the_same_key_brings_it_back() -> None:
    skipped = [decision(1, "not_needed", "2026-11", at(2026, 12, 1))]
    assert window([claim("2026-09")], skipped).proposed == ("2026-10", "2026-12")
    back = [*skipped, decision(2, "resume", "2026-11", at(2026, 12, 2))]
    assert window([claim("2026-09")], back).proposed == ("2026-11", "2026-12")
    # only the latest decision on a key counts, whatever its kind
    again = [*back, decision(3, "not_needed", "2026-11", at(2026, 12, 3))]
    assert window([claim("2026-09")], again).proposed == ("2026-12",)


def test_a_decision_on_another_unit_is_ignored() -> None:
    assert window(
        [claim("2026-09")], [decision(1, "not_needed", "2026-Q4", at(2026, 12, 1))]
    ).proposed == (
        "2026-10",
        "2026-11",
        "2026-12",
    )


def test_a_stop_leaves_nothing_from_its_period_and_a_resume_restarts_there() -> None:
    later = date(2027, 2, 9)
    stop = decision(1, "stop_from", "2027-01", at(2026, 12, 20))
    held = window([claim("2026-11")], [stop], today=later)
    assert held.proposed == ("2026-12",) and held.stopped_from == "2027-01"
    resume = decision(2, "resume", "2027-03", at(2027, 3, 1))
    back = window([claim("2026-11")], [stop, resume], today=date(2027, 4, 9))
    assert back.proposed == ("2027-03", "2027-04")  # March, and not February
    assert back.stopped_from is None


def test_a_claim_recorded_after_a_stop_at_or_past_its_period_voids_it() -> None:
    stop = decision(1, "stop_from", "2027-01", at(2027, 1, 5))
    voided = window(
        [claim("2026-11"), claim("2027-02", recorded=at(2027, 2, 20))],
        [stop],
        today=date(2027, 4, 9),
    )
    assert voided.stopped_from is None and voided.proposed == ("2027-03", "2027-04")
    # a claim recorded after the stop but BELOW its period does not void it
    below = window(
        [claim("2026-11"), claim("2026-12", recorded=at(2027, 1, 10))],
        [stop],
        today=date(2027, 4, 9),
    )
    assert below.stopped_from == "2027-01" and below.proposed == ()
    # a claim at or past the period recorded BEFORE the stop does not void it either
    before = window(
        [claim("2026-11"), claim("2027-02", recorded=at(2027, 1, 1))],
        [stop],
        today=date(2027, 4, 9),
    )
    assert before.stopped_from == "2027-01"


def test_an_inactive_company_carries_nothing_but_keeps_its_stop() -> None:
    w = window([claim("2026-09")], active=False)
    assert w == Window(True, (), 0, None, None, "2026-09")


def test_next_due_in_each_branch() -> None:
    # the oldest proposed key
    assert window([claim("2026-09")]).next_due_key == "2026-10"
    # nothing proposed: the first key after the upper bound
    assert window([claim("2026-12")]).next_due_key == "2027-01"
    # that key skipped when a decision says it is not needed
    skip = [decision(1, "not_needed", "2027-01", at(2026, 12, 5))]
    assert window([claim("2026-12")], skip).next_due_key == "2027-02"
    # a stop that holds leaves none
    stop = [decision(1, "stop_from", "2027-01", at(2026, 12, 8))]
    assert window([claim("2026-12")], stop).next_due_key is None
    # a resume ahead of the day moves it
    resume = [decision(1, "resume", "2027-03", at(2026, 12, 8))]
    assert window([claim("2026-12")], resume).next_due_key == "2027-03"


# -- 5.3 ---------------------------------------------------------------------------------------------------------


def test_the_eight_rules_of_the_three_duties_exist_in_the_catalog() -> None:
    ids = {rule.id for rule in load_catalog()}
    assert {*MONTHLY_RULES, "lkpm_quarterly", "spt_tahunan_badan"} <= ids


def _inputs(company_type: str | None, **custom):
    return profile_inputs(None, {"company_type": company_type, "custom_fields": custom})


def test_missing_attributes_make_the_dates_conditional_and_the_company_type_is_plain_when_supplied() -> (
    None
):
    dates = dates_for_period(MONTHLY_RULES, _inputs("PT PMA"), "2026-12", TODAY)
    assert [(d["rule_id"], d["due_date"]) for d in dates] == [
        ("pph21_payment", "2027-01-15"),
        ("pph23_26_payment", "2027-01-15"),
        ("pph25_installment", "2027-01-15"),
        ("spt_masa_pph21", "2027-01-20"),
        ("spt_masa_pph23_26", "2027-01-20"),
        ("spt_masa_ppn", "2027-02-01"),
    ]
    by_rule = {d["rule_id"]: d for d in dates}
    assert by_rule["pph21_payment"]["condition"] == {
        "attrs": ["has_employees"],
        "label": "if the company has employees",
    }
    assert by_rule["spt_masa_ppn"]["condition"] == {"attrs": ["pkp"], "label": "if PKP"}
    assert by_rule["pph23_26_payment"]["condition"] is None
    assert by_rule["pph23_26_payment"]["needs_review_reason"]
    assert by_rule["pph21_payment"]["needs_review_reason"] is None
    assert not any(d["overdue"] for d in dates)


def test_an_attribute_supplied_false_drops_the_rule() -> None:
    inputs = _inputs("PT PMA", has_employees=False, pkp=False)
    dates = dates_for_period(MONTHLY_RULES, inputs, "2026-12", TODAY)
    assert [d["rule_id"] for d in dates] == [
        "pph23_26_payment",
        "pph25_installment",
        "spt_masa_pph23_26",
    ]
    plain = dates_for_period(
        MONTHLY_RULES, _inputs("PT PMA", has_employees=True, pkp=True), "2026-12", TODAY
    )
    assert all(d["condition"] is None for d in plain) and len(plain) == 6


def test_a_missing_company_type_makes_the_date_conditional_with_its_label() -> None:
    [lkpm] = dates_for_period(["lkpm_quarterly"], _inputs("Yayasan"), "2026-Q3", TODAY)
    assert lkpm["condition"] == {
        "attrs": ["company_type"],
        "label": "if the company type is PT_PMA or PT_PMDN",
    }
    both = dates_for_period(["pph21_payment"], _inputs(None), "2026-12", TODAY)[0]["condition"]
    assert both["attrs"] == ["has_employees", "company_type"]
    assert both["label"].startswith("if the company has employees and if the company type is ")


def test_a_pma_company_gets_the_lkpm_date_plain_and_overdue() -> None:
    [lkpm] = dates_for_period(["lkpm_quarterly"], _inputs("PMA"), "2026-Q3", TODAY)
    assert (lkpm["due_date"], lkpm["overdue"], lkpm["condition"]) == ("2026-10-15", True, None)
    assert lkpm["verified"] in (True, False) and lkpm["needs_review_reason"]


def test_a_rule_absent_from_the_catalog_is_skipped_and_the_year_end_moves_the_annual_date() -> None:
    assert dates_for_period(["no_such_rule"], _inputs("PT PMA"), "2026-12", TODAY) == []
    [annual] = dates_for_period(
        ["spt_tahunan_badan"], _inputs("PT PMA", fiscal_year_end="03-31"), "FY2027", TODAY
    )
    assert annual["due_date"] == "2027-08-02"  # 31 July 2027 is a Saturday
