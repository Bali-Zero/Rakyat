import { readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

const TARGETS = [
  {
    relPath: "business/pt-pma-closure-dissolution.mdx",
    expectedCanonical: "https://balizero.com/business/pt-pma-closure-dissolution",
  },
  {
    relPath: "property/land-ownership-indonesia.mdx",
    expectedCanonical: "https://balizero.com/property/land-ownership-indonesia",
  },
  {
    relPath: "property/property-green-zone-alert.mdx",
    expectedCanonical: "https://balizero.com/property/property-green-zone-alert",
  },
  {
    relPath: "property/airbnb-bali-ban-truth.mdx",
    expectedCanonical: "https://balizero.com/property/airbnb-bali-ban-truth",
  },
  {
    relPath: "property/property-investment-guide.mdx",
    expectedCanonical: "https://balizero.com/property/property-investment-guide",
  },
  {
    relPath: "property/bali-property-market-trends-2026.mdx",
    expectedCanonical: "https://balizero.com/property/bali-property-market-trends-2026",
  },
  {
    relPath: "immigration/lost-passport-active-kitas.mdx",
    expectedCanonical: "https://balizero.com/visas/lost-passport-active-kitas",
  },
] as const;

describe("Unit 94: non-truncated SEO metadata, AI answerSnippets & live canonicals across 7 commercial property/PMA/KITAS guides", () => {
  it.each(TARGETS)(
    "$relPath has non-truncated seoTitle (<=60ch), seoDescription (<=155ch), answerSnippet, and live canonicalUrl",
    ({ relPath, expectedCanonical }) => {
      const raw = readFileSync(path.join(ARTICLES_ROOT, relPath), "utf8");
      const { data } = matter(raw);

      const seoTitle = String(data.seoTitle || "").trim();
      const seoDesc = String(data.seoDescription || "").trim();
      const snippet = String(data.aiOptimization?.answerSnippet || "").trim();

      expect(seoTitle.length).toBeGreaterThanOrEqual(30);
      expect(seoTitle.length).toBeLessThanOrEqual(60);
      expect(seoTitle).not.toMatch(/About Short-Term$|\.\.\.|…/);

      expect(seoDesc.length).toBeGreaterThanOrEqual(110);
      expect(seoDesc.length).toBeLessThanOrEqual(155);
      expect(seoDesc).not.toMatch(/\.\.\.$|…$/);

      expect(snippet.length).toBeGreaterThanOrEqual(150);
      expect(snippet).not.toMatch(/\.\.\.$|…$/);
      expect(snippet).toMatch(/[.!?]$/);
      if (relPath === "business/pt-pma-closure-dissolution.mdx") {
        expect(snippet).not.toMatch(/30-day claim period/i);
      }
      if (relPath === "immigration/lost-passport-active-kitas.mdx") {
        expect(snippet).toContain("4-6 weeks");
        expect(snippet).not.toContain("2-6 weeks");
      }
      if (relPath === "property/bali-property-market-trends-2026.mdx") {
        expect(snippet).toContain("8-12%");
        expect(snippet).toContain("10-15%");
      }

      expect(data.canonicalUrl).toBe(expectedCanonical);
    },
  );
});
