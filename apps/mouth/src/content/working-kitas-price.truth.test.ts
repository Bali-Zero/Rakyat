import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: apps/backend-rag/backend/data/bali_zero_official_prices_2026.json,
// services.kitas_permits "Working KITAS (Altus/Onshore)" = "36.500.000 IDR" (offshore
// 34.500.000, extend 31.500.000). Six guides still quoted the onshore Working
// KITAS at IDR 36,000,000 (or the shorthand "36M" / "36 juta" / "36 milioni"),
// 500,000 below the list. The conversion guide (E23 <-> E25B onshore) joins them. The article follows the list; the list is not edited.
const contentRoot = path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it", ".fr", ".ru"];
const slugs = [
  "business/consulting-business-guide",
  "immigration/kitas-transfer-change-sponsor",
  "immigration/e25b-director-kitas-guide",
  "immigration/e23-employee-kitas-guide",
  "immigration/e31b-spouse-dependent-kitas-guide",
  "immigration/e31e-child-dependent-kitas-guide",
  "immigration/kitas-upgrade-downgrade-conversion",
];

// The stale onshore figure: a standalone 36 followed by a full-number tail
// (000,000 in any separator style) or a million unit, without a .5 / ,5.
const wrong =
  /(?<![\d.,])36(?:[.,\u00a0\u202f ]000[.,\u00a0\u202f ]000|\s?M(?!\w|\.\d)|\s(?:million|juta|milioni|millions|миллионов|млн)(?![\p{L}]))/u;
// The listed figure: 36.5 / 36,5 million forms or 36,500,000 in any style.
const right =
  /(?<![\d.,])36(?:[.,\u00a0\u202f ]500[.,\u00a0\u202f ]000|[.,]5\s?M(?![\w.])|[.,]5\s(?:million|juta|milioni|millions|миллиона|млн))/u;

describe("Working KITAS onshore price follows the official list", () => {
  it("the official list says 36.500.000 IDR for the onshore row", () => {
    const list = JSON.parse(
      fs.readFileSync(
        path.join(
          process.cwd(),
          "../backend-rag/backend/data/bali_zero_official_prices_2026.json",
        ),
        "utf8",
      ),
    );
    expect(
      list.services.kitas_permits["Working KITAS (Altus/Onshore)"].price,
    ).toBe("36.500.000 IDR");
  });
  it.each([
    "IDR 36.000.000 (Onshore)",
    "| **E23 Onshore**   | 36,000,000 | 4-6 weeks |",
    "36 000 000 IDR (KITAS de travail Onshore)",
    "Onshore transfer costs IDR 36M (stay in Indonesia)",
    "biaya Rp 36 juta, offshore Rp 34,5 juta",
    "IDR 34,5-36 milioni",
    "costs IDR 34.5-36 million (E25B)",
    "(36 millions IDR) est préférable",
    "(36 млн IDR) лучше",
    "costing IDR 36M. Offshore processing requires",
  ])("rejects the stale figure: %s", (sample) =>
    expect(wrong.test(sample)).toBe(true),
  );
  it.each([
    "IDR 36.500.000 (Onshore)",
    "IDR 36,5 juta",
    "IDR 34.5-36.5M",
    "36 500 000 IDR",
    "Offshore IDR 34.500.000 and extend IDR 31.500.000",
    "IDR 136M capital",
    "a 0.36M fee",
    "36 months of residence",
    "2036 million rupiah",
    "IDR 36.5M. Offshore",
  ])("spares: %s", (sample) => expect(wrong.test(sample)).toBe(false));
  it.each([
    "IDR 36.500.000 (Onshore)",
    "| 36,500,000 |",
    "36 500 000 IDR",
    "costs IDR 36.5M",
    "biaya Rp 36,5 juta",
    "IDR 34,5-36,5 milioni",
    "(36,5 millions IDR)",
    "(36,5 млн IDR)",
  ])("recognises the listed figure: %s", (sample) =>
    expect(right.test(sample)).toBe(true),
  );
  describe("e25b onshore scenario total", () => {
    // KITAS 36,500,000 + DKP-TKA 19,200,000 + incidentals 500,000 = 56,200,000;
    // USD at the article's 16,000 rate = 3,512.5, rounded half up to 3,513.
    const e25b = "immigration/e25b-director-kitas-guide";
    it.each(locales)(
      "%s total is 56,200,000 (USD 3,513), not 55,700,000",
      (locale) => {
        const raw = fs.readFileSync(
          path.join(contentRoot, `${e25b}${locale}.mdx`),
          "utf8",
        );
        expect(raw).not.toContain("55,700,000");
        expect(raw).toContain("~IDR 56,200,000 (USD 3,513)");
      },
    );
  });
  describe.each(slugs)("%s", (slug) => {
    it.each(locales)(
      "%s carries the listed figure and not the stale one",
      (locale) => {
        const raw = fs.readFileSync(
          path.join(contentRoot, `${slug}${locale}.mdx`),
          "utf8",
        );
        const stale = raw
          .split("\n")
          .filter((line) => wrong.test(line))
          .map((line) => line.slice(0, 80));
        expect(stale).toEqual([]);
        expect(right.test(raw)).toBe(true);
      },
    );
  });
});
