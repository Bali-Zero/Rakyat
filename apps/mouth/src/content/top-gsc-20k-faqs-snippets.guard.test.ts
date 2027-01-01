import { readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

describe("Unit 91: 19.6k-impr ATM ID & Vehicle IT visible verbatim FAQs, SWDKLLJ/C1-C2 hygiene, and 3 EN de-truncated snippets", () => {
  it("lifestyle/atm-cash-limits-indonesia.id.mdx has /id/living/ canonical, no retired B211, and all 3 FAQs verbatim in visible body", () => {
    const raw = readFileSync(
      path.join(ARTICLES_ROOT, "lifestyle/atm-cash-limits-indonesia.id.mdx"),
      "utf8",
    );
    const { data, content } = matter(raw);
    expect(data.canonicalUrl).toBe(
      "https://balizero.com/id/living/atm-cash-limits-indonesia",
    );
    expect(content).not.toMatch(/\bB211A?\b/i);
    const faqs = data.faq as Array<{ question: string; answer: string }>;
    expect(faqs.length).toBe(3);
    for (const item of faqs) {
      expect(content).toContain(`### ${item.question}`);
      expect(content).toContain(item.answer);
    }
  });

  it("lifestyle/buying-vehicle-indonesia-foreigner.it.mdx has /it/living/ canonical, SWDKLLJ/optional-private-moto snippet, and all 3 FAQs verbatim in visible body", () => {
    const raw = readFileSync(
      path.join(
        ARTICLES_ROOT,
        "lifestyle/buying-vehicle-indonesia-foreigner.it.mdx",
      ),
      "utf8",
    );
    const { data, content } = matter(raw);
    expect(data.canonicalUrl).toBe(
      "https://balizero.com/it/living/buying-vehicle-indonesia-foreigner",
    );
    const snippet = String(data.aiOptimization?.answerSnippet ?? "");
    expect(snippet).toContain("SWDKLLJ");
    expect(snippet).toMatch(/facoltativa/i);
    expect(snippet).not.toMatch(/Sono richieste tasse annuali e assicurazione/i);
    const faqs = data.faq as Array<{ question: string; answer: string }>;
    expect(faqs.length).toBe(3);
    for (const item of faqs) {
      expect(content).toContain(`### ${item.question}`);
      expect(content).toContain(item.answer);
    }
  });

  it("EN cultural-etiquette, indonesian-schools, and building-permit guides have non-truncated answerSnippets, excerpts, and live canonicals", () => {
    const culture = matter(
      readFileSync(
        path.join(ARTICLES_ROOT, "lifestyle/cultural-etiquette.mdx"),
        "utf8",
      ),
    ).data;
    expect(culture.canonicalUrl).toBe(
      "https://balizero.com/living/cultural-etiquette",
    );
    const cultureSnip = String(culture.aiOptimization?.answerSnippet ?? "");
    expect(cultureSnip.endsWith("...")).toBe(false);
    expect(cultureSnip.endsWith(".")).toBe(true);

    const schools = matter(
      readFileSync(
        path.join(
          ARTICLES_ROOT,
          "lifestyle/indonesian-schools-expat-children.mdx",
        ),
        "utf8",
      ),
    ).data;
    const schoolsSnip = String(schools.aiOptimization?.answerSnippet ?? "");
    expect(schoolsSnip.endsWith("...")).toBe(false);
    expect(schoolsSnip.endsWith(".")).toBe(true);

    const pbg = matter(
      readFileSync(
        path.join(
          ARTICLES_ROOT,
          "business/indonesia-replaced-its-building-permit-in-2021-bali-is-enforcing-the-change.mdx",
        ),
        "utf8",
      ),
    ).data;
    const pbgExcerpt = String(pbg.excerpt ?? "");
    const pbgSnip = String(pbg.aiOptimization?.answerSnippet ?? "");
    const pbgQ = String(pbg.aiOptimization?.primaryQuestion ?? "");
    expect(pbgExcerpt.endsWith("…")).toBe(false);
    expect(pbgExcerpt.endsWith("...")).toBe(false);
    expect(pbgExcerpt.endsWith(".")).toBe(true);
    expect(pbgSnip.endsWith("…")).toBe(false);
    expect(pbgSnip.endsWith("...")).toBe(false);
    expect(pbgSnip.endsWith(".")).toBe(true);
    expect(pbgSnip).toContain("PBG");
    expect(pbgSnip).toContain("SLF");
    expect(pbgQ).not.toMatch(/What does Indonesia Replaced/i);
  });
});
