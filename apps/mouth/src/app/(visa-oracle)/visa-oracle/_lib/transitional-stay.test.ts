import { describe, expect, it } from "vitest";
import { runWalk } from "../../../../../scripts/visa-oracle/generate-walk-corpus";
import {
  mapOracleFactsToApplicantFacts,
  requestCategoryForFacts,
} from "./fact-mapper";

const clock = new Date("2026-12-04T06:00:00Z");
const answers = {
  in_indonesia: "yes",
  holds_stay_permit: "yes",
  stay_permit_code: "E23",
  permit_expiry: "2026-12-21",
  overstay_days: "0",
  wants_onshore_conversion: "yes",
  application_channel: "STATUS_BRIDGING",
  category: "other",
  other_purpose: "permit_transition",
  bridge_destination: "E23",
  bridge_filing_receipt: "yes",
  stay_days: "45",
};
function mapped(overrides: Record<string, string> = {}) {
  const walk = runWalk({ ...answers, ...overrides });
  return {
    walk,
    request: mapOracleFactsToApplicantFacts(walk.facts, {
      assessmentId: "c2639fa5-bdde-49da-b927-f6b0fe5b42a8",
      collectedAt: clock,
    }),
  };
}
describe("transitional permit interview", () => {
  it("collects the new permit from the receipt and never asks about a family sponsor", () => {
    const { walk, request } = mapped();
    expect(walk.asked).toContain("bridge_destination");
    expect(walk.asked).toContain("bridge_filing_receipt");
    expect(walk.asked).not.toContain("family_sponsor_confirmed");
    expect(walk.facts.requested_product_code).toBeUndefined();
    expect(requestCategoryForFacts(walk.facts)).toBe("other");
    expect(request.facts["intent.requested_product_code"]).toEqual({
      status: "KNOWN",
      value: "E23",
    });
    expect(request.facts["family.sponsor_confirmed"].status).toBe("UNKNOWN");
    expect(request.disclosed_review_flags).not.toContain("ACTIVITY_BOUNDARY");
  });
  it("records the actual B1 visa on arrival as the permit of origin", () => {
    const { request } = mapped({
      holds_stay_permit: "no",
      current_status_code: "B1",
    });
    expect(request.facts["immigration.current_status_code"]).toEqual({
      status: "KNOWN",
      value: "B1",
    });
    expect(request.facts["intent.requested_product_code"]).toEqual({
      status: "KNOWN",
      value: "E23",
    });
    expect(request.disclosed_review_flags).not.toContain("ACTIVITY_BOUNDARY");
  });
  it.each<Record<string, string>>([
    { bridge_filing_receipt: "no" },
    { bridge_destination: "unsure" },
    { stay_days: "61" },
    { permit_expiry: "2026-12-07" },
    { holds_stay_permit: "no", current_status_code: "ITK_FROM_VISIT_C" },
    { in_indonesia: "no" },
  ])("directs unclear or ineligible cases to review, %o", (overrides) => {
    const { request } = mapped(overrides);
    expect(request.disclosed_review_flags).toContain("ACTIVITY_BOUNDARY");
    expect(request.facts["intent.requested_product_code"].status).toBe(
      "UNKNOWN",
    );
  });
});
