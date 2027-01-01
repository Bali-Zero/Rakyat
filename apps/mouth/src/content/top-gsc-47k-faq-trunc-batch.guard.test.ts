import { readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

interface GuideSpec {
  relPath: string;
  expectedCanonical: string;
  minFaqs: number;
  faqHeadingRegex: RegExp;
  requiredLinks?: readonly string[];
}

const GUIDES: readonly GuideSpec[] = [
  {
    relPath: "lifestyle/pharmacies-bali-guide.mdx",
    expectedCanonical: "https://balizero.com/living/pharmacies-bali-guide",
    minFaqs: 3,
    faqHeadingRegex: /^## Frequently Asked Questions$/gm,
  },
  {
    relPath: "tech/starlink-indonesia-guide.mdx",
    expectedCanonical: "https://balizero.com/trends/starlink-indonesia-guide",
    minFaqs: 3,
    faqHeadingRegex: /^## Frequently Asked Questions$/gm,
  },
  {
    relPath: "tech/fintech-payments-indonesia.mdx",
    expectedCanonical: "https://balizero.com/trends/fintech-payments-indonesia",
    minFaqs: 3,
    faqHeadingRegex: /^## Frequently Asked Questions$/gm,
  },
  {
    relPath: "tax/corporate-income-tax.mdx",
    expectedCanonical: "https://balizero.com/taxes/corporate-income-tax",
    minFaqs: 3,
    faqHeadingRegex: /^## Frequently Asked Questions$/gm,
  },
];

describe("Unit 83: top-GSC 46.5k-impression FAQ parity, non-truncated snippets, and canonical hygiene", () => {
  it.each(GUIDES)(
    "$relPath has clean canonical, non-truncated metadata/snippet, zero hello@ or /insights/ links, single FAQ H2, and verbatim visible FAQs",
    ({ relPath, expectedCanonical, minFaqs, faqHeadingRegex, requiredLinks }) => {
      const raw = readFileSync(path.join(ARTICLES_ROOT, relPath), "utf8");
      const { data, content } = matter(raw);

      expect(data.canonicalUrl).toBe(expectedCanonical);

      const seoTitle = String(data.seoTitle ?? "");
      const seoDescription = String(data.seoDescription ?? "");
      const answerSnippet = String(data.aiOptimization?.answerSnippet ?? "");

      expect(seoTitle.length).toBeGreaterThan(20);
      expect(seoTitle.length).toBeLessThanOrEqual(60);
      expect(seoTitle.endsWith("...")).toBe(false);

      expect(seoDescription.length).toBeGreaterThan(60);
      expect(seoDescription.length).toBeLessThanOrEqual(155);
      expect(seoDescription.endsWith("...")).toBe(false);

      expect(answerSnippet.length).toBeGreaterThan(60);
      expect(answerSnippet.endsWith("...")).toBe(false);

      expect(raw).not.toMatch(/hello@balizero\.com/i);
      expect(content).not.toMatch(/\]\(\/insights\//);
      expect(content).not.toMatch(/\]\(\/immigration\//);

      const h2Matches = content.match(faqHeadingRegex) ?? [];
      expect(h2Matches.length).toBe(1);

      const faqs = (data.faq ?? []) as Array<{ question: string; answer: string }>;
      expect(faqs.length).toBeGreaterThanOrEqual(minFaqs);
      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }

      for (const href of requiredLinks ?? []) {
        expect(content).toContain(`(${href})`);
      }
    },
  );

  it("enforces factual consistency on fintech outbound transfers and Starlink PT Starlink Service Indonesia licensing", () => {
    const fintech = readFileSync(
      path.join(ARTICLES_ROOT, "tech/fintech-payments-indonesia.mdx"),
      "utf8",
    );
    expect(fintech).not.toMatch(/\bRemitly\b/i);
    expect(fintech).not.toMatch(/\bInstarem\b/i);
    expect(fintech).not.toMatch(/bank wire transfers \(higher fees, 1-3 days\)/i);
    expect(fintech).toContain("2-5 business days");

    const starlink = readFileSync(
      path.join(ARTICLES_ROOT, "tech/starlink-indonesia-guide.mdx"),
      "utf8",
    );
    expect(starlink).toContain("PT Starlink Service Indonesia");
    expect(starlink).not.toMatch(/under Telkomsel's existing telecommunications license/i);
    expect(starlink).not.toMatch(/Telkomsel as the licensed local partner/i);
  });
});
