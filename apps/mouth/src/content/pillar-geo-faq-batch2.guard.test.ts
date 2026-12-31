import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src/content/articles");

const BATCH2_PILLARS: Array<{
  relPath: string;
  faqHeading: string;
  requiredLinks: string[];
}> = [
  {
    relPath: "tax/double-tax-agreement-claiming-benefits.mdx",
    faqHeading: "## Frequently Asked Questions",
    requiredLinks: [
      "/services/tax",
      "/taxes/double-taxation-treaties",
      "https://jdih.kemenkeu.go.id/dok/pmk-112-tahun-2025/summary",
      "https://www.pajak.go.id/",
    ],
  },
  {
    relPath: "tax/vat-ppn-guide.mdx",
    faqHeading: "## Frequently Asked Questions",
    requiredLinks: ["/services/tax", "/taxes/coretax-efiling-spt-guide"],
  },
  {
    relPath: "tax/vat-ppn-guide.id.mdx",
    faqHeading: "## Pertanyaan Umum",
    requiredLinks: [
      "/services/tax",
      "/id/taxes/corporate-income-tax",
      "/id/business/foreign-company-incorporation-steps",
    ],
  },
  {
    relPath: "tax/vat-ppn-guide.it.mdx",
    faqHeading: "## Domande Frequenti",
    requiredLinks: [
      "/services/tax",
      "/it/taxes/corporate-income-tax",
      "/it/business/foreign-company-incorporation-steps",
    ],
  },
  {
    relPath: "tax/npwp-foreigners-guide.mdx",
    faqHeading: "## Frequently Asked Questions",
    requiredLinks: ["/services/tax", "/taxes/tax-residency-indonesia"],
  },
  {
    relPath: "property/land-certificates-indonesia-guide.mdx",
    faqHeading: "## Frequently Asked Questions",
    requiredLinks: [
      "/services/property",
      "/property/eligibility",
      "https://peraturan.go.id/",
    ],
  },
];

describe("flagship EN/ID/IT tax & property pillars batch 2 keep visible FAQ parity (BZ-013), PMK 112/2025 Form DGT accuracy, and direct /taxes/ links", () => {
  it.each(BATCH2_PILLARS)(
    "$relPath visibly renders every frontmatter FAQ question and answer and avoids /tax/ redirects or ?lang= links",
    ({ relPath, faqHeading, requiredLinks }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, relPath), "utf8");
      const { data, content } = matter(raw);
      const faqs = (data.faq ?? []) as Array<{
        question: string;
        answer: string;
      }>;
      expect(faqs.length).toBeGreaterThanOrEqual(3);
      expect(content).toContain(faqHeading);
      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
      for (const link of requiredLinks) {
        expect(content).toContain(link);
      }
      expect(content).not.toContain("](/tax/");
      expect(content).not.toContain("](/id/tax/");
      expect(content).not.toContain("](/it/tax/");
      expect(content).not.toContain("?lang=");
    },
  );

  it("double-tax-agreement-claiming-benefits.mdx reflects PMK 112/2025 Form DGT Lampiran D Parts I-VI, Guidance 2-4, Art. 8(4), Art. 9(1)(a), Art. 10(3), Art. 11(1)–(2), and Art. 15", () => {
    const raw = fs.readFileSync(
      path.join(ARTICLES_DIR, "tax/double-tax-agreement-claiming-benefits.mdx"),
      "utf8",
    );
    expect(raw).not.toMatch(
      /\*\*DGT Form [12]\*\*|Completes DGT Form [12]|### DGT Form 1|DGT Form 1 submission|Indonesian withholding agent details|One DGT form per calendar year|certified Indonesian translation|Part III — General Declaration/,
    );
    expect(raw).toContain("PMK 112/2025");
    expect(raw).toContain("Form DGT");
    expect(raw).toContain("SKD SPDN");
    expect(raw).toContain("Art. 8(4)");
    expect(raw).toContain("Art. 9(1)(a)");
    expect(raw).toContain("Art. 10(3)");
    expect(raw).toContain("Art. 11(1)–(2)");
    expect(raw).toContain("Art. 15");
    expect(raw.toLowerCase()).toContain("banking institution");
    expect(raw.toLowerCase()).toContain("pension fund");
    expect(raw).toContain("Parts I–III");
    expect(raw).toContain("Parts I, II, IV, and VI");
    expect(raw).toContain("Parts I, II, V, and VI");
  });
});
