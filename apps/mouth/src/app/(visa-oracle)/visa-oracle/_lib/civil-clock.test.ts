import { describe, expect, it } from "vitest";
import {
  ageYearsAt,
  isMinor,
  computeNextNode,
  shouldShowRetirementAgeNotice,
  shouldAskRenewalPaid,
} from "./flow";
import { mapRequestedProductCode } from "./fact-mapper";
import { daysRemaining, getLane, transitionalPermitCheck } from "./tree";

const transition = {
  in_indonesia: "yes",
  holds_stay_permit: "yes",
  stay_permit_code: "E23",
  permit_expiry: "2027-01-02",
  wants_onshore_conversion: "yes",
  application_channel: "STATUS_BRIDGING",
  category: "other",
  other_purpose: "permit_transition",
  bridge_destination: "E23",
  bridge_filing_receipt: "yes",
  stay_days: "45",
};

describe("the engine's Bali civil date applies to every visit", () => {
  it.each([
    ["2026-12-29T15:59:59.999Z", 4, 17],
    ["2026-12-29T16:00:00.000Z", 3, 18],
    ["2026-12-29T16:30:00.000Z", 3, 18],
    ["2026-12-30T00:00:00.000Z", 3, 18],
    ["2026-12-30T16:00:00.000Z", 2, 18],
  ] as const)(
    "at %s, expiry and age use the same day",
    (iso, remaining, age) => {
      const instant = new Date(iso);
      expect(daysRemaining(transition.permit_expiry, instant)).toBe(remaining);
      expect(transitionalPermitCheck(transition, instant)).toBe(
        remaining <= 3 ? "bridge.check_expiry" : null,
      );
      expect(mapRequestedProductCode(transition, instant).status).toBe(
        remaining <= 3 ? "UNKNOWN" : "KNOWN",
      );
      const birth_date = "2008-12-30";
      expect(ageYearsAt(birth_date, instant)).toBe(age);
      expect(
        computeNextNode(
          { kind: "question", questionId: "birth_date" },
          { birth_date },
          instant,
        ),
      ).toEqual({
        kind: "question",
        questionId: age < 18 ? "guardian_consent" : "category",
      });
      expect(
        shouldShowRetirementAgeNotice(
          { category: "retirement", birth_date: "1971-12-30" },
          instant,
        ),
      ).toBe(age < 18);
    },
  );

  it("keeps an unknown birth date unknown instead of assuming minority", () => {
    const at = new Date("2026-12-29T16:30:00Z");
    expect(ageYearsAt("unsure", at)).toBeNull();
    expect(
      computeNextNode(
        { kind: "question", questionId: "birth_date" },
        { birth_date: "unsure" },
        at,
      ),
    ).toEqual({ kind: "question", questionId: "category" });
  });

  it.each([
    ["2026-12-29T15:59:59.999Z", "urgent", false],
    ["2026-12-29T16:00:00.000Z", "expired", true],
  ] as const)(
    "changes the lane and renewal question together at %s",
    (at, lane, ask) => {
      const facts = { ...transition, permit_expiry: "2026-12-29" };
      expect(getLane(facts, new Date(at))).toBe(lane);
      expect(shouldAskRenewalPaid(facts, new Date(at))).toBe(ask);
    },
  );

  it("counts a leap birthday on March 1 in an ordinary year", () => {
    expect(ageYearsAt("2008-02-29", new Date("2026-02-28T15:59:59Z"))).toBe(17);
    expect(ageYearsAt("2008-02-29", new Date("2026-02-28T16:00:00Z"))).toBe(18);
  });

  it("does not turn a future birthday or unusable clock into an age or a permit", () => {
    expect(
      ageYearsAt("2026-12-31", new Date("2026-12-29T16:00:00Z")),
    ).toBeNull();
    expect(isMinor("2026-12-31", new Date("2026-12-29T16:00:00Z"))).toBe(true);
    const invalid = new Date(NaN);
    expect(ageYearsAt("2008-12-30", invalid)).toBeNull();
    expect(isMinor("2008-12-30", invalid)).toBe(true);
    expect(daysRemaining(transition.permit_expiry, invalid)).toBeNull();
    expect(transitionalPermitCheck(transition, invalid)).toBe(
      "bridge.check_expiry",
    );
  });
});
