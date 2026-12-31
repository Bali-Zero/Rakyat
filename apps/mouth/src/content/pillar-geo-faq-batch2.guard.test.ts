import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src/content/articles");

const BATCH2_PILLARS: Array<{
  relPath: string;
  requiredLinks: string[];
}> = [
  {
    relPath: "tax/double-tax-agreement-claiming-benefits.mdx",
    requiredLinks: [
      "/services/tax",
      "https://jdih.kemenkeu.go.id/dok/pmk-112-tahun-2025/summary",
      "https://www.pajak.go.id/",
    ],
  },
  {
    relPath: "tax/vat-ppn-guide.mdx",
    requiredLinks: ["/services/tax", "/taxes/coretax-efiling-spt-guide"],
  },
  {
    relPath: "tax/npwp-foreigners-guide.mdx",
    requiredLinks: ["/services/tax", "/taxes/tax-residency-indonesia"],
  },
  {
    relPath: "property/land-certificates-indonesia-guide.mdx",
    requiredLinks: [
      "/services/property",
      "/property/eligibility",
      "https://peraturan.go.id/",
    ],
  },
];

describe("flagship EN tax & property pillars batch 2 keep visible FAQ parity (BZ-013), PMK 112/2025 Form DGT accuracy, and direct /taxes/ links", () => {
  it.each(BATCH2_PILLARS)(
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

  it("double-tax-agreement-claiming-benefits.mdx uses consolidated Form DGT (PMK 112/2025) and no obsolete DGT Form 1/2 split", () => {
    const raw = fs.readFileSync(
      path.join(ARTICLES_DIR, "tax/double-tax-agreement-claiming-benefits.mdx"),
      "utf8",
    );
    expect(raw).not.toMatch(
      /\*\*DGT Form [12]\*\*|Completes DGT Form [12]|### DGT Form 1|DGT Form 1 submission/,
    );
    expect(raw).toContain("PMK 112/2025");
    expect(raw).toContain("Form DGT");
    expect(raw).toContain("SKD SPDN");
  });

  it("vat-ppn-guide.mdx and npwp-foreigners-guide.mdx use canonical /taxes/ links instead of /tax/ 308 redirects", () => {
    for (const relPath of [
      "tax/vat-ppn-guide.mdx",
      "tax/npwp-foreigners-guide.mdx",
    ]) {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, relPath), "utf8");
      expect(raw).not.toContain("](/tax/");
    }
  });
});
