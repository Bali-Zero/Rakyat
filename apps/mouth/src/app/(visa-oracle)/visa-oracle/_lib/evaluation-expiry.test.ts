import { describe, expect, it } from "vitest";
import { makeVisaOracleResponse, TEST_NOW } from "./visa-oracle-test-fixture";
import { evaluationDeadline, isCurrentAssessment } from "./evaluation-expiry";
import { buildEngineOutcome } from "./engine-adapter";

const now = Date.parse(TEST_NOW);
const iso = (n: number) => new Date(n).toISOString();
describe("the public assessment window", () => {
  it("takes the earliest limit and treats that instant as expired", () => {
    const r = makeVisaOracleResponse();
    expect(evaluationDeadline(r)).toBe(now + 1_800_000);
    const item = r.sources[0];
    item.freshness.max_age_seconds = 1200;
    expect(evaluationDeadline(r)).toBe(now + 1_200_000);
    item.legal_period_to = iso(now + 20000);
    expect(evaluationDeadline(r)).toBe(now + 20000);
    const out = buildEngineOutcome(r);
    expect(isCurrentAssessment(out, now + 19999)).toBe(true);
    expect(isCurrentAssessment(out, now + 20000)).toBe(false);
    expect(isCurrentAssessment(out, now - 60001)).toBe(false);
  });
  it("ends at Bali midnight regardless of browser time zone", () => {
    const r = makeVisaOracleResponse();
    r.decision.evaluated_at = "2026-08-03T15:56:00Z";
    expect(evaluationDeadline(r)).toBe(Date.parse("2026-08-03T16:00:00Z"));
  });
  it("does not allow a longer quote to prolong the source window", () => {
    const r = makeVisaOracleResponse();
    r.decision.quotes = [
      { valid_until: iso(now + 1000) } as (typeof r.decision.quotes)[number],
    ];
    expect(evaluationDeadline(r)).toBe(now + 1000);
    r.decision.quotes[0].valid_until = iso(now + 3600000);
    expect(evaluationDeadline(r)).toBe(now + 1800000);
    r.decision.quotes[0].valid_until = "invalid";
    expect(evaluationDeadline(r)).toBe(0);
  });
  it("also bounds the sources behind service availability", () => {
    const r = makeVisaOracleResponse();
    const s = {
      ...r.sources[0],
      source_record_id: "c35ed073-81ff-4dcf-97da-efa03890e691",
      legal_period_to: iso(now + 71),
    };
    r.sources.push(s);
    expect(evaluationDeadline(r)).toBe(now + 1800000);
    Object.assign(
      r.display.candidates[0].availability.bali_zero_service_availability,
      { status: "AVAILABLE", source_refs: [s.source_record_id] },
    );
    expect(evaluationDeadline(r)).toBe(now + 71);
  });
  it("fails closed if a cited source is missing or has no usable age", () => {
    const r = makeVisaOracleResponse();
    r.sources[0].freshness.max_age_seconds = 0;
    expect(evaluationDeadline(r)).toBe(0);
    r.sources = [];
    expect(evaluationDeadline(r)).toBe(0);
  });
  it("honours a current until-superseded policy, still bounded by law and session", () => {
    const r = makeVisaOracleResponse(),
      source = r.sources[0];
    const reason_code = "SOURCE_FRESHNESS_NOT_TIME_BOUNDED";
    Object.assign(source.freshness, { reason_code, max_age_seconds: null });
    expect(evaluationDeadline(r)).toBe(now + 1_800_000);
    delete source.freshness.max_age_seconds;
    source.legal_period_to = iso(now + 8000);
    expect(evaluationDeadline(r)).toBe(now + 8000);
    source.freshness.max_age_seconds = 300;
    expect(evaluationDeadline(r)).toBe(0);
  });
  it.each([null, undefined, NaN, Infinity, -5, 1.5, true, "600"])(
    "rejects malformed or ambiguous freshness (%s)",
    (max_age_seconds) => {
      const r = makeVisaOracleResponse();
      Object.assign(r.sources[0].freshness, { max_age_seconds });
      expect(evaluationDeadline(r)).toBe(0);
    },
  );
  it("shortens even an otherwise valid quote on operational evidence", () => {
    const r = makeVisaOracleResponse();
    const s = {
      ...r.sources[0],
      source_record_id: "c35ed073-81ff-4dcf-97da-efa03890e691",
      freshness: { ...r.sources[0].freshness, max_age_seconds: 19 },
    };
    r.sources.push(s);
    Object.assign(
      r.display.candidates[0].availability.operational_availability,
      { status: "AVAILABLE", source_refs: [s.source_record_id] },
    );
    r.decision.quotes = [
      { valid_until: iso(now + 60_000) } as (typeof r.decision.quotes)[number],
    ];
    expect(evaluationDeadline(r)).toBe(now + 19000);
    Object.assign(s.freshness, { status: "STALE" });
    expect(evaluationDeadline(r)).toBe(0);
  });
  it("fails closed for missing evidence or a missing assessment binding", () => {
    const r = makeVisaOracleResponse(),
      out = buildEngineOutcome(r);
    if (out.provenance !== "ENGINE" || out.state !== "SUPPORTED_CANDIDATES")
      throw Error("fixture");
    for (const missing of [
      { ruleset: undefined },
      { displayUntilMs: undefined },
      { displayUntilMs: Infinity },
    ]) {
      expect(
        isCurrentAssessment(
          { ...out, assessment: { ...out.assessment, ...missing } },
          now,
        ),
      ).toBe(false);
    }
    r.decision.candidates[0].source_refs = [];
    expect(evaluationDeadline(r)).toBe(0);
  });
  it("never converts a non-positive outcome to a positive one", () => {
    for (const state of [
      "NEEDS_INPUT",
      "NO_SUPPORTED_PATH",
      "HUMAN_REVIEW_REQUIRED",
      "TEMPORARILY_UNAVAILABLE",
    ] as const) {
      const out = buildEngineOutcome(makeVisaOracleResponse(state));
      expect(isCurrentAssessment(out, now + 86_400_000)).toBe(true);
      expect(out.state).toBe(state);
    }
  });
});
