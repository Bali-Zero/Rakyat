"""Obligations register: catalog validation, applicability, due dates, profile mapping, repository.

Pure-function tests plus the repository against mock_db_pool (no database).
Calendar facts used below: 2026-01-31, 2026-02-28, 2026-10-10 and 2027-07-31 are Saturdays;
2026-11-15 is a Detali; 2027-04-30 is a Friday.
"""

from __future__ import annotations

import re
from dataclasses import fields as dataclass_fields
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from backend.db.migration_base import split_migration_sql
from backend.services.compliance.obligations_register import (
    ATTRIBUTES,
    ONE_TIME_REVIEW_NOTE,
    CatalogError,
    ClientProfile,
    DueRule,
    ObligationRule,
    _review_reason,
    applies,
    due_date_for,
    due_dates,
    load_catalog,
    profile_from_rows,
    profile_inputs,
    propose,
)
from backend.services.compliance.obligations_repository import (
    MAX_PAGE,
    ObligationRow,
    ObligationsRepository,
)

MIGRATION = (
    Path(__file__).resolve().parents[3] / "db" / "migrations_v2" / "309_client_obligations.sql"
)
PMA = ClientProfile(company_type="PT_PMA", has_employees=True, employee_count=5, pkp=True)
CV = ClientProfile(company_type="CV")


@pytest.fixture(scope="module")
def catalog() -> dict[str, ObligationRule]:
    return {rule.id: rule for rule in load_catalog()}


def _synthetic(frequency: str, day: int = 10, after: int = 1, basis: str = "fiscal", month=None):
    due = DueRule(frequency, day, month, after, "none", basis)
    return ObligationRule("synthetic", "n", "a", "s", False, (), due)


def _one_time(fixed_date: date | None = None, reason: str | None = None) -> ObligationRule:
    """A one_time rule with nothing in applies_if, so it applies to every profile."""
    due = DueRule("one_time", None, None, 0, "none", "fiscal", fixed_date)
    return ObligationRule(
        "synthetic_one_time", "n", "a", "s", False, (), due, reason, trigger="when it triggers"
    )


def _rule_file(tmp_path: Path, due: str, trigger: bool) -> Path:
    """A one-rule catalog whose `due` mapping is given verbatim (trigger iff unscheduled)."""
    path = tmp_path / "rule.yaml"
    path.write_text(
        "rules:\n  - id: some_rule\n    name: n\n    authority: a\n    legal_source: s\n"
        + ("    trigger: t\n" if trigger else "")
        + f"    due: {due}\n"
    )
    return path


def _catalog_file(tmp_path: Path, predicate: str, extra: str = "") -> Path:
    path = tmp_path / "catalog.yaml"
    path.write_text(
        "rules:\n"
        "  - id: some_rule\n    name: n\n    authority: a\n    legal_source: s\n"
        f"    applies_if:\n      - {predicate}\n"
        "    due: {frequency: monthly, day: 10, months_after_period_end: 1, roll: none}\n" + extra
    )
    return path


# -- catalog ---------------------------------------------------------------------------------


def test_catalog_loads_and_every_rule_validates(catalog):
    assert len(catalog) >= 15
    assert {"lkpm_quarterly", "spt_masa_pph21", "spt_tahunan_badan", "pse_registration"} <= set(
        catalog
    )


def test_verified_rules_cite_a_source_url_and_unverified_ones_say_why(catalog):
    """The 2026-09-12 source sweep: `verified: true` is a claim, so it must carry its URL.

    What this CAN check is that a promotion carries its evidence and that a demotion explains
    itself. What no unit test can check is whether a cited article really says what the rule
    claims: that lives in docs/compliance/obligations-catalog-sources-2026-09.md, which holds the
    verbatim quote behind each of the 21 rows. The count below is a floor on how much of that
    sweep landed, not a quality score — raise it when a later sweep confirms more, and move a rule
    back to `false` the moment its source is found wanting, even if that drops the count.
    """
    verified = [rule for rule in catalog.values() if rule.verified]
    assert len(verified) >= 12, [rule.id for rule in verified]
    for rule in verified:
        assert "http" in rule.legal_source, rule.id
        assert "(verify" not in rule.legal_source, rule.id
    for rule in catalog.values():
        if not rule.verified:
            assert rule.needs_review_reason, rule.id


def test_unscheduled_rules_name_their_trigger(catalog):
    for rule in catalog.values():
        unscheduled = rule.due.frequency in ("one_time", "event")
        assert (rule.trigger is not None) == unscheduled, rule.id


@pytest.mark.parametrize(
    ("predicate", "message"),
    [
        ("{attr: pkp, op: truthy}", "unknown op"),
        ("{attr: sells_on_marketplaces, op: is_true}", "unknown attr"),
        ("{attr: company_type, op: in, value: [PT_PMA, PT_XYZ]}", "impossible company_type"),
        ("{attr: pkp, op: is_true, value: true}", "is_true"),
        ("{attr: employee_count, op: gte, value: many}", "gte"),
        ('{attr: pkp, op: eq, value: "true"}', "impossible pkp"),
        ("{attr: investment_stage, op: eq, value: comercial}", "impossible investment_stage"),
        ('{attr: employee_count, op: in, value: ["5"]}', "impossible employee_count"),
        ("{attr: fiscal_year_end, op: eq, value: 12-32}", "impossible fiscal_year_end"),
    ],
)
def test_load_catalog_rejects_bad_predicates(tmp_path, predicate, message):
    with pytest.raises(CatalogError, match=message):
        load_catalog(_catalog_file(tmp_path, predicate))


def test_load_catalog_accepts_a_valid_file(tmp_path):
    rules = load_catalog(_catalog_file(tmp_path, "{attr: employee_count, op: gte, value: 1}"))
    assert [r.id for r in rules] == ["some_rule"]


def test_load_catalog_rejects_duplicate_rule_ids(tmp_path):
    path = _catalog_file(tmp_path, "{attr: pkp, op: is_true}")
    path.write_text(path.read_text() + path.read_text().split("rules:\n", 1)[1])
    with pytest.raises(CatalogError, match="duplicate rule ids"):
        load_catalog(path)


def test_load_catalog_rejects_duplicate_yaml_keys(tmp_path):
    extra = "    due: {frequency: annual, day: 31, months_after_period_end: 4, roll: none}\n"
    with pytest.raises(CatalogError, match="duplicate keys"):
        load_catalog(_catalog_file(tmp_path, "{attr: pkp, op: is_true}", extra))


# -- applicability ---------------------------------------------------------------------------


def test_lkpm_applies_to_pt_pma_not_cv(catalog):
    assert applies(catalog["lkpm_quarterly"], PMA)
    assert not applies(catalog["lkpm_quarterly"], CV)
    assert applies(catalog["spt_tahunan_badan"], CV)


@pytest.mark.parametrize(
    "rule_id", ["spt_masa_pph21", "bpjs_kesehatan_monthly", "bpjs_ketenagakerjaan_monthly"]
)
def test_employee_rules_need_employees(catalog, rule_id):
    assert applies(catalog[rule_id], PMA)
    assert not applies(catalog[rule_id], ClientProfile(company_type="PT_PMA"))


def test_vat_return_needs_pkp(catalog):
    assert applies(catalog["spt_masa_ppn"], PMA)
    assert not applies(catalog["spt_masa_ppn"], CV)


def test_pse_registration_needs_online_and_unregistered(catalog):
    online = ClientProfile(company_type="PT_PMDN", serves_indonesian_users_online=True)
    registered = ClientProfile(
        company_type="PT_PMDN", serves_indonesian_users_online=True, pse_registered=True
    )
    assert applies(catalog["pse_registration"], online)
    assert not applies(catalog["pse_registration"], registered)
    assert not applies(catalog["pse_registration"], PMA)


# C4 (#6122): a FOREIGN_PLATFORM client must never get these six domestic-employer/VAT rules,
# even with has_employees/pkp set true — the catalog's company_type list excludes it on purpose.
@pytest.mark.parametrize(
    "rule_id",
    [
        "pph21_payment",
        "spt_masa_pph21",
        "spt_masa_ppn",
        "bpjs_kesehatan_monthly",
        "bpjs_ketenagakerjaan_monthly",
        "wajib_lapor_ketenagakerjaan",
    ],
)
def test_foreign_platform_excluded_from_employer_and_vat_rules(catalog, rule_id):
    platform = ClientProfile(company_type="FOREIGN_PLATFORM", has_employees=True, pkp=True)
    pma = ClientProfile(company_type="PT_PMA", has_employees=True, pkp=True)
    assert not applies(catalog[rule_id], platform)
    assert applies(catalog[rule_id], pma)


# -- due dates -------------------------------------------------------------------------------


def test_monthly_payment_day_15_rolls_over_weekend(catalog):
    assert due_dates(catalog["pph21_payment"], PMA, date(2026, 10, 1), 30) == [
        ("2026-09", date(2026, 10, 15))
    ]
    assert due_dates(catalog["pph23_26_payment"], PMA, date(2026, 11, 1), 30) == [
        ("2026-10", date(2026, 11, 16))
    ]


def test_bpjs_ketenagakerjaan_period_is_the_contribution_month(catalog):
    assert due_dates(catalog["bpjs_ketenagakerjaan_monthly"], PMA, date(2026, 10, 1), 31) == [
        ("2026-09", date(2026, 10, 15))
    ]


def test_payment_and_return_are_separate_deadlines(catalog):
    assert due_dates(catalog["spt_masa_pph21"], PMA, date(2026, 10, 1), 30) == [
        ("2026-09", date(2026, 10, 20))
    ]
    assert due_dates(catalog["spt_masa_pph23_26"], PMA, date(2026, 10, 15), 10) == [
        ("2026-09", date(2026, 10, 20))
    ]


def test_roll_none_keeps_the_weekend_date(catalog):
    # expat_tax_residency_review is roll: none — no regulation sets the date, so nothing moves it.
    # 2026-10-31 is a Saturday and stays one.
    assert due_dates(catalog["expat_tax_residency_review"], PMA, date(2026, 10, 1), 31) == [
        ("2026-10", date(2026, 10, 31))
    ]


def test_bpjs_kesehatan_rolls_off_a_saturday_on_its_own_clause(catalog):
    """Perpres 82/2018 art. 39(4): a 10th falling on a hari libur moves to the next hari kerja.

    Sat 10 Oct 2026 therefore becomes Mon 12 Oct. The first pass of the 2026-09 source sweep had
    this rule on roll: none, having read only art. 39(1) to (3) — the article straddles a page break.
    """
    assert due_dates(catalog["bpjs_kesehatan_monthly"], PMA, date(2026, 10, 1), 30) == [
        ("2026-10", date(2026, 10, 12))
    ]


def test_day_31_clamps_to_month_end_then_rolls(catalog):
    # 2025-12 is due Sat 31 Jan and rolls INTO the window; 2026-01 is due 28 (not 31) Feb.
    assert due_dates(catalog["spt_masa_ppn"], PMA, date(2026, 2, 1), 40) == [
        ("2025-12", date(2026, 2, 2)),
        ("2026-01", date(2026, 3, 2)),
    ]


# Permen Investasi/BKPM 5/2025 art. 286(5) moved the LKPM deadline from the 10th to the 15th.
LKPM_2026 = [
    ("2025-Q4", date(2026, 1, 15)),
    ("2026-Q1", date(2026, 4, 15)),
    ("2026-Q2", date(2026, 7, 15)),
    ("2026-Q3", date(2026, 10, 15)),
]


def test_lkpm_quarterly_dates_for_december_fiscal_year(catalog):
    assert due_dates(catalog["lkpm_quarterly"], PMA, date(2026, 1, 1), 365) == LKPM_2026


def test_lkpm_stays_on_calendar_quarters_for_non_calendar_fiscal_year(catalog):
    june_fy = ClientProfile(company_type="PT_PMA", fiscal_year_end="06-30")
    assert due_dates(catalog["lkpm_quarterly"], june_fy, date(2026, 1, 1), 365) == LKPM_2026


def test_lkpm_q4_2026_is_due_on_the_announced_10_january(catalog):
    """OSS notice of 14 December 2026: that period alone, every other one stays on the 15th."""
    rule = catalog["lkpm_quarterly"]
    assert due_dates(rule, PMA, date(2027, 1, 1), 365) == [
        ("2026-Q4", date(2027, 1, 10)),
        ("2027-Q1", date(2027, 4, 15)),
        ("2027-Q2", date(2027, 7, 15)),
        ("2027-Q3", date(2027, 10, 15)),
    ]
    assert due_date_for(rule, "2026-Q4") == date(2027, 1, 10)
    assert due_date_for(rule, "2027-Q4") == date(2028, 1, 15)
    # The window test uses the announced date: on the 11th the period is no longer ahead.
    assert due_dates(rule, PMA, date(2027, 1, 11), 30) == []


def test_an_announced_date_is_never_rolled(catalog):
    rule = catalog["lkpm_quarterly"]
    rolling = replace(rule, due=replace(rule.due, roll="next_business_day"))
    assert date(2027, 1, 10).weekday() == 6  # a Sunday: a rolled date would be the 11th
    assert due_date_for(rolling, "2026-Q4") == date(2027, 1, 10)


@pytest.mark.parametrize(
    "due",
    [
        "{frequency: monthly, day: 15, announced: {'2026-Q4': 2027-01-10}}",
        "{frequency: quarterly, day: 15, announced: {'2026-Q4': 2027-01-10}}",
        "{frequency: quarterly, basis: calendar, day: 15, announced: {}}",
        "{frequency: quarterly, basis: calendar, day: 15, announced: {'2026-Q5': 2027-01-10}}",
        "{frequency: quarterly, basis: calendar, day: 15, announced: {'2026-Q4': '10 January'}}",
        "{frequency: quarterly, basis: calendar, day: 15, announced: {'2026-Q4': 2026-01-10}}",
        "{frequency: quarterly, basis: calendar, day: 15, announced: {'2026-Q4': 2026-12-31}}",
        '{frequency: quarterly, basis: calendar, day: 15, announced: {"2026-Q4\\n": 2027-01-10}}',
    ],
)
def test_a_malformed_announced_date_does_not_load(tmp_path, due):
    good = "{frequency: quarterly, basis: calendar, day: 15, announced: {'2026-Q4': 2027-01-10}}"
    path = tmp_path / "catalog.yaml"

    def load(due_text):
        path.write_text(
            "version: 1\nrules:\n  - {id: a_rule, name: n, authority: a, legal_source: s, "
            f"due: {due_text}}}\n",
            encoding="utf-8",
        )
        return load_catalog(path)

    assert load(good)[0].due.announced == (("2026-Q4", date(2027, 1, 10)),)
    with pytest.raises(CatalogError, match="announced"):
        load(due)


def test_fiscal_quarters_follow_a_june_fiscal_year():
    june_fy = ClientProfile(company_type="PT_PMA", fiscal_year_end="06-30")
    assert due_dates(_synthetic("quarterly"), june_fy, date(2026, 7, 1), 365) == [
        ("FY2026-Q4", date(2026, 7, 10)),
        ("FY2027-Q1", date(2026, 10, 10)),
        ("FY2027-Q2", date(2027, 1, 10)),
        ("FY2027-Q3", date(2027, 4, 10)),
    ]


def test_annual_spt_badan_four_months_after_december_year_end(catalog):
    assert due_dates(catalog["spt_tahunan_badan"], PMA, date(2027, 1, 1), 365) == [
        ("FY2026", date(2027, 4, 30))
    ]


def test_annual_spt_badan_for_march_year_end_rolls_off_saturday(catalog):
    march_fy = ClientProfile(company_type="PT_PMA", fiscal_year_end="03-31")
    assert due_dates(catalog["spt_tahunan_badan"], march_fy, date(2027, 1, 1), 365) == [
        ("FY2027", date(2027, 8, 2))
    ]


def test_annual_fixed_month_is_the_first_after_fiscal_year_end():
    rule = _synthetic("annual", day=31, after=0, month=3)
    assert due_dates(rule, PMA, date(2027, 1, 1), 365) == [("FY2026", date(2027, 3, 31))]


def test_horizon_start_is_inclusive_and_end_exclusive(catalog):
    rule = catalog["pph21_payment"]
    assert due_dates(rule, PMA, date(2026, 11, 16), 1) == [("2026-10", date(2026, 11, 16))]
    assert due_dates(rule, PMA, date(2026, 10, 19), 28) == []
    assert due_dates(rule, PMA, date(2026, 11, 16), 0) == []
    with pytest.raises(ValueError):
        due_dates(rule, PMA, date(2026, 11, 16), -1)


def test_due_on_a_libur_nasional_moves_to_the_next_business_day():
    # No 2026 catalog date lands on a decreed WEEKDAY, so this case needs a synthetic rule: due on
    # the 17th means Mon 2026-08-17, Proklamasi Kemerdekaan, a holiday that is not also a weekend.
    rule = ObligationRule(
        "synthetic_17", "n", "a", "s", False, (), DueRule("monthly", 17, None, 0, "none", "fiscal")
    )
    rolling = replace(rule, due=replace(rule.due, roll="next_business_day"))
    assert due_dates(rule, PMA, date(2026, 8, 1), 30) == [("2026-08", date(2026, 8, 17))]
    assert due_dates(rolling, PMA, date(2026, 8, 1), 30) == [("2026-08", date(2026, 8, 18))]


def test_due_on_a_cuti_bersama_moves_to_the_next_business_day(catalog):
    # Fri 2026-03-20 is cuti bersama Idulfitri and the block runs to Tue 24 Mar -> Wed 25 Mar.
    assert due_dates(catalog["spt_masa_pph21"], PMA, date(2026, 3, 1), 31) == [
        ("2026-02", date(2026, 3, 25))
    ]


def test_due_on_a_weekend_skips_the_monday_holiday_too(catalog):
    # The PPh 21 DEPOSIT deadline (Pasal 94: the 15th) for Masa Pajak 2026-01 is Sun 15 Feb. The
    # old weekend-only roll stopped on Mon 16 Feb, which is cuti bersama Imlek; Tue 17 Feb is Imlek
    # itself. Wed 18 Feb is the first day the deposit can actually be made.
    assert due_dates(catalog["pph21_payment"], PMA, date(2026, 2, 1), 28) == [
        ("2026-01", date(2026, 2, 18))
    ]
    # The RETURN for the same month is a different deadline (Pasal 171: the 20th) and does not
    # move: Fri 20 Feb 2026 is a business day. Conflating the two is the easy mistake here.
    assert due_dates(catalog["spt_masa_pph21"], PMA, date(2026, 2, 1), 28) == [
        ("2026-01", date(2026, 2, 20))
    ]


def test_a_catalog_next_business_day_rule_absorbs_the_holiday_block_after_it(catalog):
    # BPJS Ketenagakerjaan for 2026-07 is due Sat 15 Aug. #6336 (M4 source sweep) confirmed PP
    # 44/2015 art. 21(3) and PP 46/2015 art. 19(3) both move a 15th falling on a hari libur to the
    # next hari kerja, so this rule is roll: next_business_day, not roll: none as it read before
    # that sweep. The next business day is Tue 18 Aug (Sun 16, then Independence Day on Mon 17).
    assert due_dates(catalog["bpjs_ketenagakerjaan_monthly"], PMA, date(2026, 8, 1), 30) == [
        ("2026-07", date(2026, 8, 18))
    ]


def test_a_year_without_a_holiday_table_rolls_weekends_only_and_says_so(catalog):
    # 2028 has no decree yet (they are issued ~September of the preceding year). Sat 2028-01-15
    # therefore rolls on the weekend alone, to Mon 17 Jan, and the proposal says the date is
    # unfinished instead of presenting it as computed.
    rule = catalog["pph21_payment"]
    assert due_dates(rule, PMA, date(2028, 1, 1), 31) == [("2027-12", date(2028, 1, 17))]
    [proposed] = propose([rule], PMA, date(2028, 1, 1), 31)
    assert proposed.needs_review_reason == "holiday calendar for 2028 not loaded"


def test_the_holiday_gap_is_flagged_per_proposal_not_per_run(catalog):
    # One horizon straddles the decreed year and the undecreed one, so the flag cannot be a
    # property of the run: 2027-11 is due inside 2027 and says nothing, 2027-12 lands in 2028.
    reasons = {
        (p.period_key, p.due_date): p.needs_review_reason
        for p in propose([catalog["spt_masa_ppn"]], PMA, date(2027, 12, 1), 75)
    }
    assert reasons == {
        ("2027-11", date(2027, 12, 31)): None,
        ("2027-12", date(2028, 1, 31)): "holiday calendar for 2028 not loaded",
    }


def test_the_holiday_gap_reason_appends_to_the_rules_own_reason(catalog):
    rule = catalog["pph25_installment"]
    assert rule.needs_review_reason  # the rule already has one; the gap must not replace it
    [proposed] = propose([rule], PMA, date(2028, 1, 10), 10)
    assert proposed.needs_review_reason == (
        f"{rule.needs_review_reason}; holiday calendar for 2028 not loaded"
    )


def test_a_next_business_day_rule_is_flagged_for_an_undecreed_year(catalog):
    # bpjs_kesehatan_monthly is roll: next_business_day (#6336, M4 source sweep: Perpres 82/2018
    # art. 39(4)). Sun 2028-09-10 rolls on the weekend alone to Mon 11 Sep, since 2028 has no
    # decreed holiday table yet, and the proposal says so instead of presenting it as settled.
    rule = catalog["bpjs_kesehatan_monthly"]
    [proposed] = propose([rule], PMA, date(2028, 9, 1), 15)
    assert proposed.due_date == date(2028, 9, 11)
    assert proposed.needs_review_reason == "holiday calendar for 2028 not loaded"


def test_a_next_business_day_rule_in_a_decreed_2027_carries_no_gap_flag(catalog):
    # Sun 2027-01-10 rolls to Mon 11 Jan on the weekend; 2027 is decreed, so nothing is flagged.
    rule = catalog["bpjs_kesehatan_monthly"]
    [proposed] = propose([rule], PMA, date(2027, 1, 1), 15)
    assert proposed.due_date == date(2027, 1, 11)
    assert proposed.needs_review_reason is None


# -- one_time triggers and the optional fixed statutory date (PR M2) -------------------------
# Before M2 these rules applied to a profile and produced nothing, so the three obligations the
# compliance offer actually sells never reached the reviewer queue. One "once" proposal per
# applicable rule now does, dated the generation date unless the catalog states a fixed_date.

PLATFORM = ClientProfile(
    company_type="FOREIGN_PLATFORM",
    serves_indonesian_users_online=True,
    pse_registered=False,
    pmse_vat_appointed=False,
)
GEN = date(2026, 9, 11)


def test_event_rules_still_schedule_nothing(catalog):
    """Per-person and per-event dates are in no profile attribute; only the trigger is stated."""
    expat = ClientProfile(
        company_type="PT_PMA",
        has_employees=True,
        has_foreign_employees=True,
        pse_registered=True,
    )
    event_ids = {"pse_data_update", "rptka_imta_expat", "wajib_lapor_ketenagakerjaan"}
    for rule_id in event_ids:
        rule = catalog[rule_id]
        assert rule.due.frequency == "event"
        assert applies(rule, expat), rule_id
        assert due_dates(rule, expat, GEN, 365) == []
    assert not {p.rule_id for p in propose(catalog.values(), expat, GEN, 365)} & event_ids


def test_one_time_rules_reach_the_queue_once_with_the_generation_date(catalog):
    """The M2 observation: the two PSE/PMSE obligations a foreign platform owes are proposed."""
    once = [p for p in propose(catalog.values(), PLATFORM, GEN, 90) if p.period_key == "once"]
    assert [(p.rule_id, p.due_date) for p in once] == [
        ("pmse_vat_assessment", GEN),
        ("pse_registration", GEN),
    ]
    for proposal in once:  # the rule's own reason (M4 gave pmse one), then the M2 note
        rule = catalog[proposal.rule_id]
        assert rule.due.fixed_date is None
        expected = ONE_TIME_REVIEW_NOTE
        if rule.needs_review_reason:
            expected = f"{rule.needs_review_reason}; {ONE_TIME_REVIEW_NOTE}"
        assert proposal.needs_review_reason == expected
    registered = replace(PLATFORM, pse_registered=True, pmse_vat_appointed=True)
    assert not [p for p in propose(catalog.values(), registered, GEN, 90) if p.period_key == "once"]


def test_halal_certification_reaches_a_pt_pma_queue_on_its_statutory_date(catalog):
    """The catalog states the UMK deadline of PP 42/2024 art. 160(2) as amended by PP 40/2026.

    PP 40/2026 moved it from 17 October 2026 to 17 October 2028. This proposal is the one case
    where a one_time due date is a real deadline: the generation-date note must NOT be added, and
    the rule's own sector caveat must survive alone.
    """
    rule = catalog["halal_certification"]
    assert rule.due.fixed_date == date(2028, 10, 17)
    [once] = propose([rule], PMA, GEN, 30)
    assert (once.rule_id, once.period_key) == ("halal_certification", "once")
    assert once.due_date == date(2028, 10, 17)
    assert once.needs_review_reason == rule.needs_review_reason
    assert ONE_TIME_REVIEW_NOTE not in (once.needs_review_reason or "")


def test_halal_certification_is_not_already_passed_after_october_2026(catalog):
    """With the superseded date a new client got the generation date and an "already passed" note."""
    [once] = propose([catalog["halal_certification"]], PMA, date(2026, 12, 15), 30)
    assert once.due_date == date(2028, 10, 17)
    assert "already passed" not in (once.needs_review_reason or "")


def test_the_one_time_note_appends_to_the_rules_own_reason():
    [once] = propose([_one_time(reason="sector is not a profile attribute")], PMA, GEN, 0)
    assert (once.period_key, once.due_date) == ("once", GEN)
    assert once.needs_review_reason == f"sector is not a profile attribute; {ONE_TIME_REVIEW_NOTE}"


def test_a_one_time_proposal_is_identical_whatever_the_horizon(catalog):
    """period_key "once" is the idempotence key: same tuple, so UNIQUE blocks the second row."""
    short = [p for p in propose(catalog.values(), PLATFORM, GEN, 1) if p.period_key == "once"]
    long = [p for p in propose(catalog.values(), PLATFORM, GEN, 400) if p.period_key == "once"]
    assert short == long
    assert len(short) == 2


def test_a_fixed_date_at_or_after_the_generation_date_becomes_the_due_date():
    rule = _one_time(fixed_date=date(2026, 10, 17), reason="sector not modelled")
    [once] = propose([rule], PMA, GEN, 1)
    assert (once.due_date, once.needs_review_reason) == (date(2026, 10, 17), "sector not modelled")
    [same_day] = propose([_one_time(fixed_date=GEN)], PMA, GEN, 1)
    assert (same_day.due_date, same_day.needs_review_reason) == (GEN, None)


def test_a_fixed_date_already_past_keeps_the_obligation_and_says_it_passed():
    """A missed statutory deadline is the one the reviewer most needs to see, not one to drop."""
    [once] = propose([_one_time(fixed_date=date(2026, 8, 31), reason="sector")], PMA, GEN, 1)
    assert once.due_date == GEN
    assert once.needs_review_reason == "sector; fixed statutory date 2026-08-31 already passed"


def test_load_catalog_accepts_a_fixed_date_on_a_one_time_rule(tmp_path):
    bare = "{frequency: one_time, months_after_period_end: 0, roll: none}"
    dated = bare[:-1] + ", fixed_date: 2026-10-17}"
    quoted = bare[:-1] + ', fixed_date: "2026-10-17"}'
    assert load_catalog(_rule_file(tmp_path, bare, True))[0].due.fixed_date is None
    assert load_catalog(_rule_file(tmp_path, dated, True))[0].due.fixed_date == date(2026, 10, 17)
    assert load_catalog(_rule_file(tmp_path, quoted, True))[0].due.fixed_date == date(2026, 10, 17)


@pytest.mark.parametrize(
    ("due", "trigger"),
    [
        ("{frequency: monthly, day: 10, months_after_period_end: 1, roll: none, fixed_date: 2026-10-17}", False),
        ("{frequency: annual, day: 31, months_after_period_end: 4, roll: none, fixed_date: 2026-10-17}", False),
        ("{frequency: event, months_after_period_end: 0, roll: none, fixed_date: 2026-10-17}", True),
    ],
)  # fmt: skip
def test_load_catalog_rejects_a_fixed_date_on_a_rule_that_would_never_read_it(
    tmp_path, due, trigger
):
    with pytest.raises(CatalogError, match="fixed_date is only for one_time rules"):
        load_catalog(_rule_file(tmp_path, due, trigger))


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("17-10-2026", "fixed_date must be YYYY-MM-DD"),
        ("20261017", "fixed_date must be YYYY-MM-DD"),
        ("2026-10", "fixed_date must be YYYY-MM-DD"),
        ("2026-02-30", "impossible fixed_date"),
    ],
)
def test_load_catalog_rejects_a_malformed_fixed_date(tmp_path, raw, message):
    due = f'{{frequency: one_time, months_after_period_end: 0, roll: none, fixed_date: "{raw}"}}'
    with pytest.raises(CatalogError, match=message):
        load_catalog(_rule_file(tmp_path, due, True))


def test_propose_is_sorted_and_carries_review_reasons(catalog):
    proposed = propose(catalog.values(), PMA, date(2026, 9, 11), 90)
    assert proposed == sorted(proposed, key=lambda p: (p.due_date, p.rule_id, p.period_key))
    scheduled = [p for p in proposed if p.period_key != "once"]  # the horizon never gates a "once"
    assert scheduled
    assert all(date(2026, 9, 11) <= p.due_date < date(2026, 12, 10) for p in scheduled)
    assert ("pph25_installment", "2026-10", date(2026, 11, 16)) in {
        (p.rule_id, p.period_key, p.due_date) for p in proposed
    }
    for p in proposed:
        if catalog[p.rule_id].due.frequency == "one_time":
            continue  # a "once" proposal carries the M2 note too; pinned by its own tests above
        assert p.needs_review_reason == catalog[p.rule_id].needs_review_reason


# -- profile mapping -------------------------------------------------------------------------


def test_profile_from_rows_maps_pt_pma_and_custom_fields():
    company = {
        "company_type": "PT PMA",
        "custom_fields": {
            "employee_count": "5",
            "pkp": "yes",
            "fiscal_year_end": "03-31",
            "annual_turnover_idr": 1200,
        },
    }
    profile = profile_from_rows({"id": 1}, company)
    assert profile == ClientProfile(
        company_type="PT_PMA",
        has_employees=True,
        employee_count=5,
        pkp=True,
        annual_turnover_idr=1200,
        fiscal_year_end="03-31",
    )


@pytest.mark.parametrize(
    ("company_type", "expected"),
    [
        ("PT Perorangan", "PT_PMDN"),
        ("pt", "PT_PMDN"),
        ("CV", "CV"),
        ("PMA", "PT_PMA"),
        (" pma ", "PT_PMA"),
        ("Yayasan", "OTHER"),
        (None, "OTHER"),
    ],
)
def test_profile_from_rows_missing_custom_fields_gives_defaults(company_type, expected):
    profile = profile_from_rows(None, {"company_type": company_type})
    assert profile == ClientProfile(company_type=expected)


@pytest.mark.parametrize("raw", ["\u00b2", "\u00bd", "12x", " ", "-3"])
def test_int_attributes_drop_a_non_decimal_string_instead_of_raising(raw):
    """isdigit() accepts "\u00b2" but int("\u00b2") raises: that ValueError reached the API as a 500."""
    company = {"company_type": "PT PMA", "custom_fields": {"employee_count": raw}}
    assert profile_from_rows(None, company) == ClientProfile(company_type="PT_PMA")


def test_profile_from_rows_reads_json_text_and_drops_malformed_values():
    company = {
        "company_type": "PT PMA",
        "custom_fields": '{"pkp": "maybe", "fiscal_year_end": "13-40", "employee_count": -3}',
    }
    assert profile_from_rows({}, company) == ClientProfile(company_type="PT_PMA")


def test_profile_from_rows_foreign_platform_only_by_flag():
    flagged = {"company_type": "Foreign company", "custom_fields": {"is_foreign_platform": True}}
    assert profile_from_rows(None, flagged).company_type == "FOREIGN_PLATFORM"
    assert profile_from_rows(None, {"company_type": "Foreign company"}).company_type == "OTHER"
    assert profile_from_rows(None, {**flagged, "company_type": "PT PMA"}).company_type == "PT_PMA"


@pytest.mark.parametrize("raw", ["PT. PMA", "PT PMA (Persero)", " pt  pma "])
def test_profile_from_rows_normalises_company_type_spelling(raw):
    assert profile_from_rows(None, {"company_type": raw}).company_type == "PT_PMA"


def test_leap_day_fiscal_year_end_is_kept():
    company = {"company_type": "CV", "custom_fields": {"fiscal_year_end": "02-29"}}
    assert profile_from_rows(None, company).fiscal_year_end == "02-29"


def test_profile_from_rows_survives_unhashable_values():
    company = {"company_type": "PT PMA", "custom_fields": {"investment_stage": [], "pkp": {}}}
    assert profile_from_rows(None, company) == ClientProfile(company_type="PT_PMA")


# --------------------------------------------------------------------------- #
# company_type precedence and the provenance profile_inputs reports (PR M3):
# compliance_company_type is written by PATCH /profile/{client_id} and must win
# over the companies.company_type string, which is what lets a reviewer fix a
# company the string mapping reads as OTHER.
# --------------------------------------------------------------------------- #
def test_compliance_company_type_wins_over_an_unrecognised_company_type_string():
    company = {
        "company_type": "Yayasan Something Unrecognised",
        "custom_fields": {"compliance_company_type": "pt_pma"},
    }
    inputs = profile_inputs(None, company)
    assert inputs.profile.company_type == "PT_PMA"
    assert "compliance_company_type" in inputs.present_keys
    assert "company_type" not in inputs.missing_attributes


def test_compliance_company_type_wins_over_a_recognised_company_type_string_too():
    company = {"company_type": "PT PMA", "custom_fields": {"compliance_company_type": "CV"}}
    assert profile_from_rows(None, company).company_type == "CV"


@pytest.mark.parametrize("bad", ["PT_XYZ", "", None, 7, ["PT_PMA"], {}])
def test_invalid_compliance_company_type_falls_back_to_the_string_mapping(bad):
    company = {"company_type": "PT PMA", "custom_fields": {"compliance_company_type": bad}}
    assert profile_from_rows(None, company).company_type == "PT_PMA"


def test_profile_inputs_reports_present_keys_and_missing_attributes():
    company = {"company_type": "PT PMA", "custom_fields": {"pkp": "yes", "employee_count": 3}}
    inputs = profile_inputs({"id": 1}, company)
    assert set(inputs.present_keys) == {"pkp", "employee_count"}
    assert "has_employees" not in inputs.missing_attributes  # derived from employee_count > 0
    assert {"pse_registered", "annual_turnover_idr", "investment_stage"} <= set(
        inputs.missing_attributes
    )
    assert "company_type" not in inputs.missing_attributes  # the string mapped to PT_PMA


def test_profile_inputs_lists_company_type_as_missing_when_it_defaulted_to_other():
    inputs = profile_inputs(None, {"company_type": "Koperasi"})
    assert inputs.profile.company_type == "OTHER"
    assert "company_type" in inputs.missing_attributes
    assert inputs.present_keys == ()


def test_profile_inputs_of_a_bare_client_has_every_attribute_missing():
    inputs = profile_inputs(None, None)
    assert set(inputs.missing_attributes) == set(ATTRIBUTES)
    assert inputs.present_keys == ()


def test_profile_inputs_counts_the_foreign_platform_flag_as_a_present_key():
    company = {"company_type": "Foreign co", "custom_fields": {"is_foreign_platform": True}}
    inputs = profile_inputs(None, company)
    assert inputs.profile.company_type == "FOREIGN_PLATFORM"
    assert inputs.present_keys == ("is_foreign_platform",)
    assert "company_type" not in inputs.missing_attributes


@pytest.mark.parametrize(
    "rule_id", ["marketplace_withholding_pmk37", "spt_masa_pph23_26", "halal_certification"]
)
def test_unknown_legal_form_still_gets_free_text_superset_rules(catalog, rule_id):
    assert applies(catalog[rule_id], ClientProfile(company_type="OTHER"))


def test_profile_rejects_unknown_company_type_and_bad_fiscal_year_end():
    with pytest.raises(ValueError):
        ClientProfile(company_type="PT PMA")
    with pytest.raises(ValueError):
        ClientProfile(company_type="PT_PMA", fiscal_year_end="31-12")


# -- repository (mock pool) ------------------------------------------------------------------


async def test_upsert_proposals_is_idempotent_and_never_resets_reviewed_rows(mock_db_pool, catalog):
    pool, conn = mock_db_pool
    conn.fetch.side_effect = [[{"id": 1}, {"id": 2}], []]
    proposals = propose(catalog.values(), PMA, date(2026, 9, 11), 90)[:2]
    repo = ObligationsRepository(pool)
    assert await repo.upsert_proposals(7, proposals) == 2
    assert await repo.upsert_proposals(7, proposals) == 0
    sql, client_id, rule_ids, *_ = conn.fetch.call_args.args
    assert "ON CONFLICT (client_id, rule_id, period_key) DO NOTHING" in sql
    assert "DO UPDATE" not in sql
    assert (client_id, rule_ids) == (7, [p.rule_id for p in proposals])


async def test_a_re_run_inserts_no_one_time_row_for_the_same_client(mock_db_pool, catalog):
    """ON CONFLICT DO NOTHING plus the stable "once" key: the second run writes nothing."""
    pool, conn = mock_db_pool
    first = propose(catalog.values(), PLATFORM, GEN, 90)
    # A day later the undated one_time proposals carry a DIFFERENT due_date (the new generation
    # date) and the same "once" key, which is the half of idempotence the engine owns: the key the
    # UNIQUE constraint matches on cannot drift with the clock. The constraint itself is pinned by
    # test_migration_309_shape_and_rollback (the DDL) and exercised end to end by the router's
    # test_generate_persists_and_is_idempotent; no live database is reachable from this suite.
    later = propose(catalog.values(), PLATFORM, date(2026, 9, 12), 90)
    assert [p.period_key for p in later] == [p.period_key for p in first]
    assert [p.due_date for p in later] != [p.due_date for p in first]
    conn.fetch.side_effect = [[{"id": n} for n in range(len(first))], []]
    repo = ObligationsRepository(pool)
    assert await repo.upsert_proposals(7, first) == len(first)
    assert await repo.upsert_proposals(7, later) == 0
    sql, client_id, rule_ids, period_keys, due_dates_arg, _reasons = conn.fetch.call_args.args
    assert "ON CONFLICT (client_id, rule_id, period_key) DO NOTHING" in sql
    assert (client_id, period_keys.count("once")) == (7, 2)
    assert {r for r, k in zip(rule_ids, period_keys, strict=True) if k == "once"} == {
        "pse_registration",
        "pmse_vat_assessment",
    }
    assert all(d >= GEN for d in due_dates_arg)


async def test_upsert_with_no_proposals_skips_the_database(mock_db_pool):
    pool, conn = mock_db_pool
    assert await ObligationsRepository(pool).upsert_proposals(7, []) == 0
    conn.fetch.assert_not_awaited()


@pytest.mark.parametrize("status", ["proposed", "alerted", "done", "bogus"])
async def test_set_status_allows_only_approve_or_reject(mock_db_pool, status):
    pool, conn = mock_db_pool
    with pytest.raises(ValueError):
        await ObligationsRepository(pool).set_status(1, status, "reviewer@example.com")
    conn.fetchrow.assert_not_awaited()


async def test_set_status_updates_only_proposed_rows(mock_db_pool):
    pool, conn = mock_db_pool
    repo = ObligationsRepository(pool)
    assert await repo.set_status(1, "approved", "Reviewer@Example.com") is None
    sql, *args = conn.fetchrow.call_args.args
    assert "WHERE id = $1 AND status = 'proposed'" in sql
    assert args == [1, "approved", "reviewer@example.com", None]
    with pytest.raises(ValueError):
        await repo.set_status(1, "rejected", "  ")


async def test_set_status_returns_the_reviewed_row(mock_db_pool):
    pool, conn = mock_db_pool
    record = {
        "id": 1, "client_id": 7, "rule_id": "spt_masa_ppn", "period_key": "2026-09", "due_date": date(2026, 11, 2),
        "status": "rejected", "needs_review_reason": None, "reviewer_email": "reviewer@example.com",
        "reviewed_at": None, "review_note": "not pkp", "alert_id": None, "created_at": None, "updated_at": None,
    }  # fmt: skip
    conn.fetchrow.return_value = record
    row = await ObligationsRepository(pool).set_status(
        1, "rejected", "reviewer@example.com", "not pkp"
    )
    assert (row.status, row.review_note, row.client_id) == ("rejected", "not pkp", 7)


async def test_list_by_status_validates_and_clamps(mock_db_pool):
    pool, conn = mock_db_pool
    repo = ObligationsRepository(pool)
    with pytest.raises(ValueError):
        await repo.list_by_status("pending")
    assert await repo.list_by_status("proposed", limit=10_000, offset=-5) == []
    assert conn.fetch.call_args.args[1:] == ("proposed", MAX_PAGE, 0)


# -- migration -------------------------------------------------------------------------------


@pytest.mark.skipif(not MIGRATION.exists(), reason="migration 309 not present yet")
def test_migration_309_shape_and_rollback():
    forward, rollback = split_migration_sql(MIGRATION.read_text())
    assert "REFERENCES clients(id) ON DELETE CASCADE" in forward
    assert "UNIQUE (client_id, rule_id, period_key)" in forward
    assert "'proposed','approved','rejected','alerted','done'" in forward
    assert "alert_id            TEXT" in forward
    # Not just presence: pin the two types upsert_proposals()/set_status() rely
    # on structurally. Council finding (kimi-code/k3): a name-only check would
    # pass a `status TEXT NOT NULL` with no default (breaks the upsert, which
    # never writes status) or a `due_date TEXT` (breaks the `$4::date[]` unnest).
    assert "status              TEXT NOT NULL DEFAULT 'proposed'" in forward
    assert "due_date            DATE NOT NULL" in forward
    # Rollback is prose, not literal DDL: the client guardrail blocks writing
    # DROP TABLE/DELETE FROM/etc. into any .sql file, even inside a comment
    # (same convention as 270_wa_broker_jobs.sql) -- it states the inverse in
    # words instead of shipping an unexecutable/blocked statement.
    assert rollback is not None
    assert "client_obligations" in rollback
    assert "guardrail" in rollback.lower()


@pytest.mark.skipif(not MIGRATION.exists(), reason="migration 309 not present yet")
def test_migration_309_covers_every_repository_column():
    """Every ObligationRow field (every column the repository SELECTs, INSERTs or
    UPDATEs) must be declared in the migration DDL -- parsed from the SQL text,
    no database required."""
    forward, _ = split_migration_sql(MIGRATION.read_text())
    start = forward.index("CREATE TABLE IF NOT EXISTS client_obligations")
    create_stmt = forward[start : forward.index(");", start) + 1]
    # Strip /* ... */ block comments first (council finding, codex-gpt-5.6-sol):
    # without this, a column commented out of the real DDL inside a block
    # comment would still count as "declared" by the bare regex below.
    create_stmt = re.sub(r"/\*.*?\*/", "", create_stmt, flags=re.DOTALL)
    declared = set(re.findall(r"^ {4}(?!CONSTRAINT\b)(\w+) +\S", create_stmt, re.MULTILINE))
    expected = {f.name for f in dataclass_fields(ObligationRow)}
    missing = expected - declared
    assert not missing, f"migration is missing columns ObligationRow reads: {sorted(missing)}"


def test_a_pma_typed_company_is_known_to_the_engine():
    inputs = profile_inputs(None, {"company_type": "PMA"})
    assert inputs.profile.company_type == "PT_PMA"
    assert "company_type" not in inputs.missing_attributes


_YEAR_ENDS = ("12-31", "03-31", "06-30")
_KEYS_PER_RULE = {"monthly": 36, "quarterly": 12, "annual": 3}


def test_due_date_for_equals_due_dates_for_every_scheduled_rule_and_key(catalog):
    start = date(2025, 1, 1)
    days = (date(2031, 1, 1) - start).days
    scheduled = [r for r in catalog.values() if r.due.frequency in _KEYS_PER_RULE]
    assert scheduled
    for rule in scheduled:
        for fye in _YEAR_ENDS:
            profile = ClientProfile("PT_PMA", fiscal_year_end=fye)
            keys = {
                key: due
                for key, due in due_dates(rule, profile, start, days)
                if 2026 <= int(key.removeprefix("FY")[:4]) <= 2028
            }
            assert len(keys) == _KEYS_PER_RULE[rule.due.frequency], (rule.id, fye)
            for key, due in keys.items():
                assert due_date_for(rule, key, fye) == due, (rule.id, fye, key)


def test_due_date_for_refuses_what_it_cannot_date(catalog):
    monthly, annual = catalog["pph21_payment"], catalog["spt_tahunan_badan"]
    for rule in (catalog["pse_registration"], catalog["pse_data_update"]):  # one_time, event
        with pytest.raises(ValueError):
            due_date_for(rule, "2026-11")
    for key in ("", "2026", "2026-13", "2026-00", "FY26", "2026-Q5", "2026-11x", "x2026-11"):
        with pytest.raises(ValueError):
            due_date_for(monthly, key)
    with pytest.raises(ValueError):
        due_date_for(annual, "2026-11")  # a month key on an annual rule
    with pytest.raises(ValueError):
        due_date_for(monthly, "2026-Q3")  # a quarter key on a monthly rule
    with pytest.raises(ValueError):
        due_date_for(monthly, "2026-11", "13-45")  # a bad year end
    with pytest.raises(ValueError):
        due_date_for(monthly, "2026-11", "")


def test_due_date_for_pinned_examples(catalog):
    # 31 January 2027 is a Sunday
    assert due_date_for(catalog["spt_masa_ppn"], "2026-12") == date(2027, 2, 1)
    assert due_date_for(catalog["lkpm_quarterly"], "2026-Q3") == date(2026, 10, 15)
    assert due_date_for(catalog["pph21_payment"], "2026-12") == date(2027, 1, 15)


def test_due_date_for_a_rolling_2028_date_carries_the_holiday_note(catalog):
    rule = catalog["spt_masa_pph21"]
    due = due_date_for(rule, "2027-12")
    assert due.year == 2028
    assert _review_reason(rule, due) == "holiday calendar for 2028 not loaded"
