import { readFileSync } from "node:fs";
import { join } from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = join(__dirname, "..", "content", "articles");

interface FaqItem {
  question: string;
  answer: string;
}

const TARGETS = [
  {
    rel: "immigration/e31-student-visa-indonesia.mdx",
    canonical: "https://balizero.com/visas/e31-student-visa-indonesia",
    heading: "## Frequently Asked Questions",
    requiredLinks: ["/services/visa"],
    forbidden: [/\bB211A?\b/i, /\/immigration\//],
  },
  {
    rel: "business/kbli-2025-food-beverage-fnb.id.mdx",
    canonical: "https://balizero.com/id/business/kbli-2025-food-beverage-fnb",
    heading: "## Pertanyaan Umum",
    requiredLinks: [
      "/id/kbli",
      "/kbli/2020-to-2025",
      "/id/services/company",
    ],
    forbidden: [],
  },
  {
    rel: "business/kbli-2025-food-beverage-fnb.mdx",
    canonical: "https://balizero.com/business/kbli-2025-food-beverage-fnb",
    heading: "## Frequently Asked Questions",
    requiredLinks: [
      "/kbli/foreign-ownership-index",
      "/kbli/2020-to-2025",
      "/services/company",
    ],
    forbidden: [],
  },
];

describe("commercial-geo-faq-batch14 (BZ-013 + canonical & hub links)", () => {
  for (const t of TARGETS) {
    it(`${t.rel} renders all frontmatter FAQs verbatim with clean links`, () => {
      const raw = readFileSync(join(ARTICLES_ROOT, t.rel), "utf8");
      const { data, content } = matter(raw);
      const faqs = (data.faq ?? []) as FaqItem[];
      expect(faqs.length).toBeGreaterThanOrEqual(3);
      expect(data.canonicalUrl).toBe(t.canonical);
      expect(content).toContain(t.heading);
      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
      for (const link of t.requiredLinks) {
        expect(content).toContain(`(${link})`);
      }
      for (const re of t.forbidden) {
        expect(content).not.toMatch(re);
      }
    });
  }
});
