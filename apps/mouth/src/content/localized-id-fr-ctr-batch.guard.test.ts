import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = resolve(process.cwd(), "src/content/articles");

const CASES = [
  {
    file: "tax/tax-loss-carryforward-indonesia.id.mdx",
    canonicalUrl: "https://balizero.com/id/taxes/tax-loss-carryforward-indonesia",
  },
  {
    file: "tax/coretax-npwp16-vs-npwp15-foreigners.id.mdx",
    canonicalUrl:
      "https://balizero.com/id/taxes/coretax-npwp16-vs-npwp15-foreigners",
  },
  {
    file: "immigration/tourist-visa-extension-indonesia-guide.id.mdx",
    canonicalUrl:
      "https://balizero.com/id/visas/tourist-visa-extension-indonesia-guide",
  },
  {
    file: "immigration/tourist-visa-extension-indonesia-guide.fr.mdx",
    canonicalUrl:
      "https://balizero.com/fr/visas/tourist-visa-extension-indonesia-guide",
  },
  {
    file: "tax/npwp-foreigners-guide.id.mdx",
    canonicalUrl: "https://balizero.com/id/taxes/npwp-foreigners-guide",
  },
  {
    file: "tax/tax-deductions-expats-indonesia.id.mdx",
    canonicalUrl: "https://balizero.com/id/taxes/tax-deductions-expats-indonesia",
  },
  {
    file: "tax/pph-21-expat-guide.id.mdx",
    canonicalUrl: "https://balizero.com/id/taxes/pph-21-expat-guide",
  },
  {
    file: "business/audit-requirements-indonesia.id.mdx",
    canonicalUrl: "https://balizero.com/id/business/audit-requirements-indonesia",
  },
] as const;

describe("Unit 74: localized ID/FR pos 4-8 CTR meta and canonical hygiene", () => {
  it.each(CASES)(
    "$file has seoTitle <= 60ch, seoDescription <= 155ch, and localized self-canonical",
    ({ file, canonicalUrl }) => {
      const raw = readFileSync(resolve(ARTICLES_ROOT, file), "utf8");
      const { data } = matter(raw);
      expect(typeof data.seoTitle).toBe("string");
      expect(data.seoTitle.length).toBeGreaterThanOrEqual(35);
      expect(data.seoTitle.length).toBeLessThanOrEqual(60);
      expect(typeof data.seoDescription).toBe("string");
      expect(data.seoDescription.length).toBeGreaterThanOrEqual(110);
      expect(data.seoDescription.length).toBeLessThanOrEqual(155);
      expect(data.canonicalUrl).toBe(canonicalUrl);
    },
  );

  it("audit-requirements-indonesia.id.mdx emits Indonesian verbatim FAQs and native /id/services/company CTA", () => {
    const raw = readFileSync(
      resolve(ARTICLES_ROOT, "business/audit-requirements-indonesia.id.mdx"),
      "utf8",
    );
    const { data, content } = matter(raw);
    expect(Array.isArray(data.faq)).toBe(true);
    expect(data.faq).toHaveLength(3);
    for (const item of data.faq as Array<{ question: string; answer: string }>) {
      expect(content).toContain(`### ${item.question}`);
      expect(content).toContain(item.answer);
    }
    expect(content).not.toContain('title="Setting up your PT PMA?"');
    expect(content).toContain("(/id/services/company)");
    // UU 40/2007 Pasal 68(1)(e): mandatory audit threshold is Rp 50 billion for BOTH assets and/or turnover, never Rp 100 billion.
    expect(raw).not.toMatch(/100\s*(?:miliar|billion)/i);
    expect(data.seoDescription).toContain("IDR 50 miliar");
    expect(data.seoDescription).toContain("UU 40/2007 Pasal 68");
  });
});
