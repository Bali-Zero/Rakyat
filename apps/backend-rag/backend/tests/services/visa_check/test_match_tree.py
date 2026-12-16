"""Unit tests for the Visa Match decision tree.

Covers every branch, the ranked-result shape, and backwards-compat
property accessors used by the router.
"""

from __future__ import annotations

import pytest

from backend.services.visa_check import match_tree
from backend.services.visa_check.catalogue import VISA_META, VisaType
from backend.services.visa_check.match_tree import (
    BudgetBand,
    MatchResult,
    Purpose,
    RankedVisa,
    WorkActivity,
    recommend_visa,
)


def _call(
    *,
    purpose: Purpose,
    duration_months: int = 6,
    budget_band: BudgetBand = BudgetBand.MID_50_500M,
    nationality: str = "USA",
) -> MatchResult:
    return recommend_visa(
        nationality=nationality,
        purpose=purpose,
        duration_months=duration_months,
        budget_band=budget_band,
    )


class TestRankedShape:
    def test_ranking_is_list_of_rankedvisa(self):
        r = _call(purpose=Purpose.LONG_TOURISM, duration_months=1)
        assert isinstance(r.ranking, list)
        for item in r.ranking:
            assert isinstance(item, RankedVisa)

    def test_ranking_sorted_by_score_desc(self):
        r = _call(purpose=Purpose.WORK_REMOTE, budget_band=BudgetBand.MID_50_500M)
        scores = [rv.score for rv in r.ranking]
        assert scores == sorted(scores, reverse=True)

    def test_every_ranked_visa_is_in_visa_meta(self):
        for purpose in Purpose:
            if purpose == Purpose.OTHER:
                continue
            for band in BudgetBand:
                r = _call(purpose=purpose, duration_months=6, budget_band=band)
                for rv in r.ranking:
                    assert rv.visa in VISA_META, f"{rv.visa} not in VISA_META"

    def test_scores_in_unit_range(self):
        r = _call(purpose=Purpose.INVESTOR, budget_band=BudgetBand.OVER_500M)
        for rv in r.ranking:
            assert 0.0 <= rv.score <= 1.0


class TestBackwardsCompatProperties:
    def test_recommended_visa_is_ranking_zero(self):
        r = _call(purpose=Purpose.LONG_TOURISM, duration_months=1)
        if r.ranking:
            assert r.recommended_visa == r.ranking[0].visa
        else:
            assert r.recommended_visa is None

    def test_alternatives_is_ranking_tail(self):
        r = _call(purpose=Purpose.INVESTOR, budget_band=BudgetBand.OVER_500M)
        expected = [rv.visa for rv in r.ranking[1:]]
        assert r.alternatives == expected

    def test_reason_is_ranking_zero_reason(self):
        r = _call(purpose=Purpose.LONG_TOURISM, duration_months=1)
        if r.ranking:
            assert r.reason == r.ranking[0].reason


class TestOther:
    def test_other_always_refers(self):
        r = _call(purpose=Purpose.OTHER)
        assert r.recommended_visa is None
        assert r.referral_mode is True
        assert r.ranking == []
        assert "WhatsApp" in r.reason


class TestLongTourism:
    def test_short_trip_is_B1(self):
        r = _call(purpose=Purpose.LONG_TOURISM, duration_months=1)
        assert r.recommended_visa is VisaType.B1
        assert r.referral_mode is False

    def test_medium_trip_stays_within_tourism_set(self):
        r = _call(purpose=Purpose.LONG_TOURISM, duration_months=5)
        # Must pick a C-series or referral — never B211A (it's gone).
        allowed = {VisaType.C1, VisaType.C2, VisaType.C6, None}
        assert r.recommended_visa in allowed

    def test_too_long_tourism_refers(self):
        r = _call(purpose=Purpose.LONG_TOURISM, duration_months=10)
        assert r.recommended_visa is None
        assert r.referral_mode is True


class TestWorkRemote:
    def test_under_budget_still_lists_e33g_ranked_lower(self):
        # Owner decision (Q7, option B): E33G is never excluded for budget; the real
        # condition is the applicant's income. Below the band it stays listed, scored lower.
        r = _call(purpose=Purpose.WORK_REMOTE, budget_band=BudgetBand.UNDER_50M)
        assert r.referral_mode is False
        assert [rv.visa for rv in r.ranking] == [VisaType.E33G]
        assert r.recommended_visa is VisaType.E33G
        assert not {rv.visa for rv in r.ranking} & {VisaType.C1, VisaType.C2, VisaType.D2}
        mid = _call(purpose=Purpose.WORK_REMOTE, budget_band=BudgetBand.MID_50_500M)
        assert r.ranking[0].score < mid.ranking[0].score
        assert "50,000,000" not in r.reason
        assert "50M" not in r.reason
        assert "requires" not in r.reason.lower()
        assert "budget" not in r.reason.lower()
        assert "USD 60,000 a year" in r.reason

    def test_under_budget_e33g_never_excluded_in_any_duration(self):
        for months in (1, 6, 12, 24, 36):
            r = _call(
                purpose=Purpose.WORK_REMOTE,
                duration_months=months,
                budget_band=BudgetBand.UNDER_50M,
            )
            assert VisaType.E33G in [rv.visa for rv in r.ranking], months

    def test_budget_never_excludes_ranks_below_budget_fitting_options(self, monkeypatch):
        # Shared mechanism: a flagged visa below its boundary stays in the list but sorts
        # after a visa that fits the budget (same purpose, same duration).
        from dataclasses import replace

        real = match_tree._get_visa_meta()
        template = real[VisaType.E33G]
        stub = {
            VisaType.E33G: template,
            VisaType.D12: replace(
                template,
                min_budget_idr=None,
                budget_never_excludes=False,
                fit_tags=frozenset(),
            ),
        }
        monkeypatch.setattr(match_tree, "_get_visa_meta", lambda: stub)
        r = _call(purpose=Purpose.WORK_REMOTE, budget_band=BudgetBand.UNDER_50M)
        assert [rv.visa for rv in r.ranking] == [VisaType.D12, VisaType.E33G]

    def test_other_visas_budget_exclusion_is_unchanged(self):
        for vt, meta in VISA_META.items():
            if vt is VisaType.E33G:
                continue
            for band in BudgetBand:
                legacy = meta.min_budget_idr is not None and not match_tree._budget_fits(
                    meta, band
                )
                assert match_tree._budget_excludes(meta, band) is legacy, (vt, band)

    def test_only_e33g_carries_budget_never_excludes(self):
        flagged = {vt for vt, m in VISA_META.items() if m.budget_never_excludes}
        assert flagged == {VisaType.E33G}

    def test_mid_budget_is_E33G(self):
        r = _call(purpose=Purpose.WORK_REMOTE, budget_band=BudgetBand.MID_50_500M)
        assert r.recommended_visa is VisaType.E33G

    def test_high_budget_is_E33G(self):
        r = _call(purpose=Purpose.WORK_REMOTE, budget_band=BudgetBand.OVER_500M)
        assert r.recommended_visa is VisaType.E33G

    def test_mid_budget_thirty_six_month_plan_is_e33g(self):
        r = _call(
            purpose=Purpose.WORK_REMOTE,
            duration_months=36,
            budget_band=BudgetBand.MID_50_500M,
        )
        assert r.recommended_visa is VisaType.E33G
        assert "Covers 2190 days total." in r.reason

    def test_impresariat_never_offered_from_generic_work_remote(self):
        for band in BudgetBand:
            r = _call(purpose=Purpose.WORK_REMOTE, budget_band=band)
            assert VisaType.E23_FREELANCE not in [rv.visa for rv in r.ranking]

    def test_mid_budget_e33g_reason_states_annual_income_not_savings(self):
        r = _call(purpose=Purpose.WORK_REMOTE, budget_band=BudgetBand.MID_50_500M)
        e33g = next((rv for rv in r.ranking if rv.visa == VisaType.E33G), None)
        assert e33g is not None
        assert "USD 60,000 a year" in e33g.reason
        assert "salary or income" in e33g.reason
        assert "savings" not in e33g.reason.lower()
        assert "IDR 50" not in e33g.reason
        assert "requires" not in e33g.reason.lower()
        assert r.reason == e33g.reason

    def test_mid_budget_e33g_steps_state_annual_income_not_balance(self):
        r = _call(purpose=Purpose.WORK_REMOTE, budget_band=BudgetBand.MID_50_500M)
        assert r.recommended_visa is VisaType.E33G
        assert any("USD 60,000 a year" in s for s in r.pre_arrival_steps)
        for step in r.pre_arrival_steps:
            lowered = step.lower()
            assert "balance" not in lowered
            assert "savings" not in lowered

    def test_over_budget_e33g_steps_state_annual_income_not_balance(self):
        r = _call(purpose=Purpose.WORK_REMOTE, budget_band=BudgetBand.OVER_500M)
        assert r.recommended_visa is VisaType.E33G
        assert any("USD 60,000 a year" in s for s in r.pre_arrival_steps)
        for step in r.pre_arrival_steps:
            lowered = step.lower()
            assert "balance" not in lowered
            assert "savings" not in lowered


class TestInvestor:
    def test_high_budget_is_E28A(self):
        r = _call(purpose=Purpose.INVESTOR, budget_band=BudgetBand.OVER_500M)
        assert r.recommended_visa is VisaType.E28A

    def test_mid_budget_ranking_excludes_e33g(self):
        r = _call(purpose=Purpose.INVESTOR, budget_band=BudgetBand.MID_50_500M)
        visas = {rv.visa for rv in r.ranking}
        assert VisaType.E33G not in visas
        assert VisaType.D12 in visas or VisaType.E28A in visas

    def test_under_budget_refers(self):
        r = _call(purpose=Purpose.INVESTOR, budget_band=BudgetBand.UNDER_50M)
        assert r.recommended_visa is None
        assert r.referral_mode is True

    def test_under_budget_referral_names_no_visa_code_and_no_savings(self):
        r = _call(purpose=Purpose.INVESTOR, budget_band=BudgetBand.UNDER_50M)
        assert r.referral_mode is True
        lowered = r.reason.lower()
        assert "e33g" not in lowered
        assert "savings" not in lowered
        assert "whatsapp" in lowered


class TestSimpleBranches:
    def test_work_employee_is_E23(self):
        r = _call(purpose=Purpose.WORK_EMPLOYEE, duration_months=12)
        assert r.recommended_visa is VisaType.E23

    def test_work_employee_short_can_suggest_c18(self):
        r = _call(purpose=Purpose.WORK_EMPLOYEE, duration_months=3)
        assert r.recommended_visa in {VisaType.E23, VisaType.C18}

    def test_family_is_E31(self):
        assert _call(purpose=Purpose.FAMILY).recommended_visa is VisaType.E31

    def test_retirement_standard_is_E33F(self):
        r = _call(purpose=Purpose.RETIREMENT, budget_band=BudgetBand.MID_50_500M)
        assert r.recommended_visa is VisaType.E33F

    def test_retirement_high_budget_surfaces_E33E(self):
        r = _call(purpose=Purpose.RETIREMENT, budget_band=BudgetBand.OVER_500M)
        visas = {rv.visa for rv in r.ranking}
        assert VisaType.E33E in visas

    def test_student_is_E30A(self):
        assert _call(purpose=Purpose.STUDENT, duration_months=24).recommended_visa is VisaType.E30A

    def test_student_six_month_plan_sees_the_academic_internship_visa_first(self):
        # C22A is 180 + one 180-day extension (official sheet), so a 6-month plan fits it and the
        # rubric's overkill penalty hits E30A (730 days > 4 x 6 months); both stay in the ranking.
        r = _call(purpose=Purpose.STUDENT, duration_months=6)
        assert [rv.visa for rv in r.ranking] == [VisaType.C22A, VisaType.E30A]

    @pytest.mark.parametrize(
        ("months", "first"),
        [
            (1, VisaType.C22A),
            (2, VisaType.C22A),
            (6, VisaType.C22A),
            (12, VisaType.C22A),  # the sheet's own limit: 12 months in all
            (13, VisaType.E30A),
            (24, VisaType.E30A),
        ],
    )
    def test_student_c22a_first_up_to_its_twelve_month_limit_then_e30a(self, months, first):
        r = _call(purpose=Purpose.STUDENT, duration_months=months)
        assert r.ranking[0].visa is first
        assert {rv.visa for rv in r.ranking} == {VisaType.C22A, VisaType.E30A}

    def test_two_month_tourist_with_a_voa_passport_keeps_b1_c1_c2(self):
        # A longer-maximum-stay tie-break once pushed B1 out (C1, C2, C6); pin main's order.
        r = recommend_visa(
            nationality="DEU",
            purpose=Purpose.LONG_TOURISM,
            duration_months=2,
            budget_band=BudgetBand.MID_50_500M,
        )
        assert [rv.visa for rv in r.ranking] == [VisaType.B1, VisaType.C1, VisaType.C2]


class TestLongStayCoverage:
    """When no visa covers the planned stay, scores tie: prefer the longer cover."""

    @pytest.mark.parametrize("months", [25, 36, 60])
    def test_work_employee_multi_year_stay_recommends_e23(self, months):
        r = _call(purpose=Purpose.WORK_EMPLOYEE, duration_months=months)
        assert r.recommended_visa is VisaType.E23
        assert r.ranking[0].visa is VisaType.E23
        assert "Max stay 90 days" not in r.reason

    @pytest.mark.parametrize("months", [25, 36, 60])
    def test_student_multi_year_stay_recommends_e30a(self, months):
        r = _call(purpose=Purpose.STUDENT, duration_months=months)
        assert r.recommended_visa is VisaType.E30A
        assert r.ranking[0].visa is VisaType.E30A

    def test_twelve_month_stays_unchanged(self):
        work = _call(purpose=Purpose.WORK_EMPLOYEE, duration_months=12)
        assert work.ranking[0].visa is VisaType.E23
        student = _call(purpose=Purpose.STUDENT, duration_months=12)
        assert student.ranking[0].visa is VisaType.C22A  # fits the sheet's 12-month limit

    def test_tied_scores_order_by_covered_days_then_code(self):
        r = _call(purpose=Purpose.WORK_EMPLOYEE, duration_months=36)
        assert [rv.visa for rv in r.ranking] == [VisaType.E23, VisaType.C18]

    def test_long_tourism_nothing_fits_prefers_longest_stay(self):
        # recommend_visa refers a 12-month tourist plan, so rank directly.
        ranking = match_tree._rank_for_purpose(Purpose.LONG_TOURISM, 12, BudgetBand.MID_50_500M, 4)
        assert ranking[0].visa is not VisaType.B1

        def covered(visa):
            meta = VISA_META[visa]
            total = meta.duration_days + meta.extensions[0] * meta.extensions[1]
            return min(total, 12 * 30)

        for first, second in zip(ranking, ranking[1:], strict=False):
            if first.score == second.score:
                assert covered(first.visa) >= covered(second.visa)


class TestPreArrivalSteps:
    def test_all_branches_with_recommendation_return_steps(self):
        scenarios = [
            (Purpose.LONG_TOURISM, 1, BudgetBand.MID_50_500M),
            (Purpose.WORK_REMOTE, 12, BudgetBand.OVER_500M),
            (Purpose.INVESTOR, 24, BudgetBand.OVER_500M),
            (Purpose.WORK_EMPLOYEE, 12, BudgetBand.MID_50_500M),
            (Purpose.FAMILY, 12, BudgetBand.UNDER_50M),
            (Purpose.RETIREMENT, 12, BudgetBand.MID_50_500M),
            (Purpose.STUDENT, 12, BudgetBand.UNDER_50M),
        ]
        for purpose, months, band in scenarios:
            r = _call(purpose=purpose, duration_months=months, budget_band=band)
            if r.recommended_visa is not None:
                assert len(r.pre_arrival_steps) >= 3, (
                    f"{purpose} with {band.value} should produce pre-arrival steps"
                )

    def test_no_recommendation_asks_what_no_official_page_asks(self):
        # imigrasi.go.id, read on 2026-12-16: no visa page names accommodation, insurance, a helper, LinkedIn, a
        # notary, a joint household or an investment plan. Every page but the one of the visa on arrival (B1) asks a
        # bank statement of the last 3 months; all ask a recent colour photo and a passport.
        seen = set()
        for purpose in Purpose:
            for months in (1, 2, 6, 12, 24, 60):
                for band in BudgetBand:
                    r = _call(purpose=purpose, duration_months=months, budget_band=band)
                    if r.recommended_visa is None:
                        continue
                    seen.add(r.recommended_visa)
                    text = " | ".join(r.pre_arrival_steps).lower()
                    for word in (
                        "accommodation", "insurance", "helper", "linkedin", "notari", "household", "investment plan",
                    ):
                        assert word not in text, (r.recommended_visa, word)
                    assert "passport" in text and "photo" in text, (r.recommended_visa, text)
                    assert ("bank statement" in text) == (r.recommended_visa is not VisaType.B1), text
        assert len(seen) >= 7, seen

    def test_every_passport_step_asks_the_six_months_of_the_official_pages(self):
        # imigrasi.go.id, pages C7A, E23, E30A, E30B, E31A, E33E, E33F, E33G read on 2026-12-16: "a national
        # passport that is valid for at least 6 months before its expiry". No page asks for 18 months, and
        # none ties the passport to the length of the study programme.
        passport = [s for steps in match_tree._STEPS_BY_VISA.values() for s in steps if s.startswith("Passport valid")]
        assert len(passport) == len(match_tree._STEPS_BY_VISA)  # one passport line in each list
        for step in passport:
            assert "6 months" in step, step
            assert "18" not in step and "programme" not in step, step

    @pytest.mark.parametrize(
        "visa",
        [
            VisaType.E33G,
            VisaType.E23_FREELANCE,
            VisaType.E23,
            VisaType.E31,
            VisaType.E30A,
            VisaType.E33E,
            VisaType.E33F,
            VisaType.E28A,
            VisaType.E33,
            None,
        ],
    )
    def test_the_checklist_of_one_visa_names_the_passport_once(self, visa):
        passport = [s for s in match_tree._steps_for(visa) if "assport valid" in s]
        assert len(passport) == 1 and passport[0].startswith("Passport valid \u2265 6 months")


class TestCoverageSweep:
    """Every purpose × budget combination must produce either a ranking or a referral."""

    def test_all_combinations_terminate(self):
        for purpose in Purpose:
            for band in BudgetBand:
                for months in (1, 6, 12, 24):
                    r = _call(purpose=purpose, duration_months=months, budget_band=band)
                    assert r.ranking or r.referral_mode, (
                        f"purpose={purpose} months={months} band={band} produced empty+no-referral"
                    )


class TestPreArrivalStepsBelongToTheRecommendedVisa:
    """A visitor's checklist must contain their route's money, and no other's.

    Every caller presents this list as ONE visa's mandatory list: the frontend
    renders it as an ordered list under "Pre-arrival checklist"
    (app/visa/match/[hash]/page.tsx), and the funnel email introduces it as
    "make sure you have the <visa> essentials"
    (notifications/funnel_email/templates.py). A purpose-level list therefore
    cannot carry a product-level figure — RETIREMENT ranks E33E and E33F, and
    only E33E requires a deposit. Stating both in one checklist tells an E33F
    client to place USD 50,000 they do not need, and shows an E33E client "no
    deposit required" immediately above a deposit.
    """

    def _steps_for_recommendation(
        self, months: int, band: BudgetBand
    ) -> tuple[VisaType, list[str]]:
        r = _call(purpose=Purpose.RETIREMENT, duration_months=months, budget_band=band)
        assert r.recommended_visa is not None
        return r.recommended_visa, r.pre_arrival_steps

    def test_e33f_client_is_never_told_to_place_a_deposit(self):
        """The defect this class exists to prevent."""
        visa, steps = self._steps_for_recommendation(12, BudgetBand.MID_50_500M)
        assert visa is VisaType.E33F
        joined = " ".join(steps)
        assert "50,000" not in joined, f"E33F client was shown E33E's deposit: {steps!r}"

    def test_e33e_client_is_told_about_the_deposit(self):
        visa, steps = self._steps_for_recommendation(60, BudgetBand.OVER_500M)
        assert visa is VisaType.E33E
        deposit = [s for s in steps if "50,000" in s]
        assert len(deposit) == 1, f"expected exactly one deposit step, got {deposit!r}"
        line = deposit[0].lower()
        assert "bumn" in line or "state-owned" in line, (
            f"the deposit is stated without naming the qualifying bank type: {line!r}"
        )
        assert "any bank" not in line and "any indonesian bank" not in line

    def test_no_checklist_both_requires_and_waives_a_deposit(self):
        """The two lines are mutually exclusive; one list must never hold both."""
        for months, band in ((12, BudgetBand.MID_50_500M), (60, BudgetBand.OVER_500M)):
            _, steps = self._steps_for_recommendation(months, band)
            joined = " ".join(steps).lower()
            waives = "no deposit" in joined or "requires no deposit" in joined
            requires = "50,000" in joined
            assert not (waives and requires), (
                f"checklist both waives and requires a deposit: {steps!r}"
            )

    def test_both_routes_state_the_shared_income_requirement(self):
        """E33E and E33F DO share the USD 3,000/month bar — only the deposit differs."""
        for months, band in ((12, BudgetBand.MID_50_500M), (60, BudgetBand.OVER_500M)):
            _, steps = self._steps_for_recommendation(months, band)
            assert any("3,000" in s for s in steps), (
                f"the shared income requirement is missing: {steps!r}"
            )

    def test_superseded_income_figure_appears_in_no_format(self):
        """USD 1,500/month is the pre-2024 figure — a forbidden claim.

        Checked in every separator style the model might emit, not just the
        one this file happens to use.
        """
        for months, band in ((12, BudgetBand.MID_50_500M), (60, BudgetBand.OVER_500M)):
            _, steps = self._steps_for_recommendation(months, band)
            joined = " ".join(steps)
            for form in ("1,500", "1.500", "1 500", "1500"):
                assert form not in joined, f"superseded figure {form!r} in {steps!r}"

    def test_other_purposes_keep_their_steps_unchanged(self):
        """The per-visa layer must not disturb branches that never needed it."""
        for purpose in (
            Purpose.INVESTOR,
            Purpose.WORK_EMPLOYEE,
            Purpose.FAMILY,
            Purpose.STUDENT,
        ):
            # A 12-month student plan is C22A's, which has its own list; 24 months is E30A's.
            r = _call(purpose=purpose, duration_months=24 if purpose is Purpose.STUDENT else 12)
            if r.recommended_visa is not None:
                assert r.pre_arrival_steps == match_tree._steps_for(r.recommended_visa), (
                    f"{purpose} steps changed"
                )


class TestImpresariat:
    """E23-FREELANCE is the Impresariat product (owner ruling 2026-10-19)."""

    def _activity(self, activity, purpose=Purpose.WORK_REMOTE):
        return recommend_visa(
            nationality="GBR",
            purpose=purpose,
            duration_months=6,
            budget_band=BudgetBand.MID_50_500M,
            activity=activity,
        )

    def test_dj_or_tennis_coach_with_impresario_sponsor_matches_impresariat(self):
        for purpose in (Purpose.WORK_REMOTE, Purpose.WORK_EMPLOYEE):
            r = self._activity(WorkActivity.SEMI_INDEPENDENT_ARTS_SPORTS, purpose)
            assert r.recommended_visa is VisaType.E23_FREELANCE
            assert "Impresariat KITAS" in r.reason
            assert "impresario" in r.reason.lower()
            assert any("Bali Zero as impresario company" in s for s in r.pre_arrival_steps)
            assert any("RPTKA" in s for s in r.pre_arrival_steps)

    def test_checklist_has_no_invoicing_framing(self):
        r = self._activity(WorkActivity.SEMI_INDEPENDENT_ARTS_SPORTS)
        text = " ".join(r.pre_arrival_steps + [r.reason]).lower()
        assert "invoice" not in text
        assert "npwp" not in text

    def test_freelancer_invoicing_indonesian_clients_is_not_impresariat(self):
        r = self._activity(WorkActivity.FREELANCE_INDONESIAN_CLIENTS)
        assert r.recommended_visa is None
        assert r.referral_mode is True
        assert VisaType.E23_FREELANCE not in [rv.visa for rv in r.ranking]
        assert "Pasal 34(1)(b)" in r.reason
        assert "employment agreement required" in r.reason
        assert "not for freelancers" in r.reason

    def test_freelancer_with_foreign_clients_gets_no_work_recommendation(self):
        for purpose in (Purpose.WORK_REMOTE, Purpose.WORK_EMPLOYEE):
            r = self._activity(WorkActivity.FREELANCE_FOREIGN_CLIENTS, purpose)
            assert r.recommended_visa is None
            assert r.referral_mode is True
            assert r.ranking == []
            assert not {rv.visa for rv in r.ranking} & {
                VisaType.C1,
                VisaType.C2,
                VisaType.D2,
                VisaType.E23_FREELANCE,
            }
            assert "employed by a company established outside Indonesia" in r.reason

    def test_catalogue_labels(self):
        meta = VISA_META[VisaType.E23_FREELANCE]
        assert meta.name_en == "Impresariat KITAS (E23, 180 days, impresario-sponsored)"
        assert meta.name_id.startswith("KITAS Impresariat (E23, 180 hari")
        assert meta.duration_days == 180
        assert "freelance" not in (meta.name_en + meta.name_id).lower()

    def test_impresariat_max_stay_is_180_days_and_not_extendable(self):
        meta = VISA_META[VisaType.E23_FREELANCE]
        assert meta.duration_days == 180
        assert meta.extensions == (0, 0)
        assert "temporary rptka" in meta.notes.lower()
        assert "a further stay needs a new application" in meta.notes.lower()

    def test_twelve_month_plan_gets_honest_max_180_days_reason(self):
        r = recommend_visa(
            nationality="GBR",
            purpose=Purpose.WORK_REMOTE,
            duration_months=12,
            budget_band=BudgetBand.MID_50_500M,
            activity=WorkActivity.SEMI_INDEPENDENT_ARTS_SPORTS,
        )
        assert r.recommended_visa is VisaType.E23_FREELANCE
        assert "Max stay 180 days" in r.reason
        assert "12-month plan" in r.reason

    def test_yes_ranks_impresariat_first_with_usual_alternatives_behind(self):
        for purpose in (Purpose.WORK_REMOTE, Purpose.WORK_EMPLOYEE):
            r = self._activity(WorkActivity.SEMI_INDEPENDENT_ARTS_SPORTS, purpose)
            assert r.ranking[0].visa is VisaType.E23_FREELANCE
            assert [rv.visa for rv in r.ranking].count(VisaType.E23_FREELANCE) == 1

    def test_no_or_unanswered_never_returns_impresariat(self):
        for purpose in (Purpose.WORK_REMOTE, Purpose.WORK_EMPLOYEE):
            for band in BudgetBand:
                r = recommend_visa(
                    nationality="GBR", purpose=purpose, duration_months=6, budget_band=band
                )
                assert VisaType.E23_FREELANCE not in [rv.visa for rv in r.ranking]

    def test_yes_on_a_non_work_purpose_is_ignored(self):
        r = self._activity(WorkActivity.SEMI_INDEPENDENT_ARTS_SPORTS, Purpose.LONG_TOURISM)
        assert VisaType.E23_FREELANCE not in [rv.visa for rv in r.ranking]


class TestMatchRequestField:
    def test_field_is_optional_and_defaults_to_none(self):
        from backend.app.routers.visa_check import MatchRequest

        base = {
            "nationality": "gbr",
            "purpose": "work_remote",
            "duration_months": 6,
            "budget_band": "50m_500m",
        }
        assert MatchRequest(**base).semi_independent_arts_sports is None
        req = MatchRequest(**base, semi_independent_arts_sports=True)
        assert req.semi_independent_arts_sports is True


class TestNationalitySafetyAndNormativeFixes:
    """Adversarial regression coverage for P12, P16, P18, P19, P20, P21, P23."""

    def test_indonesian_citizen_id_and_idn_refer_without_foreigner_visa(self):
        for code in ("ID", "IDN", "id", "ID,US"):
            r = recommend_visa(
                nationality=code,
                purpose=Purpose.LONG_TOURISM,
                duration_months=3,
                budget_band=BudgetBand.UNDER_50M,
            )
            assert r.recommended_visa is None, f"{code} got {r.recommended_visa}"
            assert r.referral_mode is True
            assert "Indonesian citizens" in r.reason or "WNI" in r.reason
            assert "whatsapp" in r.reason.lower()

    def test_india_ind_and_in_are_not_mistaken_for_indonesia(self):
        for code in ("IN", "IND"):
            r = recommend_visa(
                nationality=code,
                purpose=Purpose.LONG_TOURISM,
                duration_months=1,
                budget_band=BudgetBand.UNDER_50M,
            )
            assert r.referral_mode is False
            assert r.recommended_visa is VisaType.B1

    def test_calling_visa_nationalities_refer_to_advisor_never_voa_or_evisa(self):
        calling_codes = ("AF", "AFG", "IL", "ISR", "KP", "PRK", "LR", "LBR", "NG", "NGA", "SO", "SOM")
        for code in calling_codes:
            for purpose in (Purpose.LONG_TOURISM, Purpose.WORK_EMPLOYEE, Purpose.INVESTOR):
                r = recommend_visa(
                    nationality=code,
                    purpose=purpose,
                    duration_months=1,
                    budget_band=BudgetBand.OVER_500M,
                )
                assert r.recommended_visa is None, f"{code}/{purpose} got {r.recommended_visa}"
                assert r.referral_mode is True
                assert r.ranking == []
                assert "Calling Visa" in r.reason
                assert "whatsapp" in r.reason.lower()

    def test_a_guinean_gets_the_same_answer_as_a_nigerian(self):
        """Guinea joined the calling visa list (decree M.HH-05.GR.01.06 Tahun 2023, seq-39)."""
        for guinea, nigeria, label in (
            ("GN", "NG", "Guinea (GIN)"),
            ("GIN", "NGA", "Guinea (GIN)"),
            ("Guinea", "Nigeria", "Guinea (GIN)"),
            ("Guinean", "Nigerian", "Guinea (GIN)"),
        ):
            for purpose in (Purpose.LONG_TOURISM, Purpose.WORK_EMPLOYEE, Purpose.INVESTOR):
                kwargs = {
                    "purpose": purpose,
                    "duration_months": 1,
                    "budget_band": BudgetBand.OVER_500M,
                }
                g = recommend_visa(nationality=guinea, **kwargs)
                n = recommend_visa(nationality=nigeria, **kwargs)
                assert g.recommended_visa is None and g.referral_mode is True
                assert g.ranking == [] and n.ranking == []
                assert (g.recommended_visa, g.referral_mode) == (n.recommended_visa, n.referral_mode)
                assert label in g.reason
                assert g.reason.replace(label, "X") == n.reason.replace("Nigeria (NGA)", "X")

    def test_the_other_guineas_and_papua_new_guinea_are_not_calling_visa(self):
        from backend.services.visa_check.match_tree import CALLING_VISA_ISO3

        assert {"GIN", "AFG", "ISR", "PRK", "LBR", "NGA", "SOM"} == set(CALLING_VISA_ISO3)
        for iso in ("GNB", "GNQ", "PNG"):
            assert iso not in CALLING_VISA_ISO3
        for code in ("GW", "GNB", "GQ", "GNQ", "PG", "PNG"):
            r = recommend_visa(
                nationality=code,
                purpose=Purpose.LONG_TOURISM,
                duration_months=1,
                budget_band=BudgetBand.OVER_500M,
            )
            assert "Calling Visa" not in (r.reason or ""), code

    def test_non_voa_nationality_pk_pak_excludes_b1_and_recommends_c1(self):
        for code in ("PK", "PAK", "BD", "BGD"):
            r = recommend_visa(
                nationality=code,
                purpose=Purpose.LONG_TOURISM,
                duration_months=1,
                budget_band=BudgetBand.UNDER_50M,
            )
            assert r.referral_mode is False
            assert VisaType.B1 not in {rv.visa for rv in r.ranking}
            assert r.recommended_visa is VisaType.C1

    def test_p12_software_engineer_6m_and_24m_recommends_e23_never_c7(self):
        for months in (6, 12, 24):
            r = recommend_visa(
                nationality="IND",
                purpose=Purpose.WORK_EMPLOYEE,
                duration_months=months,
                budget_band=BudgetBand.MID_50_500M,
            )
            assert r.recommended_visa is VisaType.E23
            ranked_visas = {rv.visa for rv in r.ranking}
            assert not (ranked_visas & {VisaType.C7, VisaType.C7A, VisaType.C7B})

    def test_p23_family_steps_ask_the_family_card_and_no_ktp(self):
        r = recommend_visa(
            nationality="AUS",
            purpose=Purpose.FAMILY,
            duration_months=24,
            budget_band=BudgetBand.UNDER_50M,
        )
        assert r.recommended_visa is VisaType.E31
        assert any("family card (Kartu Keluarga) of your Indonesian parent" in s for s in r.pre_arrival_steps)
        assert not any("KTP" in s or "passport copies" in s for s in r.pre_arrival_steps)
