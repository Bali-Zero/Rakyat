import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = resolve(process.cwd(), "src/content/articles");

const META_CASES = [
  {
    file: "lifestyle/atm-cash-limits-indonesia.ru.mdx",
    canonicalUrl: "https://balizero.com/ru/living/atm-cash-limits-indonesia",
    expectFaqCount: 3,
    forbidB211: true,
    faqH2Regex: /^##\s+Часто задаваемые вопросы$/gm,
  },
  {
    file: "lifestyle/atm-cash-limits-indonesia.fr.mdx",
    canonicalUrl: "https://balizero.com/fr/living/atm-cash-limits-indonesia",
    expectFaqCount: 3,
    forbidB211: true,
    faqH2Regex: /^##\s+Questions fréquemment posées$/gm,
  },
  {
    file: "lifestyle/hospitals-comparison-bali.fr.mdx",
    canonicalUrl: "https://balizero.com/fr/living/hospitals-comparison-bali",
    expectFaqCount: 3,
    forbidB211: false,
    faqH2Regex: /^##\s+Questions fréquemment posées$/gm,
  },
  {
    file: "immigration/e31-student-visa-indonesia.id.mdx",
    canonicalUrl: "https://balizero.com/id/visas/e31-student-visa-indonesia",
    expectFaqCount: 3,
    forbidB211: true,
    faqH2Regex: /^##\s+Pertanyaan yang Sering Diajukan$/gm,
  },
  {
    file: "property/leasehold-vs-freehold.id.mdx",
    canonicalUrl: "https://balizero.com/id/property/leasehold-vs-freehold",
    expectFaqCount: 0,
    forbidB211: false,
    faqH2Regex: null,
  },
] as const;

describe("Unit 75 v2: localized RU/FR/ID verbatim FAQ parity, B211/email cleanup, and CTR meta hygiene", () => {
  it.each(META_CASES)(
    "$file has valid localized meta lengths, canonicalUrl, single FAQ H2, zero hello@, and verbatim FAQs",
    ({ file, canonicalUrl, expectFaqCount, forbidB211, faqH2Regex }) => {
      const raw = readFileSync(resolve(ARTICLES_ROOT, file), "utf8");
      const { data, content } = matter(raw);
      expect(typeof data.seoTitle).toBe("string");
      expect(data.seoTitle.length).toBeGreaterThanOrEqual(35);
      expect(data.seoTitle.length).toBeLessThanOrEqual(60);
      expect(typeof data.seoDescription).toBe("string");
      expect(data.seoDescription.length).toBeGreaterThanOrEqual(110);
      expect(data.seoDescription.length).toBeLessThanOrEqual(155);
      expect(data.canonicalUrl).toBe(canonicalUrl);
      expect(raw).not.toContain("hello@balizero.com");
      if (forbidB211) {
        expect(raw).not.toMatch(/\bB211\b/);
      }
      if (Array.isArray(data.tags)) {
        for (const tag of data.tags as string[]) {
          expect(tag).not.toMatch(/^#/);
          expect(tag).not.toContain("**");
        }
      }
      if (expectFaqCount > 0 && faqH2Regex) {
        const h2Matches = content.match(faqH2Regex) ?? [];
        expect(h2Matches).toHaveLength(1);
        expect(Array.isArray(data.faq)).toBe(true);
        expect(data.faq).toHaveLength(expectFaqCount);
        for (const item of data.faq as Array<{
          question: string;
          answer: string;
        }>) {
          expect(content).toContain(`### ${item.question}`);
          expect(content).toContain(item.answer);
        }
      }
    },
  );
});
