import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

function splitFrontmatter(raw: string): { fm: string; body: string } {
  const parts = raw.split(/^---\s*$/m);
  if (parts.length < 3) throw new Error("Missing frontmatter");
  return { fm: parts[1], body: parts.slice(2).join("---") };
}

function extractFaqPairs(fm: string): Array<{ question: string; answer: string }> {
  const idx = fm.indexOf("faq:");
  if (idx === -1) return [];
  const block = fm.slice(idx);
  const pairs: Array<{ question: string; answer: string }> = [];
  const re = /-\s*question:\s*"([^"]+)"\s*\n\s*answer:\s*"([^"]+)"/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(block)) !== null) {
    pairs.push({ question: m[1], answer: m[2] });
  }
  return pairs;
}

describe("Unit 70: ID verbatim FAQ/canonical parity & EN PT PMA calculator contextual links", () => {
  const idGuides = [
    {
      rel: "property/construction-costs-bali-2026.id.mdx",
      canonical: "https://balizero.com/id/property/construction-costs-bali-2026",
      minFaqs: 3,
      forbidTitle: "Building a villa on your land?",
    },
    {
      rel: "tax/tax-loss-carryforward-indonesia.id.mdx",
      canonical: "https://balizero.com/id/taxes/tax-loss-carryforward-indonesia",
      minFaqs: 3,
    },
    {
      rel: "tax/coretax-npwp16-vs-npwp15-foreigners.id.mdx",
      canonical: "https://balizero.com/id/taxes/coretax-npwp16-vs-npwp15-foreigners",
      minFaqs: 3,
    },
  ];

  for (const g of idGuides) {
    it(`${g.rel} has exact self-canonical and verbatim visible FAQs`, () => {
      const raw = fs.readFileSync(path.join(ARTICLES_ROOT, g.rel), "utf8");
      const { fm, body } = splitFrontmatter(raw);
      expect(fm).toContain(`canonicalUrl: "${g.canonical}"`);
      expect(fm).not.toContain("/tax-legal/");
      if (g.forbidTitle) {
        expect(body).not.toContain(g.forbidTitle);
      }
      const pairs = extractFaqPairs(fm);
      expect(pairs.length).toBeGreaterThanOrEqual(g.minFaqs);
      for (const pair of pairs) {
        expect(body).toContain(pair.question);
        expect(body).toContain(pair.answer);
      }
    });
  }

  const enPmaLinks = [
    {
      rel: "business/kbli-2025-fnb-personal-services-bali-2026.mdx",
      links: ["/business/pt-pma-cost-calculator", "/kbli/2020-to-2025"],
    },
    {
      rel: "business/oss-nib-registration-indonesia-2026.mdx",
      links: ["/business/pt-pma-cost-calculator", "/kbli/2020-to-2025"],
    },
    {
      rel: "business/kbli-2025-it-services-software.mdx",
      links: ["/business/pt-pma-cost-calculator", "/kbli/2020-to-2025"],
    },
    {
      rel: "business/pt-pma-annual-reporting-ahu-requirements.mdx",
      links: ["/business/pt-pma-cost-calculator"],
    },
  ];

  for (const item of enPmaLinks) {
    it(`${item.rel} links contextually to live PT PMA calculator / KBLI crosswalk`, () => {
      const raw = fs.readFileSync(path.join(ARTICLES_ROOT, item.rel), "utf8");
      const { body } = splitFrontmatter(raw);
      for (const href of item.links) {
        expect(body).toContain(`](${href})`);
      }
    });
  }
});
