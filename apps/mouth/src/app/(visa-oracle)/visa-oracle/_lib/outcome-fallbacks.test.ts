import { describe, expect, it } from "vitest";
import { makeVisaOracleResponse } from "./visa-oracle-test-fixture";
import type { OracleFacts } from "./tree";
import {
  buildClientGuardOutcome,
  buildDegradedHumanReviewOutcome,
  pendingEligibilityPolicy,
  buildNetworkFailureOutcome,
} from "./outcome-fallbacks";

describe("non-engine OutcomeViewModel fallbacks", () => {
  it.each(["E33G", "E31E", "E31H", "C1"])(
    "uses the responding pack to check rollout stability for %s",
    (code) => {
      const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
      response.decision.candidates[0].product_code = code;
      response.display.candidates[0].product_code = code;
      if (!response.decision.rule_pack)
        throw new Error("Expected pack provenance");
      response.decision.rule_pack.sequence = 34;
      const facts = {
        // Keep the rollout check independent of the child's age check.
        birth_date: "2015-03-16",
        stay_days: "45",
        remote_foreign_employment_agreement_confirmed: "yes",
        remote_employer_country: "IT",
        work_payer: "no",
        family_sponsor_status_code: "E23",
        family_sponsor_golden_visa_confirmed: "no",
      };
      const hold = pendingEligibilityPolicy(response, [], facts);
      expect(hold?.outage.code ?? null).toBe(
        code === "C1" ? null : "ELIGIBILITY_POLICY_UPDATE",
      );
      for (const sequence of [35, 36]) {
        response.decision.rule_pack.sequence = sequence;
        expect(pendingEligibilityPolicy(response, [], facts)).toBeNull();
      }
    },
  );
  it.each<[string, OracleFacts]>([
    ["E33G", { remote_foreign_employment_agreement_confirmed: "no" }],
    [
      "E33G",
      {
        remote_foreign_employment_agreement_confirmed: "yes",
        work_payer: "no",
        remote_employer_country: "ID",
      },
    ],
    ["E31E", { family_sponsor_golden_visa_confirmed: "yes" }],
    [
      "E31H",
      {
        family_sponsor_golden_visa_confirmed: "no",
        family_sponsor_status_code: "E33",
      },
    ],
    [
      "E31E",
      {
        family_sponsor_golden_visa_confirmed: "no",
        family_sponsor_status_code: "E23",
        family_sponsor_permit_basis: "FAMILY_REUNIFICATION",
      },
    ],
  ])("holds an incompatible later pack response for %s", (code, facts) => {
    const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
    response.decision.candidates[0].product_code = code;
    if (!response.decision.rule_pack)
      throw new Error("Expected pack provenance");
    response.decision.rule_pack.sequence = 36;
    expect(pendingEligibilityPolicy(response, [], facts)?.outage.code).toBe(
      "ELIGIBILITY_POLICY_UPDATE",
    );
    response.decision.candidates[0].product_code = "C1";
    expect(pendingEligibilityPolicy(response, [], facts)).toBeNull();
  });
  it("marks a client guard as a local hold with no decision or candidates", () => {
    const outcome = buildClientGuardOutcome({
      code: "UNREPRESENTABLE_REVIEW_FACT",
      assumptions: [{ id: "a", questionId: "review_gate", editable: true }],
    });
    expect(outcome).toMatchObject({
      state: "TEMPORARILY_UNAVAILABLE",
      provenance: "CLIENT_GUARD",
      assessment: null,
      candidates: [],
      pathsRemaining: 0,
      outage: {
        code: "UNREPRESENTABLE_REVIEW_FACT",
        retryable: false,
      },
    });
    expect(outcome.assumptions).toHaveLength(1);
    expect(outcome.nextSteps).toHaveLength(3);
  });

  it("marks a network failure separately and allows a safe retry", () => {
    const outcome = buildNetworkFailureOutcome({ code: "TIMEOUT" });
    expect(outcome).toMatchObject({
      provenance: "NETWORK_FAILURE",
      assessment: null,
      candidates: [],
      outage: { code: "TIMEOUT", retryable: true },
    });
  });

  it("can disable retry when server idempotency is unavailable", () => {
    const outcome = buildNetworkFailureOutcome({
      code: "IDEMPOTENCY_UNAVAILABLE",
      retryable: false,
    });
    expect(outcome.outage.retryable).toBe(false);
  });

  it("reports a degraded HUMAN_REVIEW_REQUIRED honestly — never as no evaluation submitted", () => {
    const outcome = buildDegradedHumanReviewOutcome({
      assumptions: [{ id: "a", questionId: "review_gate", editable: true }],
    });
    expect(outcome).toMatchObject({
      state: "HUMAN_REVIEW_REQUIRED",
      provenance: "CLIENT_GUARD",
      assessment: null,
      candidates: [],
      pathsRemaining: 1,
    });
    expect(outcome.assumptions).toHaveLength(1);
    expect(outcome.nextSteps).toHaveLength(3);
    expect(outcome.reviewReasons).toHaveLength(1);
    expect(outcome.reviewReasons[0].sourceIds).toEqual([]);
    for (const text of Object.values(outcome.reviewReasons[0].message)) {
      expect(text.toLowerCase()).not.toContain("no evaluation was submitted");
    }
  });
});
