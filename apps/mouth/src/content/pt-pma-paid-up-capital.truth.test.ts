import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: the owner ruling pinned in e28-family-articles.truth.test.ts
// (ruling 1) and the KBLI gold set apps/mouth/data/kbli-gold-all.json, from
// Permen Investasi/BKPM 5/2025: the PT PMA paid-up capital minimum is IDR 2.5
// billion per company (art. 26(10)); IDR 10 billion is the separate total
// investment threshold per 5-digit KBLI per project location (art. 26(2)). It
// is never the paid-up capital.
const root = path.join(process.cwd(), "src/content/articles/business");
const all = ["", ".id", ".it", ".fr", ".ru"];
const slugs: Record<string, { locales: string[]; minRight: number }> = {
  "kbli-2025-great-transition": { locales: all, minRight: 1 },
  "starting-a-business-in-indonesia-complete-guide": {
    locales: all,
    minRight: 3,
  },
  "kbli-2025-real-estate-property": {
    locales: ["", ".id", ".it", ".fr", ".ru"],
    minRight: 1,
  },
  "kbli-2025-agriculture-agritourism": { locales: all, minRight: 5 },
};

const unit =
  "(?:billion|miliar|miliardi|milliards?|млрд|миллиард\\p{L}*|B(?!\\p{L}))";
const ten = `(?<![\\d.,])10(?!\\d|[.,]\\d)\\s*${unit}`;
const term =
  "(?:paid-?up|disetor|versato|libéré|versé|оплаченн\\p{L}*|min\\. capital|modal minimum|capitale minimo|мин\\. капитал)";
// A paid-up term followed, in the same sentence, by the 10 billion figure; the
// figure followed by the term; a plantation/agriculture table row whose first
// money column is 10 billion; or the FAQ answer that gives 10 billion as the
// company minimum.
const wrongPaidUp = new RegExp(
  `${term}(?:(?!\\.\\s|,\\s)[^\\n]){0,80}?${ten}|${ten}\\s*(?:of\\s+)?${term}|^\\|\\s*0\\d{4}(?:-\\d{5})?\\s*\\|[^|\\n]*\\|\\s*(?:IDR\\s+)?${ten}\\s*\\||answer:\\s*"(?:IDR\\s+)?${ten}\\s+(?:di IDR\\s+)?per\\b`,
  "imu",
);
const rightPaidUp = new RegExp(
  "(?<![\\d.,])2[.,]5\\s*(?:billion|miliar|miliardi|milliards?|млрд|миллиард\\p{L}*|B(?!\\p{L}))",
  "giu",
);

describe("PT PMA paid-up capital is IDR 2.5 billion, not 10 billion", () => {
  it.each([
    "Total company paid-up capital of IDR 10 billion minimum",
    "A PT PMA must have a minimum paid-up capital of **IDR 10 billion**",
    "Your **paid-up capital** (actual cash deposited) must also be IDR 10 billion minimum.",
    '"Min. Paid-up Capital": "IDR 10 billion",',
    "requires **IDR 10 billion paid-up capital** but has none",
    "| 01111-01799 | Agriculture (general) | IDR 10 billion       | None |",
    "| **Min. Capital**     | IDR 10B             | IDR 10B |",
    "modal disetor minimum sebesar **IDR 10 miliar** per kode",
    "capitale versato minimo di **IDR 10 miliardi** per ciascun codice",
    "capital social versé de 10 milliards d'IDR",
    "минимальный оплаченный капитал в размере **10 миллиардов",
    'answer: "IDR 10 billion per 5-digit KBLI code, excluding land."',
  ])("rejects 10 billion as paid-up: %s", (sample) =>
    expect(wrongPaidUp.test(sample)).toBe(true),
  );
  it.each([
    "paid-up capital of **IDR 2.5 billion** per company (Art. 26(10)). Separately, its total investment must exceed **IDR 10 billion** per KBLI",
    "Minimum paid-up capital: IDR 2.5 billion per PT PMA (Pasal 26(10), locked in for 12 months)",
    "IDR 10 billion total investment commitment and IDR 2.5 billion paid-up capital at company level",
    "- Minimum total investment: more than IDR 10 billion per 5-digit KBLI per project location",
    "Costo/tempo: IDR 10.000.000 (analisi di laboratorio), capitale versato non richiesto",
    "| 01111-01799 | Agriculture (general) | IDR 2.5 billion      | None |",
    "Total investment threshold of IDR 10 billion per KBLI",
    "paid-up capital is set at company level, while the IDR 10 billion figure is the investment threshold",
  ])("spares the right claim: %s", (sample) =>
    expect(wrongPaidUp.test(sample)).toBe(false),
  );

  describe.each(Object.entries(slugs))("%s", (slug, { locales, minRight }) => {
    it.each(locales)("%s never gives 10 billion as paid-up capital", (loc) => {
      const raw = fs.readFileSync(path.join(root, `${slug}${loc}.mdx`), "utf8");
      expect(raw.match(wrongPaidUp)?.[0]).toBeUndefined();
    });
    it.each(locales)("%s states the 2.5 billion paid-up minimum", (loc) => {
      const raw = fs.readFileSync(path.join(root, `${slug}${loc}.mdx`), "utf8");
      expect(raw.match(rightPaidUp)?.length ?? 0).toBeGreaterThanOrEqual(
        minRight,
      );
    });
  });
});
