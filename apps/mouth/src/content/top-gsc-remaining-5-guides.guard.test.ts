import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src/content/articles");

const CASES = [
  {
    file: "lifestyle/dengue-alert-2026.mdx",
    canonicalUrl: "https://balizero.com/living/dengue-alert-2026",
    faqField: "faq" as const,
    faqCount: 3,
    faqHeading: "## Frequently Asked Questions",
  },
  {
    file: "lifestyle/driving-license-bali-foreigners-2026.mdx",
    canonicalUrl: undefined,
    faqField: "aiOptimization.faqSchema" as const,
    faqCount: 7,
    faqHeading: "## Frequently Asked Questions",
  },
  {
    file: "lifestyle/hospitals-comparison-bali.id.mdx",
    canonicalUrl: "https://balizero.com/id/living/hospitals-comparison-bali",
    faqField: "faq" as const,
    faqCount: 3,
    faqHeading: "## Pertanyaan yang Sering Diajukan",
  },
  {
    file: "immigration/e31b-spouse-dependent-kitas-guide.mdx",
    canonicalUrl: "https://balizero.com/visas/e31b-spouse-dependent-kitas-guide",
    faqField: null,
    faqCount: 0,
    faqHeading: "## Frequently Asked Questions",
  },
  {
    file: "immigration/e31-student-visa-indonesia.mdx",
    canonicalUrl: "https://balizero.com/visas/e31-student-visa-indonesia",
    faqField: "faq" as const,
    faqCount: 3,
    faqHeading: "## Frequently Asked Questions",
  },
  {
    file: "lifestyle/indonesian-schools-expat-children.mdx",
    canonicalUrl: "https://balizero.com/living/indonesian-schools-expat-children",
    faqField: "faq" as const,
    faqCount: 3,
    faqHeading: "## Frequently Asked Questions",
  },
] as const;

describe("Unit 82: top-impression GSC remaining meta, verbatim FAQ, B211, canonical, and email hygiene", () => {
  it.each(CASES)(
    "$file passes <=60/<=155 non-truncated meta, canonical, zero B211/hello@, and single FAQ H2 parity",
    ({ file, canonicalUrl, faqField, faqCount, faqHeading }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, file), "utf8");
      const { data, content } = matter(raw);

      const title = String(data.seoTitle ?? "");
      const desc = String(data.seoDescription ?? "");
      expect(title.length).toBeGreaterThan(15);
      expect(title.length).toBeLessThanOrEqual(60);
      expect(desc.length).toBeGreaterThan(50);
      expect(desc.length).toBeLessThanOrEqual(155);
      expect(desc.endsWith("...")).toBe(false);

      if (canonicalUrl) {
        expect(data.canonicalUrl).toBe(canonicalUrl);
      }

      expect(raw).not.toMatch(/\bB211[AB]?\b/);
      expect(raw).not.toContain("hello@balizero.com");

      const h2s = (
        content.match(
          /^##\s+(?:Frequently Asked Questions|Pertanyaan yang Sering Diajukan)[ \t]*$/gm,
        ) ?? []
      ).map((s) => s.trim());
      expect(h2s).toEqual([faqHeading]);

      if (faqField) {
        const faqs = (
          faqField === "faq"
            ? data.faq
            : (data.aiOptimization as { faqSchema?: unknown } | undefined)
                ?.faqSchema
        ) as Array<{ question: string; answer: string }>;
        expect(faqs).toHaveLength(faqCount);
        const normalizedBody = content.replace(/\s+/g, " ");
        for (const item of faqs) {
          expect(normalizedBody).toContain(item.question.replace(/\s+/g, " ").trim());
          expect(normalizedBody).toContain(item.answer.replace(/\s+/g, " ").trim());
        }
      }
    },
  );
});
