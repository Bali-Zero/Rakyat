import { describe, expect, it } from "vitest";
import { getArticleByLocale } from "@/lib/blog/articles";

const TARGETS: Array<{
  category: string;
  slug: string;
  locale: "en" | "id";
}> = [
  {
    category: "visas",
    slug: "indonesia-visa-timeline-comparison",
    locale: "en",
  },
  {
    category: "visas",
    slug: "indonesia-visa-timeline-comparison",
    locale: "id",
  },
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

  it("visa timeline comparison guides cite current C1/C2 visit visas and retain Bali Zero estimate qualification", async () => {
    const en = await getArticleByLocale(
      "visas",
      "indonesia-visa-timeline-comparison",
      "en",
    );
    expect(en?.seoDescription).toMatch(/C1\/C2/);
    expect(en?.seoDescription).toMatch(/5 working days/);
    expect(en?.seoDescription).toMatch(/Bali Zero estimate/i);
    expect(en?.content).not.toMatch(/B211A \(3-5 days\)/);
    expect(en?.content).not.toMatch(/\bB211A\b(?![^(\n]*\))/);

    const id = await getArticleByLocale(
      "visas",
      "indonesia-visa-timeline-comparison",
      "id",
    );
    expect(id?.seoDescription).toMatch(/C1\/C2/);
    expect(id?.seoDescription).toMatch(/5 hari kerja/);
    expect(id?.seoDescription).toMatch(/estimasi Bali Zero/i);
    expect(id?.content).not.toMatch(/B211A \(3-5 hari\)/);
    expect(id?.content).not.toMatch(/\bB211A\b(?![^(\n]*\))/);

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
