import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

const TARGETS = [
  {
    rel: "business/kbli-2025-automotive-food-textile-wholesale-bali.id.mdx",
    forbidden: ["Dividendo della Disruption"],
    requiredTitleToken: "Grosir",
  },
  {
    rel: "business_regulations/middle-east-war-rattles-global-economy-rupiah-slips-inflation-climbs.id.mdx",
    forbidden: ["Pendahuluan", "Panduan Investasi di Luar Negeri"],
    requiredTitleToken: "Timur Tengah",
  },
  {
    rel: "emerging_trends/white-house-sets-rules-for-ai-what-the-new-framework-changes.id.mdx",
    forbidden: ["Pengantar", "Panduan Memulai Bisnis"],
    requiredTitleToken: "Gedung Putih",
  },
  {
    rel: "immigration/indonesia-eyes-mandatory-wfh-day-in-new-five-day-week-framework.id.mdx",
    forbidden: ["Singapura", "Warga Negara Italia", "Pendahuluan"],
    requiredTitleToken: "Jarak Jauh",
  },
  {
    rel: "immigration/interpol-wanted-british-crime-boss-arrested-in-bali.id.mdx",
    forbidden: ["Pendahuluan", "Panduan Investasi Asing"],
    requiredTitleToken: "Interpol",
  },
  {
    rel: "immigration/mount-agung-closes-for-one-month-what-tourists-must-know.id.mdx",
    forbidden: ["Pendahuluan", "Panduan Pendirian PT PMA"],
    requiredTitleToken: "Gunung Agung",
  },
  {
    rel: "lifestyle/why-bali-keeps-drawing-the-worlds-most-restless-minds.id.mdx",
    forbidden: ["Pendahuluan", "Panduan Pendirian PT PMA"],
    requiredTitleToken: "Bali",
  },
  {
    rel: "lifestyle/why-bali-keeps-pulling-expats-back-the-lifestyle-magnet-explained.id.mdx",
    forbidden: ["Why Bali Keeps Pulling", "## Facts", "co-wo", "Pendahuluan"],
    requiredTitleToken: "Ekspatriat",
  },
] as const;

describe("Unit 102 — final Indonesian essay-description sweep and KBLI hybrid Italian-title fix", () => {
  it.each(TARGETS)("$rel has clean Indonesian metadata without hallucinated essays or foreign-language leaks", ({ rel, forbidden, requiredTitleToken }) => {
    const raw = fs.readFileSync(path.join(ARTICLES_ROOT, rel), "utf8");
    const { data } = matter(raw);

    const title = String(data.title ?? "");
    const seoTitle = String(data.seoTitle ?? "");
    const desc = String(data.description ?? "");
    const seoDesc = String(data.seoDescription ?? "");
    const excerpt = String(data.excerpt ?? "");
    const alt = String(data.coverImageAlt ?? "");
    const snippet = String(data.aiOptimization?.answerSnippet ?? "");

    expect(data.locale).toBe("id");
    expect(title).toContain(requiredTitleToken);
    expect(seoTitle.length).toBeGreaterThanOrEqual(25);
    expect(seoTitle.length).toBeLessThanOrEqual(60);
    expect(desc.length).toBeGreaterThanOrEqual(80);
    expect(desc.length).toBeLessThanOrEqual(160);
    expect(seoDesc.length).toBeGreaterThanOrEqual(80);
    expect(seoDesc.length).toBeLessThanOrEqual(155);

    for (const field of [title, seoTitle, desc, seoDesc, excerpt, alt, snippet]) {
      if (!field) continue;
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
});
