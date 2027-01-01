import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src", "content", "articles");

interface ExpectedLocalizedMeta {
  readonly rel: string;
  readonly expectedTitleContains: string;
  readonly expectedSeoTitleContains: string;
  readonly expectedSeoDescContains: string;
  readonly forbiddenEnglishTokens: readonly string[];
  readonly expectedCanonicalUrl?: string;
}

const BATCH3_TARGETS: readonly ExpectedLocalizedMeta[] = [
  {
    rel: "immigration/working-kitas-e23-indonesias-revised-legal-framework-explained.id.mdx",
    expectedTitleContains: "KITAS Kerja (E23)",
    expectedSeoTitleContains: "KITAS Kerja E23",
    expectedSeoDescContains: "RPTKA",
    forbiddenEnglishTokens: [
      "Indonesia's Revised Legal Framework",
      "issued to foreign nationals",
    ],
  },
  {
    rel: "business_regulations/pt-pma-in-bali-what-foreign-investors-must-know-in-2026.fr.mdx",
    expectedTitleContains: "Créer une PT PMA à Bali",
    expectedSeoTitleContains: "PT PMA à Bali 2026",
    expectedSeoDescContains: "Liste Positive des Investissements",
    forbiddenEnglishTokens: [
      "What Foreign Investors Must Know",
      "Learn how to set up a PT PMA",
    ],
  },
  {
    rel: "immigration/kitas-side-business-freelance.fr.mdx",
    expectedTitleContains: "freelance avec un KITAS",
    expectedSeoTitleContains: "Freelance avec un KITAS",
    expectedSeoDescContains: "un seul sponsor",
    forbiddenEnglishTokens: [
      "Can You Freelance or Run a Side Business",
      "tie you to one sponsor",
    ],
    expectedCanonicalUrl:
      "https://balizero.com/fr/visas/kitas-side-business-freelance",
  },
  {
    rel: "immigration/kitas-side-business-freelance.ru.mdx",
    expectedTitleContains: "фрилансером",
    expectedSeoTitleContains: "Фриланс с рабочим KITAS",
    expectedSeoDescContains: "одному спонсору",
    forbiddenEnglishTokens: [
      "Can You Freelance or Run a Side Business",
      "tie you to one sponsor",
    ],
    expectedCanonicalUrl:
      "https://balizero.com/ru/visas/kitas-side-business-freelance",
  },
  {
    rel: "tax-legal/indonesia-tax-holiday-application-production-date-review.id.mdx",
    expectedTitleContains: "Evaluasi Tax Holiday Indonesia",
    expectedSeoTitleContains: "Evaluasi Tax Holiday",
    expectedSeoDescContains: "BPK",
    forbiddenEnglishTokens: [
      "Indonesia Tax Holiday Scrutiny",
      "Review incentive approvals",
    ],
  },
  {
    rel: "tax/tax-residency-indonesia.id.mdx",
    expectedTitleContains: "Residensi Pajak Indonesia 2026",
    expectedSeoTitleContains: "Residensi Pajak Indonesia 2026",
    expectedSeoDescContains: "lebih dari 183 hari",
    forbiddenEnglishTokens: [
      "When Do You Become a Tax Resident",
      "Indonesian Tax Residency 2026: 183-Day Rule",
    ],
    expectedCanonicalUrl: "https://balizero.com/id/taxes/tax-residency-indonesia",
  },
  {
    rel: "tax/vat-ppn-guide.it.mdx",
    expectedTitleContains: "IVA (PPN) in Indonesia 2026",
    expectedSeoTitleContains: "IVA (PPN) Indonesia 2026",
    expectedSeoDescContains: "PMK 131/2024",
    forbiddenEnglishTokens: [
      "VAT (PPN) in Indonesia 2026: Complete Business Guide",
      "VAT PPN Indonesia 2026 | Business Compliance Guide",
    ],
    expectedCanonicalUrl: "https://balizero.com/it/taxes/vat-ppn-guide",
  },
  {
    rel: "immigration/bali-overstay-case-visa-validity-stay-permit-checks.ru.mdx",
    expectedTitleContains: "оверстея на Бали",
    expectedSeoTitleContains: "Оверстей на Бали",
    expectedSeoDescContains: "Денпасаре",
    forbiddenEnglishTokens: [
      "Bali Overstay Case: Check Your Stay Permit",
      "Two reported overstay detentions",
    ],
  },
];

describe("Commercial multilingual titles & metadata batch 3", () => {
  it.each(BATCH3_TARGETS)(
    "$rel serves native localized title, seoTitle, seoDescription, and clean tags",
    ({
      rel,
      expectedTitleContains,
      expectedSeoTitleContains,
      expectedSeoDescContains,
      forbiddenEnglishTokens,
      expectedCanonicalUrl,
    }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, rel), "utf8");
      const { data } = matter(raw);

      expect(String(data.title ?? "")).toContain(expectedTitleContains);
      expect(String(data.seoTitle ?? "")).toContain(expectedSeoTitleContains);
      expect(String(data.seoTitle ?? "").length).toBeLessThanOrEqual(65);
      expect(String(data.seoDescription ?? "")).toContain(
        expectedSeoDescContains,
      );
      expect(String(data.seoDescription ?? "").length).toBeGreaterThanOrEqual(
        110,
      );
      expect(String(data.seoDescription ?? "").length).toBeLessThanOrEqual(
        230,
      );

      const frontmatterStr = JSON.stringify({
        title: data.title,
        seoTitle: data.seoTitle,
        seoDescription: data.seoDescription,
        excerpt: data.excerpt,
      });
      for (const forbidden of forbiddenEnglishTokens) {
        expect(frontmatterStr).not.toContain(forbidden);
      }

      if (expectedCanonicalUrl) {
        expect(data.canonicalUrl).toBe(expectedCanonicalUrl);
      }

      const tags = Array.isArray(data.tags) ? data.tags.map(String) : [];
      for (const tag of tags) {
        expect(tag).not.toMatch(/[:()]$/);
      }
    },
  );
});
