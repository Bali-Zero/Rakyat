import { describe, expect, it } from "vitest";
import { getArticleByLocale } from "@/lib/blog/articles";

const LOCALIZED_TARGETS: Array<{
  category: string;
  slug: string;
  locale: "id" | "it" | "fr" | "ru";
}> = [
  { category: "business", slug: "audit-requirements-indonesia", locale: "id" },
  { category: "visas", slug: "kitas-side-business-freelance", locale: "id" },
  { category: "visas", slug: "e31-student-visa-indonesia", locale: "id" },
  {
    category: "business",
    slug: "foreign-company-incorporation-steps",
    locale: "id",
  },
  { category: "visas", slug: "retirement-visa-indonesia", locale: "fr" },
  { category: "business", slug: "pse-registration-indonesia", locale: "id" },
  {
    category: "business",
    slug: "kbli-2025-streaming-digital-media",
    locale: "id",
  },
  { category: "living", slug: "remote-work-tax", locale: "ru" },
  { category: "property", slug: "construction-costs-bali-2026", locale: "fr" },
  { category: "visas", slug: "kitas-address-change-procedure", locale: "fr" },
  { category: "property", slug: "leasehold-vs-freehold", locale: "fr" },
  { category: "property", slug: "leasehold-vs-freehold", locale: "ru" },
  {
    category: "property",
    slug: "land-certificates-indonesia-guide",
    locale: "fr",
  },
  {
    category: "property",
    slug: "land-certificates-indonesia-guide",
    locale: "ru",
  },
  {
    category: "property",
    slug: "land-certificates-indonesia-guide",
    locale: "it",
  },
  {
    category: "taxes",
    slug: "indonesia-2026-tax-rules-what-every-expat-and-investor-must-know-now",
    locale: "fr",
  },
  {
    category: "taxes",
    slug: "indonesia-2026-tax-rules-what-every-expat-and-investor-must-know-now",
    locale: "ru",
  },
];

describe("multilingual commercial article frontmatter localization guard", () => {
  it.each(LOCALIZED_TARGETS)(
    "/$locale/$category/$slug publishes native title, seoTitle, and seoDescription distinct from English base",
    async ({ category, slug, locale }) => {
      const [localized, english] = await Promise.all([
        getArticleByLocale(category, slug, locale),
        getArticleByLocale(category, slug, "en"),
      ]);
      expect(localized, `missing ${locale}/${category}/${slug}`).not.toBeNull();
      expect(english, `missing en/${category}/${slug}`).not.toBeNull();
      expect(localized?.noIndex).not.toBe(true);

      const title = localized?.title?.trim() ?? "";
      const seoTitle = localized?.seoTitle?.trim() ?? "";
      const seoDescription = localized?.seoDescription?.trim() ?? "";

      expect(title.length).toBeGreaterThan(20);
      expect(title).not.toBe(english?.title?.trim());
      expect(seoTitle).not.toBe(english?.seoTitle?.trim());
      expect(seoDescription).not.toBe(english?.seoDescription?.trim());
      expect(seoTitle.length).toBeGreaterThanOrEqual(35);
      expect(seoTitle.length).toBeLessThanOrEqual(62);
      expect(seoDescription.length).toBeGreaterThanOrEqual(110);
      expect(seoDescription.length).toBeLessThanOrEqual(180);
      expect(seoDescription.endsWith("...")).toBe(false);
    },
  );
});
