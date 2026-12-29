import { describe, expect, it } from "vitest";
import { pendingEligibilityPolicy } from "./outcome-fallbacks";
import { makeVisaOracleResponse } from "./visa-oracle-test-fixture";
import { STAY_PERMIT_CODES } from "./tree";
import { translate } from "./i18n";

const direct = "ONSHORE_CONVERSION";
const bridge = "STATUS_BRIDGING";
function request(current_status_code: string, application_channel = direct) {
  return {
    in_indonesia: "yes",
    holds_stay_permit: "no",
    current_status_code,
    wants_onshore_conversion: "yes",
    application_channel,
  };
}

function supported(...codes: string[]) {
  const r = makeVisaOracleResponse();
  const first = r.decision.candidates[0];
  r.decision.candidates = codes.map((product_code) => ({
    ...first,
    product_code,
  }));
  return r;
}

describe("checking a stay channel before displaying a result", () => {
  it.each([
    ["A1", direct],
    ["ITK_FROM_BVK", direct],
    ["B1", direct],
    ["A1", bridge],
    ["ITK_FROM_BVK", bridge],
    ["C1", bridge],
    ["C2", bridge],
    ["C6", bridge],
    ["ITK_FROM_VISIT_C", bridge],
    ["ITK_FROM_VISIT_D", bridge],
  ])("holds the entire result for %s and %s", (status, channel) => {
    for (const code of ["C1", ...STAY_PERMIT_CODES]) {
      const r = code === "C1" ? supported(code) : supported("C1", code);
      const original = JSON.stringify(r);
      const hold = pendingEligibilityPolicy(r, [], request(status, channel));
      expect(hold, code).toMatchObject({
        provenance: "CLIENT_GUARD",
        state: "TEMPORARILY_UNAVAILABLE",
        candidates: [],
        assessment: null,
        pathsRemaining: 0,
        sources: [],
        outage: { retryable: false },
      });
      expect(hold?.outage.message.en).toMatch(/current.*permit/i);
      expect(hold?.outage.message.id).toMatch(/izin tinggal.*saat ini/i);
      expect(hold?.outage.message.en).toContain(
        channel === bridge ? "bridging" : "directly",
      );
      expect(hold?.outage.message.id).toContain(
        channel === bridge ? "peralihan" : "langsung",
      );
      expect(hold?.nextSteps.map((s) => s.id)).not.toContain("try-again-soon");
      expect(JSON.stringify(r)).toEqual(original);
    }
  });

  it.each([
    ["B1", bridge],
    ["ITK_PERALIHAN", direct],
    ["C1", direct],
    ["C2", direct],
    ["ITK_FROM_VISIT_C", direct],
    ["ITK_FROM_VISIT_D", direct],
    ["A1", "OFFSHORE"],
    ["B1", "OFFSHORE"],
  ])("does not suppress the separate path %s with %s", (status, channel) => {
    expect(
      pendingEligibilityPolicy(supported("E28A"), [], request(status, channel)),
    ).toBeNull();
  });

  it("preserves the engine's non-positive decisions and keeps previews separate", () => {
    for (const state of [
      "NEEDS_INPUT",
      "NO_SUPPORTED_PATH",
      "HUMAN_REVIEW_REQUIRED",
      "TEMPORARILY_UNAVAILABLE",
    ] as const) {
      expect(
        pendingEligibilityPolicy(
          makeVisaOracleResponse(state),
          [],
          request("A1"),
        ),
      ).toBeNull();
    }
    const r = supported("E28A");
    r.mode = "CURATED";
    expect(pendingEligibilityPolicy(r, [], request("A1"))).toBeNull();
    r.mode = "ENGINE";
    expect(
      pendingEligibilityPolicy(r, [], { ...request("A1"), in_indonesia: "no" }),
    ).toBeNull();
    expect(
      pendingEligibilityPolicy(r, [], {
        ...request("A1"),
        application_channel: "unsure",
      }),
    ).toBeNull();
    expect(
      pendingEligibilityPolicy(r, [], {
        in_indonesia: "yes",
        holds_stay_permit: "yes",
        stay_permit_code: "E23",
        wants_onshore_conversion: "yes",
        application_channel: bridge,
      }),
    ).toBeNull();
  });

  it("names the origin of a visit permit without implying a prior conversion", () => {
    for (const lang of ["en", "id"] as const) {
      for (const source of ["BVK", "VISIT_C", "VISIT_D"] as const) {
        expect(
          translate(lang, `q.current_status_code.opt.ITK_FROM_${source}`),
        ).not.toMatch(/konversi|converted/i);
      }
    }
  });
});
