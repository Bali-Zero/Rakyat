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
  it.each<
    [string, string, VisaOracleFactPath, VisaOracleFactPath, OracleFacts]
  >([
    [
      "nationalities",
      "birth_date",
      "person.nationalities",
      "person.birth_date",
      { category: "tourism" },
    ],
    [
      "overstay_days",
      "birth_date",
      "immigration.overstay_days",
      "person.birth_date",
      { in_indonesia: "yes", category: "tourism" },
    ],
    [
      "nationalities",
      "family_sponsor_confirmed",
      "person.nationalities",
      "family.sponsor_confirmed",
      { category: "family", guardian_consent: "yes" },
    ],
    [
      "remote_clients",
      "remote_compensation",
      "work.serves_indonesian_clients",
      "work.indonesia_source_compensation",
      { category: "remote" },
    ],
  ])(
    "returns to the unanswered %s before editing %s",
    (earlier, later, path, other, base) => {
      // Deliberately reverse insertion order. Only the interview records the walk.
      const facts = { ...base, [later]: "unsure", [earlier]: "unsure" };
      for (const fields of [
        [other, path],
        [path, other],
      ]) {
        const editable = [earlier, later];
        const next = ask(fields, facts, editable);
        expect(next).toMatchObject({
          code: path,
          questionId: earlier,
          sourceIds: [],
        });
        expect(next?.followUp).toBeUndefined();
        for (const lang of ["en", "id"] as const) {
          expect(next?.message[lang]).toBe(
            translate(lang, QUESTIONS[earlier].i18nKey as I18nKey),
          );
          expect(next?.why?.[lang]).toBe(
            translate(lang, QUESTIONS[earlier].whyWeAsk!.i18nKey as I18nKey),
          );
        }
        expect(editable).toEqual([earlier, later]);
      }
    },
  );
  it("does not reopen an earlier nationality without both a request and an editable unknown", () => {
    const fields: VisaOracleFactPath[] = [
      "person.birth_date",
      "person.nationalities",
    ];
    const facts = {
      birth_date: "unsure",
      nationalities: "unsure",
      category: "tourism",
    };
    const history = ["nationalities", "birth_date"];
    expect(
      ask(fields, { ...facts, nationalities: "IT" }, history)?.questionId,
    ).toBe("birth_date");
    expect(ask(fields, { birth_date: "unsure" }, history)?.questionId).toBe(
      "birth_date",
    );
    expect(ask(["person.birth_date"], facts, history)?.questionId).toBe(
      "birth_date",
    );
    expect(ask(fields, facts, ["birth_date"])?.questionId).toBe("birth_date");
    expect(
      ask(fields, facts, ["birth_date", "nationalities"])?.questionId,
    ).toBe("birth_date");
  });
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
  it.each<[string, VisaOracleFactPath]>([
    [
      "remote_foreign_employment_agreement_confirmed",
      "work.foreign_employment_agreement_confirmed",
    ],
    [
      "family_sponsor_golden_visa_confirmed",
      "family.sponsor_golden_visa_confirmed",
    ],
  ])("keeps the existing action when %s is a document hint", (id, path) => {
    const basics = { [id]: "unsure", nationalities: "unsure" };
    // This first response must keep an Edit action and the second must
    // keep the instruction to consult the document, in either walk order.
    for (const order of [
      [id, "nationalities"],
      ["nationalities", id],
    ]) {
      expect(
        ask(["person.nationalities", path], basics, order)?.questionId,
      ).toBe("nationalities");
      expect(
        ask([path, "person.nationalities"], basics, order)?.questionId,
      ).toBe(id);
    }
  });
  it("recognises the specific second unknown on the retirement branch", () => {
    const facts = {
      category: "retirement",
      nationalities: "unsure",
      retirement_basis: "undecided",
      retirement_undecided_basis: "still_unsure",
    };
    for (const fields of [
      ["person.nationalities", ...income],
      [...income, "person.nationalities"],
    ] as VisaOracleFactPath[][]) {
      expect(ask(fields, facts)?.questionId).toBe("nationalities");
      expect(ask(fields, { ...facts, nationalities: "IT" })?.questionId).toBe(
        "retirement_undecided_basis",
      );
      expect(
        ask(fields, facts, ["retirement_undecided_basis", "nationalities"])
          ?.questionId,
      ).toBe("retirement_undecided_basis");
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
