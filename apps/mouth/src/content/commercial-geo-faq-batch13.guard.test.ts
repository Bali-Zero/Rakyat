import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src/content/articles");

const BATCH13_FILES = [
  {
    file: "property/land-certificates-indonesia-guide.fr.mdx",
    minFaqs: 3,
    forbidEnglishFaq: true,
    requiredLinks: ["/services/property"],
  },
  {
    file: "property/land-certificates-indonesia-guide.ru.mdx",
    minFaqs: 3,
    forbidEnglishFaq: true,
    requiredLinks: ["/services/property"],
  },
  {
    file: "immigration/passport-renewal-active-kitas-guide.fr.mdx",
    minFaqs: 3,
    forbidEnglishFaq: true,
    requiredLinks: ["/services/visa"],
  },
  {
    file: "immigration/passport-renewal-active-kitas-guide.ru.mdx",
    minFaqs: 3,
    forbidEnglishFaq: true,
    requiredLinks: ["/services/visa"],
  },
  {
    file: "property/rental-income-tax.fr.mdx",
    minFaqs: 3,
    forbidEnglishFaq: true,
    requiredLinks: ["/services/tax"],
  },
  {
    file: "property/rental-income-tax.ru.mdx",
    minFaqs: 3,
    forbidEnglishFaq: true,
    requiredLinks: ["/services/tax"],
  },
  {
    file: "tax/bphtb-property-transfer-tax.id.mdx",
    minFaqs: 3,
    forbidEnglishFaq: false,
    requiredLinks: ["/services/property", "/services/tax"],
  },
] as const;

describe("Commercial GEO FAQ Batch 13 — visible verbatim FAQ parity (BZ-013) & localized FR/RU FAQs", () => {
  it.each(BATCH13_FILES)(
    "$file renders every frontmatter FAQ verbatim in body and uses canonical contact/links",
    ({ file, minFaqs, forbidEnglishFaq, requiredLinks }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, file), "utf8");
      const { data, content } = matter(raw);
      const faqs = Array.isArray(data.faq) ? data.faq : [];
      expect(faqs.length).toBeGreaterThanOrEqual(minFaqs);

      for (const item of faqs as Array<{ question: string; answer: string }>) {
        expect(content).toContain(item.question.trim());
        expect(content).toContain(item.answer.trim());
        if (forbidEnglishFaq) {
          expect(item.question).not.toMatch(/^(What|How|Do|Can)\b/);
        }
      }

      expect(raw).not.toContain("hello@balizero.com");
      expect(raw).not.toContain("zantara@balizero.com");
      for (const link of requiredLinks) {
        expect(content).toContain(link);
      }
    },
  );
});
