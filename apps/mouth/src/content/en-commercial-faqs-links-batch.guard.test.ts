import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.join(process.cwd(), "src/content/articles");

const TARGETS = [
  {
    rel: "immigration/work-permit-costs.mdx",
    expectedFaqs: 3,
    forbidB211: true,
    mustContain: [],
  },
  {
    rel: "immigration/work-permit-costs.id.mdx",
    expectedFaqs: 3,
    forbidB211: true,
    mustContain: ['title="Menyusun anggaran izin kerja tenaga asing?"'],
  },
  {
    rel: "immigration/kitas-extension-renewal-guide.id.mdx",
    expectedFaqs: 4,
    forbidB211: true,
    mustContain: [],
  },
  {
    rel: "immigration/kitas-upgrade-downgrade-conversion.mdx",
    expectedFaqs: 4,
    forbidB211: true,
    mustContain: [],
  },
  {
    rel: "digital-nomad/remote-work-tax.mdx",
    expectedFaqs: 3,
    forbidB211: true,
    mustContain: [
      "](/taxes/183-day-calculator)",
      "](/visas/kitas-side-business-freelance)",
    ],
  },
  {
    rel: "immigration/e31e-child-dependent-kitas-guide.mdx",
    expectedFaqs: 3,
    forbidB211: true,
    mustContain: [],
  },
] as const;

describe("Unit 78 commercial EN/ID guides: visible verbatim FAQs, zero duplicate FAQ H2s, clean links & B211 cleanup", () => {
  it.each(TARGETS)(
    "$rel renders all $expectedFaqs frontmatter FAQs verbatim under a single FAQ H2 with clean internal links",
    ({ rel, expectedFaqs, forbidB211, mustContain }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_ROOT, rel), "utf8");
      const { data, content } = matter(raw);
      const faqs = (data.faq ?? []) as Array<{ question: string; answer: string }>;

      expect(faqs.length).toBe(expectedFaqs);
      const normalizedBody = content.replace(/\s+/g, " ");
      for (const item of faqs) {
        expect(normalizedBody).toContain(item.question.replace(/\s+/g, " ").trim());
        expect(normalizedBody).toContain(item.answer.replace(/\s+/g, " ").trim());
      }

      // Guard against duplicate FAQ H2 headings
      const faqH2s = content
        .split("\n")
        .filter((line) => /^##\s+(?:FAQ|Frequently Asked Questions|Pertanyaan yang Sering Diajukan)/i.test(line));
      expect(faqH2s.length).toBe(1);

      // Zero legacy redirect links
      expect(content).not.toMatch(/\]\(\/(?:insights|immigration|tax-legal|lifestyle|digital-nomad)\//);

      if (forbidB211) {
        expect(content).not.toMatch(/\bB211[AB]?\b/);
      }

      for (const needle of mustContain) {
        expect(content).toContain(needle);
      }
    },
  );
});
