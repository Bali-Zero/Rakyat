import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";
import { getArticleByLocale } from "@/lib/blog/articles";

const TARGETS: Array<{
  category: string;
  slug: string;
  locale: "en" | "id";
}> = [
  {
    category: "visas",
    slug: "passport-renewal-active-kitas-guide",
    locale: "en",
  },
  {
    category: "visas",
    slug: "tourist-visa-extension-indonesia-guide",
    locale: "id",
  },
  { category: "visas", slug: "investor-kitas-guide", locale: "en" },
  { category: "visas", slug: "investor-kitas-guide", locale: "id" },
  { category: "visas", slug: "e28a-investor-kitas-guide", locale: "en" },
  { category: "visas", slug: "e28a-investor-kitas-guide", locale: "id" },
  {
    category: "property",
    slug: "land-certificates-indonesia-guide",
    locale: "id",
  },
  { category: "property", slug: "leasehold-vs-freehold", locale: "en" },
  { category: "property", slug: "leasehold-vs-freehold", locale: "id" },
  { category: "property", slug: "land-ownership-indonesia", locale: "en" },
  { category: "property", slug: "land-ownership-rules", locale: "en" },
  { category: "taxes", slug: "bphtb-property-transfer-tax", locale: "en" },
  { category: "taxes", slug: "bphtb-property-transfer-tax", locale: "id" },
  {
    category: "taxes",
    slug: "double-tax-agreement-claiming-benefits",
    locale: "id",
  },
  {
    category: "taxes",
    slug: "coretax-npwp16-vs-npwp15-foreigners",
    locale: "id",
  },
  { category: "taxes", slug: "vat-ppn-guide", locale: "en" },
  { category: "taxes", slug: "npwp-foreigners-guide", locale: "en" },
  { category: "taxes", slug: "tax-residency-indonesia", locale: "en" },
  {
    category: "business",
    slug: "foreign-company-incorporation-steps",
    locale: "en",
  },
];

describe("striking-distance commercial article metadata hygiene", () => {
  it.each(TARGETS)(
    "$category/$slug ($locale) resolves indexable with clean, non-truncated seoTitle and seoDescription",
    async ({ category, slug, locale }) => {
      const article = await getArticleByLocale(category, slug, locale);
      expect(article, `missing ${locale}/${category}/${slug}`).not.toBeNull();
      expect(article?.noIndex).not.toBe(true);

      const seoTitle = article?.seoTitle?.trim() ?? "";
      const seoDescription = article?.seoDescription?.trim() ?? "";

      expect(seoTitle.length).toBeGreaterThanOrEqual(35);
      expect(seoTitle.length).toBeLessThanOrEqual(62);
      expect(seoDescription.length).toBeGreaterThanOrEqual(110);
      expect(seoDescription.length).toBeLessThanOrEqual(180);
      expect(seoDescription.endsWith("...")).toBe(false);
      expect(seoDescription).not.toMatch(/Talk to a consultant on WhatsApp/i);
    },
  );

  it("preserves tax-residency canonical URL and passport working-day accuracy", async () => {
    const rawTaxRes = fs.readFileSync(
      path.join(
        process.cwd(),
        "src/content/articles/tax/tax-residency-indonesia.mdx",
      ),
      "utf8",
    );
    const { data } = matter(rawTaxRes, {});
    expect(data.canonicalUrl).toBe(
      "https://balizero.com/taxes/tax-residency-indonesia",
    );

    const passport = await getArticleByLocale(
      "visas",
      "passport-renewal-active-kitas-guide",
      "en",
    );
    expect(passport?.seoDescription).toMatch(/3-7 working days/);
  });

  it("cannibalizing commercial pairs use distinct seoTitle focus", async () => {
    const landA = await getArticleByLocale(
      "property",
      "land-ownership-indonesia",
      "en",
    );
    const landB = await getArticleByLocale(
      "property",
      "land-ownership-rules",
      "en",
    );
    expect(landA?.seoTitle).not.toBe(landB?.seoTitle);

    const invA = await getArticleByLocale(
      "visas",
      "investor-kitas-guide",
      "en",
    );
    const invB = await getArticleByLocale(
      "visas",
      "e28a-investor-kitas-guide",
      "en",
    );
    expect(invA?.seoTitle).not.toBe(invB?.seoTitle);
  });
});
