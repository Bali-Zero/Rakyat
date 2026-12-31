import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = resolve(process.cwd(), "src/content/articles/lifestyle");

const EDITIONS = [
  {
    file: "dengue-alert-2026.mdx",
    canonicalUrl: "https://balizero.com/living/dengue-alert-2026",
    faqH2: /^##\s+Frequently Asked Questions$/gm,
    expectTwinHash: false,
  },
  {
    file: "dengue-alert-2026.id.mdx",
    canonicalUrl: "https://balizero.com/id/living/dengue-alert-2026",
    faqH2: /^##\s+Pertanyaan yang Sering Diajukan$/gm,
    expectTwinHash: true,
  },
  {
    file: "dengue-alert-2026.it.mdx",
    canonicalUrl: "https://balizero.com/it/living/dengue-alert-2026",
    faqH2: /^##\s+Domande Frequenti$/gm,
    expectTwinHash: true,
  },
  {
    file: "dengue-alert-2026.fr.mdx",
    canonicalUrl: "https://balizero.com/fr/living/dengue-alert-2026",
    faqH2: /^##\s+Questions fréquemment posées$/gm,
    expectTwinHash: true,
  },
  {
    file: "dengue-alert-2026.ru.mdx",
    canonicalUrl: "https://balizero.com/ru/living/dengue-alert-2026",
    faqH2: /^##\s+Часто задаваемые вопросы$/gm,
    expectTwinHash: true,
  },
] as const;

describe("P15 follow-up: dengue-alert-2026 removes discontinued Dengvaxia, aligns hospital costs, and renders 15 verbatim FAQs across 5 locales", () => {
  const enRaw = readFileSync(resolve(ARTICLES_ROOT, "dengue-alert-2026.mdx"), "utf8");
  const enSha256 = createHash("sha256").update(enRaw, "utf8").digest("hex");

  it.each(EDITIONS)(
    "$file omits discontinued Dengvaxia, references Qdenga/TAK-003, reconciles inpatient vs ICU/evac costs, and renders 3/3 verbatim FAQs",
    ({ file, canonicalUrl, faqH2, expectTwinHash }) => {
      const raw = readFileSync(resolve(ARTICLES_ROOT, file), "utf8");
      const { data, content } = matter(raw);

      expect(raw).not.toMatch(/dengvaxia/i);
      expect(raw).toContain("Qdenga");
      expect(raw).toContain("TAK-003");
      expect(raw).toMatch(/5(?:\s*à\s*|[–-])30/);
      expect(raw).toMatch(/5[,. ]000(?:\s*à\s*|[–-])20[,. ]000/);
      // Never attribute medical air evacuation to the $5,000-$20,000 ICU hospital bracket
      expect(raw).not.toMatch(
        /(?:evacuation|evakuasi|evacuazione|évacuation|эвакуац)[^.\n()]{0,80}5[,. ]000(?:\s*à\s*|[–-])20[,. ]000/i,
      );
      expect(raw).not.toMatch(/\b(?:voyageurs courts|viaggiatori brevi)\b/i);

      expect(typeof data.seoTitle).toBe("string");
      expect(data.seoTitle.length).toBeGreaterThanOrEqual(35);
      expect(data.seoTitle.length).toBeLessThanOrEqual(60);
      expect(typeof data.seoDescription).toBe("string");
      expect(data.seoDescription.length).toBeGreaterThanOrEqual(110);
      expect(data.seoDescription.length).toBeLessThanOrEqual(155);
      expect(data.canonicalUrl).toBe(canonicalUrl);

      if (expectTwinHash) {
        expect(data.source_sha256).toBe(enSha256);
      }

      const h2Matches = content.match(faqH2) ?? [];
      expect(h2Matches).toHaveLength(1);
      expect(Array.isArray(data.faq)).toBe(true);
      expect(data.faq).toHaveLength(3);
      for (const item of data.faq as Array<{ question: string; answer: string }>) {
        expect(content).toContain(`### ${item.question}`);
        expect(content).toContain(item.answer);
      }
    },
  );
});
