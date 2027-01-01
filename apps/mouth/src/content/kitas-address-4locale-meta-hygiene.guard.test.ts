import { readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

const TARGETS = [
  {
    relPath: "immigration/kitas-address-change-procedure.id.mdx",
    canonical: "https://balizero.com/id/visas/kitas-address-change-procedure",
    mustMatch: /\b(?:alamat|SKTT|Dukcapil|imigrasi)\b/i,
  },
  {
    relPath: "immigration/kitas-address-change-procedure.it.mdx",
    canonical: "https://balizero.com/it/visas/kitas-address-change-procedure",
    mustMatch: /\b(?:indirizzo|SKTT|Dukcapil|immigrazione)\b/i,
  },
  {
    relPath: "immigration/kitas-address-change-procedure.fr.mdx",
    canonical: "https://balizero.com/fr/visas/kitas-address-change-procedure",
    mustMatch: /\b(?:adresse|SKTT|Dukcapil|immigration)\b/i,
  },
  {
    relPath: "immigration/kitas-address-change-procedure.ru.mdx",
    canonical: "https://balizero.com/ru/visas/kitas-address-change-procedure",
    mustMatch: /[А-Яа-яЁё]/,
  },
] as const;

describe("Unit 96: native metadata, zero hidden/untranslated FAQPage JSON-LD, and live /visas/ canonicals on kitas-address-change-procedure (ID/IT/FR/RU)", () => {
  it.each(TARGETS)(
    "$relPath has native title/seoTitle/seoDescription/description/answerSnippet, no hidden FAQ array, and live canonicalUrl",
    ({ relPath, canonical, mustMatch }) => {
      const raw = readFileSync(path.join(ARTICLES_ROOT, relPath), "utf8");
      const { data } = matter(raw);

      expect(data.canonicalUrl).toBe(canonical);
      expect(data.faq).toBeUndefined();
      expect(data.contentStructure?.hasFAQ).toBe(false);

      const title = String(data.title || "").trim();
      const seoTitle = String(data.seoTitle || "").trim();
      const seoDesc = String(data.seoDescription || "").trim();
      const desc = String(data.description || "").trim();
      const excerpt = String(data.excerpt || "").trim();
      const snippet = String(data.aiOptimization?.answerSnippet || "").trim();
      const primaryQ = String(data.aiOptimization?.primaryQuestion || "").trim();

      for (const field of [title, seoTitle, seoDesc, desc, excerpt, snippet, primaryQ]) {
        expect(field.length).toBeGreaterThan(20);
        expect(field).toMatch(mustMatch);
        expect(field).not.toMatch(/^(?:How to Change|Moving to a new|Step-by-step guide|To change your KITAS|How do I change)/i);
      }

      expect(seoTitle.length).toBeLessThanOrEqual(60);
      expect(seoDesc.length).toBeLessThanOrEqual(155);
      expect(desc.length).toBeLessThanOrEqual(220);
      expect(desc).not.toContain("**");
    },
  );
});
