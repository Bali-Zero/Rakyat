import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = resolve(process.cwd(), "src/content/articles");

const CASES = [
  { file: "lifestyle/atm-cash-limits-indonesia.mdx", faqCount: 3, noB211: true },
  { file: "lifestyle/buying-vehicle-indonesia-foreigner.mdx", faqCount: 3, noB211: false },
  { file: "immigration/kitas-extension-renewal-guide.mdx", faqCount: 4, noB211: false },
  { file: "lifestyle/cultural-etiquette.mdx", faqCount: 3, noB211: false },
  { file: "lifestyle/indonesian-schools-expat-children.mdx", faqCount: 3, noB211: false },
  { file: "lifestyle/banking-for-foreigners.mdx", faqCount: 3, noB211: false },
  { file: "business/kbli-2025-great-transition.mdx", faqCount: 4, noB211: false },
] as const;

describe("Unit 76: visible verbatim FAQs (BZ-013) and /insights/ 301 cleanup on 7 high-impression EN guides", () => {
  it.each(CASES)(
    "$file renders all $faqCount frontmatter FAQ items verbatim in visible body",
    ({ file, faqCount, noB211 }) => {
      const raw = readFileSync(resolve(ARTICLES_ROOT, file), "utf8");
      const { data, content } = matter(raw);
      expect(Array.isArray(data.faq)).toBe(true);
      expect(data.faq).toHaveLength(faqCount);
      for (const item of data.faq as Array<{ question: string; answer: string }>) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
      if (noB211) {
        expect(raw).not.toMatch(/\bB211\b/);
      }
      expect(content).not.toContain("(/insights/");
      const faqH2s = content
        .split("\n")
        .filter((line) => /^##\s+(?:FAQ|Frequently Asked Questions)\b/i.test(line));
      expect(faqH2s).toHaveLength(1);
    },
  );

  it("kbli-2025-great-transition.mdx links live /kbli/2020-to-2025 and /business/pt-pma-cost-calculator", () => {
    const raw = readFileSync(
      resolve(ARTICLES_ROOT, "business/kbli-2025-great-transition.mdx"),
      "utf8",
    );
    expect(raw).toContain("(/kbli/2020-to-2025)");
    expect(raw).toContain("(/business/pt-pma-cost-calculator)");
  });
});
