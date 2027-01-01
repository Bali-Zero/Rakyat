import { readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

const TARGETS = [
  {
    relPath: "lifestyle/hospitals-comparison-bali.mdx",
    forbidEnglish: null,
    mustMatchLocale: /\b(?:Bali|BIMC|Siloam)\b/i,
  },
  {
    relPath: "lifestyle/hospitals-comparison-bali.it.mdx",
    forbidEnglish: /\bHow much does an ER visit\b/i,
    mustMatchLocale: /[àèéìòù]|ospedal[ei]|pronto soccorso/i,
  },
  {
    relPath: "lifestyle/hospitals-comparison-bali.ru.mdx",
    forbidEnglish: /\bHow much does an ER visit\b/i,
    mustMatchLocale: /[А-Яа-яЁё]/,
  },
  {
    relPath: "lifestyle/buying-vehicle-indonesia-foreigner.fr.mdx",
    forbidEnglish: /\bCan I buy a motorbike in Bali\b/i,
    mustMatchLocale: /[éèêàç]|moto|véhicule/i,
  },
  {
    relPath: "lifestyle/buying-vehicle-indonesia-foreigner.ru.mdx",
    forbidEnglish: /\bCan I buy a motorbike in Bali\b/i,
    mustMatchLocale: /[А-Яа-яЁё]/,
  },
] as const;

describe("Unit 93: 15/15 verbatim visible FAQ parity on hospitals (EN/IT/RU) and buying-vehicle (FR/RU)", () => {
  it.each(TARGETS)(
    "$relPath has frontmatter FAQs rendered verbatim in visible Markdown body",
    ({ relPath, forbidEnglish, mustMatchLocale }) => {
      const raw = readFileSync(path.join(ARTICLES_ROOT, relPath), "utf8");
      const { data, content } = matter(raw);
      const faqs = data.faq as Array<{ question: string; answer: string }>;
      expect(faqs.length).toBe(3);
      for (const item of faqs) {
        if (forbidEnglish) {
          expect(item.question).not.toMatch(forbidEnglish);
        }
        expect(item.question).toMatch(mustMatchLocale);
        expect(item.answer).toMatch(mustMatchLocale);
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
    },
  );
});
