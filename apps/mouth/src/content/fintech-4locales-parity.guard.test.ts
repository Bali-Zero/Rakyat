import { readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const TECH_DIR = path.resolve(__dirname, "articles/tech");

const LOCALES = [
  { locale: "id", h2: /^## Pertanyaan Umum$/gm, canonical: "https://balizero.com/id/trends/fintech-payments-indonesia" },
  { locale: "it", h2: /^## Domande Frequenti$/gm, canonical: "https://balizero.com/it/trends/fintech-payments-indonesia" },
  { locale: "fr", h2: /^## Questions Fréquentes$/gm, canonical: "https://balizero.com/fr/trends/fintech-payments-indonesia" },
  { locale: "ru", h2: /^## Частые вопросы$/gm, canonical: "https://balizero.com/ru/trends/fintech-payments-indonesia" },
] as const;

describe("Unit 86: 4-locale fintech-payments-indonesia parity (no Instarem/Remitly/hello@, 12 verbatim FAQs, localized metadata)", () => {
  it.each(LOCALES)(
    "$locale edition has clean localized canonical/metadata, zero Instarem/Remitly/hello@, single FAQ H2, and 3/3 verbatim visible FAQs",
    ({ locale, h2, canonical }) => {
      const raw = readFileSync(path.join(TECH_DIR, `fintech-payments-indonesia.${locale}.mdx`), "utf8");
      const { data, content } = matter(raw);

      expect(data.canonicalUrl).toBe(canonical);
      expect(String(data.seoTitle ?? "").length).toBeLessThanOrEqual(60);
      expect(String(data.seoDescription ?? "").length).toBeLessThanOrEqual(155);
      if (locale === "ru") {
        expect(String(data.seoTitle ?? "")).toMatch(/[А-Яа-яЁё]/);
      }

      expect(raw).not.toMatch(/\bInstarem\b/i);
      expect(raw).not.toMatch(/\bRemitly\b/i);
      expect(raw).not.toMatch(/hello@balizero\.com/i);
      expect(raw).toContain("info@balizero.com");

      const h2Matches = content.match(h2) ?? [];
      expect(h2Matches.length).toBe(1);

      const faqs = (data.faq ?? []) as Array<{ question: string; answer: string }>;
      expect(faqs.length).toBe(3);
      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
    },
  );
});
