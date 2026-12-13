import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: the verified rule lkpm_quarterly of
// apps/backend-rag/backend/data/obligations_catalog.yaml, from Permen
// Investasi/BKPM 5/2025 art. 286(5): the quarterly LKPM is due on the 15th of
// April, July, October and January. No rule ever set the 5th.
const slug = "pt-pma-compliance-in-indonesia-what-foreign-investors-must-track";
const root = path.join(
  process.cwd(),
  "src/content/articles/business_regulations",
);
const locales = ["", ".id", ".it", ".fr", ".ru"];
const months =
  "April|July|October|January|Juli|Oktober|Januari|aprile|luglio|ottobre|gennaio|avril|juillet|octobre|janvier|апреля|июля|октября|января";
const day = (n: number, flags: string) =>
  new RegExp(
    `(?<![\\d.])${n}\\s+(?:${months})(?![\\p{L}])|(?:April|July|October|January)\\s+${n}\\b`,
    flags,
  );
const wrongDay = day(5, "iu");
const rightDay = day(15, "giu");

describe("LKPM quarterly deadline is the 15th", () => {
  it.each(["April 5", "5 Juli", "5 gennaio", "5 octobre", "5 апреля"])(
    "rejects the 5th: %s",
    (sample) => expect(wrongDay.test(sample)).toBe(true),
  );
  it.each(["April 15", "15 Juli", "15 gennaio", "15 octobre", "2025 April"])(
    "spares: %s",
    (sample) => expect(wrongDay.test(sample)).toBe(false),
  );
  it.each(locales)("%s names the 15th and never the 5th", (locale) => {
    const raw = fs.readFileSync(
      path.join(root, `${slug}${locale}.mdx`),
      "utf8",
    );
    expect(raw).not.toMatch(wrongDay);
    expect(raw.match(rightDay)?.length ?? 0).toBeGreaterThanOrEqual(4);
  });
});
