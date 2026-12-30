import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { parseVisaOracleEvaluateResponse } from "./engine-response";
import { makeVisaOracleResponse, TEST_NOW } from "./visa-oracle-test-fixture";
import windows from "./source-windows.generated.json";
import {
  sourceCurrentThrough,
  definitiveWindow,
  remainingDisplayMs,
  displayBudget,
} from "./source-window";

const reviewed = [
  [
    38,
    "2026.12.15",
    "2026-12-15T20:48:48.182498Z",
    "2027-01-16T17:19:57.000000Z",
  ],
  [
    39,
    "2026.12.16",
    "2026-12-16T07:53:16.841068Z",
    "2027-01-16T17:19:57.000000Z",
  ],
  [
    40,
    "2026.12.29",
    "2026-12-29T18:57:45.835891Z",
    "2027-01-30T01:17:51.000000Z",
  ],
] as const;
const direct = new Set<string>();
const reference = ["2026-12-29T22:28:22Z", "2026-12-30T15:59:59Z"] as const;
const probes = new Map<number, readonly [string, string]>([
  [38, reference],
  [39, reference],
  [40, reference],
]);

// Preserve the final three digits across a second or millisecond boundary.
function shiftMicros(iso: string, delta: number) {
  const sub = Number(iso.slice(23, 26)) + delta;
  const ms = Date.parse(iso.slice(0, 23) + "Z") + Math.floor(sub / 1000);
  return (
    new Date(ms).toISOString().slice(0, 23) +
    String(((sub % 1000) + 1000) % 1000).padStart(3, "0") +
    "Z"
  );
}

it("matches only the public fields of each reviewed envelope", () => {
  const packs = resolve(
    dirname(fileURLToPath(import.meta.url)),
    "../../../../../../backend-rag/backend/services/visa_engine/contracts/packs",
  );
  expect(windows).toHaveLength(reviewed.length);
  for (const [
    index,
    [sequence, version, from, through],
  ] of reviewed.entries()) {
    const data = readFileSync(
      resolve(
        packs,
        "rulepack-prod-" + String(sequence).padStart(3, "0") + ".signed.json",
      ),
    );
    const {
      payload,
      payload_sha256,
      protected: header,
    } = JSON.parse(data.toString());
    // The fullstack check pins each complete signed file. Independently
    // verify the payload identity the browser matches to the rule pack.
    expect(
      createHash("sha256").update(JSON.stringify(payload)).digest("hex"),
    ).toBe(payload_sha256);
    expect(header.signed_at).toBe(from);
    expect([payload.sequence, payload.version]).toEqual([sequence, version]);
    expect(windows[index]).toEqual({
      sequence,
      version,
      rule_pack_id: payload.rule_pack_id,
      payload_sha256,
      from,
      through,
    });
  }
});

describe.each(windows)(
  "reviewed pack $sequence",
  ({ from, through, ...pack }) => {
    const pair = probes.get(pack.sequence);
    if (!pair) throw new Error("Missing observation and Bali midnight probes");
    const [observation, midnight] = pair;
    function response(at = observation, negative = false) {
      const raw = makeVisaOracleResponse(
        negative ? "NO_SUPPORTED_PATH" : "SUPPORTED_CANDIDATES",
      );
      const dto = parseVisaOracleEvaluateResponse(
        JSON.parse(JSON.stringify(raw).replaceAll(TEST_NOW, at)),
      );
      dto.decision.rule_pack = { ...pack };
      dto.sources[0].freshness.reason_code = "SOURCE_FRESHNESS_CURRENT";
      return dto;
    }
    it("requires the whole reference even when two deadlines match", () => {
      const r = response();
      expect(sourceCurrentThrough(r)).toBe(through);
      for (const key of [
        "sequence",
        "version",
        "payload_sha256",
        "rule_pack_id",
      ] as const) {
        const other = windows.find((w) => w[key] !== pack[key])!;
        r.decision.rule_pack = { ...pack, [key]: other[key] };
        expect(sourceCurrentThrough(r)).toBeNull();
      }
      r.decision.rule_pack = null;
      expect(sourceCurrentThrough(r)).toBeNull();
      expect(sourceCurrentThrough(response(TEST_NOW))).toBeNull();
    });
    it("uses the earliest quote deadline and rejects invalid or elapsed terms", () => {
      const r = response();
      const evaluated = Date.parse(observation);
      const quote = (valid_until: string) =>
        ({ valid_until }) as (typeof r.decision.quotes)[number];
      const at = (delta: number) => new Date(evaluated + delta).toISOString();
      r.decision.quotes = [quote(at(3600000)), quote(at(1000))];
      expect(definitiveWindow(r, direct)?.displayUntilMs).toBe(
        evaluated + 1000,
      );
      r.decision.quotes.reverse();
      expect(definitiveWindow(r, direct)?.displayUntilMs).toBe(
        evaluated + 1000,
      );
      for (const end of [at(0), at(-1), "invalid"]) {
        r.decision.quotes[1] = quote(end);
        expect(definitiveWindow(r, direct)).toBeNull();
      }
    });
    it("excludes other states even with known identifiers and coherent clocks", () => {
      const r = response();
      expect(sourceCurrentThrough({ ...r, mode: "CURATED" })).toBeNull();
      for (const state of [
        "NEEDS_INPUT",
        "HUMAN_REVIEW_REQUIRED",
        "TEMPORARILY_UNAVAILABLE",
      ] as const) {
        r.decision.state = state;
        expect(sourceCurrentThrough(r)).toBeNull();
      }
    });
    it("rejects normalized, over-precise or incomplete instants", () => {
      for (const invalid of [
        "2026-12-32T01:06:00Z",
        "2026-12-29T24:00:00Z",
        "2026-12-29T22:28:22.0000000Z",
        "2026-12-29T22:28:22",
        "2026-12-29T22:28:22Z\n",
      ]) {
        const r = response();
        r.decision.effective_at =
          r.decision.observed_at =
          r.decision.evaluated_at =
            invalid;
        expect(sourceCurrentThrough(r)).toBeNull();
      }
    });
    it("distinguishes the signed start and sub-millisecond offsets", () => {
      const r = response(from);
      expect(sourceCurrentThrough(r)).toBe(through);
      const earlier = shiftMicros(from, -1);
      expect(sourceCurrentThrough(response(earlier))).toBeNull();
      r.decision.effective_at = from.replace("Z", "+00:00");
      expect(sourceCurrentThrough(r)).toBe(through);
      for (const clock of [
        "observed_at",
        "effective_at",
        "evaluated_at",
      ] as const) {
        const changed = response(from);
        changed.decision[clock] = earlier;
        expect(sourceCurrentThrough(changed)).toBeNull();
      }
    });
    for (const negative of [false, true]) {
      it(
        negative
          ? "withdraws a negative with no usable millisecond"
          : "withdraws a positive with no usable millisecond",
        () => {
          for (const at of [shiftMicros(through, -1), through]) {
            const r = response(at, negative);
            expect(sourceCurrentThrough(r)).toBe(through);
            expect(definitiveWindow(r, direct)).toBeNull();
          }
          const last = Date.parse(through.slice(0, 23) + "Z");
          const finalMs = new Date(last - 1).toISOString();
          expect(definitiveWindow(response(finalMs, negative), direct)).toEqual(
            {
              evaluatedCeilMs: last - 1,
              displayUntilMs: last,
            },
          );
          expect(
            sourceCurrentThrough(response(shiftMicros(through, 1), negative)),
          ).toBeNull();
        },
      );
      it(
        negative
          ? "keeps stricter negative evidence"
          : "keeps stricter positive evidence",
        () => {
          const r = response(observation, negative),
            s = r.sources[0];
          const start = Date.parse(observation);
          s.freshness.max_age_seconds = 2;
          expect(definitiveWindow(r, direct)?.displayUntilMs).toBe(
            start + 2000,
          );
          s.legal_period_to = new Date(start + 1000).toISOString();
          expect(definitiveWindow(r, direct)?.displayUntilMs).toBe(
            start + 1000,
          );
          s.legal_period_to = observation;
          expect(definitiveWindow(r, direct)).toBeNull();
          s.legal_period_to = null;
          s.freshness.evaluated_at = observation.replace("Z", ".000001Z");
          expect(definitiveWindow(r, direct)).toBeNull();
        },
      );
    }
    it("does not generalize the adapter's narrow sourceless exception", () => {
      const r = response(observation, true),
        reason = r.decision.no_path_reasons[0];
      const allowed = new Set(["DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH"]);
      reason.source_refs = [];
      expect(definitiveWindow(r, allowed)).toBeNull();
      reason.code = "DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH";
      expect(definitiveWindow(r, allowed)?.displayUntilMs).toBe(
        Date.parse(observation) + 1800000,
      );
      reason.source_refs = ["missing"];
      expect(definitiveWindow(r, allowed)).toBeNull();
    });
    it("closes at Bali midnight and rejects lost time anchors", () => {
      const t = Date.parse(midnight);
      const b = definitiveWindow(response(new Date(t).toISOString()), direct);
      const clock = {
        sent: t,
        received: t,
        now: t,
        latest: t,
        latestElapsedMs: 0,
        elapsedSinceSendMs: 0,
      };
      expect(remainingDisplayMs(b, clock)).toBe(1000);
      expect(
        remainingDisplayMs(b, { ...clock, elapsedSinceSendMs: 999.01 }),
      ).toBe(0);
      expect(remainingDisplayMs(b, { ...clock, latest: t + 1 })).toBe(0);
      expect(remainingDisplayMs(b, { ...clock, now: t + 1000 })).toBe(0);
      expect(remainingDisplayMs(b, { ...clock, elapsedSinceSendMs: NaN })).toBe(
        0,
      );
      expect(
        remainingDisplayMs(b, {
          ...clock,
          latestElapsedMs: 1000,
          elapsedSinceSendMs: 1,
        }),
      ).toBe(0);
    });
  },
);

it("leaves non-definitive responses and internal projections out", () => {
  for (const s of [
    "NEEDS_INPUT",
    "HUMAN_REVIEW_REQUIRED",
    "TEMPORARILY_UNAVAILABLE",
  ] as const) {
    expect(sourceCurrentThrough(makeVisaOracleResponse(s))).toBeNull();
  }
  expect(
    sourceCurrentThrough({ ...makeVisaOracleResponse(), mode: "CURATED" }),
  ).toBeNull();
});

// A cache hit can be older than the local request. Wall time alone does
// not account for a stall between sending the request and receiving it.
describe("display budget for cached decisions", () => {
  const sent = Date.parse("2026-12-30T12:00:00Z");
  const received = sent + 1;
  it.each([10_000, 1_800_000])(
    "charges every switch between stalled clocks over %i ms",
    (length) => {
      const half = length / 2;
      for (const reverse of [false, true]) {
        const remaining = displayBudget(
          { evaluatedCeilMs: sent, displayUntilMs: sent + length },
          sent,
          sent,
          0,
        );
        const read = (a: number, b: number) =>
          reverse ? remaining(sent + b, a) : remaining(sent + a, b);
        expect(read(half, 0)).toBe(half);
        expect(read(half, half - 1)).toBe(1);
        expect(read(half + 1, half - 1)).toBe(0);
        expect(read(half, half - 1)).toBe(0);
      }
    },
  );

  it("debits alternating advances across receipt without rounding each observation", () => {
    const bounds = {
      evaluatedCeilMs: sent - 60_000,
      displayUntilMs: sent + 10_000,
    };
    const remaining = displayBudget(bounds, sent, sent + 2000, 3000);
    expect(remaining(sent + 2000, 3000)).toBe(7000);
    for (let i = 1; i <= 2000; i++) {
      const now = sent + 2000 + i;
      const elapsed = 3000 + i * 0.25;
      expect(remaining(now, elapsed)).toBe(
        7000 - i - Math.ceil((i - 1) * 0.125),
      );
      expect(remaining(now, elapsed + 0.125)).toBe(
        7000 - i - Math.ceil(i * 0.125),
      );
    }
  });

  it.each([
    [1999, 1],
    [1999.01, 0],
    [2000, 0],
    [3000, 0],
  ])(
    "closes at an absolute cutoff with %d ms in transport",
    (elapsed, left) => {
      const budget = displayBudget(
        { evaluatedCeilMs: sent - 60_000, displayUntilMs: sent + 2000 },
        sent,
        received,
        elapsed,
      );
      expect(budget(received, elapsed)).toBe(left);
      expect(budget(received, elapsed + 1)).toBe(0);
      expect(budget(received, elapsed)).toBe(0);
    },
  );

  it.each([
    [-60_000, 60_000],
    [-4, 4],
    [0, 0],
    [6366, 0],
  ])(
    "charges transport only once with an issue offset of %d ms",
    (offset, lost) => {
      const evaluatedCeilMs = sent + offset;
      const age = 6366;
      const budget = displayBudget(
        { evaluatedCeilMs, displayUntilMs: evaluatedCeilMs + 1_800_000 },
        sent,
        sent + age,
        age,
      );
      expect(budget(sent + age, age)).toBe(1_800_000 - lost - age);
      expect(budget(sent + age, 1_800_000 - lost - 1)).toBe(1);
      expect(budget(sent + age, 1_800_000 - lost)).toBe(0);
    },
  );
});
