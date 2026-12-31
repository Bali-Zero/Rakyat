import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const DIR = path.join(process.cwd(), "src/content/articles/business");

const FILES = [
  {
    file: "audit-requirements-indonesia.mdx",
    canonicalUrl: "https://balizero.com/business/audit-requirements-indonesia",
  },
  {
    file: "audit-requirements-indonesia.it.mdx",
    canonicalUrl: "https://balizero.com/it/business/audit-requirements-indonesia",
  },
  {
    file: "audit-requirements-indonesia.fr.mdx",
    canonicalUrl: "https://balizero.com/fr/business/audit-requirements-indonesia",
  },
  {
    file: "audit-requirements-indonesia.ru.mdx",
    canonicalUrl: "https://balizero.com/ru/business/audit-requirements-indonesia",
  },
] as const;

describe("Unit 79: UU 40/2007 Pasal 68(1)(e) IDR 50B audit threshold & localized FAQ parity across EN/IT/FR/RU", () => {
  it.each(FILES)(
    "$file removes false IDR 100B asset threshold, enforces <=60ch title / <=155ch desc / localized canonical, and renders verbatim FAQs",
    ({ file, canonicalUrl }) => {
      const raw = fs.readFileSync(path.join(DIR, file), "utf8");
      const { data, content } = matter(raw);

      // UU 40/2007 Art. 68(1)(e): IDR 50B threshold applies to BOTH assets and/or turnover
      expect(raw).not.toMatch(/100\s*(?:billion|miliardi|milliards|миллиардов|млрд)/i);
      expect(raw).toContain("68(1)(e)");

      // answerSnippet must attribute the full mandatory-audit list to Art. 68(1)
      // and reserve letter (e) specifically for the IDR 50B threshold (never "planning an IPO")
      const snippet = String((data.aiOptimization as { answerSnippet?: string } | undefined)?.answerSnippet ?? "");
      expect(snippet).toContain("68(1)");
      expect(snippet).not.toContain("68(1)(e)");
      expect(snippet).toMatch(/(?:letter|lettera|lettre|подпункт)\s+e\b/i);
      expect(snippet).not.toMatch(/planning an IPO/i);
      if (file.endsWith(".ru.mdx")) {
        expect(snippet).toContain("любого из критериев");
      }

      expect(String(data.seoTitle).length).toBeLessThanOrEqual(60);
      expect(String(data.seoDescription).length).toBeLessThanOrEqual(155);
      expect(data.canonicalUrl).toBe(canonicalUrl);

      const faqs = (data.faq ?? []) as Array<{ question: string; answer: string }>;
      expect(faqs).toHaveLength(3);
      const normalizedBody = content.replace(/\s+/g, " ");
      for (const item of faqs) {
        expect(normalizedBody).toContain(item.question.replace(/\s+/g, " ").trim());
        expect(normalizedBody).toContain(item.answer.replace(/\s+/g, " ").trim());
      }
    },
  );
});
