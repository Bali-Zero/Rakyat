import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: the "EPO (Exit Permit Only)" row of
// apps/backend-rag/backend/data/bali_zero_official_prices_2026.json, price
// "800.000 IDR" since 2027-01-01. The comparison card of the exit/re-entry
// article must quote 800K for EPO, not the former 700K or the stale "~500K".
// Only the EPO card entry is scoped; the SERP entry and the Costs Summary
// table are separate claims.
const slug = "exit-reentry-permits";
const root = path.join(process.cwd(), "src/content/articles/immigration");
const locales = ["", ".id", ".it", ".fr", ".ru"];
const epoCost = (raw: string) =>
  raw.match(/name:\s*"EPO",[\s\S]*?Cost:\s*"([^"]*)"/)?.[1] ?? "";
const wrongCost = /(?<![\d.,])[57]00(?:[\s\u00a0]000|K|\s*тыс\.?)?(?![\d])/iu;
const rightCost = /(?<![\d.,])800(?:[\s\u00a0]000|K|\s*тыс\.?)?(?![\d])/iu;

describe("EPO comparison-card cost follows the official price list", () => {
  it.each([
    "~IDR 500K",
    "~500 000 IDR",
    "~500 тыс. IDR",
    "IDR 500,000",
    "IDR 700K",
    "700 000 IDR",
    "700 тыс. IDR",
  ])("rejects the stale figure: %s", (sample) =>
    expect(wrongCost.test(sample)).toBe(true),
  );
  it.each(["IDR 800K", "800 000 IDR", "800 тыс. IDR", "IDR 1,500K"])(
    "spares: %s",
    (sample) => expect(wrongCost.test(sample)).toBe(false),
  );
  it.each(["IDR 800K", "800 000 IDR", "800 тыс. IDR"])(
    "accepts the right figure: %s",
    (sample) => expect(rightCost.test(sample)).toBe(true),
  );
  it.each(locales)("%s EPO card quotes 800K, never 500K or 700K", (locale) => {
    const raw = fs.readFileSync(
      path.join(root, `${slug}${locale}.mdx`),
      "utf8",
    );
    const cost = epoCost(raw);
    expect(cost).not.toBe("");
    expect(cost).not.toMatch(wrongCost);
    expect(cost).toMatch(rightCost);
  });
});
