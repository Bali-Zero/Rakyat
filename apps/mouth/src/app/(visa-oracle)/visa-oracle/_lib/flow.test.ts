import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { describe, expect, it } from "vitest";
import { CATEGORY_KEYS, getLane, QUESTIONS, type OracleFacts } from "./tree";
import { translate, type I18nKey } from "./i18n";
// The walk corpus' own default-answer convention, reused so a test that drives
// the interview forward answers exactly what the committed fixtures answer.
import { answerFor } from "../../../../../scripts/visa-oracle/generate-walk-corpus";
import {
  D12_MAX_STAY_DAYS,
  INTERVIEW_SNAPSHOT_SCHEMA_VERSION,
  RETIREMENT_MIN_AGE,
  ageYearsAt,
  computeNextNode,
  createInterviewSnapshot,
  flowReducer,
  followUpPrerequisitesMet,
  getCategoryQuestionIds,
  initialFlowState,
  restoreInterviewSnapshot,
  retirementAgeNoticeDate,
  shouldShowRetirementAgeNotice,
  type FlowState,
} from "./flow";

function reduce(
  state: FlowState,
  action: Parameters<typeof flowReducer>[1],
): FlowState {
  return flowReducer(state, action);
}

function expectQuestion(state: FlowState, questionId: string): void {
  expect(state.history[state.history.length - 1]).toEqual({
    kind: "question",
    questionId,
  });
}

describe("Slice A6-2 — declared conservative Not sure branches", () => {
  it("keeps the nine conservative branches separate from in_indonesia", () => {
    const conservative = Object.entries(QUESTIONS)
      .filter(([, question]) => question.notSure?.mode === "conservative")
      .map(([id]) => id)
      .sort();
    expect(conservative).toEqual([
      // Slice A6-bis.
      "diaspora_documents",
      "retirement_basis",
      // PR-M (owner ruling 2026-09-27): the E33F penjamin sibling maps a
      // "not sure" retiree to "no" — they are not ambiguous, they simply do
      // not have a penjamin yet.
      "retirement_penjamin_confirmed",
      "secondhome_deposit_usd",
      "secondhome_own_name",
      "secondhome_passive_income_usd",
      "secondhome_property_title",
      "secondhome_property_value_usd",
      "secondhome_state_bank",
      "study_admission_confirmed",
      "study_sponsor_confirmed",
    ]);
    expect(QUESTIONS.in_indonesia.notSure).toEqual({
      mode: "human-review",
      because: "direction-unproven",
    });
  });
});

describe("Slice A7-M — guardian consent follows a minor birth date", () => {
  const today = new Date("2026-09-22T12:00:00Z");

  function reachesBirthDate(): FlowState {
    let state = initialFlowState("en");
    state = reduce(state, { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "no", today);
    state = answer(state, "holds_stay_permit", "no", today);
    state = answer(state, "nationalities", "IT", today);
    return state;
  }

  it("asks guardian consent for a minor, then continues to category", () => {
    let state = reachesBirthDate();
    state = answer(state, "birth_date", "2015-01-01", today);
    expectQuestion(state, "guardian_consent");
    state = answer(state, "guardian_consent", "no", today);
    expectQuestion(state, "category");
  });

  it("treats the exact eighteenth birthday as an adult", () => {
    const state = answer(reachesBirthDate(), "birth_date", "2008-09-22", today);
    expectQuestion(state, "category");
  });
});

/** `today` is optional and defaults to undefined, so every existing caller is
 * unchanged. Pass it ONLY on a transition whose next node depends on a date
 * comparison — `shouldAskRenewalPaid` is the one that does. The reducer
 * forwards it to `computeNextNode` (flow.ts), so this is the clock the engine
 * actually READS; freezing anything else would leave the forward build on the
 * real wall clock, which is precisely how the two fixtures below went off. */
function answer(
  state: FlowState,
  questionId: string,
  value: string,
  today?: Date,
): FlowState {
  expectQuestion(state, questionId);
  return reduce(state, { type: "ANSWER", questionId, value, today });
}

/** The date the two date-sensitive tests below were WRITTEN on. Their fixture
 * `permit_expiry: "2026-09-01"` was picked as "8 days out" from here, so the
 * `renewal_paid` gate skipped and the chain reached `overstay_days`. Judged
 * against the real wall clock that stopped being true at 00:00 UTC on
 * 2026-09-02, and both went red with no code change behind them. The sibling
 * `renewal_paid gating` block never had this fault: its fixtures are
 * 2020-01-01 and 2099-01-01, far enough out on both sides that no clock
 * reaches them. Those tests are deliberately left alone. */
const PERMIT_STILL_CURRENT = new Date("2026-08-24T00:00:00Z");

function startOffshore(category?: string): FlowState {
  let state = initialFlowState("en");
  state = reduce(state, { type: "ADVANCE" });
  state = answer(state, "in_indonesia", "no");
  // Offshore now asks a single permit-status gate question before
  // converging (fixed 2026-08-24, D12 offshore-reachability P0, then
  // re-fixed same day after a funnel-cost review — see `computeNextNode`'s
  // `in_indonesia`/`holds_stay_permit` cases). "no" here converges
  // straight to `nationalities` with no further questions (the fact
  // resolves from this answer alone via `fact-mapper.ts`'s synthesized
  // `NO_STAY_PERMIT`) — preserved here to keep every downstream test's
  // original intent (none of them are about permit status). D19
  // (2026-09-16): `overstay_days` itself is no longer asked offshore at
  // all, so it is not answered here either — `flow.test.ts`'s dedicated
  // D19 describe block below covers that skip directly.
  state = answer(state, "holds_stay_permit", "no");
  state = answer(state, "nationalities", "IT");
  state = answer(state, "birth_date", "1990-02-03");
  if (category) state = answer(state, "category", category);
  return state;
}

describe("Family visit without a sponsor", () => {
  const visitor = {
    ...startOffshore("family").facts,
    trip_scope: "single",
    sponsor_category: "NONE",
  };
  it.each(["180", "181", "365", "unsure"])(
    "keeps the family questions reachable when the visit limit is exceeded or unknown (%s)",
    (duration) => {
      let state = answer(startOffshore("family"), "trip_scope", "single");
      state = answer(state, "sponsor_category", "NONE");
      state = answer(state, "stay_days", duration);
      if (duration === "180") {
        expectQuestion(state, "review_gate");
        return;
      }
      expectQuestion(state, "family_relation");
      state = answer(state, "family_relation", "SPOUSE");
      expectQuestion(state, "marital_status");
      expect(getCategoryQuestionIds(state.facts)).toContain(
        "family_sponsor_nationalities",
      );
      state = reduce(state, { type: "EDIT", questionId: "stay_days" });
      state = answer(state, "stay_days", "60");
      expectQuestion(state, "review_gate");
      expect(state.facts.family_relation).toBeUndefined();
    },
  );
  it("asks only about stay length, then disclosures, and lets the visitor change their mind", () => {
    let state = answer(startOffshore("family"), "trip_scope", "single");
    state = answer(state, "sponsor_category", "NONE");
    expectQuestion(state, "stay_days");
    state = answer(state, "stay_days", "60");
    expectQuestion(state, "review_gate");
    expect(
      Object.keys(state.facts).filter((key) => key.startsWith("family_")),
    ).toEqual([]);
    state = reduce(reduce(state, { type: "BACK" }), { type: "BACK" });
    expectQuestion(state, "sponsor_category");
    state = answer(state, "sponsor_category", "INDIVIDUAL");
    expectQuestion(state, "family_relation");
    state = answer(state, "family_relation", "SPOUSE");
    state = reduce(state, { type: "EDIT", questionId: "sponsor_category" });
    state = answer(state, "sponsor_category", "NONE");
    expectQuestion(state, "stay_days");
    expect(state.facts.family_relation).toBeUndefined();
  });

  it.each<OracleFacts>([
    { sponsor_category: "unsure" },
    { sponsor_category: "INDIVIDUAL" },
    { guardian_consent: "yes" },
    { birth_date: "unsure" },
    { category: "diaspora" },
    { trip_scope: "multiple" },
    { in_indonesia: "yes" },
    { holds_stay_permit: "yes" },
  ])("retains the detailed questions for %o", (changes) => {
    expect(getCategoryQuestionIds({ ...visitor, ...changes })).toContain(
      "family_relation",
    );
  });
});

const CATEGORY_CASES: ReadonlyArray<{
  category: (typeof CATEGORY_KEYS)[number];
  branch: readonly [questionId: string, value: string][];
}> = [
  {
    category: "tourism",
    branch: [
      ["stay_days", "30"],
      ["entry_pattern", "SINGLE"],
    ],
  },
  {
    category: "business",
    branch: [
      ["business_activity", "meetings"],
      ["work_indonesia_compensation", "no"],
      ["stay_days", "14"],
      ["entry_pattern", "SINGLE"],
    ],
  },
  {
    category: "work",
    branch: [
      ["sponsor_category", "EMPLOYER"],
      ["work_payer", "yes"],
      ["work_indonesia_compensation", "yes"],
      ["work_sponsor_confirmed", "yes"],
      ["stay_days", "365"],
    ],
  },
  {
    category: "invest",
    branch: [
      ["sponsor_category", "INVESTMENT"],
      ["investment_vehicle", "pt_pma"],
      ["investment_pt_pma", "yes"],
      ["investment_capital_idr", "1000000000"],
      ["investment_paid_up_capital_idr", "500000000"],
      ["investment_own_shareholding_idr", "500000000"],
      ["investment_role", "SHAREHOLDER_DIRECTOR"],
      ["investment_establishes_company", "yes"],
      ["investment_foreign_branch", "no"],
      ["investment_ikn_subsidiary", "no"],
      ["investment_meets_threshold", "yes"],
      ["family_sponsor_confirmed", "no"],
      // `startOffshore` drives every CATEGORY_CASES walk, so the invest
      // branch's offshore-only `wants_onshore_conversion` is asked here.
      ["wants_onshore_conversion", "no"],
      ["stay_days", "730"],
    ],
  },
  {
    category: "remote",
    branch: [
      ["sponsor_category", "NONE"],
      ["remote_clients", "foreign"],
      ["remote_compensation", "no"],
      ["work_payer", "no"],
      ["remote_employer_country", "US"],
      ["remote_foreign_employment_agreement_confirmed", "yes"],
      ["remote_annual_income_usd", "60000"],
      ["remote_pt_pma", "no"],
      ["stay_days", "365"],
    ],
  },
  {
    category: "family",
    branch: [
      ["sponsor_category", "INDIVIDUAL"],
      ["family_relation", "SPOUSE"],
      ["marital_status", "MARRIED"],
      ["family_sponsor_nationalities", "ID"],
      ["family_marriage_registered", "yes"],
      ["family_spouse_application_support_confirmed", "yes"],
      ["stay_days", "365"],
    ],
  },
  {
    category: "retirement",
    branch: [
      // R2: the 1990 birth date is below the retirement age, so the notice
      // sits between trip_scope and the branch; Continue goes on.
      ["retirement_age_notice", "continue"],
      ["retirement_basis", "passive_income"],
      ["secondhome_passive_income_usd", "3000"],
      ["retirement_penjamin_confirmed", "yes"],
      ["stay_days", "365"],
    ],
  },
  {
    category: "second_home",
    branch: [
      ["secondhome_basis", "property"],
      ["secondhome_property_title", "completed_strata"],
      ["secondhome_property_value_usd", "2000000"],
      ["stay_days", "1825"],
    ],
  },
  {
    category: "study",
    branch: [
      ["sponsor_category", "EDUCATION"],
      ["study_level", "POSTGRADUATE"],
      ["study_admission_confirmed", "yes"],
      ["study_sponsor_confirmed", "yes"],
      ["study_kek_campus", "no"],
      ["study_formal_exchange", "no"],
      ["stay_days", "365"],
    ],
  },
  {
    category: "diaspora",
    branch: [
      ["diaspora_connection", "former_wni"],
      ["diaspora_documents", "yes"],
      // Diaspora now serves the FAMILY question set verbatim (owner
      // ruling 4) — `getCategoryQuestionIds` composes the two
      // diaspora-context questions with `familyQuestionIds`.
      ["sponsor_category", "INDIVIDUAL"],
      ["family_relation", "PARENT"],
      ["marital_status", "MARRIED"],
      ["family_sponsor_nationalities", "ID"],
      ["family_marriage_registered", "yes"],
      ["family_sponsor_confirmed", "yes"],
      ["stay_days", "365"],
    ],
  },
  {
    category: "other",
    branch: [
      ["other_purpose", "medical"],
      ["other_paid_activity", "no"],
      ["family_sponsor_confirmed", "yes"],
      ["stay_days", "30"],
      ["entry_pattern", "SINGLE"],
    ],
  },
];

describe("the eleven behavioral interview branches", () => {
  it.each(["yes", "no", "unknown"])(
    "resumes study after a %s answer about the campus and still asks about exchange",
    (campus) => {
      let state = startOffshore("study");
      state = answer(state, "trip_scope", "single");
      for (const [id, value] of CATEGORY_CASES.find(
        (item) => item.category === "study",
      )!.branch) {
        if (id === "study_kek_campus") break;
        state = answer(state, id, value);
      }
      state = answer(state, "study_kek_campus", campus);
      const restored = restoreInterviewSnapshot(
        createInterviewSnapshot(state),
        "id",
      );
      expect(restored?.facts.study_kek_campus).toBe(campus);
      for (const exchange of ["yes", "no", "unknown"]) {
        const next = answer(restored!, "study_formal_exchange", exchange);
        expect(next.facts.study_formal_exchange).toBe(exchange);
        expectQuestion(next, "stay_days");
      }
    },
  );

  it("resumes an older study interview at the first missing programme question", () => {
    let state = answer(startOffshore("study"), "trip_scope", "single");
    for (const [id, value] of CATEGORY_CASES.find(
      (item) => item.category === "study",
    )!.branch) {
      state = answer(state, id, value);
    }
    const old = createInterviewSnapshot(state);
    const newIds = ["study_kek_campus", "study_formal_exchange"];
    const resumed = restoreInterviewSnapshot({
      ...old,
      history: old.history.filter(
        (node) => node.kind !== "question" || !newIds.includes(node.questionId),
      ),
      facts: Object.fromEntries(
        Object.entries(old.facts).filter(([id]) => !newIds.includes(id)),
      ),
    })!;
    expectQuestion(resumed, "study_kek_campus");
    expect(resumed.facts).toMatchObject({
      study_level: "POSTGRADUATE",
      study_admission_confirmed: "yes",
      study_sponsor_confirmed: "yes",
    });
  });

  it("asks an unpaid volunteer for the filing sponsor and the activity letter separately", () => {
    const facts = {
      category: "other",
      other_purpose: "volunteer",
      other_paid_activity: "no",
    };
    expect(getCategoryQuestionIds(facts)).toEqual([
      "other_purpose",
      "social_activity",
      "other_paid_activity",
      "social_filing_sponsor",
      "social_activity_letter",
      "stay_days",
      "entry_pattern",
    ]);
  });

  it("reopens a legacy volunteer snapshot at the new activity question and drops its family sponsor", () => {
    let state = answer(startOffshore("other"), "trip_scope", "single");
    state = answer(state, "other_purpose", "volunteer");
    const snapshot = createInterviewSnapshot(state);
    const oldHistory = [
      ...snapshot.history.slice(0, -1),
      ...["other_paid_activity", "family_sponsor_confirmed", "stay_days"].map(
        (questionId) => ({ kind: "question" as const, questionId }),
      ),
    ];
    const restored = restoreInterviewSnapshot({
      ...snapshot,
      history: oldHistory,
      facts: {
        ...snapshot.facts,
        other_paid_activity: "no",
        family_sponsor_confirmed: "yes",
      },
    })!;
    expectQuestion(restored, "social_activity");
    expect(restored.facts.family_sponsor_confirmed).toBeUndefined();
  });

  it.each(CATEGORY_CASES)(
    "$category reaches review and confirmation without a dead end",
    ({ category, branch }) => {
      let state = startOffshore(category);
      state = answer(state, "trip_scope", "single");
      for (const [questionId, value] of branch) {
        state = answer(state, questionId, value);
      }
      expectQuestion(state, "review_gate");
      state = answer(state, "review_gate", "none");
      expect(state.history[state.history.length - 1]).toEqual({
        kind: "confirmation",
      });
      state = reduce(state, { type: "ADVANCE" });
      expect(state.history[state.history.length - 1]).toEqual({
        kind: "verdict",
      });
    },
  );

  it("covers exactly the eleven category keys", () => {
    expect(CATEGORY_CASES.map(({ category }) => category)).toEqual(
      CATEGORY_KEYS,
    );
  });

  it("uses only registered questions in every branch", () => {
    for (const { category, branch } of CATEGORY_CASES) {
      const facts = Object.fromEntries(branch) as OracleFacts;
      const ids = getCategoryQuestionIds({ ...facts, category });
      expect(ids.every((id) => QUESTIONS[id] !== undefined)).toBe(true);
    }
  });
});

describe("retirement evidence branches", () => {
  it.each([
    [
      "bank_deposit",
      [
        "retirement_basis",
        "secondhome_deposit_usd",
        "secondhome_state_bank",
        "secondhome_own_name",
        "secondhome_passive_income_usd",
        "retirement_penjamin_confirmed",
        "stay_days",
      ],
    ],
    [
      "passive_income",
      [
        "retirement_basis",
        "secondhome_passive_income_usd",
        "retirement_penjamin_confirmed",
        "stay_days",
      ],
    ],
    [
      "family_sponsor",
      [
        "retirement_basis",
        "secondhome_passive_income_usd",
        "retirement_penjamin_confirmed",
        "stay_days",
      ],
    ],
  ] as const)(
    "%s collects every fact needed before review",
    (retirementBasis, expectedQuestionIds) => {
      expect(
        getCategoryQuestionIds({
          category: "retirement",
          retirement_basis: retirementBasis,
        }),
      ).toEqual(expectedQuestionIds);
    },
  );

  it.each([
    {
      basis: "bank_deposit",
      answers: [
        ["secondhome_deposit_usd", "100000"],
        ["secondhome_state_bank", "yes"],
        ["secondhome_own_name", "yes"],
        ["secondhome_passive_income_usd", "3000"],
        ["retirement_penjamin_confirmed", "yes"],
        ["stay_days", "365"],
      ],
    },
    {
      basis: "passive_income",
      answers: [
        ["secondhome_passive_income_usd", "3000"],
        ["retirement_penjamin_confirmed", "yes"],
        ["stay_days", "365"],
      ],
    },
    {
      basis: "family_sponsor",
      answers: [
        ["secondhome_passive_income_usd", "3000"],
        ["retirement_penjamin_confirmed", "yes"],
        ["stay_days", "365"],
      ],
    },
  ] as const)(
    "$basis reaches the review gate without a dead end",
    ({ basis, answers }) => {
      let state = startOffshore("retirement");
      state = answer(state, "trip_scope", "single");
      state = answer(state, "retirement_age_notice", "continue");
      state = answer(state, "retirement_basis", basis);
      for (const [questionId, value] of answers) {
        state = answer(state, questionId, value);
      }
      expectQuestion(state, "review_gate");
    },
  );

  it("prunes deposit evidence when the retirement basis changes", () => {
    let state = startOffshore("retirement");
    state = answer(state, "trip_scope", "single");
    state = answer(state, "retirement_age_notice", "continue");
    state = answer(state, "retirement_basis", "bank_deposit");
    state = answer(state, "secondhome_deposit_usd", "100000");
    state = answer(state, "secondhome_state_bank", "yes");
    state = answer(state, "secondhome_own_name", "yes");
    state = answer(state, "secondhome_passive_income_usd", "3000");

    state = reduce(state, {
      type: "EDIT",
      questionId: "retirement_basis",
    });
    state = answer(state, "retirement_basis", "family_sponsor");

    expect(state.facts.secondhome_deposit_usd).toBeUndefined();
    expect(state.facts.secondhome_state_bank).toBeUndefined();
    expect(state.facts.secondhome_own_name).toBeUndefined();
    expect(state.facts.secondhome_passive_income_usd).toBeUndefined();
    expectQuestion(state, "secondhome_passive_income_usd");
  });
});

describe("onshore/offshore canonical fact collection", () => {
  it("collects exact onshore status, active overstay and application channel", () => {
    let state = initialFlowState("en");
    state = reduce(state, { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "yes");
    state = answer(state, "permit_expiry", "2026-09-01");
    state = answer(state, "holds_stay_permit", "no");
    state = answer(state, "current_status_code", "C1");
    state = answer(state, "overstay_days", "0");
    state = answer(state, "wants_onshore_conversion", "yes");
    state = answer(state, "application_channel", "ONSHORE_CONVERSION");
    expectQuestion(state, "nationalities");
    expect(state.facts).toMatchObject({
      current_status_code: "C1",
      overstay_days: "0",
      wants_onshore_conversion: "yes",
      application_channel: "ONSHORE_CONVERSION",
    });
  });

  it("offshore + holds a permit: gates on holds_stay_permit first, then asks the full chain, then converges", () => {
    // Fixed 2026-08-24 (D12 offshore-reachability P0, then re-fixed same
    // day after a funnel-cost review): before the P0 fix, "no" skipped
    // straight to overstay_days, so an offshore applicant's
    // current-status/permit facts could never be collected — including
    // the exact person the D12 owner ruling names (someone abroad holding
    // an unlapsed KITAS). The first fix mirrored the onshore order
    // unconditionally (permit_expiry asked before knowing whether the
    // applicant even holds a permit); this version gates on
    // holds_stay_permit FIRST for offshore instead, to avoid paying the
    // full chain for applicants who don't hold one (see the sibling test
    // below). wants_onshore_conversion/application_channel remain
    // onshore-only, unchanged by this fix. D19 (2026-09-16): the chain no
    // longer stops at `overstay_days` either — offshore converges straight
    // on `nationalities` (see the dedicated D19 describe block below).
    let state = initialFlowState("en");
    state = reduce(state, { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "no");
    expectQuestion(state, "holds_stay_permit");
    state = answer(state, "holds_stay_permit", "yes");
    expectQuestion(state, "permit_expiry");
    state = answer(state, "permit_expiry", "2026-09-01");
    expectQuestion(state, "stay_permit_code");
    state = answer(state, "stay_permit_code", "E28A", PERMIT_STILL_CURRENT);
    expectQuestion(state, "nationalities");
    expect(state.facts.stay_permit_code).toBe("E28A");
    expect(state.facts.overstay_days).toBeUndefined();
    expect(state.facts.application_channel).toBeUndefined();
  });

  it("offshore + no permit: converges on nationalities after exactly one gate question, no code/expiry/overstay asked", () => {
    // The funnel-cost half of the same 2026-08-24 fix: an offshore
    // applicant who does not hold a permit pays exactly ONE extra
    // question (holds_stay_permit itself), not the full 3-question
    // chain — permit_expiry/stay_permit_code/current_status_code are
    // never reached at all. Reachability of
    // derived.has_active_stay_permit from this path (the synthesized
    // NO_STAY_PERMIT sentinel resolving to a definite False) is proven
    // at the backend in fact-mapper.test.ts and
    // test_d12_active_stay_permit_exclusion.py, not here — this test
    // only proves the frontend never asks the redundant questions. D19
    // (2026-09-16): `overstay_days` joins that redundant-question list —
    // you cannot overstay while outside Indonesia, so it is never shown.
    let state = initialFlowState("en");
    state = reduce(state, { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "no");
    expectQuestion(state, "holds_stay_permit");
    state = answer(state, "holds_stay_permit", "no");
    expectQuestion(state, "nationalities");
    expect(state.facts.permit_expiry).toBeUndefined();
    expect(state.facts.stay_permit_code).toBeUndefined();
    expect(state.facts.current_status_code).toBeUndefined();
    expect(state.facts.overstay_days).toBeUndefined();
    expect(state.facts.application_channel).toBeUndefined();
  });

  it("records unknown current status without substituting a code", () => {
    let state = initialFlowState("en");
    state = reduce(state, { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "yes");
    state = answer(state, "permit_expiry", "2026-09-01");
    state = answer(state, "holds_stay_permit", "no");
    expectQuestion(state, "current_status_code");
    state = reduce(state, { type: "SKIP", questionId: "current_status_code" });
    expect(state.facts.current_status_code).toBe("unsure");
    expectQuestion(state, "overstay_days");
  });

  it.each([
    [0, "urgent"],
    [1, "urgent"],
    [2, "urgent"],
    [60, "extend"],
    [61, "planning"],
  ] as const)("keeps %i permit days in the %s display lane", (days, lane) => {
    const today = new Date("2026-07-17T04:00:00Z");
    const iso = new Date(Date.UTC(2026, 6, 17 + days))
      .toISOString()
      .slice(0, 10);
    expect(getLane({ in_indonesia: "yes", permit_expiry: iso }, today)).toBe(
      lane,
    );
  });

  it("never derives active overstay days from an expired permit date", () => {
    const next = computeNextNode(
      { kind: "question", questionId: "permit_expiry" },
      { in_indonesia: "yes", permit_expiry: "2020-01-01" },
    );
    // permit_expiry always advances to the holds_stay_permit gate now
    // (never straight to overstay_days) — an expired date does not
    // short-circuit the interview into treating the applicant as already
    // out of status without asking what they currently hold.
    expect(next).toEqual({
      kind: "question",
      questionId: "holds_stay_permit",
    });
  });
});

describe("D19 — offshore never asks overstay_days (owner ruling, Zero, 2026-09-16)", () => {
  // "You cannot be overstaying in Indonesia while you are outside it." Every
  // offshore transition that used to lead into `overstay_days` now leads
  // straight to `nationalities` instead; onshore is untouched.
  it("guilt: holds_stay_permit='no' chain converges on nationalities, not overstay_days", () => {
    expect(
      computeNextNode(
        { kind: "question", questionId: "holds_stay_permit" },
        { in_indonesia: "no", holds_stay_permit: "no" },
      ),
    ).toEqual({ kind: "question", questionId: "nationalities" });
  });

  it("guilt: holds_stay_permit='yes' chain, current permit (no renewal_paid gate), converges on nationalities", () => {
    expect(
      computeNextNode(
        { kind: "question", questionId: "stay_permit_code" },
        {
          in_indonesia: "no",
          holds_stay_permit: "yes",
          permit_expiry: "2099-01-01",
          stay_permit_code: "E28A",
        },
        new Date("2026-08-24T04:00:00Z"),
      ),
    ).toEqual({ kind: "question", questionId: "nationalities" });
  });

  it("guilt: holds_stay_permit='yes' chain, expired permit (renewal_paid gate fires), still converges on nationalities after it", () => {
    expect(
      computeNextNode(
        { kind: "question", questionId: "renewal_paid" },
        {
          in_indonesia: "no",
          holds_stay_permit: "yes",
          permit_expiry: "2020-01-01",
          stay_permit_code: "E28A",
          renewal_paid: "yes",
        },
      ),
    ).toEqual({ kind: "question", questionId: "nationalities" });
  });

  it("innocence: onshore holds_stay_permit='no' chain still asks overstay_days, unchanged", () => {
    expect(
      computeNextNode(
        { kind: "question", questionId: "current_status_code" },
        {
          in_indonesia: "yes",
          holds_stay_permit: "no",
          current_status_code: "C1",
        },
      ),
    ).toEqual({ kind: "question", questionId: "overstay_days" });
  });

  it("innocence: onshore holds_stay_permit='yes' chain still asks overstay_days, unchanged", () => {
    expect(
      computeNextNode(
        { kind: "question", questionId: "stay_permit_code" },
        {
          in_indonesia: "yes",
          holds_stay_permit: "yes",
          permit_expiry: "2099-01-01",
          stay_permit_code: "E28A",
        },
        new Date("2026-08-24T04:00:00Z"),
      ),
    ).toEqual({ kind: "question", questionId: "overstay_days" });
  });
});

describe("renewal_paid gating (F4, 2026-08-24 owner ruling)", () => {
  it("is reached for an onshore expired-permit path", () => {
    let state = initialFlowState("en");
    state = reduce(state, { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "yes");
    state = answer(state, "permit_expiry", "2020-01-01");
    state = answer(state, "holds_stay_permit", "yes");
    state = answer(state, "stay_permit_code", "E28A");
    expectQuestion(state, "renewal_paid");
    state = answer(state, "renewal_paid", "yes");
    expectQuestion(state, "overstay_days");
    expect(state.facts.renewal_paid).toBe("yes");
  });

  it("is reached for an onshore not-sure-expiry path", () => {
    let state = initialFlowState("en");
    state = reduce(state, { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "yes");
    state = answer(state, "permit_expiry", "unsure");
    state = answer(state, "holds_stay_permit", "yes");
    state = answer(state, "stay_permit_code", "E28A");
    expectQuestion(state, "renewal_paid");
  });

  it("is reached for an offshore expired-permit path", () => {
    let state = initialFlowState("en");
    state = reduce(state, { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "no");
    state = answer(state, "holds_stay_permit", "yes");
    state = answer(state, "permit_expiry", "2020-01-01");
    state = answer(state, "stay_permit_code", "E28A");
    expectQuestion(state, "renewal_paid");
  });

  it("is NOT reached for a known-current permit (onshore)", () => {
    const next = computeNextNode(
      { kind: "question", questionId: "stay_permit_code" },
      {
        in_indonesia: "yes",
        permit_expiry: "2099-01-01",
        holds_stay_permit: "yes",
        stay_permit_code: "E28A",
      },
      new Date("2026-08-24T04:00:00Z"),
    );
    expect(next).toEqual({ kind: "question", questionId: "overstay_days" });
  });

  it("is NOT reached when no stay permit is held (current_status_code branch never routes here)", () => {
    const next = computeNextNode(
      { kind: "question", questionId: "current_status_code" },
      {
        in_indonesia: "yes",
        permit_expiry: "2020-01-01",
        holds_stay_permit: "no",
        current_status_code: "C1",
      },
      new Date("2026-08-24T04:00:00Z"),
    );
    expect(next).toEqual({ kind: "question", questionId: "overstay_days" });
  });
});

/**
 * `wants_onshore_conversion` and `application_channel` describe the SAME
 * real-world fact from two angles. Left uncross-checked, `false` +
 * `ONSHORE_CONVERSION` disarms the safety-critical hard filter
 * `hf.d12-onshore-conversion-excluded` (which reads only
 * `process.wants_onshore_conversion`) while the channel that actually
 * describes the applicant's real intent sits unread by every rule in the
 * pack — D12 got recommended as if the applicant were applying from
 * offshore. `channelConflictsWithOnshoreIntent` in flow.ts is the fix:
 * the reducer refuses to record a contradictory `application_channel`
 * answer at all, rather than deriving or silently overwriting either fact.
 */
describe("wants_onshore_conversion / application_channel cross-validation (2026-08-23)", () => {
  function reachApplicationChannel(wantsOnshoreConversion: string): FlowState {
    let state = initialFlowState("en");
    state = reduce(state, { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "yes");
    state = answer(state, "permit_expiry", "2026-09-01");
    state = answer(state, "holds_stay_permit", "no");
    state = answer(state, "current_status_code", "C1");
    state = answer(state, "overstay_days", "0");
    state = answer(state, "wants_onshore_conversion", wantsOnshoreConversion);
    expectQuestion(state, "application_channel");
    return state;
  }

  /**
   * The FULL cross product, enumerated rather than sampled: 3
   * `wants_onshore_conversion` values × 4 `application_channel` values =
   * 12 combinations, 3 of them contradictory. Sampling risks the exact
   * failure mode a guard like this can hide — a widened check (here,
   * `yes + OFFSHORE` was added beyond the originally-measured leak) is
   * precisely where a false positive on an honest, coherent answer would
   * live undetected. Every one of the other 9 is asserted to pass, not
   * merely a representative few.
   */
  const WANTS_VALUES = ["yes", "no", "unsure"] as const;
  const CHANNEL_VALUES = [
    "OFFSHORE",
    "ONSHORE_CONVERSION",
    "STATUS_BRIDGING",
    "unsure",
  ] as const;
  const BLOCKED_PAIRS = new Set([
    "no|ONSHORE_CONVERSION",
    "no|STATUS_BRIDGING",
    "yes|OFFSHORE",
  ]);
  const FULL_CROSS_PRODUCT = WANTS_VALUES.flatMap((wants) =>
    CHANNEL_VALUES.map(
      (channel) =>
        [wants, channel, BLOCKED_PAIRS.has(`${wants}|${channel}`)] as const,
    ),
  );

  it("the cross product table itself covers exactly 12 combinations, 3 blocked and 9 passing", () => {
    expect(FULL_CROSS_PRODUCT).toHaveLength(12);
    expect(FULL_CROSS_PRODUCT.filter(([, , blocked]) => blocked)).toHaveLength(
      3,
    );
    expect(FULL_CROSS_PRODUCT.filter(([, , blocked]) => !blocked)).toHaveLength(
      9,
    );
  });

  it.each(FULL_CROSS_PRODUCT)(
    "wants_onshore_conversion=%s + application_channel=%s -> blocked=%s",
    (wants, channel, shouldBlock) => {
      const before = reachApplicationChannel(wants);
      const after = reduce(before, {
        type: "ANSWER",
        questionId: "application_channel",
        value: channel,
      });
      if (shouldBlock) {
        // GUILT: still parked on the same question, the fact never
        // recorded, neither answer touched or overwritten.
        expectQuestion(after, "application_channel");
        expect(after.facts.application_channel).toBeUndefined();
        expect(after.facts.wants_onshore_conversion).toBe(wants);
        expect(after.blockedAnswer).toEqual({
          questionId: "application_channel",
          conflictsWithQuestionId: "wants_onshore_conversion",
        });
      } else {
        // INNOCENCE: advances untouched, both facts recorded exactly as
        // answered, no block set.
        expectQuestion(after, "nationalities");
        expect(after.facts.wants_onshore_conversion).toBe(wants);
        expect(after.facts.application_channel).toBe(channel);
        expect(after.blockedAnswer).toBeNull();
      }
    },
  );

  describe("guilt: every contradictory pair is blocked", () => {
    it("the exact measured production leak never reaches facts: false + ONSHORE_CONVERSION", () => {
      const before = reachApplicationChannel("no");
      const after = reduce(before, {
        type: "ANSWER",
        questionId: "application_channel",
        value: "ONSHORE_CONVERSION",
      });
      expect(after.facts.application_channel).toBeUndefined();
      expect(after.facts.wants_onshore_conversion).toBe("no");
      expectQuestion(after, "application_channel");
    });

    it("picking a different, coherent channel after a blocked attempt clears the block and advances", () => {
      const blocked = reduce(reachApplicationChannel("no"), {
        type: "ANSWER",
        questionId: "application_channel",
        value: "ONSHORE_CONVERSION",
      });
      expect(blocked.blockedAnswer).not.toBeNull();

      const recovered = answer(blocked, "application_channel", "OFFSHORE");
      expect(recovered.blockedAnswer).toBeNull();
      expect(recovered.facts.application_channel).toBe("OFFSHORE");
      expectQuestion(recovered, "nationalities");
    });

    it("going Back to correct wants_onshore_conversion instead also clears the block", () => {
      const blocked = reduce(reachApplicationChannel("no"), {
        type: "ANSWER",
        questionId: "application_channel",
        value: "ONSHORE_CONVERSION",
      });
      const backed = reduce(blocked, { type: "BACK" });
      expect(backed.blockedAnswer).toBeNull();
      expectQuestion(backed, "wants_onshore_conversion");
    });
  });

  describe("innocence: 'unsure' on either side is never treated as a conflict", () => {
    it("an unsure wants_onshore_conversion accepts any application_channel", () => {
      const before = reachApplicationChannel("unsure");
      const after = answer(before, "application_channel", "ONSHORE_CONVERSION");
      expectQuestion(after, "nationalities");
      expect(after.facts.wants_onshore_conversion).toBe("unsure");
      expect(after.facts.application_channel).toBe("ONSHORE_CONVERSION");
      expect(after.blockedAnswer).toBeNull();
    });

    it("skipping application_channel (unsure) is accepted regardless of wants_onshore_conversion", () => {
      const before = reachApplicationChannel("no");
      const after = reduce(before, {
        type: "SKIP",
        questionId: "application_channel",
      });
      expectQuestion(after, "nationalities");
      expect(after.facts.application_channel).toBe("unsure");
      expect(after.blockedAnswer).toBeNull();
    });
  });

  it("innocence: in_indonesia=no skips both questions entirely — no false trigger", () => {
    const state = startOffshore();
    expect(state.facts.wants_onshore_conversion).toBeUndefined();
    expect(state.facts.application_channel).toBeUndefined();
    expect(state.blockedAnswer).toBeNull();
  });
});

describe("seq-10 companion: the marriage question fires for PARENT-relation family interviews", () => {
  // Kimi refuter finding 1 (2026-08-19): E31C's engine rules require the
  // PARENTS' registered marriage, but this question only fired for SPOUSE —
  // every PARENT-relation interview shipped `family.marriage_registered`
  // UNKNOWN by construction, so the seq-10 HARD_FILTER would dead-end those
  // applicants in NEEDS_INPUT with no way to ever answer the question.
  it("asks family_marriage_registered when the sponsor is a parent", () => {
    const ids = getCategoryQuestionIds({
      category: "family",
      family_relation: "PARENT",
    } as OracleFacts);
    expect(ids).toContain("family_marriage_registered");
  });

  it("still asks it for SPOUSE, and not for CHILD (innocence)", () => {
    expect(
      getCategoryQuestionIds({
        category: "family",
        family_relation: "SPOUSE",
      } as OracleFacts),
    ).toContain("family_marriage_registered");
    expect(
      getCategoryQuestionIds({
        category: "family",
        family_relation: "CHILD",
      } as OracleFacts),
    ).not.toContain("family_marriage_registered");
  });
});

describe("2026-08-23 owner ruling: family_sponsor_permit_basis rides the same condition as family_sponsor_status_code", () => {
  it("guilt: asks it when the sponsor's nationalities exclude ID", () => {
    const ids = getCategoryQuestionIds({
      category: "family",
      family_sponsor_nationalities: "US",
    } as OracleFacts);
    expect(ids).toContain("family_sponsor_status_code");
    expect(ids).toContain("family_sponsor_permit_basis");
  });

  it("innocence: does not ask it when the sponsor is Indonesian", () => {
    const ids = getCategoryQuestionIds({
      category: "family",
      family_sponsor_nationalities: "ID",
    } as OracleFacts);
    expect(ids).not.toContain("family_sponsor_status_code");
    expect(ids).not.toContain("family_sponsor_permit_basis");
  });

  it("innocence: does not ask it before the nationalities question is answered", () => {
    const ids = getCategoryQuestionIds({
      category: "family",
    } as OracleFacts);
    expect(ids).not.toContain("family_sponsor_permit_basis");
  });
});

describe("2026-08-23 owner ruling: stepchild evidence questions fire only for family_relation=STEPCHILD", () => {
  // research/visa/2026-08-15-gold-family-refuter.md diagnosed E31D's rules
  // as reducible to bare `intent.purposes ∩ FAMILY` — the interview never
  // had a way to collect either evidence fact this ruling names.
  it("guilt: asks both evidence questions for STEPCHILD", () => {
    const ids = getCategoryQuestionIds({
      category: "family",
      family_relation: "STEPCHILD",
    } as OracleFacts);
    expect(ids).toContain("family_stepchild_marriage_certificate_confirmed");
    expect(ids).toContain("family_stepchild_birth_certificate_confirmed");
  });

  it("innocence: asks neither for SPOUSE, PARENT or CHILD", () => {
    for (const relation of ["SPOUSE", "PARENT", "CHILD"] as const) {
      const ids = getCategoryQuestionIds({
        category: "family",
        family_relation: relation,
      } as OracleFacts);
      expect(ids).not.toContain(
        "family_stepchild_marriage_certificate_confirmed",
      );
      expect(ids).not.toContain("family_stepchild_birth_certificate_confirmed");
    }
  });
});

describe("editing, pruning and branch projection", () => {
  // `study_level` is a REGISTERED question that this tourism interview never
  // asked (was `work_role`, deleted from the registry 2026-09-06 — an
  // unregistered id no longer exercises the "registered but off-path"
  // half of this assertion). `unknown-question` covers the unregistered
  // half.
  it.each(["study_level", "unknown-question"])(
    "EDIT resets an absent target %s without retaining the previous interview",
    (questionId) => {
      const state: FlowState = {
        ...startOffshore("tourism"),
        language: "id",
        attempt: 7,
        blockedAnswer: {
          questionId: "application_channel",
          conflictsWithQuestionId: "wants_onshore_conversion",
        },
      };
      expect(state.history).not.toContainEqual({
        kind: "question",
        questionId,
      });
      const next = reduce(state, { type: "EDIT", questionId });
      expect(next).toEqual({
        language: "id",
        attempt: 8,
        history: [{ kind: "framing" }],
        facts: {},
        blockedAnswer: null,
        pendingFollowUp: null,
      });
    },
  );

  it("EDIT keeps the current visited question in the same attempt", () => {
    const state: FlowState = {
      ...startOffshore("tourism"),
      language: "id",
      attempt: 7,
    };
    expectQuestion(state, "trip_scope");
    expect(reduce(state, { type: "EDIT", questionId: "trip_scope" })).toEqual(
      state,
    );
  });

  it("editing category removes stale descendants from the abandoned branch", () => {
    let state = startOffshore("work");
    state = answer(state, "trip_scope", "single");
    state = answer(state, "sponsor_category", "EMPLOYER");
    state = answer(state, "work_payer", "yes");
    state = answer(state, "work_indonesia_compensation", "yes");
    expect(state.facts.work_payer).toBe("yes");

    state = reduce(state, { type: "EDIT", questionId: "category" });
    state = answer(state, "category", "tourism");
    expect(state.facts.sponsor_category).toBeUndefined();
    expect(state.facts.work_payer).toBeUndefined();
    expect(state.facts.work_indonesia_compensation).toBeUndefined();
    expectQuestion(state, "trip_scope");
  });

  it("editing in_indonesia prunes stale answers and re-enters the (now shared, differently-ordered) permit-status chain", () => {
    // Renamed and updated 2026-08-24 (D12 offshore-reachability P0 fix,
    // then re-fixed same day after a funnel-cost review): the fact is no
    // longer onshore-only-reachable — both branches can reach it now —
    // but the OFFSHORE order gates on holds_stay_permit first (funnel-cost
    // minimization: a "no" answer converges immediately, see the
    // dedicated tests above), so switching to "no" re-enters a
    // differently-shaped chain, not the identical onshore one.
    // application_channel remains genuinely onshore-only (only reachable
    // after wants_onshore_conversion, which stays gated on
    // in_indonesia==="yes"), so it is still correctly pruned and
    // unreachable here.
    let state = initialFlowState("en");
    state = reduce(state, { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "yes");
    state = answer(state, "permit_expiry", "2026-09-01");
    state = answer(state, "holds_stay_permit", "no");
    state = answer(state, "current_status_code", "C1");
    state = answer(state, "overstay_days", "0");
    state = answer(state, "wants_onshore_conversion", "yes");
    state = answer(state, "application_channel", "STATUS_BRIDGING");

    state = reduce(state, { type: "EDIT", questionId: "in_indonesia" });
    state = answer(state, "in_indonesia", "no");
    expect(state.facts.permit_expiry).toBeUndefined();
    expect(state.facts.current_status_code).toBeUndefined();
    expect(state.facts.application_channel).toBeUndefined();
    expectQuestion(state, "holds_stay_permit");

    // Prove the chain is genuinely reachable now, not just present in
    // history — answer it through to convergence via BOTH offshore
    // sub-branches are covered by the dedicated tests above; here, prove
    // re-entry specifically converges correctly on the "no" path. D19
    // (2026-09-16): that convergence point is `nationalities`, not
    // `overstay_days` — offshore never asks it at all, so the stale "0"
    // answered onshore above must be pruned away, not carried over.
    state = answer(state, "holds_stay_permit", "no");
    expectQuestion(state, "nationalities");
    expect(state.facts.permit_expiry).toBeUndefined();
    expect(state.facts.current_status_code).toBeUndefined();
    expect(state.facts.application_channel).toBeUndefined();
    expect(state.facts.overstay_days).toBeUndefined();
  });

  it("back is a real history step and prunes the removed answer", () => {
    let state = startOffshore("tourism");
    expectQuestion(state, "trip_scope");
    state = reduce(state, { type: "BACK" });
    expectQuestion(state, "category");
    expect(state.facts.category).toBe("tourism");
    state = reduce(state, { type: "BACK" });
    expectQuestion(state, "birth_date");
    expect(state.facts.category).toBeUndefined();
  });
});

describe("resume snapshot validation", () => {
  const before = new Date("2026-12-29T15:59:30.000Z");
  const midnight = new Date("2026-12-29T16:00:00.000Z");

  function throughBirthDate(value: string, today: Date) {
    let state = reduce(initialFlowState("en"), { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "no", today);
    state = answer(state, "holds_stay_permit", "no", today);
    state = answer(state, "nationalities", "IT", today);
    return answer(state, "birth_date", value, today);
  }

  it("keeps historical answers until a newly required renewal question", () => {
    let state = reduce(initialFlowState("en"), { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "yes", before);
    state = answer(state, "permit_expiry", "2026-12-29", before);
    state = answer(state, "holds_stay_permit", "yes", before);
    state = answer(state, "stay_permit_code", "E28A", before);
    const prefix = state.facts;
    state = answer(state, "overstay_days", "0", before);
    expectQuestion(state, "wants_onshore_conversion");
    const snapshot = createInterviewSnapshot(state, before);
    const historical = restoreInterviewSnapshot(snapshot, "en", before);
    expect(historical?.history).toEqual(state.history);
    expect(historical?.facts).toEqual(state.facts);
    expect(historical?.facts.overstay_days).toBe("0");

    const resumed = restoreInterviewSnapshot(snapshot, "en", midnight)!;
    expectQuestion(resumed, "renewal_paid");
    expect(resumed.facts).toEqual(prefix);
  });

  it.each([
    ["2008-12-30", before, midnight],
    [
      "2008-02-29",
      new Date("2026-02-28T15:59:59.999Z"),
      new Date("2026-02-28T16:00:00.000Z"),
    ],
  ] as const)("replays the 18th birthday in Bali for %s", (birth, at, now) => {
    let state = throughBirthDate(birth, at);
    const prefix = state.facts;
    state = answer(state, "guardian_consent", "yes", at);
    state = answer(state, "category", "tourism", at);
    state = answer(state, "trip_scope", "single", at);
    const snapshot = createInterviewSnapshot(state, at);
    const sameDay = restoreInterviewSnapshot(snapshot, "id", at)!;
    expect(sameDay.history).toEqual(state.history);
    expect(sameDay.facts).toEqual(state.facts);
    const adult = restoreInterviewSnapshot(snapshot, "id", now)!;
    expectQuestion(adult, "category");
    expect(adult.facts).toEqual(prefix);
    expect(adult.language).toBe("id");
    expect(adult.attempt).toBe(state.attempt);
  });

  it("reopens retirement at the first changed question on the 55th birthday", () => {
    let state = throughBirthDate("1971-12-30", before);
    state = answer(state, "category", "retirement", before);
    state = answer(state, "trip_scope", "single", before);
    const prefix = state.facts;
    state = answer(state, "retirement_age_notice", "continue", before);
    const snapshot = createInterviewSnapshot(state, before);
    const resumed = restoreInterviewSnapshot(snapshot, "en", midnight)!;
    expectQuestion(resumed, "retirement_basis");
    expect(resumed.facts).toEqual(prefix);
  });

  it("rejects a saved path that first becomes possible on the 18th birthday", () => {
    let state = throughBirthDate("2008-12-30", midnight);
    const prefix = state.facts;
    state = answer(state, "category", "tourism", midnight);
    state = answer(state, "trip_scope", "single", midnight);
    // This history claims the adult route was already taken the day before.
    const snapshot = createInterviewSnapshot(state, before);
    const resumed = restoreInterviewSnapshot(snapshot, "en", midnight)!;
    expectQuestion(resumed, "category");
    expect(resumed.facts).toEqual(prefix);
  });

  it.each(["2026-12-30", "2027-01-02"])(
    "stops at a birth date that was future when recorded (%s)",
    (birth_date) => {
      const snapshot = createInterviewSnapshot(
        startOffshore("tourism"),
        before,
      );
      for (const now of [before, midnight]) {
        const resumed = restoreInterviewSnapshot(
          { ...snapshot, facts: { ...snapshot.facts, birth_date } },
          "en",
          now,
        )!;
        expectQuestion(resumed, "birth_date");
        expect(resumed.facts).toEqual({
          in_indonesia: "no",
          holds_stay_permit: "no",
          nationalities: "IT",
        });
      }
    },
  );

  it.each(["unsure", "1990-02-03"])(
    "preserves %s and every compatible fact across midnight",
    (birth) => {
      let state = throughBirthDate(birth, before);
      state = answer(state, "category", "tourism", before);
      state = answer(state, "trip_scope", "single", before);
      state = answer(state, "stay_days", "unsure", before);
      const snapshot = createInterviewSnapshot(state, before);
      const resumed = restoreInterviewSnapshot(snapshot, "id", midnight)!;
      expect(resumed.history).toEqual(state.history);
      expect(resumed.facts).toEqual(state.facts);
    },
  );

  it("allows today's birth date and a future permit expiry", () => {
    const bornToday = throughBirthDate("2026-12-30", midnight);
    const current = restoreInterviewSnapshot(
      createInterviewSnapshot(bornToday, midnight),
      "id",
      midnight,
    )!;
    expectQuestion(current, "guardian_consent");
    expect(current.facts.birth_date).toBe("2026-12-30");
    let state = reduce(initialFlowState("en"), { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "yes", before);
    state = answer(state, "permit_expiry", "2026-12-31", before);
    const snapshot = createInterviewSnapshot(state, before);
    expect(restoreInterviewSnapshot(snapshot, "en", midnight)?.facts).toEqual(
      state.facts,
    );
  });

  it("rejects a future snapshot or unusable replay clock", () => {
    const snapshot = createInterviewSnapshot(startOffshore(), midnight);
    for (const now of [new Date(midnight.getTime() - 1), new Date(NaN)]) {
      expect(restoreInterviewSnapshot(snapshot, "en", now)).toBeNull();
    }
  });

  it("serializes language-neutral facts and restores in a different language", () => {
    const state = startOffshore("tourism");
    const snapshot = createInterviewSnapshot(
      state,
      new Date("2026-08-03T00:00:00Z"),
    );
    expect(JSON.stringify(snapshot)).not.toContain('"en"');
    // Pure replay is also used for in-memory undo. Storage enforces its own TTL.
    const restored = restoreInterviewSnapshot(
      snapshot,
      "id",
      new Date("2026-08-25T00:00:00Z"),
    );
    expect(restored?.language).toBe("id");
    expect(restored?.facts).toEqual(state.facts);
  });

  it("rejects an unknown schema version", () => {
    expect(
      restoreInterviewSnapshot({
        schemaVersion: INTERVIEW_SNAPSHOT_SCHEMA_VERSION + 1,
        attempt: 0,
        history: [{ kind: "framing" }],
        facts: {},
        updatedAtIso: "2026-08-03T00:00:00Z",
      }),
    ).toBeNull();
  });

  it("fails closed on a typo status code instead of treating it as KNOWN", () => {
    const snapshot = {
      schemaVersion: INTERVIEW_SNAPSHOT_SCHEMA_VERSION,
      attempt: 0,
      updatedAtIso: "2026-08-03T00:00:00Z",
      history: [
        { kind: "framing" },
        { kind: "question", questionId: "in_indonesia" },
        { kind: "question", questionId: "permit_expiry" },
        { kind: "question", questionId: "holds_stay_permit" },
        { kind: "question", questionId: "current_status_code" },
        { kind: "question", questionId: "overstay_days" },
      ],
      facts: {
        in_indonesia: "yes",
        permit_expiry: "2026-09-01",
        holds_stay_permit: "no",
        current_status_code: "C22",
      },
    };
    const restored = restoreInterviewSnapshot(
      snapshot,
      "en",
      new Date(snapshot.updatedAtIso),
    );
    expect(restored?.history[restored.history.length - 1]).toEqual({
      kind: "question",
      questionId: "current_status_code",
    });
    expect(restored?.facts.current_status_code).toBeUndefined();
  });

  it("invalidates the legacy composite overstay/blacklist value", () => {
    let state = startOffshore("tourism");
    state = answer(state, "trip_scope", "single");
    state = answer(state, "stay_days", "30");
    state = answer(state, "entry_pattern", "SINGLE");
    const snapshot = createInterviewSnapshot(state);
    const legacy = {
      ...snapshot,
      history: [...snapshot.history, { kind: "confirmation" as const }],
      facts: {
        ...snapshot.facts,
        review_gate: "overstay_or_blacklist",
      },
    };
    const restored = restoreInterviewSnapshot(legacy);
    expect(restored?.history[restored.history.length - 1]).toEqual({
      kind: "question",
      questionId: "review_gate",
    });
    expect(restored?.facts.review_gate).toBeUndefined();
  });

  it("rejects non-canonical country-code sets and out-of-range integers", () => {
    const state = startOffshore();
    const snapshot = createInterviewSnapshot(state);
    const badCountry = {
      ...snapshot,
      facts: { ...snapshot.facts, nationalities: "US,IT" },
    };
    expect(
      restoreInterviewSnapshot(badCountry)?.facts.nationalities,
    ).toBeUndefined();

    const unknownCountry = {
      ...snapshot,
      facts: { ...snapshot.facts, nationalities: "ZZ" },
    };
    expect(
      restoreInterviewSnapshot(unknownCountry)?.facts.nationalities,
    ).toBeUndefined();

    const tooManyCountries = {
      ...snapshot,
      facts: { ...snapshot.facts, nationalities: "AU,FR,ID,IT,US" },
    };
    expect(
      restoreInterviewSnapshot(tooManyCountries)?.facts.nationalities,
    ).toBeUndefined();

    const onshoreHistory = [
      { kind: "framing" as const },
      { kind: "question" as const, questionId: "in_indonesia" },
      { kind: "question" as const, questionId: "permit_expiry" },
      { kind: "question" as const, questionId: "holds_stay_permit" },
      { kind: "question" as const, questionId: "current_status_code" },
      { kind: "question" as const, questionId: "overstay_days" },
      { kind: "question" as const, questionId: "wants_onshore_conversion" },
    ];
    const badOverstay = {
      schemaVersion: INTERVIEW_SNAPSHOT_SCHEMA_VERSION,
      attempt: 0,
      updatedAtIso: "2026-08-03T00:00:00Z",
      history: onshoreHistory,
      facts: {
        in_indonesia: "yes",
        permit_expiry: "2026-09-01",
        holds_stay_permit: "no",
        current_status_code: "C1",
        overstay_days: "36501",
      },
    };
    const restored = restoreInterviewSnapshot(
      badOverstay,
      "en",
      new Date(badOverstay.updatedAtIso),
    );
    expect(restored?.history[restored.history.length - 1]).toEqual({
      kind: "question",
      questionId: "overstay_days",
    });
    expect(restored?.facts.overstay_days).toBeUndefined();
  });

  it("fails closed (returns null, never throws) on a pre-deletion snapshot paused on either dead node (E4 slice)", () => {
    // Guilt: a snapshot from before this cleanup could have `history`
    // ending on `tourism_duration`/`remote_income` (a real user paused an
    // interview there pre-deploy). Both ids are gone from QUESTIONS now —
    // `isOracleNode`'s hasOwnProperty guard must reject the whole snapshot,
    // not throw and not silently accept an unknown node.
    const base = {
      schemaVersion: INTERVIEW_SNAPSHOT_SCHEMA_VERSION,
      attempt: 0,
      updatedAtIso: "2026-08-03T00:00:00Z",
      facts: {},
    };
    for (const deadId of ["tourism_duration", "remote_income"]) {
      const snapshot = {
        ...base,
        history: [
          { kind: "framing" as const },
          { kind: "question" as const, questionId: deadId },
        ],
      };
      expect(() => restoreInterviewSnapshot(snapshot)).not.toThrow();
      expect(restoreInterviewSnapshot(snapshot)).toBeNull();
    }
  });
});

describe("dead-node cleanup — E4 slice (question-registry-audit.md §2)", () => {
  it("no live category sequence (fixed or dynamic) ever names a dead node", () => {
    // Innocence: the full behavioral graph reachable from every category
    // (fixed sequences + every dynamic branch combination already exercised
    // by "the ten behavioral interview branches" above) never mentions
    // either id — proving their removal from tree.ts/flow.ts changed
    // nothing about any LIVE path.
    const deadIds = new Set(["tourism_duration", "remote_income"]);
    for (const category of CATEGORY_KEYS) {
      for (const facts of [
        { category },
        { category, investment_vehicle: "pt_pma" },
        { category, investment_vehicle: "property" },
        { category, investment_vehicle: "bank_deposit" },
        { category, retirement_basis: "bank_deposit" },
        { category, retirement_basis: "property" },
        { category, retirement_basis: "passive_income" },
        { category, retirement_basis: "family_sponsor" },
        { category, family_relation: "SPOUSE" },
        { category, family_sponsor_nationalities: "US" },
        { category, family_sponsor_nationalities: "ID" },
      ] as OracleFacts[]) {
        for (const id of getCategoryQuestionIds(facts)) {
          expect(deadIds.has(id)).toBe(false);
        }
      }
    }
  });

  it("computeNextNode never routes any live transition into a dead node", () => {
    // Guilt: if either id were re-wired into a live sequence, this would
    // catch it via the ten-branch happy paths above already asserting
    // exact next-question ids at every step — this test additionally pins
    // that `tourism_duration`/`remote_income` are absent from every fixed
    // sequence's declared ids.
    const fixedIds = CATEGORY_KEYS.flatMap((category) =>
      getCategoryQuestionIds({ category }),
    );
    expect(fixedIds).not.toContain("tourism_duration");
    expect(fixedIds).not.toContain("remote_income");
  });
});

describe("attempt and verdict navigation", () => {
  function complete(answers: OracleFacts): FlowState {
    let state = reduce(initialFlowState("en"), { type: "ADVANCE" });
    for (let step = 0; step < 50; step++) {
      const node = state.history[state.history.length - 1];
      if (node.kind === "confirmation")
        return reduce(state, { type: "ADVANCE" });
      if (node.kind !== "question") throw new Error(node.kind);
      state = answer(
        state,
        node.questionId,
        answerFor(node.questionId, answers, state.facts),
        PERMIT_STILL_CURRENT,
      );
    }
    throw new Error("interview did not reach confirmation");
  }

  const itinerary = {
    in_indonesia: "no",
    holds_stay_permit: "no",
    nationalities: "IT",
    birth_date: "1990-02-03",
    trip_scope: "multiple",
    stay_days: "21",
    business_activity: "exploring_meetings",
    work_indonesia_compensation: "yes",
    wants_onshore_conversion: "no",
    entry_pattern: "SINGLE",
    review_gate: "none",
  };

  it.each(["BACK", "EDIT"] as const)(
    "keeps the complete saved work itinerary when %s reopens an itinerary question",
    (action) => {
      const visit = complete({
        ...itinerary,
        category: "business",
        business_activity: "exploring",
      });
      const sponsor = reduce(visit, {
        type: "SELECT_CATEGORY",
        category: "work",
      });
      expectQuestion(sponsor, "sponsor_category");
      let confirmation = answer(sponsor, "sponsor_category", "EMPLOYER");
      confirmation = answer(confirmation, "work_payer", "yes");
      confirmation = answer(confirmation, "work_sponsor_confirmed", "yes");
      expect(confirmation.history[confirmation.history.length - 1].kind).toBe(
        "confirmation",
      );
      let back = sponsor;
      for (const id of ["wants_onshore_conversion", "entry_pattern"]) {
        back = reduce(back, { type: "BACK" });
        const opened =
          action === "BACK"
            ? back
            : reduce(confirmation, { type: "EDIT", questionId: id });
        expectQuestion(opened, id);
        let resumed = opened;
        for (let cycle = 0; cycle < 2; cycle++) {
          resumed = restoreInterviewSnapshot(createInterviewSnapshot(resumed))!;
          expect(resumed.history).toEqual(opened.history);
          expect(resumed.carriedWorkAnswers).toEqual(opened.carriedWorkAnswers);
          expect(resumed.facts).toEqual(opened.facts);
        }
        expect(
          answer(resumed, id, opened.facts[id]).facts.wants_onshore_conversion,
        ).toBe("no");
      }
    },
  );

  it.each(["sponsor_category", "confirmation", "trip_scope"])(
    "preserves a direct work prefix when a misplaced itinerary follows %s",
    (frontier) => {
      const direct = complete({
        ...itinerary,
        category: "work",
        sponsor_category: "EMPLOYER",
      });
      const saved = createInterviewSnapshot(direct);
      const end = saved.history.findIndex((node) =>
        node.kind === "question"
          ? node.questionId === frontier
          : node.kind === frontier,
      );
      expect(end).toBeGreaterThan(0);
      const wrong =
        frontier === "trip_scope"
          ? [{ kind: "question", questionId: "wants_onshore_conversion" }]
          : [
              { kind: "question", questionId: "entry_pattern" },
              { kind: "question", questionId: "wants_onshore_conversion" },
            ];
      const restored = restoreInterviewSnapshot({
        ...saved,
        history: [
          ...saved.history.slice(0, end + 1),
          ...wrong,
          ...saved.history.slice(end + 1),
        ],
        facts: {
          ...saved.facts,
          ...(frontier !== "trip_scope" && { entry_pattern: "MULTIPLE" }),
          wants_onshore_conversion: "yes",
        },
      });
      expect(restored?.history).toEqual(saved.history.slice(0, end + 2));
      expect(restored?.facts.entry_pattern).toBeUndefined();
      expect(restored?.facts.wants_onshore_conversion).toBeUndefined();
    },
  );

  it.each(["sponsor_category", "confirmation", "verdict"])(
    "restores only future work answers when a saved %s contains extra carried facts",
    (frontier) => {
      const original = complete({
        ...itinerary,
        category: "work",
        sponsor_category: "EMPLOYER",
      });
      const state =
        frontier === "verdict"
          ? original
          : frontier === "confirmation"
            ? reduce(original, { type: "REVIEW_ANSWERS" })
            : reduce(original, { type: "EDIT", questionId: frontier });
      const saved = createInterviewSnapshot(state);
      const extra = {
        entry_pattern: "MULTIPLE",
        wants_onshore_conversion: "yes",
      };
      const restored = restoreInterviewSnapshot({
        ...saved,
        facts: { ...saved.facts, ...extra, sponsor_category: "EMPLOYER" },
        carriedWorkAnswers: { ...extra, sponsor_category: "EMPLOYER" },
      });
      expect(restored?.history).toEqual(state.history);
      expect(restored?.facts.entry_pattern).toBeUndefined();
      expect(restored?.facts.wants_onshore_conversion).toBeUndefined();
      expect(restored?.facts.sponsor_category).toBe(
        frontier === "sponsor_category" ? undefined : "EMPLOYER",
      );
      expect(restored?.carriedWorkAnswers).toBeUndefined();
    },
  );

  it("drops an offshore conversion follow-up when the paid visitor's location is unknown", () => {
    let state = complete({
      ...itinerary,
      in_indonesia: "unsure",
      category: "business",
    });
    state = reduce(state, {
      type: "ASK_FOLLOW_UP",
      questionId: "wants_onshore_conversion",
    });
    expectQuestion(state, "wants_onshore_conversion");
    state = answer(state, "wants_onshore_conversion", "yes");
    state = reduce(state, { type: "ADVANCE" });
    state = reduce(state, { type: "SELECT_CATEGORY", category: "work" });
    expect(state.facts.wants_onshore_conversion).toBeUndefined();
    for (const [id, value] of [
      ["sponsor_category", "EMPLOYER"],
      ["work_payer", "yes"],
      ["work_sponsor_confirmed", "yes"],
    ]) {
      expectQuestion(state, id);
      state = answer(state, id, value);
    }
    expect(state.history[state.history.length - 1]).toEqual({
      kind: "confirmation",
    });
    expect(state.carriedWorkAnswers).toBeUndefined();
    for (const id of Object.keys(state.facts)) {
      expectQuestion(reduce(state, { type: "EDIT", questionId: id }), id);
    }
  });

  it.each([
    ["GOVERNMENT", "sponsor_government_invitation"],
    ["INDIVIDUAL", "sponsor_diplomatic_household"],
    ["NONE", "sponsor_government_collaboration"],
    ["unsure", "sponsor_category"],
  ])(
    "resumes mixed-purpose meetings at the first unanswered work question for %s",
    (sponsor, first) => {
      let state = complete({ ...itinerary, category: "business" });
      if (!state.facts.sponsor_category) {
        state = reduce(state, {
          type: "ASK_FOLLOW_UP",
          questionId: "sponsor_category",
        });
        state = answer(state, "sponsor_category", sponsor);
        state = reduce(state, { type: "ADVANCE" });
      }
      state = reduce(state, { type: "SELECT_CATEGORY", category: "work" });
      expectQuestion(state, first);
      expect(state.facts.trip_scope).toBe("multiple");
      while (state.history.length > 1) {
        const current = state.history[state.history.length - 1];
        if (current.kind === "question" && current.questionId === "category")
          break;
        state = reduce(state, { type: "BACK" });
      }
      expectQuestion(state, "category");
      expect(state.carriedWorkAnswers).toBeUndefined();
      expect(state.facts.entry_pattern).toBeUndefined();
    },
  );

  it("keeps the onshore permit and application channel in a paid visit handoff", () => {
    const before = complete({
      ...itinerary,
      category: "business",
      in_indonesia: "yes",
      permit_expiry: "2027-01-01",
      current_status_code: "C1",
      overstay_days: "0",
    });
    const work = reduce(before, { type: "SELECT_CATEGORY", category: "work" });
    expectQuestion(work, "sponsor_category");
    for (const id of [
      "current_status_code",
      "permit_expiry",
      "application_channel",
      "wants_onshore_conversion",
    ]) {
      expect(before.facts[id]).toBeDefined();
      expect(work.facts[id]).toBe(before.facts[id]);
    }
  });

  it.each([
    ["entry_pattern", "MULTIPLE"],
    ["wants_onshore_conversion", "yes"],
  ])(
    "restores the original work verdict when %s was first answered in a later follow-up",
    (id, value) => {
      const original = complete({
        ...itinerary,
        category: "work",
        sponsor_category: "EMPLOYER",
      });
      expect(original.facts[id]).toBeUndefined();
      const asked = reduce(original, { type: "ASK_FOLLOW_UP", questionId: id });
      const answered = answer(asked, id, value);
      expect(answered.facts[id]).toBe(value);
      const restored = restoreInterviewSnapshot(
        createInterviewSnapshot(answered),
      );
      expect(restored?.history).toEqual(original.history);
      expect(restored?.facts).toEqual(original.facts);
    },
  );

  it("keeps a supplemental work answer in review but drops it on editing an earlier answer", () => {
    let state = complete({
      ...itinerary,
      category: "work",
      sponsor_category: "EMPLOYER",
    });
    expect(state.facts.entry_pattern).toBeUndefined();
    state = reduce(state, {
      type: "ASK_FOLLOW_UP",
      questionId: "entry_pattern",
    });
    state = answer(state, "entry_pattern", "MULTIPLE");
    expect(state.facts.entry_pattern).toBe("MULTIPLE");
    state = reduce(state, { type: "ADVANCE" });
    state = reduce(state, { type: "REVIEW_ANSWERS" });
    expect(state.facts.entry_pattern).toBe("MULTIPLE");
    expect(state.carriedWorkAnswers).toBeUndefined();
    state = reduce(state, { type: "EDIT", questionId: "trip_scope" });
    expectQuestion(state, "trip_scope");
    expect(state.facts.entry_pattern).toBeUndefined();
    expect(state.carriedWorkAnswers).toBeUndefined();
    expect(state.facts.nationalities).toBe("IT");
  });

  it("increments attempt only on a true restart", () => {
    let state = startOffshore("tourism");
    const attempt = state.attempt;
    state = reduce(state, { type: "EDIT", questionId: "category" });
    expect(state.attempt).toBe(attempt);
    state = reduce(state, { type: "RESTART" });
    expect(state.attempt).toBe(attempt + 1);
    expect(state.facts).toEqual({});
  });

  it("SELECT_CATEGORY reuses the interview and prunes the prior branch", () => {
    let state = startOffshore("work");
    state = answer(state, "trip_scope", "single");
    state = answer(state, "sponsor_category", "EMPLOYER");
    state = answer(state, "work_payer", "yes");
    state = reduce(state, { type: "SELECT_CATEGORY", category: "study" });
    expect(state.facts.category).toBe("study");
    expect(state.facts.sponsor_category).toBeUndefined();
    expect(state.facts.work_payer).toBeUndefined();
    expectQuestion(state, "trip_scope");
  });

  it("continues a paid visit at the unanswered work sponsor and retains the trip through confirmation", () => {
    let state = startOffshore("business");
    for (const [id, value] of [
      ["trip_scope", "single"],
      ["business_activity", "exploring"],
      ["business_sponsor_confirmed", "yes"],
      ["wants_onshore_conversion", "no"],
      ["stay_days", "150"],
      ["work_indonesia_compensation", "yes"],
      ["entry_pattern", "SINGLE"],
      ["review_gate", "prior_refusal"],
    ]) {
      expectQuestion(state, id);
      state = answer(state, id, value);
    }
    state = reduce(state, { type: "ADVANCE" });
    state = reduce(state, { type: "SELECT_CATEGORY", category: "work" });
    expectQuestion(state, "sponsor_category");
    const retained = {
      nationalities: "IT",
      birth_date: "1990-02-03",
      trip_scope: "single",
      wants_onshore_conversion: "no",
      stay_days: "150",
      work_indonesia_compensation: "yes",
      entry_pattern: "SINGLE",
      review_gate: "prior_refusal",
      category: "work",
    };
    expect(state.facts).toMatchObject(retained);
    expect(state.facts.business_sponsor_confirmed).toBeUndefined();
    const resumed = restoreInterviewSnapshot(
      createInterviewSnapshot(state),
      "id",
    );
    expect(resumed?.facts).toMatchObject(retained);
    state = answer(resumed!, "sponsor_category", "EMPLOYER");
    expectQuestion(state, "work_payer");
    state = answer(state, "work_payer", "yes");
    expectQuestion(state, "work_sponsor_confirmed");
    state = answer(state, "work_sponsor_confirmed", "yes");
    expect(state.history[state.history.length - 1]).toEqual({
      kind: "confirmation",
    });
    expect(state.facts).toMatchObject(retained);
    for (const id of Object.keys(retained)) {
      expectQuestion(reduce(state, { type: "EDIT", questionId: id }), id);
    }
    let edited = reduce(state, { type: "EDIT", questionId: "trip_scope" });
    edited = answer(edited, "trip_scope", "single");
    expectQuestion(edited, "work_payer");
    expect(edited.facts).toMatchObject(retained);
    edited = reduce(edited, { type: "EDIT", questionId: "entry_pattern" });
    edited = answer(edited, "entry_pattern", "MULTIPLE");
    expect(edited.facts).toMatchObject({
      ...retained,
      entry_pattern: "MULTIPLE",
    });
    expect(
      restoreInterviewSnapshot(createInterviewSnapshot(state), "en")?.facts,
    ).toEqual(state.facts);
    state = reduce(state, { type: "SELECT_CATEGORY", category: "study" });
    expectQuestion(state, "trip_scope");
    expect(state.facts.work_indonesia_compensation).toBeUndefined();
  });
});

// ────────────────────────────────────────────────────────────────────────
// 2026-09-06 decisiveness wave (PR-3): the +1 questions that supply the
// facts the engine still asks for, and the follow-up loop that asks a
// modelled-but-unasked question instead of rendering a dead row.
// ────────────────────────────────────────────────────────────────────────

describe("PR-3 · wants_onshore_conversion is asked OFFSHORE in the invest branch only", () => {
  it("guilt: the offshore invest branch asks it exactly once, immediately before stay_days", () => {
    const ids = getCategoryQuestionIds({
      category: "invest",
      investment_vehicle: "pt_pma",
      in_indonesia: "no",
    });
    expect(ids.filter((id) => id === "wants_onshore_conversion")).toHaveLength(
      1,
    );
    expect(ids[ids.indexOf("wants_onshore_conversion") + 1]).toBe("stay_days");
  });

  it("innocence: the ONSHORE invest branch does not repeat the spine question", () => {
    // Onshore, `computeNextNode`'s `overstay_days` case already routes
    // through it — asking again in the branch would be a duplicate node.
    const ids = getCategoryQuestionIds({
      category: "invest",
      investment_vehicle: "pt_pma",
      in_indonesia: "yes",
    });
    expect(ids).not.toContain("wants_onshore_conversion");
  });

  it("innocence: no other category asks it, onshore or offshore", () => {
    for (const category of CATEGORY_KEYS) {
      if (category === "invest") continue;
      for (const inIndonesia of ["yes", "no"]) {
        expect(
          getCategoryQuestionIds({ category, in_indonesia: inIndonesia }),
        ).not.toContain("wants_onshore_conversion");
      }
    }
  });

  it("guilt: answering it offshore continues the invest branch, never the onshore spine", () => {
    // The regression this guards: `computeNextNode` matches by question id
    // BEFORE falling through to the category sequence, so the offshore
    // occurrence used to route to `application_channel` — an onshore-only
    // question the applicant had already skipped past.
    const facts: OracleFacts = {
      in_indonesia: "no",
      category: "invest",
      investment_vehicle: "pt_pma",
    };
    expect(
      computeNextNode(
        { kind: "question", questionId: "wants_onshore_conversion" },
        facts,
      ),
    ).toEqual({ kind: "question", questionId: "stay_days" });
  });

  it("innocence: the onshore spine still routes it to application_channel", () => {
    expect(
      computeNextNode(
        { kind: "question", questionId: "wants_onshore_conversion" },
        { in_indonesia: "yes", category: "invest" },
      ),
    ).toEqual({ kind: "question", questionId: "application_channel" });
  });
});

describe("PR-3 · family_sponsor_confirmed reaches the invest and other branches", () => {
  it.each(["invest", "other", "family", "diaspora"] as const)(
    "guilt: %s asks it exactly once",
    (category) => {
      const ids = getCategoryQuestionIds({
        category,
        investment_vehicle: "pt_pma",
      });
      expect(
        ids.filter((id) => id === "family_sponsor_confirmed"),
      ).toHaveLength(1);
    },
  );

  it("innocence: the branches whose covering rules do not read it are untouched", () => {
    for (const category of ["tourism", "business", "work", "study"] as const) {
      expect(getCategoryQuestionIds({ category })).not.toContain(
        "family_sponsor_confirmed",
      );
    }
  });
});

// PR-M (owner ruling 2026-09-27): the retirement branch asks the E33F-only
// penjamin sibling instead — same `family.sponsor_confirmed` fact, penjamin
// wording. The family question must not appear on the retirement branch.
describe("PR-M · retirement asks retirement_penjamin_confirmed, never the family wording", () => {
  it("guilt: every retirement basis asks the penjamin sibling exactly once and never family_sponsor_confirmed", () => {
    for (const retirementBasis of [
      "bank_deposit",
      "property",
      "passive_income",
      "family_sponsor",
    ] as const) {
      const ids = getCategoryQuestionIds({
        category: "retirement",
        retirement_basis: retirementBasis,
      });
      expect(
        ids.filter((id) => id === "retirement_penjamin_confirmed"),
      ).toHaveLength(1);
      expect(ids).not.toContain("family_sponsor_confirmed");
    }
    const undecided = getCategoryQuestionIds({
      category: "retirement",
      retirement_basis: "undecided",
      retirement_undecided_basis: "deposit_or_income",
    });
    expect(
      undecided.filter((id) => id === "retirement_penjamin_confirmed"),
    ).toHaveLength(1);
    expect(undecided).not.toContain("family_sponsor_confirmed");
  });

  it("innocence: a not-sure on the penjamin question is a conservative no, not a human-review hold", () => {
    expect(QUESTIONS.retirement_penjamin_confirmed.notSure).toEqual({
      mode: "conservative",
      conservativeValue: "no",
    });
  });
});

describe("PR-3 · work_payer reaches the remote branch", () => {
  it("guilt: remote asks it exactly once, right before the employer country", () => {
    const ids = getCategoryQuestionIds({ category: "remote" });
    expect(ids.filter((id) => id === "work_payer")).toHaveLength(1);
    expect(ids[ids.indexOf("work_payer") + 1]).toBe("remote_employer_country");
  });

  it("innocence: work still asks it once and no third branch picked it up", () => {
    expect(
      getCategoryQuestionIds({ category: "work" }).filter(
        (id) => id === "work_payer",
      ),
    ).toHaveLength(1);
    const others = CATEGORY_KEYS.filter(
      (category) => category !== "work" && category !== "remote",
    );
    for (const category of others) {
      expect(getCategoryQuestionIds({ category })).not.toContain("work_payer");
    }
  });
});

describe("seq-28 Step B · annual foreign income reaches only the remote branch", () => {
  it("guilt: remote asks it exactly once, after the employer country", () => {
    const ids = getCategoryQuestionIds({ category: "remote" });
    expect(ids.filter((id) => id === "remote_annual_income_usd")).toHaveLength(
      1,
    );
    expect(ids[ids.indexOf("remote_employer_country") + 1]).toBe(
      "remote_foreign_employment_agreement_confirmed",
    );
    expect(
      ids[ids.indexOf("remote_foreign_employment_agreement_confirmed") + 1],
    ).toBe("remote_annual_income_usd");
    expect(ids[ids.indexOf("remote_annual_income_usd") + 1]).toBe(
      "remote_pt_pma",
    );
  });

  it("innocence: no other category asks it", () => {
    for (const category of CATEGORY_KEYS.filter(
      (candidate) => candidate !== "remote",
    )) {
      expect(getCategoryQuestionIds({ category })).not.toContain(
        "remote_annual_income_usd",
      );
    }
  });
});

describe("PR-3 · work_role is gone from every live sequence (owner ruling 6)", () => {
  it("guilt: no category sequence names it and the registry has no entry", () => {
    for (const category of CATEGORY_KEYS) {
      expect(getCategoryQuestionIds({ category })).not.toContain("work_role");
    }
    expect(Object.prototype.hasOwnProperty.call(QUESTIONS, "work_role")).toBe(
      false,
    );
  });

  it("innocence: the work branch still collects every fact E23 reads", () => {
    // `el.e23-employment-support` requires `intent.purposes`,
    // `work.employer_is_indonesian_entity` and
    // `work.indonesian_work_sponsor_confirmed` — deleting the role
    // question must not have taken any of them with it.
    const ids = getCategoryQuestionIds({ category: "work" });
    expect(ids).toContain("work_payer");
    expect(ids).toContain("work_sponsor_confirmed");
    expect(ids).toContain("work_indonesia_compensation");
  });
});

describe("PR-3 · the second_home branch (owner ruling 3)", () => {
  it("guilt: each basis serves the property-title filter and the evidence its E33 support rule reads", () => {
    expect(
      getCategoryQuestionIds({
        category: "second_home",
        secondhome_basis: "property",
      }),
    ).toEqual(["secondhome_basis", "secondhome_property_title", "stay_days"]);
    expect(
      getCategoryQuestionIds({
        category: "second_home",
        secondhome_basis: "property",
        secondhome_property_title: "completed_strata",
      }),
    ).toEqual([
      "secondhome_basis",
      "secondhome_property_title",
      "secondhome_property_value_usd",
      "stay_days",
    ]);
    expect(
      getCategoryQuestionIds({
        category: "second_home",
        secondhome_basis: "property",
        secondhome_property_title: "non_qualifying_leasehold_villa_offplan",
      }),
    ).toEqual(["secondhome_basis", "secondhome_property_title", "stay_days"]);
    expect(
      getCategoryQuestionIds({
        category: "invest",
        investment_vehicle: "property",
        secondhome_property_title: "non_qualifying_leasehold_villa_offplan",
      }),
    ).toEqual([
      "sponsor_category",
      "investment_vehicle",
      "secondhome_property_title",
      "stay_days",
    ]);
    expect(
      getCategoryQuestionIds({
        category: "invest",
        investment_vehicle: "property",
        secondhome_property_title: "completed_strata",
      }),
    ).toEqual([
      "sponsor_category",
      "investment_vehicle",
      "secondhome_property_title",
      "secondhome_property_value_usd",
      "stay_days",
    ]);
    expect(
      getCategoryQuestionIds({
        category: "second_home",
        secondhome_basis: "bank_deposit",
      }),
    ).toEqual([
      "secondhome_basis",
      "secondhome_deposit_usd",
      "secondhome_state_bank",
      "secondhome_own_name",
      "stay_days",
    ]);
  });

  it("innocence: before the basis is answered no evidence question is asked", () => {
    expect(getCategoryQuestionIds({ category: "second_home" })).toEqual([
      "secondhome_basis",
      "stay_days",
    ]);
  });

  it("guilt: the retirement property branch shares the same strata-title gate before asking USD value (NC-08 / F3)", () => {
    expect(
      getCategoryQuestionIds({
        category: "retirement",
        retirement_basis: "property",
      }),
    ).toEqual([
      "retirement_basis",
      "secondhome_property_title",
      // Added (PR-D3, D3-3): `property` now asks the same E33F fallback
      // pair every other retirement basis does — see flow.ts. PR-M: the
      // sponsor half of the pair is the penjamin wording.
      "secondhome_passive_income_usd",
      "retirement_penjamin_confirmed",
      "stay_days",
    ]);
    expect(
      getCategoryQuestionIds({
        category: "retirement",
        retirement_basis: "property",
        secondhome_property_title: "completed_strata",
      }),
    ).toEqual([
      "retirement_basis",
      "secondhome_property_title",
      "secondhome_property_value_usd",
      "secondhome_passive_income_usd",
      "retirement_penjamin_confirmed",
      "stay_days",
    ]);
    expect(
      getCategoryQuestionIds({
        category: "retirement",
        retirement_basis: "property",
        secondhome_property_title: "non_qualifying_leasehold_villa_offplan",
      }),
    ).toEqual([
      "retirement_basis",
      "secondhome_property_title",
      "secondhome_passive_income_usd",
      "retirement_penjamin_confirmed",
      "stay_days",
    ]);
  });
});

describe("PR-3 · diaspora serves the FAMILY question set (owner ruling 4)", () => {
  it("guilt: the diaspora sequence is its two context questions plus the family branch verbatim", () => {
    const facts: OracleFacts = {
      family_relation: "PARENT",
      family_sponsor_nationalities: "ID",
    };
    expect(getCategoryQuestionIds({ ...facts, category: "diaspora" })).toEqual([
      "diaspora_connection",
      "diaspora_documents",
      ...getCategoryQuestionIds({ ...facts, category: "family" }),
    ]);
  });

  it("guilt: a diaspora STEPCHILD interview reaches the stepchild evidence questions", () => {
    const ids = getCategoryQuestionIds({
      category: "diaspora",
      family_relation: "STEPCHILD",
    });
    expect(ids).toContain("family_stepchild_marriage_certificate_confirmed");
    expect(ids).toContain("family_stepchild_birth_certificate_confirmed");
  });

  it("innocence: the family tile keeps its own sequence, with no diaspora questions", () => {
    const ids = getCategoryQuestionIds({ category: "family" });
    expect(ids).not.toContain("diaspora_connection");
    expect(ids).not.toContain("diaspora_documents");
    expect(ids[0]).toBe("sponsor_category");
  });
});

describe("PR-3 · ASK_FOLLOW_UP appends, and never destroys the interview", () => {
  function atVerdict(): FlowState {
    let state = startOffshore("tourism");
    state = answer(state, "trip_scope", "single");
    state = answer(state, "stay_days", "30");
    state = answer(state, "entry_pattern", "SINGLE");
    state = answer(state, "review_gate", "none");
    state = reduce(state, { type: "ADVANCE" });
    expect(state.history[state.history.length - 1]).toEqual({
      kind: "verdict",
    });
    return state;
  }

  it("guilt: appends the never-asked question and keeps every fact already answered", () => {
    const before = atVerdict();
    const after = reduce(before, {
      type: "ASK_FOLLOW_UP",
      questionId: "study_level",
    });
    expect(after.history).toEqual([
      ...before.history,
      { kind: "question", questionId: "study_level" },
    ]);
    expect(after.facts).toEqual(before.facts);
    expect(after.attempt).toBe(before.attempt);
    expect(after.pendingFollowUp).toBe("study_level");
  });

  it("guilt: EDIT on the same absent target would have wiped the interview — the contrast is the point", () => {
    const before = atVerdict();
    const wiped = reduce(before, { type: "EDIT", questionId: "study_level" });
    expect(wiped.facts).toEqual({});
    expect(wiped.attempt).toBe(before.attempt + 1);
  });

  it("ignores a repeated answer on the review gate and on ordinary questions", () => {
    const verdict = atVerdict();
    const gate = reduce(verdict, { type: "EDIT", questionId: "review_gate" });
    for (const action of [
      { type: "ANSWER", questionId: "review_gate", value: "none" },
      { type: "SKIP", questionId: "review_gate" },
    ] as const) {
      const reviewed = reduce(gate, action);
      expect(reviewed.history[reviewed.history.length - 1]).toEqual({
        kind: "confirmation",
      });
      expect(reduce(reviewed, action)).toBe(reviewed);
      const submitted = reduce(reviewed, { type: "ADVANCE" });
      expect(reduce(submitted, action)).toBe(submitted);
    }
    const start = reduce(initialFlowState("en"), { type: "ADVANCE" });
    const permits = answer(start, "in_indonesia", "no");
    expectQuestion(permits, "holds_stay_permit");
    expect(
      reduce(permits, {
        type: "ANSWER",
        questionId: "in_indonesia",
        value: "yes",
      }),
    ).toBe(permits);
    expect(reduce(permits, { type: "SKIP", questionId: "in_indonesia" })).toBe(
      permits,
    );
  });

  it("ignores duplicate supplemental answer and skip events at review", () => {
    const pending = reduce(atVerdict(), {
      type: "ASK_FOLLOW_UP",
      questionId: "wants_onshore_conversion",
    });
    for (const action of [
      { type: "ANSWER", questionId: "wants_onshore_conversion", value: "yes" },
      { type: "SKIP", questionId: "wants_onshore_conversion" },
    ] as const) {
      const reviewed = reduce(pending, action);
      expect(reduce(reviewed, action)).toBe(reviewed);
      const reopened = reduce(reviewed, { type: "BACK" });
      expect(reopened.history).toEqual(pending.history);
      expect(reopened.facts).toEqual(reviewed.facts);
      const removed = reduce(reopened, { type: "BACK" });
      expect(removed.facts).toEqual(pending.facts);
      expect(removed.history[removed.history.length - 1]).toEqual({
        kind: "confirmation",
      });
    }
  });

  it("binds the evaluation clock to a single accepted review and never saves it", () => {
    const before = new Date("2026-12-29T15:59:59.999Z");
    const midnight = new Date("2026-12-29T16:00:00Z");
    const review = reduce(atVerdict(), { type: "REVIEW_ANSWERS" });
    const confirmed = reduce(review, { type: "ADVANCE", today: before });
    expect(confirmed.confirmedAt).toBe(before.getTime());
    expect(reduce(confirmed, { type: "ADVANCE", today: midnight })).toBe(
      confirmed,
    );
    const draft = createInterviewSnapshot(confirmed, before);
    expect(draft).not.toHaveProperty("confirmedAt");
    expect(
      restoreInterviewSnapshot(draft, "en", before)?.confirmedAt,
    ).toBeUndefined();
    for (const action of [
      { type: "REVIEW_ANSWERS" },
      { type: "ASK_FOLLOW_UP", questionId: "wants_onshore_conversion" },
      { type: "EDIT", questionId: "stay_days" },
      { type: "BACK" },
      { type: "RESTART" },
    ] as const)
      expect(reduce(confirmed, action).confirmedAt).toBeUndefined();
    expect(
      reduce(review, { type: "ADVANCE", today: new Date(NaN) }).confirmedAt,
    ).toBeUndefined();
  });

  it("requires confirmation of a supplemental answer before returning to the verdict", () => {
    let state = reduce(atVerdict(), {
      type: "ASK_FOLLOW_UP",
      questionId: "study_level",
    });
    state = reduce(state, {
      type: "ANSWER",
      questionId: "study_level",
      value: "POSTGRADUATE",
    });
    expect(state.history[state.history.length - 1]).toEqual({
      kind: "confirmation",
    });
    expect(state.facts.study_level).toBe("POSTGRADUATE");
    expect(state.facts.stay_days).toBe("30");
    expect(state.pendingFollowUp).toBeNull();
    const confirmed = reduce(state, { type: "ADVANCE", today: new Date() });
    expect(confirmed.history[confirmed.history.length - 1].kind).toBe(
      "verdict",
    );
  });

  it("requires confirmation of a skipped supplemental answer and records uncertainty", () => {
    let state = reduce(atVerdict(), {
      type: "ASK_FOLLOW_UP",
      questionId: "study_level",
    });
    state = reduce(state, { type: "SKIP", questionId: "study_level" });
    expect(state.history[state.history.length - 1]).toEqual({
      kind: "confirmation",
    });
    expect(state.facts.study_level).toBe("unsure");
  });

  it("innocence: an unregistered id is a no-op, not a reset", () => {
    const before = atVerdict();
    expect(
      reduce(before, { type: "ASK_FOLLOW_UP", questionId: "not-a-question" }),
    ).toBe(before);
  });

  it("refuses a forced Golden follow-up when the sponsor permit claim conflicts with E23", () => {
    const baseline = atVerdict();
    const before = {
      ...baseline,
      facts: {
        ...baseline.facts,
        family_sponsor_permit_basis: "FAMILY_REUNIFICATION",
        family_sponsor_status_code: "E23",
      },
    };
    expect(
      reduce(before, {
        type: "ASK_FOLLOW_UP",
        questionId: "family_sponsor_golden_visa_confirmed",
      }),
    ).toBe(before);
  });

  it("innocence: an ALREADY-ASKED question is a no-op — reopening it is EDIT's job", () => {
    const before = atVerdict();
    expect(
      reduce(before, { type: "ASK_FOLLOW_UP", questionId: "stay_days" }),
    ).toBe(before);
  });

  it("cancels a pending question to confirmation without reopening a verdict", () => {
    const before = atVerdict();
    const asked = reduce(before, {
      type: "ASK_FOLLOW_UP",
      questionId: "study_level",
    });
    const back = reduce(asked, { type: "BACK" });
    expect(back.history).toEqual(before.history.slice(0, -1));
    expect(back.facts).toEqual(before.facts);
    expect(back.pendingFollowUp).toBeNull();
  });

  // `pendingFollowUp` is cleared by BACK, so an applicant who answers the
  // follow-up, steps BACK onto it and answers again holds no pending id.
  // Routing that second answer by question id would drop them into
  // `review_gate` — the interview they had already finished, re-opened.
  it("requires confirmation again when re-answering a follow-up after BACK", () => {
    let state = reduce(atVerdict(), {
      type: "ASK_FOLLOW_UP",
      questionId: "study_level",
    });
    state = reduce(state, {
      type: "ANSWER",
      questionId: "study_level",
      value: "POSTGRADUATE",
    });
    state = reduce(state, { type: "BACK" });
    expectQuestion(state, "study_level");
    expect(state.pendingFollowUp).toBeNull();
    state = reduce(state, {
      type: "ANSWER",
      questionId: "study_level",
      value: "UNDERGRADUATE",
    });
    expect(state.history[state.history.length - 1]).toEqual({
      kind: "confirmation",
    });
    expect(state.facts.study_level).toBe("UNDERGRADUATE");
  });

  it("keeps two confirmed supplements in memory for expiry, editing and undo", () => {
    const base = atVerdict();
    const ask = (s: FlowState, questionId: string) =>
      reduce(s, { type: "ASK_FOLLOW_UP", questionId });
    const first = answer(ask(base, "study_level"), "study_level", "RESEARCH");
    const submitted = reduce(first, { type: "ADVANCE", today: new Date() });
    const pending = ask(submitted, "study_admission_confirmed");
    expect(reduce(pending, { type: "BACK" }).history).toEqual(first.history);
    const second = answer(pending, "study_admission_confirmed", "yes");
    const confirmed = reduce(second, { type: "ADVANCE", today: new Date() });
    expect(confirmed.history[confirmed.history.length - 1].kind).toBe(
      "verdict",
    );
    const review = reduce(confirmed, { type: "REVIEW_ANSWERS" });
    expect(review.history).toEqual(second.history);
    expect(review.facts).toEqual({
      ...base.facts,
      study_level: "RESEARCH",
      study_admission_confirmed: "yes",
    });
    expect(
      restoreInterviewSnapshot(createInterviewSnapshot(confirmed))?.facts,
    ).toEqual(base.facts);
    const edit = reduce(review, { type: "EDIT", questionId: "study_level" });
    expect(edit.facts.study_admission_confirmed).toBeUndefined();
    const corrected = answer(edit, "study_level", "OTHER");
    expect(corrected.history[corrected.history.length - 1].kind).toBe(
      "confirmation",
    );
    expect(corrected.facts).toEqual({ ...base.facts, study_level: "OTHER" });
  });

  it("never submits invalid supplemental values or facts missing from review", () => {
    const base = atVerdict();
    const pending = reduce(base, {
      type: "ASK_FOLLOW_UP",
      questionId: "study_level",
    });
    const review = answer(pending, "study_level", "RESEARCH");
    const extras: OracleFacts[] = [
      { study_level: "invalid" },
      { family_relation: "CHILD" },
    ];
    for (const extra of extras) {
      const state = { ...review, facts: { ...review.facts, ...extra } };
      const next = reduce(state, { type: "ADVANCE", today: new Date() });
      expect(next.history).toEqual(base.history.slice(0, -1));
      expect(next.facts).toEqual(base.facts);
    }
  });

  it("innocence: an ordinary in-sequence answer is unaffected by the follow-up machinery", () => {
    let state = startOffshore("tourism");
    state = answer(state, "trip_scope", "single");
    state = answer(state, "stay_days", "30");
    expectQuestion(state, "entry_pattern");
    expect(state.pendingFollowUp).toBeNull();
  });
});

// W-VO-Q (mission SAETTA-VO3): the ten seq-21 qualification questions are
// asked only where the rule that reads each one can match — the sponsor
// premise its `sponsor.type` names, on a branch whose purpose the rule
// covers (`rulepack-prod-021.source.json`, FACTS-FOR-THE-TREE.md).
describe("seq-21 qualification questions — asked only where their rule can match", () => {
  const SPONSOR_QUESTIONS = [
    "sponsor_government_invitation",
    "sponsor_government_collaboration",
    "sponsor_world_figure_invitation",
    "sponsor_diplomatic_household",
    "sponsor_trade_office",
  ];
  const ROUTE_QUESTIONS = [
    "investment_establishes_company",
    "investment_capital_market_only",
    "investment_foreign_branch",
    "investment_ikn_subsidiary",
    "investment_meets_threshold",
  ];
  const TEN = [...SPONSOR_QUESTIONS, ...ROUTE_QUESTIONS];
  const SPONSORS = QUESTIONS.sponsor_category.options.map(({ key }) => key);
  const asked = (facts: OracleFacts) =>
    TEN.filter((id) => getCategoryQuestionIds(facts).includes(id));

  it("gives each of the ten tree.*/q.*/why.* i18n labels in both languages", () => {
    // Found in the browser, not by a test: before these labels existed, the
    // (since-removed) process rail rendered the raw key
    // `tree.investment_establishes_company`.
    for (const id of TEN) {
      for (const lang of ["en", "id"] as const) {
        expect(translate(lang, `tree.${id}` as I18nKey)).not.toBe(`tree.${id}`);
        expect(translate(lang, `q.${id}` as I18nKey)).not.toBe(`q.${id}`);
        expect(translate(lang, `why.${id}` as I18nKey)).not.toBe(`why.${id}`);
      }
    }
  });

  it("registers all ten as yes/no FACT questions with no Not-sure affordance", () => {
    for (const id of TEN) {
      const question = QUESTIONS[id];
      expect(question.options.map(({ key }) => key)).toEqual(["yes", "no"]);
      expect(question.decisionMapping.kind).toBe("FACT");
      expect(question.notSure).toBeUndefined();
    }
  });

  it.each([
    ["GOVERNMENT", ["sponsor_government_invitation", "sponsor_trade_office"]],
    ["INDIVIDUAL", ["sponsor_diplomatic_household"]],
    ["NONE", ["sponsor_government_collaboration"]],
    ["EMPLOYER", []],
    ["EDUCATION", []],
    ["INVESTMENT", []],
    ["unsure", []],
  ])(
    "an EMPLOYMENT branch with sponsor %s asks exactly %j",
    (sponsor, expected) => {
      expect(asked({ category: "work", sponsor_category: sponsor })).toEqual(
        expected,
      );
      expect(
        asked({
          category: "other",
          other_paid_activity: "yes",
          sponsor_category: sponsor,
        }),
      ).toEqual(expected);
    },
  );

  it("guilt: no category outside work, paid other and invest ever asks one, whatever the sponsor", () => {
    const quiet = CATEGORY_KEYS.filter(
      (category) => category !== "work" && category !== "invest",
    );
    for (const category of quiet) {
      for (const sponsor_category of SPONSORS) {
        const facts: OracleFacts = { category, sponsor_category };
        expect(asked(facts)).toEqual([]);
        expect(asked({ ...facts, other_paid_activity: "no" })).toEqual([]);
      }
    }
  });

  it("a Second Home vehicle asks none of the ten, even with a government sponsor", () => {
    for (const investment_vehicle of ["property", "bank_deposit"]) {
      expect(
        asked({
          category: "invest",
          sponsor_category: "GOVERNMENT",
          investment_vehicle,
          investment_establishes_company: "yes",
        }),
      ).toEqual([]);
    }
  });

  it("the world-figure question needs an INVESTMENT vehicle AND a government sponsor", () => {
    const base = { category: "invest", investment_vehicle: "pt_pma" };
    expect(
      asked({ ...base, sponsor_category: "GOVERNMENT" }).includes(
        "sponsor_world_figure_invitation",
      ),
    ).toBe(true);
    for (const sponsor_category of SPONSORS.filter((s) => s !== "GOVERNMENT")) {
      expect(asked({ ...base, sponsor_category })).not.toContain(
        "sponsor_world_figure_invitation",
      );
    }
  });

  it.each([
    [
      { investment_establishes_company: "yes" },
      [
        "investment_establishes_company",
        "investment_foreign_branch",
        "investment_ikn_subsidiary",
        "investment_meets_threshold",
      ],
    ],
    [
      {
        investment_establishes_company: "no",
        investment_foreign_branch: "no",
        investment_capital_market_only: "yes",
      },
      [
        "investment_establishes_company",
        "investment_capital_market_only",
        "investment_foreign_branch",
        "investment_meets_threshold",
      ],
    ],
    [
      {
        investment_establishes_company: "no",
        investment_foreign_branch: "no",
        investment_capital_market_only: "no",
      },
      [
        "investment_establishes_company",
        "investment_capital_market_only",
        "investment_foreign_branch",
      ],
    ],
    // A stale IKN "yes" left behind by an edit to "no company" is never
    // re-asked and never read: its question is off the sequence, and
    // fact-mapper.ts sends the fact KNOWN(false) on the company answer.
    [
      {
        investment_establishes_company: "no",
        investment_foreign_branch: "no",
        investment_ikn_subsidiary: "yes",
        investment_capital_market_only: "no",
      },
      [
        "investment_establishes_company",
        "investment_capital_market_only",
        "investment_foreign_branch",
      ],
    ],
    [{}, ["investment_establishes_company", "investment_foreign_branch"]],
  ])("investment routes for %j are %j", (routeAnswers, expected) => {
    expect(
      asked({
        category: "invest",
        sponsor_category: "NONE",
        investment_vehicle: "merit",
        ...routeAnswers,
      }),
    ).toEqual(expected);
  });

  it("the capital-market vehicle keeps INVESTMENT and asks the same route questions", () => {
    expect(
      asked({
        category: "invest",
        sponsor_category: "NONE",
        investment_vehicle: "capital_market",
        investment_establishes_company: "no",
        investment_capital_market_only: "yes",
      }),
    ).toEqual([
      "investment_establishes_company",
      "investment_capital_market_only",
      "investment_foreign_branch",
      "investment_meets_threshold",
    ]);
  });

  /**
   * Council round 3 (council/journal.jsonl), on `el.e28c.capital-market`
   * (seq-21): its premises are `INVESTMENT` + `investment.capital_market_only`
   * + `investment.meets_published_threshold` — there is NO
   * "and no company is being established" conjunct. So if a stale
   * `investment_capital_market_only = "yes"` survived an edit back to "yes, I
   * am establishing a company", `fact-mapper.ts` would send it KNOWN(true) and
   * the engine would hand the same applicant E28B ("establishing a company")
   * and E28C ("capital market ONLY, without establishing a company") at once —
   * two answers that contradict each other.
   *
   * It cannot survive, and this is the measurement rather than the argument:
   * `EDIT` truncates history AT its target and `pruneFacts` then drops every
   * fact whose question is no longer in that history. The mapper reads
   * `state.facts`, so the fact it cannot see is the fact it cannot send.
   * The mirror case — a stale `investment_ikn_subsidiary` — is covered above
   * by the route table AND by an explicit KNOWN(false) in the mapper; this one
   * needs no mapper rule because the answer itself is gone.
   */
  it("innocence: an edit back to 'I am establishing a company' erases the stale capital-market answer", () => {
    const answers: Record<string, string> = {
      in_indonesia: "no",
      holds_stay_permit: "no",
      trip_scope: "single",
      category: "invest",
      sponsor_category: "NONE",
      investment_vehicle: "merit",
      investment_establishes_company: "no",
      investment_capital_market_only: "yes",
      investment_foreign_branch: "no",
      investment_meets_threshold: "yes",
    };
    /** Answer whatever question is on screen until `stopAt` is reached, using
     * the corpus generator's own default (first option / fixed synthetic
     * value) for every question this test has no opinion about. Bounded, so a
     * routing bug is a red here and never a hung suite. */
    const driveTo = (start: FlowState, stopAt: string): FlowState => {
      let state = start;
      for (let step = 0; step < 40; step += 1) {
        const head = state.history[state.history.length - 1];
        if (head.kind !== "question") break;
        if (head.questionId === stopAt) return state;
        state = answer(
          state,
          head.questionId,
          answerFor(head.questionId, answers),
        );
      }
      throw new Error(
        `never reached ${stopAt}; asked ${state.history
          .filter((n) => n.kind === "question")
          .map((n) => (n as { questionId: string }).questionId)
          .join(", ")}`,
      );
    };

    let state = initialFlowState("en");
    state = reduce(state, { type: "ADVANCE" });
    state = driveTo(state, "investment_meets_threshold");
    expect(state.facts.investment_capital_market_only).toBe("yes");
    expect(state.facts.investment_establishes_company).toBe("no");

    state = reduce(state, {
      type: "EDIT",
      questionId: "investment_establishes_company",
    });
    state = answer(state, "investment_establishes_company", "yes");

    expect(state.facts.investment_capital_market_only).toBeUndefined();
    expect(
      getCategoryQuestionIds(state.facts).includes(
        "investment_capital_market_only",
      ),
    ).toBe(false);
  });

  it("walks a government-invited employee through both sponsor questions to the verdict", () => {
    let state = startOffshore("work");
    state = answer(state, "trip_scope", "single");
    state = answer(state, "sponsor_category", "GOVERNMENT");
    expectQuestion(state, "sponsor_government_invitation");
    state = answer(state, "sponsor_government_invitation", "yes");
    expectQuestion(state, "sponsor_trade_office");
    state = answer(state, "sponsor_trade_office", "no");
    expectQuestion(state, "work_payer");
  });
});

// W-VO-Q, coverage report §B2 rows 16–17: the two corpus walks that still end
// NEEDS_INPUT at engine level. The doctrine (COMMON-ADD §B, Zero 2026-09-13)
// allows NEEDS_INPUT only as "the missing fact, re-asked by the tree" — so
// what must hold is that the interview CAN ask each blocking fact again, not
// that the walk hides it. Row 16 (`unsure` on the work sponsor) asks it in its
// own history; row 17 (`still_unsure` retirement basis) reaches it as a
// follow-up, the same question the family branch asks.
describe("§B2 rows 16–17 — the blocking fact is one the tree re-asks", () => {
  it("row 16: offshore/other/paid/sponsor_unsure asks work_sponsor_confirmed on its own walk", () => {
    const facts: OracleFacts = {
      in_indonesia: "no",
      holds_stay_permit: "no",
      category: "other",
      other_paid_activity: "yes",
      sponsor_category: "NONE",
      work_payer: "yes",
    };
    expect(getCategoryQuestionIds(facts)).toContain("work_sponsor_confirmed");
    expect(QUESTIONS.work_sponsor_confirmed.decisionMapping).toEqual({
      kind: "FACT",
      factPaths: ["work.indonesian_work_sponsor_confirmed"],
    });
  });

  it("row 17: offshore/retirement/undecided/age64/still_unsure can follow up on family_sponsor_confirmed", () => {
    const facts: OracleFacts = {
      in_indonesia: "no",
      holds_stay_permit: "no",
      category: "retirement",
      retirement_basis: "undecided",
      retirement_undecided_basis: "still_unsure",
    };
    expect(getCategoryQuestionIds(facts)).not.toContain(
      "family_sponsor_confirmed",
    );
    expect(followUpPrerequisitesMet("family_sponsor_confirmed", facts)).toBe(
      true,
    );
  });
});

// W-VO-Q item 7 (owner ruling 2026-09-14): the business visitor exploring
// whether to invest or open a business. INVESTMENT purpose (`mapPurposes`),
// so the explorer is asked what `el.d12-*` and `el.c2.business` read, and —
// only when the conversion answer excludes D12 — what the investor products
// read, so the engine is never left asking for a fact the walk skipped.
describe("business explorer — the D12 sequence", () => {
  const explorer: OracleFacts = {
    in_indonesia: "no",
    category: "business",
    business_activity: "exploring",
  };

  it("offshore, asks for sponsorship, conversion plans, stay length, local compensation and entries", () => {
    expect(getCategoryQuestionIds(explorer)).toEqual([
      "business_activity",
      "business_sponsor_confirmed",
      "wants_onshore_conversion",
      "stay_days",
      "work_indonesia_compensation",
      "entry_pattern",
    ]);
    expect(
      getCategoryQuestionIds({ ...explorer, wants_onshore_conversion: "no" }),
    ).toEqual([
      "business_activity",
      "business_sponsor_confirmed",
      "wants_onshore_conversion",
      "stay_days",
      "work_indonesia_compensation",
      "entry_pattern",
    ]);
  });

  it("onshore, never asks the conversion question twice (the spine already did)", () => {
    expect(
      getCategoryQuestionIds({
        ...explorer,
        in_indonesia: "yes",
        wants_onshore_conversion: "no",
      }),
    ).toEqual([
      "business_activity",
      "business_sponsor_confirmed",
      "stay_days",
      "work_indonesia_compensation",
      "entry_pattern",
    ]);
  });

  const INVESTOR_FACTS_AFTER_THE_STAY = [
    "business_activity",
    "business_sponsor_confirmed",
    "wants_onshore_conversion",
    "stay_days",
    "work_indonesia_compensation",
    "entry_pattern",
    "sponsor_category",
    "investment_pt_pma",
    "investment_establishes_company",
    "investment_foreign_branch",
  ];

  it("a conversion yes asks the investor facts after the stay: sponsor, PT PMA commitment, routes", () => {
    expect(
      getCategoryQuestionIds({ ...explorer, wants_onshore_conversion: "yes" }),
    ).toEqual(INVESTOR_FACTS_AFTER_THE_STAY);
    const committed = getCategoryQuestionIds({
      ...explorer,
      wants_onshore_conversion: "yes",
      sponsor_category: "GOVERNMENT",
      investment_pt_pma: "yes",
      investment_establishes_company: "yes",
    });
    expect(committed).toEqual([
      "business_activity",
      "business_sponsor_confirmed",
      "wants_onshore_conversion",
      "stay_days",
      "work_indonesia_compensation",
      "entry_pattern",
      "sponsor_category",
      "sponsor_world_figure_invitation",
      "investment_pt_pma",
      "investment_capital_idr",
      "investment_paid_up_capital_idr",
      "investment_own_shareholding_idr",
      "investment_role",
      "investment_establishes_company",
      "investment_foreign_branch",
      "investment_ikn_subsidiary",
      "investment_meets_threshold",
    ]);
  });

  it("a stay beyond D12's own bound asks the investor facts too; a stay inside it does not", () => {
    const noConversion = { ...explorer, wants_onshore_conversion: "no" };
    expect(
      getCategoryQuestionIds({
        ...noConversion,
        stay_days: String(D12_MAX_STAY_DAYS + 1),
      }),
    ).toEqual(INVESTOR_FACTS_AFTER_THE_STAY);
    expect(
      getCategoryQuestionIds({
        ...noConversion,
        stay_days: String(D12_MAX_STAY_DAYS),
      }),
    ).toEqual([
      "business_activity",
      "business_sponsor_confirmed",
      "wants_onshore_conversion",
      "stay_days",
      "work_indonesia_compensation",
      "entry_pattern",
    ]);
  });

  /** The SIGNED pack and the CANDIDATE source pack are resolved SEPARATELY,
   * and the constant must equal BOTH bounds.
   *
   * Reading only "the highest sequence on disk" was an under-match (council
   * round 6, council/journal.jsonl): a future window could move the bound in
   * an unsigned source pack AND in this constant together, leave the signed
   * pack — the one production actually evaluates — at the old bound, and this
   * test would still be green while the live interview asked the investor
   * questions at the wrong day count. Measured when the finding was taken:
   * sequences 1-19 carry `lte 180`, sequence 20 (signed, in force) and
   * sequence 21-31 carry `lte 360`; seq 32 (source, candidate) carries `lte 180`
   * (owner ruling 2026-10-19), so the signed side was red until the signed
   * seq-32 file lands. If they ever disagree,
   * the constant cannot satisfy both and the red names which side moved. */
  it("D12_MAX_STAY_DAYS is the stay bound of el.d12-multi-entry-support in BOTH the highest signed pack and the highest source pack", () => {
    const packs = path.resolve(
      path.dirname(fileURLToPath(import.meta.url)),
      "../../../../../../backend-rag/backend/services/visa_engine/contracts/packs",
    );
    type Pack = { sequence: number; rules: Array<Record<string, unknown>> };
    const highest: Record<"signed" | "source", Pack | null> = {
      signed: null,
      source: null,
    };
    for (const name of fs.readdirSync(packs)) {
      const match = /^rulepack-prod-\d+\.(signed|source)\.json$/.exec(name);
      if (!match) continue;
      const kind = match[1] as "signed" | "source";
      const raw = JSON.parse(fs.readFileSync(path.join(packs, name), "utf-8"));
      const payload = (raw.payload ?? raw) as {
        sequence?: number;
        rules?: Array<Record<string, unknown>>;
      };
      if (typeof payload.sequence !== "number" || !payload.rules) continue;
      const best = highest[kind];
      if (best === null || payload.sequence > best.sequence) {
        highest[kind] = { sequence: payload.sequence, rules: payload.rules };
      }
    }
    const stayBound = (pack: Pack | null): unknown => {
      const rule = pack?.rules.find(
        (r) => r.rule_id === "el.d12-multi-entry-support",
      ) as { when: { args: Array<Record<string, unknown>> } } | undefined;
      return rule?.when.args.find(
        (arg) => arg.op === "lte" && arg.fact === "intent.stay_days",
      )?.value;
    };
    // Both lanes must be present: an empty one would make its assertion
    // vacuously true against `undefined`, which is the failure shape this
    // test exists to refuse.
    expect(highest.signed?.sequence ?? 0).toBeGreaterThanOrEqual(20);
    expect(highest.source?.sequence ?? 0).toBeGreaterThanOrEqual(20);
    expect(stayBound(highest.signed)).toBe(D12_MAX_STAY_DAYS);
    expect(stayBound(highest.source)).toBe(D12_MAX_STAY_DAYS);
  });

  it("the capital-market vehicle asks the PT PMA commitment, and the capital questions only after a yes", () => {
    const base: OracleFacts = {
      category: "invest",
      sponsor_category: "NONE",
      investment_vehicle: "capital_market",
    };
    const ids = getCategoryQuestionIds(base);
    expect(ids).toContain("investment_pt_pma");
    expect(ids).not.toContain("investment_capital_idr");
    expect(
      getCategoryQuestionIds({ ...base, investment_pt_pma: "yes" }),
    ).toEqual(
      expect.arrayContaining([
        "investment_capital_idr",
        "investment_paid_up_capital_idr",
        "investment_own_shareholding_idr",
        "investment_role",
      ]),
    );
  });

  it("asks the E28D/E28F company role for a foreign branch outside PT PMA, without duplicating PT PMA's role", () => {
    const capitalMarketForeignBranch: OracleFacts = {
      category: "invest",
      sponsor_category: "NONE",
      investment_vehicle: "capital_market",
      investment_pt_pma: "no",
      investment_establishes_company: "yes",
      investment_foreign_branch: "yes",
      investment_ikn_subsidiary: "yes",
      investment_meets_threshold: "yes",
    };
    expect(getCategoryQuestionIds(capitalMarketForeignBranch)).toEqual(
      expect.arrayContaining(["investment_role"]),
    );

    const ptPmaForeignBranch = getCategoryQuestionIds({
      ...capitalMarketForeignBranch,
      investment_vehicle: "pt_pma",
      investment_pt_pma: "yes",
    });
    expect(ptPmaForeignBranch.filter((id) => id === "investment_role")).toEqual(
      ["investment_role"],
    );

    expect(
      getCategoryQuestionIds({
        ...capitalMarketForeignBranch,
        investment_foreign_branch: "no",
      }),
    ).not.toContain("investment_role");
    expect(
      getCategoryQuestionIds({
        ...capitalMarketForeignBranch,
        investment_foreign_branch: "unsure",
      }),
    ).not.toContain("investment_role");

    expect(
      getCategoryQuestionIds({
        ...capitalMarketForeignBranch,
        investment_role: "SHAREHOLDER_DIRECTOR",
      }).filter((id) => id === "investment_role"),
    ).toEqual(["investment_role"]);
    expect(
      computeNextNode(
        { kind: "question", questionId: "investment_role" },
        {
          ...capitalMarketForeignBranch,
          investment_role: "SHAREHOLDER_DIRECTOR",
        },
      ),
    ).toEqual({ kind: "question", questionId: "family_sponsor_confirmed" });

    for (const investment_pt_pma of ["no", "unsure"]) {
      expect(
        getCategoryQuestionIds({
          ...capitalMarketForeignBranch,
          investment_vehicle: "pt_pma",
          investment_pt_pma,
        }).filter((id) => id === "investment_role"),
      ).toEqual(["investment_role"]);
    }

    for (const investment_pt_pma of ["yes", "no", "unsure"]) {
      const ids = getCategoryQuestionIds({
        ...explorer,
        wants_onshore_conversion: "yes",
        investment_pt_pma,
        investment_foreign_branch: "yes",
      });
      expect(ids.filter((id) => id === "investment_role")).toEqual([
        "investment_role",
      ]);
    }
  });

  it("asks the same trip facts when surveys also include meetings", () => {
    expect(
      getCategoryQuestionIds({
        ...explorer,
        business_activity: "exploring_meetings",
      }),
    ).toEqual(getCategoryQuestionIds(explorer));
  });

  it("guilt: every other business answer keeps the meetings sequence", () => {
    for (const { key } of QUESTIONS.business_activity.options) {
      if (key === "exploring" || key === "exploring_meetings") continue;
      expect(
        getCategoryQuestionIds({
          ...explorer,
          business_activity: key,
          wants_onshore_conversion: "yes",
        }),
      ).toEqual([
        "business_activity",
        "work_indonesia_compensation",
        "stay_days",
        "entry_pattern",
      ]);
    }
  });

  it("walks an offshore explorer to the verdict through the real reducer", () => {
    let state = startOffshore("business");
    state = answer(state, "trip_scope", "single");
    state = answer(state, "business_activity", "exploring");
    state = answer(state, "business_sponsor_confirmed", "no");
    state = answer(state, "wants_onshore_conversion", "no");
    state = answer(state, "stay_days", "90");
    state = answer(state, "work_indonesia_compensation", "no");
    state = answer(state, "entry_pattern", "SINGLE");
    expectQuestion(state, "review_gate");
  });

  it.each([180, 181, 360])(
    "keeps an offshore, unsponsored explorer on the D12-compatible route at %i days",
    (stay_days) => {
      expect(
        getCategoryQuestionIds({
          category: "business",
          business_activity: "exploring",
          in_indonesia: "no",
          business_sponsor_confirmed: "no",
          wants_onshore_conversion: "no",
          stay_days: String(stay_days),
        }),
      ).toEqual([
        "business_activity",
        "business_sponsor_confirmed",
        "wants_onshore_conversion",
        "stay_days",
        "work_indonesia_compensation",
        "entry_pattern",
      ]);
    },
  );

  it("routes an offshore, unsponsored explorer above 360 days to investment facts", () => {
    expect(
      getCategoryQuestionIds({
        category: "business",
        business_activity: "exploring",
        in_indonesia: "no",
        business_sponsor_confirmed: "no",
        wants_onshore_conversion: "no",
        stay_days: "361",
      }),
    ).toEqual(
      expect.arrayContaining([
        "stay_days",
        "sponsor_category",
        "investment_pt_pma",
      ]),
    );
  });
});

describe("R2 · the retirement-age notice (owner decision 2026-10-11)", () => {
  const utc = (iso: string) => new Date(`${iso}T00:00:00Z`);

  /** Offshore spine to the answered trip scope, clock injected on every step. */
  function atTripScope(category: string, birth: string, today: Date) {
    let state = initialFlowState("en");
    state = reduce(state, { type: "ADVANCE" });
    state = answer(state, "in_indonesia", "no", today);
    state = answer(state, "holds_stay_permit", "no", today);
    state = answer(state, "nationalities", "IT", today);
    state = answer(state, "birth_date", birth, today);
    state = answer(state, "category", category, today);
    return answer(state, "trip_scope", "single", today);
  }

  it("pins RETIREMENT_MIN_AGE to hf.e33e / hf.e33f age-below-55 in the newest signed pack", () => {
    const packs = path.resolve(
      path.dirname(fileURLToPath(import.meta.url)),
      "../../../../../../backend-rag/backend/services/visa_engine/contracts/packs",
    );
    let newest: {
      sequence: number;
      rules: { rule_id: string; when?: { op?: string; value?: unknown } }[];
    } | null = null;
    for (const name of fs.readdirSync(packs)) {
      if (!/^rulepack-prod-\d+\.signed\.json$/.test(name)) continue;
      const payload = JSON.parse(
        fs.readFileSync(path.join(packs, name), "utf-8"),
      ).payload;
      if (newest === null || payload.sequence > newest.sequence) {
        newest = payload;
      }
    }
    expect(newest).not.toBeNull();
    for (const ruleId of ["hf.e33e.age-below-55", "hf.e33f.age-below-55"]) {
      const rule = newest!.rules.find((r) => r.rule_id === ruleId);
      expect(
        rule,
        `${ruleId} is absent from the newest signed pack`,
      ).toBeDefined();
      // seq-28 scopes the age filter to RETIREMENT, so the leaf sits under an
      // `all`; older packs carry it bare.
      const when = rule!.when as { op?: string; args?: unknown[] };
      const leaves = when.op === "all" ? (when.args ?? []) : [when];
      expect(leaves).toContainEqual(
        expect.objectContaining({
          fact: "derived.age_years",
          op: "lt",
          value: RETIREMENT_MIN_AGE,
        }),
      );
    }
  });

  it.each([
    // The engine's own boundary rows (test_fact_registry.py::TestDeriveAgeYears).
    ["1971-09-06", "2026-09-05", 54],
    ["1971-09-06", "2026-09-06", 55],
    ["1972-02-29", "2027-02-28", 54],
    ["1972-02-29", "2027-03-01", 55],
    ["1972-02-29", "2028-02-28", 55],
    ["1972-02-29", "2028-02-29", 56],
  ] as const)(
    "ageYearsAt(%s at %s) = %i, like derived.age_years",
    (birth, at, years) => {
      expect(ageYearsAt(birth, utc(at))).toBe(years);
    },
  );

  it("ageYearsAt is null for a missing, malformed or future date of birth", () => {
    expect(ageYearsAt(undefined, utc("2026-10-11"))).toBeNull();
    expect(ageYearsAt("not-a-date", utc("2026-10-11"))).toBeNull();
    expect(ageYearsAt("2027-01-01", utc("2026-10-11"))).toBeNull();
  });

  it("matches the fact registry's Asia/Makassar birthday across both midnights", () => {
    // The engine derives age on effective_at.astimezone(GARUDA_CIVIL_TIMEZONE).
    expect(ageYearsAt("1971-09-06", new Date("2026-09-05T15:59:59Z"))).toBe(54);
    expect(ageYearsAt("1971-09-06", new Date("2026-09-05T16:00:00Z"))).toBe(55);
    expect(ageYearsAt("1971-09-06", new Date("2026-09-05T23:59:59Z"))).toBe(55);
    expect(ageYearsAt("1971-09-06", new Date("2026-09-06T00:00:00Z"))).toBe(55);
  });

  it("guilt: age 54 on the retirement tile is shown the notice after trip_scope, before the branch", () => {
    const today = utc("2026-09-05");
    const state = atTripScope("retirement", "1971-09-06", today);
    expectQuestion(state, "retirement_age_notice");
  });

  it("innocence: age 55 exactly (the birthday itself) never sees it", () => {
    const today = utc("2026-09-06");
    const state = atTripScope("retirement", "1971-09-06", today);
    expectQuestion(state, "retirement_basis");
  });

  it("leap-day birth: still 54 on 28 Feb 2027, the notice goes away on 1 March", () => {
    expect(
      shouldShowRetirementAgeNotice(
        { category: "retirement", birth_date: "1972-02-29" },
        utc("2027-02-28"),
      ),
    ).toBe(true);
    expect(
      shouldShowRetirementAgeNotice(
        { category: "retirement", birth_date: "1972-02-29" },
        utc("2027-03-01"),
      ),
    ).toBe(false);
  });

  it("innocence: other categories and unusable birth dates never see it", () => {
    const young = "1990-02-03";
    const today = utc("2026-10-11");
    for (const category of CATEGORY_KEYS.filter((c) => c !== "retirement")) {
      expect(
        shouldShowRetirementAgeNotice({ category, birth_date: young }, today),
        category,
      ).toBe(false);
    }
    expect(
      shouldShowRetirementAgeNotice({ category: "retirement" }, today),
    ).toBe(false);
    expect(
      shouldShowRetirementAgeNotice(
        { category: "retirement", birth_date: "2099-01-01" },
        today,
      ),
    ).toBe(false);
  });

  it("Continue is fail-open: it records one value and the unchanged retirement branch follows", () => {
    const today = utc("2026-10-11");
    let state = atTripScope("retirement", "1990-02-03", today);
    expectQuestion(state, "retirement_age_notice");
    state = answer(state, "retirement_age_notice", "continue", today);
    expectQuestion(state, "retirement_basis");
    expect(state.facts.retirement_age_notice).toBe("continue");
    // The branch itself is untouched by the notice.
    expect(getCategoryQuestionIds({ category: "retirement" })[0]).toBe(
      "retirement_basis",
    );
  });

  it("Change my answers: editing the date of birth past 55 drops the notice and its answer", () => {
    const today = utc("2026-10-11");
    let state = atTripScope("retirement", "1990-02-03", today);
    state = answer(state, "retirement_age_notice", "continue", today);
    state = reduce(state, { type: "EDIT", questionId: "birth_date" });
    expect(state.facts.retirement_age_notice).toBeUndefined();
    state = answer(state, "birth_date", "1960-01-01", today);
    state = answer(state, "category", "retirement", today);
    state = answer(state, "trip_scope", "single", today);
    expectQuestion(state, "retirement_basis");
  });

  it("Look at Second Home: SELECT_CATEGORY leaves the notice behind and asks the Second Home questions", () => {
    const today = utc("2026-10-11");
    let state = atTripScope("retirement", "1990-02-03", today);
    state = reduce(state, {
      type: "SELECT_CATEGORY",
      category: "second_home",
      today,
    });
    expect(state.facts.category).toBe("second_home");
    expect(state.history).not.toContainEqual({
      kind: "question",
      questionId: "retirement_age_notice",
    });
    state = answer(state, "trip_scope", "single", today);
    expectQuestion(state, "secondhome_basis");
  });

  it("names the 55th birthday in the visitor's language, in UTC", () => {
    const facts = { category: "retirement", birth_date: "1972-02-29" };
    expect(retirementAgeNoticeDate(facts, "en")).toBe("1 March 2027");
    expect(retirementAgeNoticeDate(facts, "id")).toBe("1 Maret 2027");
    expect(retirementAgeNoticeDate({ birth_date: "1971-09-06" }, "en")).toBe(
      "6 September 2026",
    );
  });

  it("the copy carries the {{date}} placeholder and claims nothing about any product", () => {
    for (const language of ["en", "id"] as const) {
      const hint = translate(
        language,
        "q.retirement_age_notice.hint" as I18nKey,
      );
      expect(hint).toContain("{{date}}");
      expect(hint).toContain("55");
    }
  });
});
