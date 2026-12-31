import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

interface FaqItem {
  question: string;
  answer: string;
}

const TARGETS = [
  {
    rel: "property/rental-income-tax.mdx",
    heading: "## Frequently Asked Questions",
    expectedLinks: [
      "/property/property-investment-guide",
      "/property/villa-investment-guide",
      "/taxes/indonesia-tax-guide-for-foreigners",
    ],
  },
  {
    rel: "property/land-ownership-rules.mdx",
    heading: "## Frequently Asked Questions",
    expectedLinks: [
      "/property/property-investment-guide",
      "/property/villa-purchase-bali",
    ],
  },
  {
    rel: "tax/pph-final-umkm-profesi-khusus.mdx",
    heading: "## Pertanyaan yang Sering Diajukan",
    expectedLinks: ["/services/tax"],
  },
  {
    rel: "tax/freelancer-tax-guide.mdx",
    heading: "## Frequently Asked Questions",
    expectedLinks: [
      "/taxes/indonesia-tax-guide-for-foreigners",
      "/taxes/npwp-foreigners-guide",
      "/taxes/annual-tax-return-guide",
      "/visas/kitas-side-business-freelance",
    ],
  },
  {
    rel: "immigration/kitas-side-business-freelance.mdx",
    heading: "## Frequently Asked Questions",
    expectedLinks: ["/services/visa", "/services/company"],
  },
  {
    rel: "immigration/multiple-kitas-indonesia.mdx",
    heading: "## Frequently Asked Questions",
    expectedLinks: [],
  },
  {
    rel: "immigration/kitas-photo-biometric-requirements.mdx",
    heading: "## Frequently Asked Questions",
    expectedLinks: [],
  },
  {
    rel: "immigration/kitas-renewal-denied-common-reasons.mdx",
    heading: "## Frequently Asked Questions",
    expectedLinks: [],
  },
  {
    rel: "immigration/work-permit-timeline.mdx",
    heading: "## Frequently Asked Questions",
    expectedLinks: ["/visas/work-permit-costs"],
  },
  {
    rel: "business/bali-oss-restrictions-pma-kbli-before-lease.id.mdx",
    heading: "## Pertanyaan yang Sering Diajukan",
    expectedLinks: ["/kbli/foreign-ownership-index", "/services/company"],
  },
];

describe("Unit 25 commercial pillars (visible verbatim FAQs & zero /insights/ links)", () => {
  for (const target of TARGETS) {
    it(`${target.rel} renders every frontmatter FAQ verbatim and has zero /insights/ redirect links`, () => {
      const raw = fs.readFileSync(path.join(ARTICLES_ROOT, target.rel), "utf8");
      const { data, content } = matter(raw);
      const faqs = (data.faq ?? []) as FaqItem[];

      expect(faqs.length).toBeGreaterThanOrEqual(3);
      expect(content).toContain(target.heading);
      expect(content).not.toMatch(/\]\(\/(?:insights|tax|immigration)\//);

      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }

      for (const link of target.expectedLinks) {
        expect(content).toContain(`(${link})`);
      }
    });
  }
});
