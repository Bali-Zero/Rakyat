import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src/content/articles");

const GEO_PILLARS: Array<{
  relPath: string;
  requiredLinks: string[];
}> = [
  {
    relPath: "property/leasehold-vs-freehold.mdx",
    requiredLinks: [
      "/services/property",
      "/property/eligibility",
      "https://peraturan.go.id/",
      "https://simbg.pu.go.id/",
    ],
  },
  {
    relPath: "property/property-due-diligence-bali.mdx",
    requiredLinks: [
      "/services/property",
      "/property/eligibility",
      "https://peraturan.go.id/",
      "https://simbg.pu.go.id/",
    ],
  },
  {
    relPath: "business/is-nib-enough-bali-pma-risk-based-licensing-check.mdx",
    requiredLinks: ["/services/company", "/kbli/foreign-ownership-index"],
  },
  {
    relPath:
      "business/kbli-2025-hospitality-villa-hotel-bali-investment-guide.mdx",
    requiredLinks: [
      "/services/company",
      "/kbli/foreign-ownership-index",
      "https://oss.go.id/",
    ],
  },
  {
    relPath: "business/bali-oss-restrictions-pma-kbli-before-lease.mdx",
    requiredLinks: ["/services/company", "/kbli/foreign-ownership-index"],
  },
];

describe("flagship English GEO pillars keep visible FAQ parity (BZ-013), official sources, and money-page links", () => {
  it.each(GEO_PILLARS)(
    "$relPath visibly renders every frontmatter FAQ question and answer in its body",
    ({ relPath, requiredLinks }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, relPath), "utf8");
      const { data, content } = matter(raw);
      const faqs = (data.faq ?? []) as Array<{
        question: string;
        answer: string;
      }>;
      expect(faqs.length).toBeGreaterThanOrEqual(3);
      expect(content).toContain("## Frequently Asked Questions");
      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
      for (const link of requiredLinks) {
        expect(content).toContain(link);
      }
    },
  );

  it("leasehold-vs-freehold.mdx uses direct /property/ links instead of legacy /insights/ redirects", () => {
    const raw = fs.readFileSync(
      path.join(ARTICLES_DIR, "property/leasehold-vs-freehold.mdx"),
      "utf8",
    );
    expect(raw).not.toContain("](/insights/property/");
  });
});
