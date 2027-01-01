import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

const TARGETS = [
  {
    rel: "business_regulations/pt-pma-in-bali-the-legal-vehicle-hospitality-investors-must-understand.id.mdx",
    forbidden: ["Il Veicolo Legale", "Settore dell", "Pendahuluan", "Pengantar"],
    requiredTitleToken: "PT PMA",
  },
  {
    rel: "immigration/indonesias-digital-nomad-visa-what-remote-workers-need-to-know.id.mdx",
    forbidden: ["Cosa Devono Sapere", "Lavoratori Remoti", "Pendahuluan", "Gambaran Umum"],
    requiredTitleToken: "Digital Nomad",
  },
  {
    rel: "immigration/indonesias-kitas-work-visa-what-foreign-workers-must-know-in-2026.id.mdx",
    forbidden: ["Visa Lavoro", "Cosa Devono Sapere", "Lavoratori Stranieri", "Pendahuluan"],
    requiredTitleToken: "KITAS",
  },
  {
    rel: "immigration/indonesias-golden-visa-what-the-2026-rules-mean-for-high-net-worth-investors.id.mdx",
    forbidden: ["Pendahuluan", "Panduan Pendirian PT PMA"],
    requiredTitleToken: "Visa Emas",
  },
  {
    rel: "immigration/kitas-2026-the-complete-indonesia-work-stay-permit-roadmap.id.mdx",
    forbidden: ["Pendahuluan", "Panduan Pendirian PT PMA"],
    requiredTitleToken: "KITAS",
  },
  {
    rel: "immigration/leasehold-or-freehold-in-bali-what-foreign-buyers-must-know-in-2026.id.mdx",
    forbidden: ["Pendahuluan", "Panduan Pendirian PT PMA"],
    requiredTitleToken: "Hak Sewa",
  },
  {
    rel: "immigration/indonesia-2026-what-every-traveler-must-know-before-entry.id.mdx",
    forbidden: ["What Every Traveler Must Know", "Pendahuluan", "Panduan Investasi di Indonesia untuk Investor Asing", "## Facts"],
    requiredTitleToken: "Indonesia",
  },
  {
    rel: "tax-legal/indonesia-tightens-visa-rules-for-bali-visitors-whats-changed.id.mdx",
    forbidden: ["Indonesia Tightens Visa Rules", "Pendahuluan", "Panduan Investasi", "## Facts"],
    requiredTitleToken: "Aturan Visa",
  },
] as const;

describe("Unit 100 — 8 Indonesian commercial guides have native Indonesian titles and clean SERP descriptions (zero hallucinated essays or Italian leaks)", () => {
  it.each(TARGETS)("$rel has clean Indonesian metadata", ({ rel, forbidden, requiredTitleToken }) => {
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
      for (const bad of forbidden) {
        expect(field).not.toContain(bad);
      }
    }

    if (Array.isArray(data.tags)) {
      for (const tag of data.tags) {
        expect(String(tag)).not.toMatch(/^#+\s/);
        expect(String(tag).length).toBeLessThanOrEqual(60);
      }
    }

    const snippet = String(data.aiOptimization?.answerSnippet ?? "");
    if (snippet) {
      expect(snippet).not.toContain("## Facts");
      expect(snippet).not.toContain("Indonesia's immigration framework");
    }
  });
});
