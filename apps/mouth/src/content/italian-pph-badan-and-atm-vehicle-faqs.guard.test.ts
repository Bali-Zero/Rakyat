import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

describe("Unit 92: zero bogus IRES in Italian tax guides + 6/6 verbatim visible FAQs on ATM IT (no B211) and buying-vehicle ID", () => {
  it("forbids bogus Italian IRES label across all Italian tax guides (use PPh Badan)", () => {
    const taxDir = path.join(ARTICLES_ROOT, "tax");
    const itTaxFiles = readdirSync(taxDir).filter((f) => f.endsWith(".it.mdx"));
    expect(itTaxFiles.length).toBeGreaterThan(20);
    const offenders: string[] = [];
    for (const file of itTaxFiles) {
      const raw = readFileSync(path.join(taxDir, file), "utf8");
      if (/\bIRES\b/.test(raw)) {
        offenders.push(file);
      }
    }
    expect(offenders).toEqual([]);
  });

  it("tax/tax-loss-carryforward-indonesia.it.mdx excerpt accurately states taxable income subject to 22% PPh Badan", () => {
    const raw = readFileSync(
      path.join(ARTICLES_ROOT, "tax/tax-loss-carryforward-indonesia.it.mdx"),
      "utf8",
    );
    const { data } = matter(raw);
    expect(String(data.excerpt ?? "")).not.toContain("PPh Badan imponibile");
    expect(String(data.excerpt ?? "")).toContain("reddito imponibile soggetto a PPh Badan al 22%");
  });

  it("tax/tax-incentives-indonesia.it.mdx has /it/taxes/ canonical and uses PPh Badan in FAQ #3", () => {
    const raw = readFileSync(
      path.join(ARTICLES_ROOT, "tax/tax-incentives-indonesia.it.mdx"),
      "utf8",
    );
    const { data } = matter(raw);
    expect(data.canonicalUrl).toBe(
      "https://balizero.com/it/taxes/tax-incentives-indonesia",
    );
    const faqs = data.faq as Array<{ question: string; answer: string }>;
    expect(faqs[2].answer).toContain("PPh Badan");
    expect(faqs[2].answer).not.toMatch(/\bIRES\b/);
  });

  it("lifestyle/atm-cash-limits-indonesia.it.mdx has /it/living/ canonical, no retired B211, and all 3 FAQs verbatim in visible body", () => {
    const raw = readFileSync(
      path.join(ARTICLES_ROOT, "lifestyle/atm-cash-limits-indonesia.it.mdx"),
      "utf8",
    );
    const { data, content } = matter(raw);
    expect(data.canonicalUrl).toBe(
      "https://balizero.com/it/living/atm-cash-limits-indonesia",
    );
    expect(content).not.toMatch(/\bB211A?\b/i);
    const faqs = data.faq as Array<{ question: string; answer: string }>;
    expect(faqs.length).toBe(3);
    for (const item of faqs) {
      expect(content).toContain(`### ${item.question}`);
      expect(content).toContain(item.answer);
    }
  });

  it("lifestyle/buying-vehicle-indonesia-foreigner.id.mdx renders all 3 Indonesian FAQs verbatim in visible body", () => {
    const raw = readFileSync(
      path.join(
        ARTICLES_ROOT,
        "lifestyle/buying-vehicle-indonesia-foreigner.id.mdx",
      ),
      "utf8",
    );
    const { data, content } = matter(raw);
    expect(data.canonicalUrl).toBe(
      "https://balizero.com/id/living/buying-vehicle-indonesia-foreigner",
    );
    const faqs = data.faq as Array<{ question: string; answer: string }>;
    expect(faqs.length).toBe(3);
    for (const item of faqs) {
      expect(content).toContain(`### ${item.question}`);
      expect(content).toContain(item.answer);
    }
  });
});
