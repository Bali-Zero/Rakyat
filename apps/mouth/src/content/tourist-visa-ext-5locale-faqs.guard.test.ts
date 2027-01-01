import { readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

const TARGETS = [
  {
    relPath: "immigration/tourist-visa-extension-indonesia-guide.mdx",
    expectedCanonical: "https://balizero.com/visas/tourist-visa-extension-indonesia-guide",
  },
  {
    relPath: "immigration/tourist-visa-extension-indonesia-guide.id.mdx",
    expectedCanonical: "https://balizero.com/id/visas/tourist-visa-extension-indonesia-guide",
  },
  {
    relPath: "immigration/tourist-visa-extension-indonesia-guide.it.mdx",
    expectedCanonical: "https://balizero.com/it/visas/tourist-visa-extension-indonesia-guide",
  },
  {
    relPath: "immigration/tourist-visa-extension-indonesia-guide.fr.mdx",
    expectedCanonical: "https://balizero.com/fr/visas/tourist-visa-extension-indonesia-guide",
  },
  {
    relPath: "immigration/tourist-visa-extension-indonesia-guide.ru.mdx",
    expectedCanonical: "https://balizero.com/ru/visas/tourist-visa-extension-indonesia-guide",
  },
] as const;

describe("Unit 95: 25/25 verbatim visible FAQ parity and live localized canonicals across all 5 locales of tourist-visa-extension-indonesia-guide", () => {
  it.each(TARGETS)(
    "$relPath has all 5 frontmatter FAQs rendered verbatim in visible Markdown body and exact localized canonicalUrl",
    ({ relPath, expectedCanonical }) => {
      const raw = readFileSync(path.join(ARTICLES_ROOT, relPath), "utf8");
      const { data, content } = matter(raw);
      expect(data.canonicalUrl).toBe(expectedCanonical);

      const faqs = data.faq as Array<{ question: string; answer: string }>;
      expect(faqs.length).toBe(5);
      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
    },
  );
});
