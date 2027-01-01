import { readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

const GUIDES = [
  {
    relPath: "lifestyle/hospitals-comparison-bali.mdx",
    expectedCanonical: "https://balizero.com/living/hospitals-comparison-bali",
  },
  {
    relPath: "lifestyle/buying-vehicle-indonesia-foreigner.mdx",
    expectedCanonical: "https://balizero.com/living/buying-vehicle-indonesia-foreigner",
  },
  {
    relPath: "property/land-certificates-indonesia-guide.mdx",
    expectedCanonical: "https://balizero.com/property/land-certificates-indonesia-guide",
  },
  {
    relPath: "property/rental-income-tax.mdx",
    expectedCanonical: "https://balizero.com/property/rental-income-tax",
  },
  {
    relPath: "tax/tax-deductions-expats-indonesia.mdx",
    expectedCanonical: "https://balizero.com/taxes/tax-deductions-expats-indonesia",
  },
  {
    relPath: "tax/tax-payment-methods-indonesia.mdx",
    expectedCanonical: "https://balizero.com/taxes/tax-payment-methods-indonesia",
  },
  {
    relPath: "tax/npwp-foreigners-guide.mdx",
    expectedCanonical: "https://balizero.com/taxes/npwp-foreigners-guide",
  },
] as const;

describe("Unit 85: top-GSC 22.7k-impression complete AI answerSnippets and live canonical URLs", () => {
  it.each(GUIDES)(
    "$relPath has a non-truncated answerSnippet ending cleanly and a canonicalUrl matching its live route",
    ({ relPath, expectedCanonical }) => {
      const raw = readFileSync(path.join(ARTICLES_ROOT, relPath), "utf8");
      const { data } = matter(raw);

      expect(data.canonicalUrl).toBe(expectedCanonical);

      const snippet = String(data.aiOptimization?.answerSnippet ?? "");
      expect(snippet.length).toBeGreaterThan(80);
      expect(snippet.endsWith("...")).toBe(false);
      expect(snippet.endsWith(".")).toBe(true);
    },
  );

  it("preserves factual legal distinctions in vehicle, land-certificate, and tax-deduction snippets", () => {
    const vehicle = matter(
      readFileSync(path.join(ARTICLES_ROOT, "lifestyle/buying-vehicle-indonesia-foreigner.mdx"), "utf8"),
    ).data.aiOptimization?.answerSnippet as string;
    expect(vehicle).not.toMatch(/\binsurance required\b/i);
    expect(vehicle).toContain("SWDKLLJ");

    const land = matter(
      readFileSync(path.join(ARTICLES_ROOT, "property/land-certificates-indonesia-guide.mdx"), "utf8"),
    ).data.aiOptimization?.answerSnippet as string;
    expect(land).toContain("not a certificate of ownership");

    const taxDed = matter(
      readFileSync(path.join(ARTICLES_ROOT, "tax/tax-deductions-expats-indonesia.mdx"), "utf8"),
    ).data.aiOptimization?.answerSnippet as string;
    expect(taxDed).toContain("BPJS JHT/JP");
  });
});
