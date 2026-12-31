import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src/content/articles");
const bodyOf = (raw: string) =>
  raw.replace(/^---\s*\n([\s\S]*?)\n---\s*\n/, "");

const CASES = [
  {
    relPath: "tax/double-tax-agreement-claiming-benefits.id.mdx",
    heading: "## Pertanyaan Umum",
    requiredLinks: [
      "/services/tax",
      "/id/taxes/double-taxation-treaties",
      "https://jdih.kemenkeu.go.id/api/download/8830a44a-12f5-4717-84c0-fed0e6239bdf/2025pmkeuangan112.pdf",
      "https://www.pajak.go.id/",
    ],
  },
  {
    relPath: "tax/double-tax-agreement-claiming-benefits.it.mdx",
    heading: "## Domande Frequenti",
    requiredLinks: [
      "/services/tax",
      "/it/taxes/double-taxation-treaties",
      "https://jdih.kemenkeu.go.id/api/download/8830a44a-12f5-4717-84c0-fed0e6239bdf/2025pmkeuangan112.pdf",
      "https://www.pajak.go.id/",
    ],
  },
  {
    relPath: "property/land-certificates-indonesia-guide.id.mdx",
    heading: "## Pertanyaan Umum",
    requiredLinks: [
      "/services/property",
      "/property/eligibility",
      "https://peraturan.go.id/",
    ],
  },
  {
    relPath: "property/land-certificates-indonesia-guide.it.mdx",
    heading: "## Domande Frequenti",
    requiredLinks: [
      "/services/property",
      "/property/eligibility",
      "https://peraturan.go.id/",
    ],
  },
];

describe("Unit 23 ID/IT DTA (PMK 112/2025) & Land Certificates visible FAQ parity and link hygiene", () => {
  it.each(CASES)(
    "$relPath renders all frontmatter FAQs verbatim and links required canonical/official URLs",
    ({ relPath, heading, requiredLinks }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, relPath), "utf8");
      const { data, content } = matter(raw);
      const faqs = (data.faq ?? []) as Array<{ question: string; answer: string }>;
      expect(faqs.length).toBeGreaterThanOrEqual(3);
      expect(content).toContain(heading);
      for (const item of faqs) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
      for (const link of requiredLinks) {
        expect(content).toContain(link);
      }
      expect(content).not.toContain("](/tax/");
      expect(content).not.toContain("](/insights/");

      // Verify canonical source_sha256 matches the current EN body (same bodyOf as translate-articles.py & b1-guides.truth.test.ts)
      const enPath = relPath.replace(/\.(id|it)\.mdx$/, ".mdx");
      const enRaw = fs.readFileSync(path.join(ARTICLES_DIR, enPath), "utf8");
      const expectedSha = createHash("sha256")
        .update(bodyOf(enRaw), "utf8")
        .digest("hex");
      expect(data.source_sha256).toBe(expectedSha);
    },
  );

  it.each([
    "tax/double-tax-agreement-claiming-benefits.id.mdx",
    "tax/double-tax-agreement-claiming-benefits.it.mdx",
  ])(
    "%s reflects PMK 112/2025 Lampiran D Parts I-VI, Guidance 2-4, and removes obsolete DGT 1/2 split",
    (relPath) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, relPath), "utf8");
      expect(raw).not.toMatch(
        /\*\*Formulir DGT [12]\*\*|\*\*Modulo DGT [12]\*\*|Melengkapi Formulir DGT [12]|Compila il Modulo DGT [12]|Satu formulir DGT per tahun kalender|Un modulo DGT per anno solare|terjemahan bahasa Indonesia tersertifikasi|traduzione certificata in indonesiano/,
      );
      expect(raw).toContain("PMK 112/2025");
      expect(raw).toContain("Form DGT");
      expect(raw).toContain("SKD SPDN");
      expect(raw).toMatch(/Part I–III|Parts I–III/);
    },
  );
});
