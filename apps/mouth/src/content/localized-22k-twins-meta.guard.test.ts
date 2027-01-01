import { readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

const TARGETS = [
  {
    relPath: "lifestyle/hospitals-comparison-bali.it.mdx",
    expectedCanonical: "https://balizero.com/it/living/hospitals-comparison-bali",
    forbidEnglishTitle: /\bBali Hospitals Compared\b/i,
  },
  {
    relPath: "lifestyle/hospitals-comparison-bali.ru.mdx",
    expectedCanonical: "https://balizero.com/ru/living/hospitals-comparison-bali",
    forbidEnglishTitle: /\bBali Hospitals Compared\b/i,
  },
  {
    relPath: "lifestyle/buying-vehicle-indonesia-foreigner.id.mdx",
    expectedCanonical: "https://balizero.com/id/living/buying-vehicle-indonesia-foreigner",
    forbidEnglishTitle: /\bBuy Motorbike\b/i,
  },
  {
    relPath: "lifestyle/buying-vehicle-indonesia-foreigner.fr.mdx",
    expectedCanonical: "https://balizero.com/fr/living/buying-vehicle-indonesia-foreigner",
    forbidEnglishTitle: /\bCan foreigners buy\b/i,
  },
  {
    relPath: "lifestyle/buying-vehicle-indonesia-foreigner.ru.mdx",
    expectedCanonical: "https://balizero.com/ru/living/buying-vehicle-indonesia-foreigner",
    forbidEnglishTitle: /\bCan foreigners buy\b/i,
  },
  {
    relPath: "tax/npwp-foreigners-guide.it.mdx",
    expectedCanonical: "https://balizero.com/it/taxes/npwp-foreigners-guide",
    forbidEnglishTitle: /\bNPWP Foreigners\b/i,
  },
  {
    relPath: "tax/tax-deductions-expats-indonesia.it.mdx",
    expectedCanonical: "https://balizero.com/it/taxes/tax-deductions-expats-indonesia",
    forbidEnglishTitle: /\bTax Deductions\b/i,
  },
] as const;

describe("Unit 90: localized twins of top-GSC 22.7k guides — SERP lengths, native RU/FR metadata, SWDKLLJ/BPJS JHT-JP precision, live canonicals", () => {
  it.each(TARGETS)(
    "$relPath has live localized canonicalUrl, <=60ch seoTitle, <=155ch seoDescription, and localized non-truncated answerSnippet",
    ({ relPath, expectedCanonical, forbidEnglishTitle }) => {
      const raw = readFileSync(path.join(ARTICLES_ROOT, relPath), "utf8");
      const { data } = matter(raw);

      expect(data.canonicalUrl).toBe(expectedCanonical);

      const seoTitle = String(data.seoTitle ?? "");
      const seoDesc = String(data.seoDescription ?? "");
      const title = String(data.title ?? "");
      const snippet = String(data.aiOptimization?.answerSnippet ?? "");
      const primaryQ = String(data.aiOptimization?.primaryQuestion ?? "");

      expect(title).not.toMatch(forbidEnglishTitle);
      expect(seoTitle).not.toMatch(forbidEnglishTitle);
      expect(primaryQ).not.toMatch(forbidEnglishTitle);
      expect(seoTitle.length).toBeGreaterThanOrEqual(35);
      expect(seoTitle.length).toBeLessThanOrEqual(60);
      expect(seoDesc.length).toBeGreaterThanOrEqual(110);
      expect(seoDesc.length).toBeLessThanOrEqual(155);
      expect(snippet.length).toBeGreaterThan(80);
      expect(snippet.endsWith("...")).toBe(false);
      expect(snippet.endsWith(".")).toBe(true);
    },
  );

  it("enforces SWDKLLJ (not private insurance required) on buying-vehicle ID/FR/RU and BPJS JHT/JP on tax-deductions IT", () => {
    for (const loc of ["id", "fr", "ru"] as const) {
      const raw = readFileSync(
        path.join(ARTICLES_ROOT, `lifestyle/buying-vehicle-indonesia-foreigner.${loc}.mdx`),
        "utf8",
      );
      const snippet = String(matter(raw).data.aiOptimization?.answerSnippet ?? "");
      expect(snippet).toContain("SWDKLLJ");
      expect(snippet).not.toMatch(/insurance are required|asuransi diperlukan/i);
      if (loc === "fr" || loc === "ru") {
        expect(snippet).not.toMatch(/^Yes, foreigners with a valid KITAS/i);
      }
    }

    const hospRu = matter(
      readFileSync(path.join(ARTICLES_ROOT, "lifestyle/hospitals-comparison-bali.ru.mdx"), "utf8"),
    ).data;
    expect(String(hospRu.aiOptimization?.answerSnippet ?? "")).not.toMatch(/^BIMC is the top choice/i);
    expect(String(hospRu.seoTitle ?? "")).toMatch(/[А-Яа-яЁё]/);

    const taxIt = String(
      matter(
        readFileSync(path.join(ARTICLES_ROOT, "tax/tax-deductions-expats-indonesia.it.mdx"), "utf8"),
      ).data.aiOptimization?.answerSnippet ?? "",
    );
    expect(taxIt).toContain("BPJS JHT/JP");
  });
});
