import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src/content/articles");

const FAQ_PARITY_FILES: Array<{
  relPath: string;
  heading: string;
  requiredLinks: string[];
}> = [
  {
    relPath: "immigration/visa-overstay-penalties-indonesia-guide.mdx",
    heading: "## Frequently Asked Questions",
    requiredLinks: [
      "/services/visa",
      "/visas/tourist-visa-extension-indonesia-guide",
      "/visas/kitas-extension-renewal-guide",
    ],
  },
  {
    relPath: "immigration/emergency-visa-procedures-indonesia-guide.mdx",
    heading: "## Frequently Asked Questions",
    requiredLinks: ["/services/visa"],
  },
  {
    relPath: "tax/corporate-income-tax.mdx",
    heading: "## Frequently Asked Questions",
    requiredLinks: [
      "/business/foreign-company-incorporation-steps",
      "/taxes/vat-ppn-guide",
      "/taxes/withholding-tax-guide",
    ],
  },
  {
    relPath: "tax/corporate-income-tax.id.mdx",
    heading: "## Pertanyaan Umum",
    requiredLinks: [
      "/id/business/foreign-company-incorporation-steps",
      "/id/taxes/vat-ppn-guide",
      "/id/taxes/withholding-tax-guide",
    ],
  },
  {
    relPath: "tax/corporate-income-tax.it.mdx",
    heading: "## Domande Frequenti",
    requiredLinks: [
      "/it/business/foreign-company-incorporation-steps",
      "/it/taxes/vat-ppn-guide",
      "/it/taxes/withholding-tax-guide",
    ],
  },
];

describe("Unit 19 visa & corporate-tax pillars preserve BZ-013 visible FAQ parity, canonical links, and /services/visa links", () => {
  it.each(FAQ_PARITY_FILES)(
    "$relPath renders every frontmatter FAQ verbatim and has zero /insights/ or /tax/ redirect links",
    ({ relPath, heading, requiredLinks }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, relPath), "utf8");
      const { data, content } = matter(raw);
      const faqs = (data.faq ?? []) as Array<{
        question: string;
        answer: string;
      }>;
      expect(faqs.length).toBeGreaterThanOrEqual(3);
      expect(content).toContain(heading);
      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
      for (const link of requiredLinks) {
        expect(content).toContain(link);
      }
      expect(content).not.toContain("](/insights/");
      expect(content).not.toContain("](/tax/");
    },
  );

  it("passport-renewal-active-kitas-guide.mdx uses canonical /visas/ links with zero /insights/ redirects", () => {
    const raw = fs.readFileSync(
      path.join(ARTICLES_DIR, "immigration/passport-renewal-active-kitas-guide.mdx"),
      "utf8",
    );
    expect(raw).not.toContain("](/insights/");
    expect(raw).toContain("/visas/kitas-extension-renewal-guide");
    expect(raw).toContain("/visas/kitas-renewal-denied-common-reasons");
    expect(raw).toContain("/visas/stm-exit-reentry-permit-guide");
  });

  it("kitas-cancellation-company-closure links contextually to /services/visa across all 5 locales", () => {
    for (const ext of ["", ".id", ".it", ".fr", ".ru"]) {
      const raw = fs.readFileSync(
        path.join(
          ARTICLES_DIR,
          `immigration/kitas-cancellation-company-closure${ext}.mdx`,
        ),
        "utf8",
      );
      expect(raw).toContain("](/services/visa)");
    }
  });
});
