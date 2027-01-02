import { existsSync } from "fs";
import { dirname, join } from "path";
import { describe, expect, it } from "vitest";

// A loading.tsx puts a Suspense boundary over every page below it. React sends a
// finished boundary as a hidden block, behind the skeleton, when it is over 500
// bytes and takes what was already flushed past 12,800. So a prerendered page
// showed no text without script, and notFound() answered 200.
// Measured 2026-12-30: on a static page the skeleton saved no time at all; on a
// dynamic one it does, so those keep their own file, next to their page.
// Not listed: sign-in forms and private areas, which do nothing without script.
const APP = dirname(__filename);
const NO_SKELETON = [
  "(marketing)",
  "(marketing)/editorial",
  "(nuzantara)/nuzantara",
  "(assessment)/assessment",
  "(assessment)/assessment/briefing",
  "(blog)/[category]",
  "(blog)/[category]/page/[page]",
  "(blog)/about",
  "(blog)/careers",
  "(blog)/contact",
  "(blog)/cookies",
  "(blog)/fr",
  "(blog)/fr/kbli",
  "(blog)/fr/cookies",
  "(blog)/fr/privacy",
  "(blog)/fr/services/company",
  "(blog)/fr/services/property",
  "(blog)/fr/services/tax",
  "(blog)/fr/services/visa",
  "(blog)/fr/[category]/[slug]",
  "(blog)/id",
  "(blog)/id/kbli",
  "(blog)/id/cookies",
  "(blog)/id/privacy",
  "(blog)/id/services/company",
  "(blog)/id/services/property",
  "(blog)/id/services/tax",
  "(blog)/id/services/visa",
  "(blog)/id/[category]/[slug]",
  "(blog)/it",
  "(blog)/it/kbli",
  "(blog)/it/cookies",
  "(blog)/it/privacy",
  "(blog)/it/services/company",
  "(blog)/it/services/property",
  "(blog)/it/services/tax",
  "(blog)/it/services/visa",
  "(blog)/it/[category]/[slug]",
  "(blog)/ru",
  "(blog)/ru/kbli",
  "(blog)/ru/cookies",
  "(blog)/ru/privacy",
  "(blog)/ru/services/company",
  "(blog)/ru/services/property",
  "(blog)/ru/services/tax",
  "(blog)/ru/services/visa",
  "(blog)/ru/[category]/[slug]",
  "(blog)/press",
  "(blog)/privacy",
  "(blog)/property",
  "(blog)/property/due-diligence-checklist",
  "(blog)/services",
  "(blog)/services/compliance",
  "(blog)/services/[slug]",
  "(blog)/taxes/183-day-calculator",
  "(blog)/team",
  "(blog)/terms",
  "(blog)/v",
  "(book)/book",
  "(book)/book/[chapter]",
  "kbli-explorer",
  "kbli/[code]",
  "kbli/2020-to-2025",
  "kbli/builder",
  "kbli/decoder",
  "kbli/foreign-ownership-index",
  "kbli/sectors",
  "kbli/sectors/[id]",
  "partner-program",
  "property/eligibility",
  "taxes/gap",
  "visa/clock",
  "visa/privacy",
  "visa/second-home",
  "visa/second-home/[locale]",
  "visa/second-home/studio",
  "visa/terms",
];

describe("static public pages have no loading boundary above them", () => {
  it.each(NO_SKELETON)("%s", (page) => {
    expect(existsSync(join(APP, page, "page.tsx"))).toBe(true);
    const above = page
      .split("/")
      .map((_, i, parts) => parts.slice(0, i + 1).join("/"));
    expect(
      ["", ...above].filter((dir) => existsSync(join(APP, dir, "loading.tsx"))),
    ).toEqual([]);
  });
});
