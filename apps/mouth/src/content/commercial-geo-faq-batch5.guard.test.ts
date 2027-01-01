import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

interface FaqItem {
  question: string;
  answer: string;
}

const FAQ_AND_LINK_TARGETS = [
  {
    rel: "business/kbli-2025-fnb-personal-services-bali-2026.mdx",
    requiredLinks: ["/kbli/foreign-ownership-index", "/services/company"],
  },
  {
    rel: "immigration/border-runs-indonesia-reality-check-2026.mdx",
    requiredLinks: ["/services/visa"],
  },
  {
    rel: "immigration/divorce-kitas-implications.mdx",
    requiredLinks: [],
  },
];

const LINK_ONLY_TARGETS = [
  {
    rel: "tax/tax-loss-carryforward-indonesia.mdx",
    requiredLinks: ["/services/tax"],
  },
  {
    rel: "tax/tax-loss-carryforward-indonesia.it.mdx",
    requiredLinks: ["/services/tax"],
  },
  {
    rel: "business/indonesia-replaced-its-building-permit-in-2021-bali-is-enforcing-the-change.mdx",
    requiredLinks: ["/services/property", "/services/company"],
  },
  {
    rel: "business/pt-pma-closure-dissolution.mdx",
    requiredLinks: ["/services/company", "/services/tax"],
  },
  {
    rel: "business/bali-tourism-business-license-what-you-need-to-start-legally.mdx",
    requiredLinks: ["/kbli/foreign-ownership-index", "/services/company"],
  },
  {
    rel: "business/oss-nib-registration-indonesia-2026.mdx",
    requiredLinks: ["/kbli/foreign-ownership-index", "/services/company"],
  },
  {
    rel: "immigration/work-permit-costs.id.mdx",
    requiredLinks: [
      "/id/visas/rptka-imta-explained",
      "/id/visas/work-permit-timeline",
    ],
  },
];

describe("Unit 26 commercial guides (visible verbatim FAQs, money links, and zero /insights/ redirects)", () => {
  for (const target of FAQ_AND_LINK_TARGETS) {
    it(`${target.rel} renders every frontmatter FAQ verbatim and carries required links`, () => {
      const raw = fs.readFileSync(path.join(ARTICLES_ROOT, target.rel), "utf8");
      const { data, content } = matter(raw);
      const faqs = (data.faq ?? []) as FaqItem[];

      expect(faqs.length).toBeGreaterThanOrEqual(3);
      expect(content).toContain("## Frequently Asked Questions");
      expect(content).not.toMatch(/\]\(\/(?:insights|tax|immigration)\//);

      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }

      for (const link of target.requiredLinks) {
        expect(content).toContain(`(${link})`);
      }
    });
  }

  for (const target of LINK_ONLY_TARGETS) {
    it(`${target.rel} carries required canonical/money links and zero /insights/ redirects`, () => {
      const raw = fs.readFileSync(path.join(ARTICLES_ROOT, target.rel), "utf8");
      const { content } = matter(raw);

      expect(content).not.toMatch(/\]\(\/(?:insights|tax|immigration)\//);
      for (const link of target.requiredLinks) {
        expect(content).toContain(`(${link})`);
      }
    });
  }
});
