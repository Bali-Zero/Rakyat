import { readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

const GUIDES = [
  {
    relPath: "immigration/kitas-photo-biometric-requirements.mdx",
    expectedCanonical: "https://balizero.com/visas/kitas-photo-biometric-requirements",
  },
  {
    relPath: "business/kbli-2025-hospitality-villa-hotel-bali-investment-guide.mdx",
    expectedCanonical:
      "https://balizero.com/business/kbli-2025-hospitality-villa-hotel-bali-investment-guide",
  },
  {
    relPath: "tax/tax-loss-carryforward-indonesia.mdx",
    expectedCanonical: "https://balizero.com/taxes/tax-loss-carryforward-indonesia",
  },
  {
    relPath: "property/land-ownership-rules.mdx",
    expectedCanonical: "https://balizero.com/property/land-ownership-rules",
  },
  {
    relPath: "business/kbli-2025-great-transition.mdx",
    expectedCanonical: "https://balizero.com/business/kbli-2025-great-transition",
  },
  {
    relPath: "property/land-certificates-indonesia-guide.mdx",
    expectedCanonical: "https://balizero.com/property/land-certificates-indonesia-guide",
  },
] as const;

describe("Unit 87: KBLI, property, tax & KITAS complete AI answerSnippets, live canonicals, and title/excerpt precision", () => {
  it.each(GUIDES)(
    "$relPath has a non-truncated answerSnippet ending cleanly and a canonicalUrl matching its live route",
    ({ relPath, expectedCanonical }) => {
      const raw = readFileSync(path.join(ARTICLES_ROOT, relPath), "utf8");
      const { data } = matter(raw);

      expect(data.canonicalUrl).toBe(expectedCanonical);

      const snippet = String(data.aiOptimization?.answerSnippet ?? "");
      expect(snippet.length).toBeGreaterThan(80);
      expect(snippet.endsWith("...")).toBe(false);
      expect(snippet.endsWith("..")).toBe(false);
      expect(snippet.endsWith(".")).toBe(true);
    },
  );

  it("fixes the truncated brand suffix on kbli-2025-great-transition seoTitle", () => {
    const raw = readFileSync(
      path.join(ARTICLES_ROOT, "business/kbli-2025-great-transition.mdx"),
      "utf8",
    );
    const { data } = matter(raw);
    const title = String(data.seoTitle ?? "");
    expect(title).not.toMatch(/\|\s*Bali$/);
    expect(title).toContain("| Bali Zero");
    expect(title.length).toBeLessThanOrEqual(60);
  });

  it("keeps land-certificates-indonesia-guide excerpt consistent with AJB not being an ownership certificate", () => {
    const raw = readFileSync(
      path.join(ARTICLES_ROOT, "property/land-certificates-indonesia-guide.mdx"),
      "utf8",
    );
    const { data } = matter(raw);
    const excerpt = String(data.excerpt ?? "");
    expect(excerpt).not.toMatch(/five main land certificate types/i);
    expect(excerpt).toMatch(/four main land certificates/i);
    expect(excerpt).toMatch(/not ownership certificates/i);
  });
});
