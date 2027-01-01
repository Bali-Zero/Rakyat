import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

interface ArticleSpec {
  relPath: string;
  requiredSnippetTokens: string[];
  forbiddenPatterns?: RegExp[];
}

const TARGETS: ArticleSpec[] = [
  {
    relPath:
      "immigration/working-kitas-e23-indonesias-revised-legal-framework-explained.mdx",
    requiredSnippetTokens: [
      "E23",
      "RPTKA",
      "19 prohibited positions (Kepmenaker 349/2019)",
      "One Sponsor Policy",
    ],
    forbiddenPatterns: [/permitted-role decrees.*349\/2019/i],
  },
  {
    relPath:
      "immigration/indonesias-multiple-entry-tourist-visa-what-expats-need-to-know-in-2025.mdx",
    requiredSnippetTokens: ["METV", "60 days", "evisa.imigrasi.go.id"],
  },
  {
    relPath:
      "immigration/inside-indonesias-toughest-visa-rules-for-foreign-talent-and-event-workers.mdx",
    requiredSnippetTokens: ["C7C", "Permenkumham", "RPTKA"],
  },
  {
    relPath:
      "immigration/indonesia-plans-zero-tax-financial-zone-with-golden-visa-non-resident-status.mdx",
    requiredSnippetTokens: ["IFC", "Golden Visa", "implementing regulation"],
  },
  {
    relPath:
      "tax-legal/indonesias-tax-filing-amnesty-fails-to-move-the-compliance-needle.mdx",
    requiredSnippetTokens: ["DJP", "SPT", "AEoI"],
  },
  {
    relPath:
      "immigration/indonesia-automates-border-checks-nationwide-what-expats-must-know.mdx",
    requiredSnippetTokens: ["autogates", "biometric", "Ngurah Rai"],
  },
  {
    relPath:
      "business/indonesia-tightens-pma-rules-what-foreign-investors-must-know.mdx",
    requiredSnippetTokens: ["PMA", "KBLI", "OSS", "nominee agreement"],
    forbiddenPatterns: [/nominee PTs are void/i, /local nominee PT is legally void/i],
  },
  {
    relPath:
      "immigration/indonesia-work-visa-landscape-what-foreign-workers-must-know.mdx",
    requiredSnippetTokens: ["RPTKA", "KITAS", "Law No. 63/2024"],
  },
];

describe("high-impression visa, PMA, and tax metadata & AI summary guard (Unit 99)", () => {
  for (const target of TARGETS) {
    it(`${target.relPath} has complete non-truncated seoTitle, seoDescription, excerpt, and clean plain-prose answerSnippet`, () => {
      const fullPath = path.join(ARTICLES_ROOT, target.relPath);
      const raw = fs.readFileSync(fullPath, "utf-8");
      const { data } = matter(raw);

      const seoTitle = String(data.seoTitle ?? "").trim();
      expect(seoTitle.length).toBeGreaterThanOrEqual(40);
      expect(seoTitle.length).toBeLessThanOrEqual(60);
      expect(seoTitle).not.toMatch(
        /\.\.\.$|…$|—\s*What Expats$|\bMust$|\bMove the Compliance$/i,
      );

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
      for (const pattern of target.forbiddenPatterns ?? []) {
        expect(seoDescription).not.toMatch(pattern);
        expect(answerSnippet).not.toMatch(pattern);
      }
    });
  }
});
