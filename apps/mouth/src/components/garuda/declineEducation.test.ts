import { voaCopy } from "../../app/visa/voa/voa-copy";
import {
  buildDeclineEducation,
  primaryDeclineCode,
  type DeclineCode,
  type EligibilitySubmission,
} from "./declineEducation";

/**
 * Bite-proof for owner decision 5 / constraint 5b: "A DECLINE is positively
 * educational, never rejecting." These tests are written to actually fail if
 * the taboo phrase creeps back in, or if a new DeclineCode ships without a
 * mapping — not just to describe the intended shape.
 */

const ALL_CODES: DeclineCode[] = [
  "NATIONALITY_NOT_ELIGIBLE",
  "PURPOSE_NOT_ELIGIBLE",
  "GROUP_CASE",
  "PASSPORT_TYPE",
  "PASSPORT_VALIDITY",
  "NOT_SELF_PAY",
  "FEEDBACK_REQUIRED",
  "URGENT_CASE",
  "SPECIAL_PASSPORT",
  "PRIOR_ISSUE",
  "ELIGIBILITY_UNCONFIRMED",
  "FASTLANE_REQUEST",
  "EXPIRY_UNKNOWN",
  "EXPIRES_TOO_SOON",
  "EXTENSION_ALREADY_USED",
  "ARRIVAL_TOO_SOON",
  "ARRIVAL_DATE_UNCONFIRMED",
  "ARRIVAL_TOO_FAR",
  "EXTENSION_EXCEEDS_MAX_STAY",
  "EXTENSION_DATES_INCONSISTENT",
];

const baseAnswers: EligibilitySubmission = {
  case_type: "issuance",
  nationality: "USA",
  purpose: "business-meeting",
  travellers: 1,
  self_pay: true,
  extension_already_used: false,
};

describe("buildDeclineEducation — every engine code is covered", () => {
  it.each(ALL_CODES)(
    "%s produces a full 4-part education, no taboo phrase",
    (code) => {
      const edu = buildDeclineEducation(code, baseAnswers);
      expect(edu.mirror.length).toBeGreaterThan(0);
      expect(edu.forbids.length).toBeGreaterThan(0);
      expect(edu.alternative.length).toBeGreaterThan(0);
      expect(["oracle", "whatsapp"]).toContain(edu.routeKind);

      // Bite: mutate the taboo phrase in — this assertion must catch it.
      const rejectingShapes = [
        /not for you/i,
        /you are not eligible for anything/i,
      ];
      for (const re of rejectingShapes) {
        expect(edu.forbids).not.toMatch(re);
        expect(edu.mirror).not.toMatch(re);
        expect(edu.alternative).not.toMatch(re);
      }
    },
  );
});

describe("buildDeclineEducation — mirror uses the customer's OWN answer, not a generic line", () => {
  it("PURPOSE_NOT_ELIGIBLE names the actual submitted purpose", () => {
    const edu = buildDeclineEducation("PURPOSE_NOT_ELIGIBLE", {
      ...baseAnswers,
      purpose: "business-meeting",
    });
    expect(edu.mirror).toContain("business meeting");

    const eduFamily = buildDeclineEducation("PURPOSE_NOT_ELIGIBLE", {
      ...baseAnswers,
      purpose: "family",
    });
    expect(eduFamily.mirror).toContain("visiting family");
    // Bite: the two must actually differ — a hardcoded string would pass the
    // "contains" checks above with the wrong purpose baked in.
    expect(edu.mirror).not.toEqual(eduFamily.mirror);
  });

  it("NATIONALITY_NOT_ELIGIBLE names the actual submitted nationality", () => {
    const edu = buildDeclineEducation("NATIONALITY_NOT_ELIGIBLE", {
      ...baseAnswers,
      nationality: "XYZ",
    });
    expect(edu.mirror).toContain("XYZ");
  });

  it("GROUP_CASE names the actual traveller count", () => {
    const edu = buildDeclineEducation("GROUP_CASE", {
      ...baseAnswers,
      travellers: 4,
    });
    expect(edu.mirror).toContain("4");
  });
});

describe("buildDeclineEducation — never names a specific alternative visa product", () => {
  it("the alternative text never contains a visa product code (e.g. B211, E33, KITAS)", () => {
    const banned = /\bB211\b|\bE33\b|\bKITAS\b|\bC1\b|\bC7\b/i;
    for (const code of ALL_CODES) {
      const edu = buildDeclineEducation(code, baseAnswers);
      expect(edu.alternative).not.toMatch(banned);
    }
  });
});

describe("buildDeclineEducation — an extension's expiry date is the visa's, not the passport's", () => {
  it.each(["en", "id"] as const)(
    "%s: the two visa-expiry reasons name the Visa on Arrival and never the passport",
    (locale) => {
      for (const code of ["EXPIRES_TOO_SOON", "EXPIRY_UNKNOWN"] as const) {
        const edu = buildDeclineEducation(
          code,
          { ...baseAnswers, case_type: "extension" },
          voaCopy(locale),
        );
        const text = [edu.mirror, edu.forbids, edu.alternative].join(" ");
        expect(text).toContain("Visa on Arrival");
        expect(text).not.toMatch(/passport|paspor/i);
        expect(edu.alternative).toMatch(/consultant|konsultan/);
      }
    },
  );
});

describe("buildDeclineEducation — each reason names the cause the engine acts on", () => {
  const FALSE_CLAIMS: Array<[DeclineCode, RegExp]> = [
    // the B1 covers family, transit and meetings: our form takes tourism only
    [
      "PURPOSE_NOT_ELIGIBLE",
      /doesn't cover|here's what does|tidak mencakup|yang mencakup/i,
    ],
    // another reason can still stand after the renewal
    ["PASSPORT_VALIDITY", /will clear|akan lolos/i],
    // the checkout is not card-only
    ["NOT_SELF_PAY", /\bcard\b|\bkartu\b/i],
    // also said of an arrival date already past
    ["ARRIVAL_TOO_SOON", /too close|\byet\b|fast-track|terlalu dekat/i],
    // the cause is how long the visa stays usable, not its price
    ["ARRIVAL_TOO_FAR", /price|harga/i],
  ];
  it.each(FALSE_CLAIMS)("%s does not say %s", (code, claim) => {
    for (const locale of ["en", "id"] as const) {
      const edu = buildDeclineEducation(code, baseAnswers, voaCopy(locale));
      expect([edu.forbids, edu.alternative].join(" ")).not.toMatch(claim);
    }
  });
});

describe("primaryDeclineCode", () => {
  it("returns the first code and null on empty", () => {
    expect(primaryDeclineCode(["GROUP_CASE", "NOT_SELF_PAY"])).toBe(
      "GROUP_CASE",
    );
    expect(primaryDeclineCode([])).toBeNull();
  });
});

describe("buildDeclineEducation — a reason code outside the enum", () => {
  const unknown = "SOME_FUTURE_CODE" as DeclineCode;

  it("does not crash and gives a neutral generic reason", () => {
    const edu = buildDeclineEducation(unknown, baseAnswers);
    expect(edu.code).toBeNull();
    expect(edu.mirror).toBe("We looked at the answers you just gave us.");
    expect(edu.forbids).toBe(
      "We can't confirm a Visa on Arrival for this check right now.",
    );
    expect(edu.alternative.length).toBeGreaterThan(0);
    expect(edu.routeKind).toBe("whatsapp");
  });

  it("invents no specific reason: it matches none of the known sentences", () => {
    const edu = buildDeclineEducation(unknown, baseAnswers);
    for (const code of ALL_CODES) {
      const known = buildDeclineEducation(code, baseAnswers);
      expect(edu.forbids).not.toBe(known.forbids);
      expect(edu.mirror).not.toBe(known.mirror);
    }
  });

  it("treats inherited object keys as unknown too", () => {
    const edu = buildDeclineEducation(
      "constructor" as DeclineCode,
      baseAnswers,
    );
    expect(edu.code).toBeNull();
  });

  it("reads in Indonesian when asked", async () => {
    const { voaCopy } = await import("../../app/visa/voa/voa-copy");
    const edu = buildDeclineEducation(unknown, baseAnswers, voaCopy("id"));
    expect(edu.mirror).toBe(
      "Kami telah melihat jawaban yang baru Anda berikan.",
    );
  });

  it("keeps the real code on a known one", () => {
    expect(buildDeclineEducation("GROUP_CASE", baseAnswers).code).toBe(
      "GROUP_CASE",
    );
  });
});
