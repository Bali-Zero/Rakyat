import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const TAX_DIR = path.join(process.cwd(), "src/content/articles/tax");

function bodyOf(raw: string): string {
  return raw.replace(/^---\s*\n([\s\S]*?)\n---\s*\n/, "");
}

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

const ART_8_4_DURATION_FILES = [
  { file: "double-taxation-treaties.mdx", needle: "Valid for up to 12 months (Art. 8(4))" },
  { file: "double-taxation-treaties.id.mdx", needle: "Berlaku hingga 12 bulan (Pasal 8(4))" },
  { file: "double-taxation-treaties.it.mdx", needle: "Valido fino a 12 mesi (Art. 8(4))" },
  { file: "withholding-tax-guide.mdx", needle: "Valid for up to 12 months (Art. 8(4))" },
  { file: "withholding-tax-guide.id.mdx", needle: "Berlaku hingga 12 bulan (Pasal 8(4))" },
  { file: "withholding-tax-guide.it.mdx", needle: "Valido fino a 12 mesi (Art. 8(4))" },
];

const TRANSLATION_PAIRS = [
  { file: "double-taxation-treaties.id.mdx", en: "double-taxation-treaties.mdx" },
  { file: "double-taxation-treaties.it.mdx", en: "double-taxation-treaties.mdx" },
  { file: "withholding-tax-guide.id.mdx", en: "withholding-tax-guide.mdx" },
  { file: "withholding-tax-guide.it.mdx", en: "withholding-tax-guide.mdx" },
  { file: "tax-planning-expats.id.mdx", en: "tax-planning-expats.mdx" },
  { file: "tax-planning-expats.it.mdx", en: "tax-planning-expats.mdx" },
];

const DTT_FAQ_FILES = [
  { file: "double-taxation-treaties.mdx", heading: "## Frequently Asked Questions" },
  { file: "double-taxation-treaties.id.mdx", heading: "## Pertanyaan Umum" },
  { file: "double-taxation-treaties.it.mdx", heading: "## Domande Frequenti" },
];

describe("Tax DGT consistency (PMK 112/2025 Form DGT) and canonical link hygiene across EN/ID/IT tax cluster", () => {
  it.each(ALL_NINE_FILES)(
    "%s uses consolidated Form DGT (zero obsolete DGT-1/DGT-2, zero fixed 12-month claim) and zero /tax/ or /insights/ redirect links",
    (file) => {
      const raw = fs.readFileSync(path.join(TAX_DIR, file), "utf8");
      const { content } = matter(raw);
      expect(content).not.toMatch(/\bDGT[- ]?[12]\b/i);
      expect(content).not.toMatch(/Valid for 12 months|Berlaku selama 12 bulan|Valido per 12 mesi/i);
      expect(content).not.toContain("](/tax/");
      expect(content).not.toContain("](/insights/");
      expect(content).toContain("Form DGT");
    },
  );

  it.each(ART_8_4_DURATION_FILES)(
    "$file states PMK 112/2025 Art. 8(4) validity up to 12 months",
    ({ file, needle }) => {
      const raw = fs.readFileSync(path.join(TAX_DIR, file), "utf8");
      expect(raw).toContain(needle);
    },
  );

  it.each(TRANSLATION_PAIRS)(
    "$file keeps canonical bodyOf source_sha256 synchronized with $en",
    ({ file, en }) => {
      const enRaw = fs.readFileSync(path.join(TAX_DIR, en), "utf8");
      const expected = crypto.createHash("sha256").update(bodyOf(enRaw)).digest("hex");
      const { data } = matter(fs.readFileSync(path.join(TAX_DIR, file), "utf8"));
      expect(data.source_sha256).toBe(expected);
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
