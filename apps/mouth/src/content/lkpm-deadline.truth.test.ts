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

// Second sweep (same source): the filing-schedule tables and the "within 10
// days" row of three more articles said the 10th, the deadline Perka BKPM 5/2021
// set and Permen 5/2025 art. 286(5) replaced. Scoped to the LKPM entity: the
// quarter-end months with a 10, or a "within 10 days" phrase, never "IDR 10
// billion" or an unrelated 10 January.
const tenthPhrase = new RegExp(
  "(?:within|dalam|entro|dans les|\u0432 \u0442\u0435\u0447\u0435\u043d\u0438\u0435)\\s+10\\s+(?:days|hari|giorni|jours|\u0434\u043d\u0435\u0439)",
  "iu",
);
const wrongLkpm10 = (s: string) => day(10, "iu").test(s) || tenthPhrase.test(s);
const sweepArticles: [string, string, string[]][] = [
  ["business", "kbli-2025-capital-investment-requirements", locales],
  ["tax", "quarterly-tax-reporting-indonesia", ["", ".id", ".it"]],
  ["tax", "tax-compliance-checklist-pt-pma", ["", ".id", ".it"]],
];
const articlesRoot = path.join(process.cwd(), "src/content/articles");

describe("LKPM schedule tables and rows follow the verified 15th", () => {
  it.each([
    "April 10",
    "10 Juli",
    "10 ottobre",
    "10 janvier",
    "10 \u0430\u043f\u0440\u0435\u043b\u044f",
    "Within 10 days after quarter-end",
    "Dalam 10 hari setelah akhir triwulan",
    "Entro 10 giorni dalla fine del trimestre",
  ])("rejects the 10th: %s", (sample) =>
    expect(wrongLkpm10(sample)).toBe(true),
  );
  it.each([
    "April 15",
    "15 Juli",
    "IDR 10 billion total investment",
    "10 tahun",
    "IDR 10 billion, reported each January",
    "Entro il 15 del mese successivo",
    "By the 15th of the month after quarter-end",
  ])("spares: %s", (sample) => expect(wrongLkpm10(sample)).toBe(false));

  const cases = sweepArticles.flatMap(([dir, slug, locs]) =>
    locs.map((l) => [dir, slug, l] as const),
  );
  it.each(cases)("%s/%s%s: LKPM names the 15th, never the 10th", (dir, slug, l) => {
    const raw = fs.readFileSync(
      path.join(articlesRoot, dir, `${slug}${l}.mdx`),
      "utf8",
    );
    expect(raw).not.toMatch(day(10, "iu"));
    expect(tenthPhrase.test(raw)).toBe(false);
    expect(raw.match(rightDay)?.length ?? 0).toBeGreaterThanOrEqual(4);
  });
});
