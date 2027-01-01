import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

interface ArticleSpec {
  relPath: string;
  requiredSnippetTokens: string[];
}

const TARGETS: ArticleSpec[] = [
  {
    relPath:
      "tax-legal/balis-rp150000-tourist-levy-conservation-fee-or-revenue-play.mdx",
    requiredSnippetTokens: ["Rp 150,000", "conservation"],
  },
  {
    relPath:
      "immigration/balis-visa-crackdown-reaches-digital-nomads-as-australia-raises-alert.mdx",
    requiredSnippetTokens: ["Immigration", "DFAT", "Law No. 6 of 2011"],
  },
  {
    relPath:
      "immigration/bali-immigration-brings-permit-services-to-discovery-mall.mdx",
    requiredSnippetTokens: ["Ngurah Rai", "Discovery Mall", "Kuta"],
  },
  {
    relPath:
      "immigration/e31a-spouse-visa-married-expats-can-work-in-indonesia-without-a-sponsor.mdx",
    requiredSnippetTokens: ["E31A", "Penanggung Jawab", "UU 63/2024"],
  },
  {
    relPath:
      "immigration/indonesia-deports-78-foreign-workers-in-illegal-employment-crackdown.mdx",
    requiredSnippetTokens: ["78", "Ditjen Imigrasi", "RPTKA"],
  },
  {
    relPath:
      "business/balis-sub-50k-villa-boom-accessible-luxury-or-due-diligence-trap.mdx",
    requiredSnippetTokens: ["$50,000", "Hak Milik", "due diligence"],
  },
  {
    relPath:
      "tax-legal/indonesia-tax-office-to-cross-check-bank-accounts-against-tax-returns-from-2027.mdx",
    requiredSnippetTokens: ["2027", "DJP", "SPT Tahunan", "Coretax"],
  },
];

describe("high-impression news & analysis metadata and AI summary guard (Unit 97)", () => {
  for (const target of TARGETS) {
    it(`${target.relPath} has complete non-truncated seoTitle, seoDescription, excerpt, and clean plain-prose answerSnippet`, () => {
      const fullPath = path.join(ARTICLES_ROOT, target.relPath);
      const raw = fs.readFileSync(fullPath, "utf-8");
      const { data } = matter(raw);

      const seoTitle = String(data.seoTitle ?? "").trim();
      expect(seoTitle.length).toBeGreaterThanOrEqual(40);
      expect(seoTitle.length).toBeLessThanOrEqual(60);
      expect(seoTitle).not.toMatch(/\.\.\.$|…$|—\s*What$/i);

      const seoDescription = String(data.seoDescription ?? "").trim();
      expect(seoDescription.length).toBeGreaterThanOrEqual(120);
      expect(seoDescription.length).toBeLessThanOrEqual(158);
      expect(seoDescription).not.toMatch(/\.\.\.|…/);
      expect(seoDescription).toMatch(/[.!?]$/);

      const excerpt = String(data.excerpt ?? "").trim();
      expect(excerpt.length).toBeGreaterThanOrEqual(120);
      expect(excerpt).not.toMatch(/\.\.\.|…/);
      expect(excerpt).toMatch(/[.!?]$/);

      const answerSnippet = String(
        (data.aiOptimization as { answerSnippet?: string } | undefined)
          ?.answerSnippet ?? "",
      ).trim();
      expect(answerSnippet.length).toBeGreaterThanOrEqual(180);
      expect(answerSnippet.length).toBeLessThanOrEqual(420);
      expect(answerSnippet).not.toMatch(/^##\s+/);
      expect(answerSnippet).not.toMatch(/\.\.\.|…/);
      expect(answerSnippet).toMatch(/[.!?]$/);
      for (const token of target.requiredSnippetTokens) {
        expect(answerSnippet).toContain(token);
      }
    });
  }
});
