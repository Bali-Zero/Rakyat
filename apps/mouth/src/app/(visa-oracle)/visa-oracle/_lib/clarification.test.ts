import { describe, expect, it } from "vitest";
import type { VisaOracleFactPath } from "./visa-oracle-contract";
import {
  buildEngineOutcome,
  shouldOfferWorkAssessment,
} from "./engine-adapter";
import { translate, type I18nKey } from "./i18n";
import { QUESTIONS, type OracleFacts } from "./tree";
import { makeVisaOracleResponse } from "./visa-oracle-test-fixture";

function ask(
  paths: VisaOracleFactPath[],
  facts: OracleFacts,
  editable = Object.keys(facts),
) {
  const response = makeVisaOracleResponse("NEEDS_INPUT");
  response.decision.missing_facts = paths;
  const out = buildEngineOutcome(response, {
    facts,
    editableQuestionIds: editable,
  });
  if (out.state !== "NEEDS_INPUT") throw Error(out.state);
  expect(out.missingInputs.map((i) => i.code)).toEqual(paths);
  expect(out.candidates).toHaveLength(0);
  return out.nextInput;
}

const sponsor: VisaOracleFactPath[] = [
  "family.sponsor_confirmed",
  "person.birth_date",
];
const location: VisaOracleFactPath[] = ["immigration.overstay_days"];
const deposit: VisaOracleFactPath[] = [
  "secondhome.bank_deposit_at_state_bank",
  "secondhome.bank_deposit_in_own_name",
  "secondhome.bank_deposit_usd",
  "secondhome.qualifying_property_value_usd",
];
const income: VisaOracleFactPath[] = ["secondhome.passive_monthly_income_usd"];
const bridge = { category: "other", other_purpose: "permit_transition" };
describe("one next step from this interview", () => {
  it.each<[string, VisaOracleFactPath[], OracleFacts]>([
    ["birth_date", sponsor, { ...bridge, birth_date: "unsure" }],
    ["birth_date", sponsor, { category: "tourism", birth_date: "unsure" }],
    [
      "birth_date",
      sponsor,
      {
        category: "business",
        business_sponsor_confirmed: "unsure",
        birth_date: "unsure",
      },
    ],
    ["in_indonesia", location, { in_indonesia: "unsure" }],
    [
      "secondhome_basis",
      deposit,
      { category: "second_home", secondhome_basis: "unsure" },
    ],
    [
      "retirement_basis",
      income,
      { category: "retirement", retirement_basis: "unsure" },
    ],
    [
      "retirement_undecided_basis",
      income,
      {
        category: "retirement",
        retirement_basis: "undecided",
        retirement_undecided_basis: "still_unsure",
      },
    ],
    [
      "investment_pt_pma",
      [
        "investment.own_shareholding_idr",
        "investment.paid_up_capital_idr",
        "investment.pt_pma_committed",
        "investment.sponsoring_company_confirmed",
      ],
      { category: "business", investment_pt_pma: "unsure" },
    ],
  ])(
    "reopens the prerequisite %s and explains it in both languages",
    (id, paths, facts) => {
      const next = ask(paths, facts);
      expect(next?.questionId).toBe(id);
      expect(next?.followUp).toBeUndefined();
      for (const lang of ["en", "id"] as const) {
        const q = QUESTIONS[id];
        expect(next?.message[lang]).toBe(translate(lang, q.i18nKey as I18nKey));
        expect(next?.why?.[lang]).toBe(
          translate(lang, q.whyWeAsk?.i18nKey as I18nKey),
        );
        expect(next?.why?.[lang]).not.toMatch(/{{|^why\.|^$/);
      }
    },
  );
  it.each<[VisaOracleFactPath, string, boolean]>([
    ["person.birth_date", "birth_date", false],
    ["sponsor.type", "sponsor_category", true],
  ])(
    "offers the paid-work switch only at the sponsor step (%s)",
    (path, id, switchWork) => {
      const facts = {
        category: "business",
        business_activity: "meetings",
        work_indonesia_compensation: "yes",
        [id]: "unsure",
      };
      const response = makeVisaOracleResponse("NEEDS_INPUT");
      response.decision.missing_facts = [path];
      const out = buildEngineOutcome(response, {
        facts,
        editableQuestionIds: Object.keys(facts),
      });
      expect(shouldOfferWorkAssessment(out, facts)).toBe(switchWork);
    },
  );
  it("revisits location before birth when correcting both answers would rewind the interview", () => {
    const inputs = [...sponsor, ...location];
    for (const order of [inputs, [...inputs].reverse()]) {
      expect(
        ask(order, {
          in_indonesia: "unsure",
          birth_date: "unsure",
          category: "tourism",
        })?.questionId,
      ).toBe("in_indonesia");
    }
  });
  it("does not append a sponsor answer that the transition mapper cannot use", () => {
    expect(ask(sponsor.slice(0, 1), bridge)?.questionId).toBeUndefined();
  });
  it("keeps an eligible supplemental question for a minor", () => {
    expect(
      ask(sponsor.slice(0, 1), { category: "work", birth_date: "2012-01-01" }),
    ).toMatchObject({ questionId: "family_sponsor_confirmed", followUp: true });
  });
  it("does not guess at missing history, decisive existing answers or unrelated categories", () => {
    expect(
      ask(location, { in_indonesia: "unsure" }, [])?.questionId,
    ).toBeUndefined();
    expect(ask(location, { in_indonesia: "no" })?.questionId).toBeUndefined();
    expect(
      ask(deposit, {
        category: "second_home",
        secondhome_basis: "bank_deposit",
      })?.questionId,
    ).not.toBe("secondhome_basis");
    expect(
      ask(income, { category: "tourism", retirement_basis: "unsure" })
        ?.questionId,
    ).not.toBe("retirement_basis");
  });
});
