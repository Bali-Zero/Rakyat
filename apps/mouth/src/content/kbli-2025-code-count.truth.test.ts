import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: apps/mouth/data/KBLI_2025_FINAL_CLEAN.json (BPS 7/2025 +
// PP 28/2025): metadata.total_codes is 1559 and data holds 1559 distinct
// five-digit kode_kbli_2025 entries. The articles state that total as about
// 1,560. Two wrong forms existed: great-transition said the five-digit count
// rose "from 1,348 to 1,417" (plus an unsourced 1,562 "sub-variants" figure),
// and bali-transformation said "over 1,560" (the data holds fewer).
const root = path.join(process.cwd(), "src/content/articles/business");
const locales = ["", ".id", ".it", ".fr", ".ru"];
const num = (n: string) => n.split("").join("[.,\\s\u00a0\u202f]?");

// great-transition: the old and "sub-variant" totals of five-digit codes.
const wrongTotals = new RegExp(
  `(?<![\\d.,])(?:${num("1348")}|${num("1417")}|${num("1562")})(?![\\d])`,
);
const wrongTotalsFlag = (s: string) => wrongTotals.test(s);

// bali-transformation: "over/more than 1,560" five-digit codes.
const overWords =
  "over|more than|lebih dari|oltre|più di|plus de|более чем|более";
const wrongOver = new RegExp(
  `(?:${overWords})\\s+\\**${num("1560")}(?![\\d])`,
  "iu",
);
const rightAbout = new RegExp(
  `(?:about|sekitar|circa|environ|около)\\s+\\**${num("1560")}(?![\\d])`,
  "iu",
);

const read = (slug: string, locale: string) =>
  fs.readFileSync(path.join(root, `${slug}${locale}.mdx`), "utf8");

describe("KBLI 2025 five-digit total follows the dataset (1,559, about 1,560)", () => {
  it.each([
    "from 1,348 to 1,417",
    "dari 1.348 menjadi 1.417",
    "passa da 1.348 a 1.417",
    "с 1348 до 1417",
    "as high as 1,562 when accounting",
  ])("rejects the old totals: %s", (sample) =>
    expect(wrongTotalsFlag(sample)).toBe(true),
  );
  it.each([
    "now at about 1,560",
    "1,559 classified codes",
    "from 2,011 to 2,020",
    "IDR 11,417,000",
    "KBLI 41017",
  ])("spares: %s", (sample) => expect(wrongTotalsFlag(sample)).toBe(false));

  it.each(locales)("great-transition%s has no old total", (locale) => {
    const raw = read("kbli-2025-great-transition", locale);
    expect(raw).not.toMatch(wrongTotals);
  });
  it.each([".id", ".it", "", ".ru"])(
    "great-transition%s states about 1,560 five-digit codes",
    (locale) => {
      const raw = read("kbli-2025-great-transition", locale);
      const re = new RegExp(
        `(?:about|sekitar|circa|около)\\s+${num("1560")}`,
        "iu",
      );
      expect(raw).toMatch(re);
    },
  );

  it.each([
    "with over **1,560 five-digit codes**",
    "dengan lebih dari **1.560 kode lima digit**",
    "con oltre **1.560 codici a cinque cifre**",
    "avec plus de **1 560 codes à cinq chiffres**",
    "с более чем **1560 пятизначными кодами**",
  ])("rejects over-1,560: %s", (sample) =>
    expect(wrongOver.test(sample)).toBe(true),
  );
  it.each([
    "with about **1,560 five-digit codes**",
    "con circa **1.560 codici a cinque cifre**",
    "over 15,600 visitors",
    "more than 1,5600 items",
  ])("spares: %s", (sample) => expect(wrongOver.test(sample)).toBe(false));

  it.each(locales)("bali-transformation%s never says over 1,560", (locale) => {
    const raw = read("kbli-2025-bali-transformation", locale);
    expect(raw).not.toMatch(wrongOver);
    expect(raw).toMatch(rightAbout);
  });
});

// great-transition: the count went DOWN (1789 distinct KBLI 2020 ancestor
// codes in data[].bps_2020_ancestors.codes against 1559 in 2025), so the
// sentence that states the 2025 total must not say granularity "increased".
const growth =
  /\b(?:has also increased|also increased|increased)\b|meningkat|aumentato|возросла/iu;
const stating = new RegExp(`${num("1560")}`);
const countSentences = (raw: string) =>
  raw.split(/(?<=\.)\s+/).filter((s) => stating.test(s) && /KBLI/.test(s));

describe("great-transition does not call the lower five-digit count an increase", () => {
  it.each([
    "The granularity of the system has also increased, with 5-digit KBLI codes at about 1,560.",
    "Granularitas sistem juga meningkat, dengan kode KBLI 5 digit sekitar 1.560.",
    "È aumentato anche il livello di dettaglio: codici KBLI a 5 cifre circa 1.560.",
    "Детализация системы также возросла: кодов KBLI около 1560.",
  ])("rejects growth wording: %s", (sample) =>
    expect(countSentences(sample).some((s) => growth.test(s))).toBe(true),
  );
  it.each([
    "The five-digit level was reorganised rather than enlarged: KBLI 2025 has about 1,560 five-digit codes.",
    "Visitor numbers increased to 1,560 last year.",
  ])("spares: %s", (sample) =>
    expect(countSentences(sample).some((s) => growth.test(s))).toBe(false),
  );
  it.each([".id", ".it", "", ".ru"])(
    "great-transition%s count sentence has no growth wording",
    (locale) => {
      const found = countSentences(read("kbli-2025-great-transition", locale));
      expect(found.length).toBeGreaterThan(0);
      expect(found.some((s) => growth.test(s))).toBe(false);
    },
  );
});

// beginners-guide, migration-guide and oss-fiktif-positif once stated the
// total as 1,562 (and "over 1,562"); the dataset holds 1,559, so every locale
// says about 1,560.
const stale1562 = new RegExp(`(?<![\\d.,])${num("1562")}(?![\\d])`);
describe("beginners-guide, migration-guide and oss-fiktif-positif state about 1,560, never 1,562", () => {
  it.each([
    "organizes 1,562 business activities",
    "1.562 codici",
    "1 562 codes",
    "1562 пятизначных",
  ])("rejects: %s", (sample) => expect(stale1562.test(sample)).toBe(true));
  it.each(["about 1,560 codes", "11,562,000", "15,620"])("spares: %s", (sample) =>
    expect(stale1562.test(sample)).toBe(false),
  );
  // the migration guide's own approximation words are roughly / примерно
  const approx = new RegExp(
    `(?:about|roughly|sekitar|circa|environ|около|примерно)\\s+\\**${num("1560")}(?![\\d])`,
    "iu",
  );
  const slugs = [
    "beginners-guide-kbli-2025",
    "kbli-2020-to-2025-migration-guide",
    "oss-kbli-2025-fiktif-positif",
  ];
  for (const slug of slugs) {
    it.each(locales)(`${slug}%s has no 1,562 and says about 1,560`, (locale) => {
      const raw = read(slug, locale);
      expect(raw).not.toMatch(stale1562);
      expect(raw).toMatch(approx);
    });
  }
});
