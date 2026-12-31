import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { CATEGORY_PILLARS } from "@/lib/blog/category-pillars";
import { INDEXED_CATEGORIES } from "@/lib/blog/category-page";
import { getArticleBySlug } from "@/lib/blog/articles";
import { extractJsonLdBlocks } from "@/lib/seo/ssr-html-contract";

vi.mock("@/i18n", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));
vi.mock("@/components/blog/NewsletterForm", () => ({
  NewsletterSidebar: () => null,
}));
vi.mock("@/components/video/ServiceVideoBriefings", () => ({
  ServiceVideoBriefings: () => null,
}));
vi.mock("@/lib/blog/category-page", async () => {
  const actual = await vi.importActual<typeof import("@/lib/blog/category-page")>(
    "@/lib/blog/category-page",
  );
  return {
    ...actual,
    getCategoryPage: vi.fn(async (category: string) => ({
      category,
      articles: [
        {
          id: "a1",
          slug: "sample-guide",
          title: "Sample Guide",
          excerpt: "Sample excerpt",
          coverImage: "/static/og.jpg",
          category,
          author: { id: "a", name: "Bali Zero", avatar: "", role: "", isAI: true },
          publishedAt: new Date("2026-12-20T00:00:00Z"),
          readingTime: 4,
          viewCount: 0,
          featured: false,
          trending: false,
          aiGenerated: false,
        },
      ],
      page: 1,
      totalPages: 2,
      total: 40,
    })),
  };
});

import CategoryPage, { revalidate as categoryRevalidate } from "./page";
import CategoryIndex from "./CategoryIndex";
import PropertyPage, {
  revalidate as propertyRevalidate,
} from "../property/page";

describe("Topic pillar hubs (/visas, /business, /taxes, /property, /living, /trends)", () => {
  it("exports revalidate = 3600 on both category and property hubs", () => {
    expect(categoryRevalidate).toBe(3600);
    expect(propertyRevalidate).toBe(3600);
  });

  it.each(INDEXED_CATEGORIES)(
    "/%s emits BreadcrumbList + CollectionPage JSON-LD and links its money-page desk & pillar guides",
    async (category) => {
      const el = await CategoryPage({
        params: Promise.resolve({ category }),
      });
      const html = renderToStaticMarkup(el);
      const blocks = extractJsonLdBlocks(html);
      const types = blocks.map((b) => (b as Record<string, unknown>)["@type"]);
      expect(types).toContain("BreadcrumbList");
      expect(types).toContain("CollectionPage");

      const pillar = CATEGORY_PILLARS[category];
      expect(html).toContain(`href="${pillar.serviceDesk.href}"`);
      for (const guide of pillar.essentialGuides) {
        expect(html).toContain(`href="${guide.href}"`);
      }
    },
  );

  it("omits the pillar bridge on page 2+ to avoid duplicating hub content on paginated routes", () => {
    const html = renderToStaticMarkup(
      <CategoryIndex
        category="visas"
        articles={[]}
        page={2}
        totalPages={3}
        total={60}
      />,
    );
    expect(html).not.toContain('data-category-pillars="visas"');
  });

  it("/property emits BreadcrumbList JSON-LD and links /services/property + all 5 property pillar guides", () => {
    const html = renderToStaticMarkup(<PropertyPage />);
    const blocks = extractJsonLdBlocks(html);
    const types = blocks.map((b) => (b as Record<string, unknown>)["@type"]);
    expect(types).toContain("BreadcrumbList");

    const pillar = CATEGORY_PILLARS.property;
    expect(html).toContain(`href="${pillar.serviceDesk.href}"`);
    expect(html).toContain('href="/property/eligibility"');
    for (const guide of pillar.essentialGuides) {
      expect(html).toContain(`href="${guide.href}"`);
    }
  });

  it("every article href in CATEGORY_PILLARS resolves to a published indexable article", async () => {
    for (const pillar of Object.values(CATEGORY_PILLARS)) {
      for (const guide of pillar.essentialGuides) {
        const parts = guide.href.split("/").filter(Boolean);
        if (
          parts.length === 2 &&
          ["visas", "business", "taxes", "property", "living", "trends"].includes(
            parts[0],
          ) &&
          parts[1] !== "eligibility"
        ) {
          const article = await getArticleBySlug(parts[0], parts[1]);
          expect(article, `missing article ${guide.href}`).not.toBeNull();
          expect(article?.noIndex, `noIndex article ${guide.href}`).not.toBe(
            true,
          );
          expect(article?.category).toBe(parts[0]);
        }
      }
    }
  });
});
