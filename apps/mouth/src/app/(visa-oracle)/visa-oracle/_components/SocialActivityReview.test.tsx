import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { buildEngineOutcome } from "../_lib/engine-adapter";
import { mapOracleFactsToApplicantFacts } from "../_lib/fact-mapper";
import { getCategoryQuestionIds } from "../_lib/flow";
import { translate } from "../_lib/i18n";
import type { OracleFacts } from "../_lib/tree";
import { makeVisaOracleResponse } from "../_lib/visa-oracle-test-fixture";
import { OutcomeSheet } from "./OutcomeSheet";
import { socialActivityCheck } from "./SocialActivityReview";

const base = {
  category: "other",
  other_purpose: "volunteer",
  other_paid_activity: "no",
  social_activity: "programme",
};
const options = {
  assessmentId: "33333333-3333-4333-8333-333333333333",
  collectedAt: new Date("2026-12-04T00:00:00Z"),
};

it.each([
  "religious",
  "medical",
  "journalism",
  "arts_sport",
  "crew",
  "other",
  "transit",
])("keeps the original questions and decision boundary for %s", (purpose) => {
  const facts = {
    ...base,
    other_purpose: purpose,
    family_sponsor_confirmed: "yes",
    social_filing_sponsor: "yes",
    social_activity_letter: "yes",
  };
  expect(socialActivityCheck(facts)).toBeNull();
  expect(getCategoryQuestionIds(facts)).not.toContain("social_activity");
  const wire = mapOracleFactsToApplicantFacts(facts, options);
  expect(wire.disclosed_review_flags.includes("ACTIVITY_BOUNDARY")).toBe(
    purpose !== "transit",
  );
  expect(wire.facts["intent.purposes"]).toMatchObject({
    value: [purpose === "transit" ? "TRANSIT" : "OTHER"],
  });
});

describe.each(["en", "id"] as const)(
  "social-activity review in %s",
  (language) => {
    it.each(["yes", "no", "unknown"])(
      "tracks a %s filing sponsor independently of the letter",
      (sponsor) => {
        for (const letter of ["yes", "no", "unknown"]) {
          const facts = {
            ...base,
            social_filing_sponsor: sponsor,
            social_activity_letter: letter,
          };
          const check = socialActivityCheck(facts)!;
          expect(check.details).toContain(
            sponsor === "yes"
              ? "social.review.sponsor_yes"
              : "social.review.sponsor_needed",
          );
          expect(check.details).toContain(
            letter === "yes"
              ? "social.review.letter_yes"
              : "social.review.letter_needed",
          );
          const wire = mapOracleFactsToApplicantFacts(facts, options);
          expect(wire.disclosed_review_flags).toContain("ACTIVITY_BOUNDARY");
          expect(wire.facts["family.sponsor_confirmed"].status).toBe("UNKNOWN");
          expect(wire).toEqual(mapOracleFactsToApplicantFacts(base, options));
        }
      },
    );

    it.each([
      ["programme", "social.review.programme", 3],
      ["aid", "social.review.aid", 2],
      ["different", "social.review.unclear", 0],
      ["unknown", "social.review.unclear", 0],
    ] as const)(
      "shows the appropriate sources and preserves the real hold for %s",
      async (activity, heading, links) => {
        const facts = { ...base, social_activity: activity };
        const response = makeVisaOracleResponse("HUMAN_REVIEW_REQUIRED");

        const outcome = buildEngineOutcome(response, { facts });
        render(
          <OutcomeSheet language={language} facts={facts} outcome={outcome} />,
        );
        const panel = within(
          screen.getByRole("region", { name: translate(language, heading) }),
        );
        expect(panel.queryAllByRole("link")).toHaveLength(links);
        expect(
          screen.queryByRole("heading", {
            name: translate(language, "outcome.supported_paths"),
          }),
        ).toBeNull();
        expect(outcome.state).toBe("HUMAN_REVIEW_REQUIRED");
        const copy = vi.mocked(navigator.clipboard.writeText);
        copy.mockClear();
        fireEvent.click(
          screen.getByRole("button", {
            name: translate(language, "outcome.copy_cta"),
          }),
        );
        await waitFor(() => expect(copy).toHaveBeenCalledTimes(1));
        expect(copy.mock.calls[0][0]).toContain(translate(language, heading));
      },
    );

    it.each([
      ["indonesia", "social.review.local"],
      ["overseas", "social.review.overseas"],
      ["unknown", "social.review.unknown_pay"],
    ] as const)(
      "sends paid activity to the employment questions with a specific %s explanation",
      (source, explanation) => {
        const facts: OracleFacts = {
          ...base,
          other_paid_activity: "yes",
          social_payment_source: source,
        };
        expect(getCategoryQuestionIds(facts)).toEqual(
          expect.arrayContaining([
            "social_payment_source",
            "sponsor_category",
            "work_payer",
            "work_sponsor_confirmed",
          ]),
        );
        expect(getCategoryQuestionIds(facts)).not.toContain(
          "social_activity_letter",
        );
        const wire = mapOracleFactsToApplicantFacts(facts, options);
        expect(wire.facts["intent.purposes"]).toMatchObject({
          value: ["EMPLOYMENT"],
        });
        expect(wire.disclosed_review_flags).toContain("ACTIVITY_BOUNDARY");
        expect(socialActivityCheck(facts)?.details).toEqual([explanation]);
        expect(
          socialActivityCheck({ ...facts, other_paid_activity: "unsure" })
            ?.details,
        ).toEqual(["social.review.unknown_pay"]);
      },
    );
  },
);
