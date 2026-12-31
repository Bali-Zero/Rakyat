import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const TAX_DIR = path.join(process.cwd(), "src/content/articles/tax");

const ALL_NINE_FILES = [
  "double-taxation-treaties.mdx",
  "double-taxation-treaties.id.mdx",
  "double-taxation-treaties.it.mdx",
  "withholding-tax-guide.mdx",
  "withholding-tax-guide.id.mdx",
  "withholding-tax-guide.it.mdx",
  "tax-planning-expats.mdx",
  "tax-planning-expats.id.mdx",
  "tax-planning-expats.it.mdx",
];

const DTT_FAQ_FILES = [
  { file: "double-taxation-treaties.mdx", heading: "## Frequently Asked Questions" },
  { file: "double-taxation-treaties.id.mdx", heading: "## Pertanyaan Umum" },
  { file: "double-taxation-treaties.it.mdx", heading: "## Domande Frequenti" },
];

describe("Tax DGT consistency (PMK 112/2025 Form DGT) and canonical link hygiene across EN/ID/IT tax cluster", () => {
  it.each(ALL_NINE_FILES)(
    "%s uses consolidated Form DGT (zero obsolete DGT-1/DGT-2) and zero /tax/ or /insights/ redirect links",
    (file) => {
      const raw = fs.readFileSync(path.join(TAX_DIR, file), "utf8");
      const { content } = matter(raw);
      expect(content).not.toMatch(/\bDGT[- ]?[12]\b/i);
      expect(content).not.toContain("](/tax/");
      expect(content).not.toContain("](/insights/");
      expect(content).toContain("Form DGT");
    },
  );

  it.each(DTT_FAQ_FILES)(
    "$file renders all 3 frontmatter FAQs verbatim under $heading",
    ({ file, heading }) => {
      const raw = fs.readFileSync(path.join(TAX_DIR, file), "utf8");
      const { data, content } = matter(raw);
      const faqs = (data.faq ?? []) as Array<{ question: string; answer: string }>;
      expect(faqs.length).toBeGreaterThanOrEqual(3);
      expect(content).toContain(heading);
      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
    },
  );
});
