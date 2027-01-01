import { readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

interface LocalizedSpec {
  relPath: string;
  locale: "it" | "fr" | "ru";
  expectedCanonical: string;
  expectedFaqCount: number;
  faqHeadingRegex: RegExp;
}

const GUIDES: readonly LocalizedSpec[] = [
  {
    relPath: "immigration/kitas-extension-renewal-guide.it.mdx",
    locale: "it",
    expectedCanonical: "https://balizero.com/it/visas/kitas-extension-renewal-guide",
    expectedFaqCount: 4,
    faqHeadingRegex: /^## Domande frequenti$/gm,
  },
  {
    relPath: "immigration/kitas-extension-renewal-guide.fr.mdx",
    locale: "fr",
    expectedCanonical: "https://balizero.com/fr/visas/kitas-extension-renewal-guide",
    expectedFaqCount: 4,
    faqHeadingRegex: /^## Questions fréquemment posées$/gm,
  },
  {
    relPath: "immigration/kitas-extension-renewal-guide.ru.mdx",
    locale: "ru",
    expectedCanonical: "https://balizero.com/ru/visas/kitas-extension-renewal-guide",
    expectedFaqCount: 4,
    faqHeadingRegex: /^## Часто задаваемые вопросы$/gm,
  },
  {
    relPath: "lifestyle/pharmacies-bali-guide.fr.mdx",
    locale: "fr",
    expectedCanonical: "https://balizero.com/fr/living/pharmacies-bali-guide",
    expectedFaqCount: 3,
    faqHeadingRegex: /^## Questions fréquemment posées$/gm,
  },
  {
    relPath: "lifestyle/pharmacies-bali-guide.ru.mdx",
    locale: "ru",
    expectedCanonical: "https://balizero.com/ru/living/pharmacies-bali-guide",
    expectedFaqCount: 3,
    faqHeadingRegex: /^## Часто задаваемые вопросы$/gm,
  },
];

describe("Unit 84: localized IT/FR/RU KITAS renewal & Bali pharmacies FAQ parity and native SERP metadata", () => {
  it.each(GUIDES)(
    "$relPath has localized metadata, exact self-canonical, single FAQ H2, and verbatim visible FAQs",
    ({ relPath, locale, expectedCanonical, expectedFaqCount, faqHeadingRegex }) => {
      const raw = readFileSync(path.join(ARTICLES_ROOT, relPath), "utf8");
      const { data, content } = matter(raw);

      expect(data.canonicalUrl).toBe(expectedCanonical);

      const seoTitle = String(data.seoTitle ?? "");
      const seoDescription = String(data.seoDescription ?? "");
      expect(seoTitle.length).toBeGreaterThan(20);
      expect(seoTitle.length).toBeLessThanOrEqual(60);
      expect(seoDescription.length).toBeGreaterThan(60);
      expect(seoDescription.length).toBeLessThanOrEqual(155);

      if (locale === "ru") {
        expect(seoTitle).toMatch(/[А-Яа-яЁё]/);
        expect(String(data.title ?? "")).toMatch(/[А-Яа-яЁё]/);
        expect(String(data.description ?? "")).toMatch(/[А-Яа-яЁё]/);
        expect(String(data.aiOptimization?.primaryQuestion ?? "")).toMatch(/[А-Яа-яЁё]/);
      } else if (locale === "fr") {
        expect(seoTitle).not.toMatch(/How to Renew|Renewal Cost|Complete guide/i);
        expect(String(data.description ?? "")).not.toMatch(/Complete guide/i);
        expect(String(data.aiOptimization?.primaryQuestion ?? "")).not.toMatch(/^How do I|^Can I buy/i);
      }

      const h2Matches = content.match(faqHeadingRegex) ?? [];
      expect(h2Matches.length).toBe(1);

      const faqs = (data.faq ?? []) as Array<{ question: string; answer: string }>;
      expect(faqs.length).toBe(expectedFaqCount);
      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
    },
  );
});
