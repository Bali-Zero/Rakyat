import type { OutcomeViewModel } from "./outcome-view-model";
import { describe, expect, it } from "vitest";
import { makeVisaOracleResponse, TEST_NOW } from "./visa-oracle-test-fixture";
import { buildEngineOutcome } from "./engine-adapter";
import { compareVisits, visitExpires, visitTotal } from "./visit-diff";

const now = Date.parse(TEST_NOW);
const facts = {
  stay_days: "21",
  category: "tourism",
  entry_pattern: "SINGLE",
  trip_scope: "single",
};
function result() {
  const out = buildEngineOutcome(makeVisaOracleResponse(), { facts });
  if (out.provenance !== "ENGINE" || out.state !== "SUPPORTED_CANDIDATES")
    throw Error("fixture");
  const item = out.candidates[0];
  return {
    ...out,
    candidates: [
      {
        ...item,
        code: "B1",
        initialStay: { days: 30, coverage: "initial" as const },
        price: {
          status: "AVAILABLE" as const,
          amount: 100,
          currency: "IDR" as const,
          allInclusive: true as const,
          quotedAtIso: TEST_NOW,
        },
      },
    ] as const,
  };
}
function diff(after: OutcomeViewModel = result(), override = {}, t = now) {
  return compareVisits(
    result(),
    after,
    facts,
    { ...facts, stay_days: "45", ...override },
    "en",
    t,
  );
}
describe("visit comparison", () => {
  it("uses the same currency label as the product card", () => {
    const current = result().candidates[0];
    const c = { ...current, price: { ...current.price, amount: 1234567 } };
    expect(visitTotal(c, "id")).toMatch(/^Rp\s?1\.234\.567$/);
    expect(visitTotal(c, "en")).toMatch(/^IDR\s1,234,567$/);
  });
  it.each([
    ["en", "Free"],
    ["id", "Gratis"],
  ] as const)(
    "respects a confirmed free option in %s without assuming free extensions",
    (lang, label) => {
      const current = result().candidates[0];
      const free = {
        ...current,
        code: "A1",
        price: { ...current.price, amount: 0 },
      };
      expect(visitTotal(free, lang)).toBe(label);
      expect(
        visitTotal(
          { ...free, initialStay: { days: 30, coverage: "check" } },
          lang,
        ),
      ).toBe(lang === "id" ? "Minta penawaran" : "Quote needed");
    },
  );
  it("binds the comparison to a rule pack and the other interview answers", () => {
    const a = result();
    expect(
      diff({
        ...a,
        assessment: {
          ...a.assessment,
          ruleset: { ...a.assessment.ruleset!, sequence: 42 },
        },
      }),
    ).toBe("rules");
    expect(
      diff({
        ...a,
        assessment: {
          ...a.assessment,
          ruleset: { ...a.assessment.ruleset!, digest: "b".repeat(64) },
        },
      }),
    ).toBe("rules");
    expect(
      diff({ ...a, assessment: { ...a.assessment, ruleset: undefined } }),
    ).toBe("rules");
    expect(diff(a, { entry_pattern: "MULTIPLE" })).toBe("facts");
    expect(diff(a, { review_gate: "other" })).toBe("facts");
  });
  it("shows only the changed approval and cost scope, never an extension price", () => {
    const a = result();
    const current: OutcomeViewModel = {
      ...a,
      candidates: [
        {
          ...a.candidates[0],
          initialStay: { days: 30, coverage: "extension" },
        },
      ],
    };
    expect(diff(current)).toEqual([
      expect.objectContaining({
        label: "B1 · Stay",
        before: expect.stringMatching(/initial/i),
        after: expect.stringMatching(/approval/i),
      }),
      expect.objectContaining({
        label: "B1 · Full stay",
        before: expect.stringContaining("100"),
        after: expect.stringMatching(/quote/i),
      }),
    ]);
    expect(diff()).toEqual([]);
  });
  it("matches by code, surfaces new options and actual document changes", () => {
    const a = result(),
      c = a.candidates[0];
    const doc = {
      id: "p",
      label: { en: "Passport", id: "Paspor" },
      status: "REQUIRED" as const,
      sourceIds: [],
    };
    expect(
      diff({
        ...a,
        candidates: [
          { ...c, documents: [doc] },
          { ...c, code: "C1" },
        ],
      }),
    ).toEqual([
      expect.objectContaining({
        label: "Options",
        before: "B1",
        after: "B1, C1",
      }),
      expect.objectContaining({
        label: "B1 · Documents",
        after: expect.stringContaining("Passport"),
      }),
    ]);
  });
  it("stops a comparison at the earlier of Bali midnight and the quote deadline", () => {
    const a = result();
    const midnight = Date.parse("2026-08-03T16:00:00Z");
    const near = {
      ...a,
      assessment: {
        ...a.assessment,
        evaluatedAtIso: "2026-08-03T15:56:00Z",
        displayUntilMs: midnight,
      },
    };
    expect(visitExpires(near)).toBe(midnight);
    expect(compareVisits(near, near, facts, facts, "en", midnight - 1)).toEqual(
      [],
    );
    expect(compareVisits(near, near, facts, facts, "en", midnight)).toBe(
      "expired",
    );
  });
  it("excludes stale decisions, non-engine and expired prices", () => {
    const a = result(),
      c = a.candidates[0],
      limit = now + 1000;
    const quote = {
      ...a,
      assessment: { ...a.assessment, displayUntilMs: limit },
      candidates: [
        {
          ...c,
          price: { ...c.price, validUntilIso: new Date(limit).toISOString() },
        },
      ] as const,
    };
    expect(visitExpires(quote)).toBe(limit);
    expect(diff(quote, {}, limit - 1)).toEqual([]);
    expect(diff(quote, {}, limit)).toBe("expired");
    expect(diff(a, {}, now + 1_800_000)).toBe("expired");
    expect(diff(a, {}, now - 60_001)).toBe("expired");
    expect(
      diff({
        ...a,
        assessment: { ...a.assessment, displayUntilMs: undefined },
      }),
    ).toBe("expired");
    expect(diff({ ...a, provenance: "PREVIEW", assessment: null })).toBe(
      "unavailable",
    );
    expect(
      diff(buildEngineOutcome(makeVisaOracleResponse("NEEDS_INPUT"))),
    ).toBe("unavailable");
  });
});
