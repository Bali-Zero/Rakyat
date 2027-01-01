import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

const ID_TARGETS = [
  {
    rel: "business/retiring-in-bali-2026-what-foreign-buyers-must-know-before-they-sign.id.mdx",
    forbidden: ["Pensi di Andare", "Acquirenti Stranieri", "What Foreign Buyers Must Know", "Pendahuluan", "## Facts"],
    requiredTitleToken: "Pensiun",
  },
  {
    rel: "business/foreign-investor-defrauded-in-pererenan-property-scam-criminal-case-strong.id.mdx",
    forbidden: ["Warga Negara Italia", "Pendahuluan"],
    requiredTitleToken: "Pererenan",
  },
  {
    rel: "business_regulations/bank-indonesia-confirms-no-cap-on-usd-purchases-above-50k-monthly.id.mdx",
    forbidden: ["Pengantar", "Panduan Investasi di Indonesia"],
    requiredTitleToken: "Bank Indonesia",
  },
  {
    rel: "business_regulations/bank-indonesia-pledges-rupiah-defense-during-nyepi-and-lebaran-2026.id.mdx",
    forbidden: ["Pendahuluan", "Panduan Pendirian PT PMA"],
    requiredTitleToken: "Bank Indonesia",
  },
  {
    rel: "business_regulations/legal-500-2026-indonesias-regulatory-landscape-gets-global-benchmark-review.id.mdx",
    forbidden: ["Pendahuluan", "Panduan Pendirian PT PMA"],
    requiredTitleToken: "Legal500",
  },
  {
    rel: "immigration/germany-national-deported-after-unauthorized-research-in-indonesian-park.id.mdx",
    forbidden: ["Singapura", "Warga Negara Italia", "Pendahuluan"],
    requiredTitleToken: "Dideportasi",
  },
  {
    rel: "immigration/bali-gets-direct-links-to-avalon-and-sunshine-coast-as-australia-routes-expand.id.mdx",
    forbidden: ["Pendahuluan", "Panduan Investasi di Perusahaan Asing"],
    requiredTitleToken: "Avalon",
  },
] as const;

describe("Unit 101 — final Indonesian Italian-title fix, 7 essay-corrupt descriptions, and IT ATM FAQ #2 USD parity", () => {
  it.each(ID_TARGETS)("$rel has clean Indonesian metadata without hallucinated essays or foreign-language leaks", ({ rel, forbidden, requiredTitleToken }) => {
    const raw = fs.readFileSync(path.join(ARTICLES_ROOT, rel), "utf8");
    const { data } = matter(raw);

    const title = String(data.title ?? "");
    const seoTitle = String(data.seoTitle ?? "");
    const desc = String(data.description ?? "");
    const seoDesc = String(data.seoDescription ?? "");

    expect(data.locale).toBe("id");
    expect(title).toContain(requiredTitleToken);
    expect(seoTitle.length).toBeGreaterThanOrEqual(25);
    expect(seoTitle.length).toBeLessThanOrEqual(60);
    expect(desc.length).toBeGreaterThanOrEqual(80);
    expect(desc.length).toBeLessThanOrEqual(160);
    expect(seoDesc.length).toBeGreaterThanOrEqual(80);
    expect(seoDesc.length).toBeLessThanOrEqual(155);

    for (const field of [title, seoTitle, desc, seoDesc]) {
      expect(field).not.toContain("\n");
      expect(field).not.toContain("**");
      expect(field).not.toContain("##");
      expect(field).not.toMatch(/\.\.\.$/);
      for (const bad of forbidden) {
        expect(field).not.toContain(bad);
      }
    }

    if (Array.isArray(data.tags)) {
      for (const tag of data.tags) {
        expect(String(tag)).not.toMatch(/^#+\s/);
        expect(String(tag)).not.toContain("**");
        expect(String(tag).length).toBeLessThanOrEqual(50);
      }
    }
  });

  it("lifestyle/atm-cash-limits-indonesia.it.mdx FAQ #2 matches body table USD currency verbatim in frontmatter and body", () => {
    const raw = fs.readFileSync(path.join(ARTICLES_ROOT, "lifestyle/atm-cash-limits-indonesia.it.mdx"), "utf8");
    const { data, content } = matter(raw);
    const faq2 = (data.faq as Array<{ question: string; answer: string }>)[1];
    expect(faq2.answer).toContain("0,30-1,90 USD");
    expect(faq2.answer).toContain("3-5 USD");
    expect(faq2.answer).not.toContain("EUR");
    expect(content).toContain(faq2.question);
    expect(content).toContain(faq2.answer);
  });
});
