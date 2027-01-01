import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

interface FaqItem {
  question: string;
  answer: string;
}

describe("Unit 27 pillar consolidation, thin-stub expansion, and flagship visible FAQs", () => {
  it("expands buying-property-in-bali-as-a-foreigner-whats-legal-whats-not beyond thin stub and links flagship property pillars", () => {
    const raw = fs.readFileSync(
      path.join(
        ARTICLES_ROOT,
        "business/buying-property-in-bali-as-a-foreigner-whats-legal-whats-not.mdx",
      ),
      "utf8",
    );
    const { data, content } = matter(raw);
    expect(content.trim().split(/\s+/).length).toBeGreaterThanOrEqual(350);
    expect(data.author).toBe("Bali Zero Editorial Team");
    expect(String(data.seoDescription).length).toBeGreaterThanOrEqual(110);
    expect(content).toContain("UU No. 5/1960");
    expect(content).toContain("Article 26(2)");
    expect(content).toContain("PP No. 18/2021");
    for (const href of [
      "/property/buying-property-bali-foreigners-guide",
      "/property/leasehold-vs-freehold",
      "/property/property-due-diligence-bali",
      "/property/eligibility",
      "/services/property",
      "/kbli/foreign-ownership-index",
      "https://peraturan.go.id/",
    ]) {
      expect(content).toContain(`(${href})`);
    }
  });

  for (const rel of [
    "property/buying-property-bali-foreigners-guide.mdx",
    "business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026.mdx",
  ]) {
    it(`${rel} renders all 6 frontmatter FAQs visibly verbatim (BZ-013)`, () => {
      const raw = fs.readFileSync(path.join(ARTICLES_ROOT, rel), "utf8");
      const { data, content } = matter(raw);
      const faqs = (data.faq ?? []) as FaqItem[];
      expect(faqs).toHaveLength(6);
      expect(content).toContain("## Frequently Asked Questions");
      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
    });
  }

  it("links pondok-wisata-vs-villa, misplaced property guides, and LKPM posts to canonical pillars and KBLI/money hubs", () => {
    const checks: Array<[string, string[]]> = [
      [
        "business_regulations/pondok-wisata-vs-villa.mdx",
        [
          "/kbli/55201",
          "/kbli/55203",
          "/kbli/55204",
          "/kbli/foreign-ownership-index",
          "/property/property-due-diligence-bali",
        ],
      ],
      [
        "business/bali-villa-leasehold-12-document-checks-foreign-buyers.mdx",
        [
          "/property/buying-property-bali-foreigners-guide",
          "/property/property-due-diligence-bali",
          "/property/leasehold-vs-freehold",
          "/property/eligibility",
        ],
      ],
      [
        "business/bali-property-foreigners-lease-hak-pakai-pt-pma.mdx",
        [
          "/property/buying-property-bali-foreigners-guide",
          "/property/leasehold-vs-freehold",
          "/property/land-certificates-indonesia-guide",
          "/property/eligibility",
          "/services/property",
        ],
      ],
      [
        "business/lkpm-q3-2026-october-reporting-window.mdx",
        ["/services/company", "/services/tax", "/kbli/foreign-ownership-index"],
      ],
      [
        "business/pt-pma-q4-lkpm-year-end-preparation-2026.mdx",
        ["/services/company", "/services/tax", "/kbli/foreign-ownership-index"],
      ],
    ];

    for (const [rel, links] of checks) {
      const content = matter(
        fs.readFileSync(path.join(ARTICLES_ROOT, rel), "utf8"),
      ).content;
      expect(content).not.toMatch(/\]\(\/(?:insights|tax|immigration)\//);
      for (const href of links) {
        expect(content, `${rel} missing ${href}`).toContain(`(${href})`);
      }
    }
  });
});
