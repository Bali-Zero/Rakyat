import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { extractJsonLdBlocks } from "@/lib/seo/ssr-html-contract";

vi.mock("@/components/video/ServiceVideoBriefings", () => ({
  ServiceVideoBriefings: () => null,
}));
vi.mock("./_components/GoogleReviewsBlock", () => ({
  GoogleReviewsBlock: () => null,
}));
vi.mock("../(book)/book/BookPage", () => ({
  BookPage: () => <main>Book</main>,
}));
vi.mock("../taxes/gap/_components/TaxGapCTA", () => ({
  TaxGapCTA: () => <section>TaxGap</section>,
}));
vi.mock("@/i18n", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));
vi.mock("@/components/blog/NewsletterForm", () => ({
  NewsletterSidebar: () => null,
}));
vi.mock("@/lib/blog/category-page", async () => {
  const actual = await vi.importActual<typeof import("@/lib/blog/category-page")>(
    "@/lib/blog/category-page",
  );
  return {
    ...actual,
    getCategoryPage: vi.fn(async (category: string) => ({
      category,
      articles: [],
      page: 1,
      totalPages: 1,
      total: 42,
    })),
  };
});

import AboutPage, { metadata as aboutMeta } from "./about/page";
import ServicesPage, { metadata as servicesMeta } from "./services/page";
import PropertyPage, { metadata as propertyMeta } from "./property/page";
import BookRootPage, { metadata as bookMeta } from "../(book)/book/page";
import TaxGapPage, { metadata as taxGapMeta } from "../taxes/gap/page";
import CategoryPage from "./[category]/page";

describe("BZ-010 page-specific Open Graph, BreadcrumbList, and CollectionPage schema", () => {
  it.each([
    ["/about", aboutMeta, "https://balizero.com/about"],
    ["/services", servicesMeta, "https://balizero.com/services"],
    ["/property", propertyMeta, "https://balizero.com/property"],
    ["/book", bookMeta, "https://balizero.com/book"],
    ["/taxes/gap", taxGapMeta, "https://balizero.com/taxes/gap"],
  ])("%s exports exact self-canonical, page-specific og:url, and og:image", (_path, meta, url) => {
    expect(meta.alternates?.canonical).toBe(url);
    expect(meta.openGraph?.url).toBe(url);
    expect(meta.openGraph?.siteName).toBe("Bali Zero");
    const imgs = meta.openGraph?.images;
    const list = Array.isArray(imgs) ? imgs : imgs ? [imgs] : [];
    expect(list.length).toBeGreaterThanOrEqual(1);
    const urls = list.map((img) =>
      typeof img === "string" ? img : img instanceof URL ? img.toString() : img.url.toString(),
    );
    expect(urls.some((u) => u.endsWith("/static/og-image.jpg"))).toBe(true);
  });

  it.each([
    ["/about", aboutMeta, "About Bali Zero"],
    ["/property", propertyMeta, "Property"],
    ["/book", bookMeta, "The story | Bali Zero"],
    ["/taxes/gap", taxGapMeta, "Tax Gap Analysis"],
  ])("%s exports page-specific summary_large_image twitter card", (_path, meta, expectedTitlePart) => {
    const tw = meta.twitter as
      | { card?: string; title?: string; description?: string; images?: unknown }
      | undefined;
    expect(tw).toBeDefined();
    expect(tw?.card).toBe("summary_large_image");
    expect(String(tw?.title ?? "")).toContain(expectedTitlePart);
    expect(String(tw?.title ?? "")).not.toBe("Bali Zero | Visa & Business Experts in Bali");
    expect(String(tw?.description ?? "").length).toBeGreaterThan(20);
  });

  it.each([
    ["/about", () => <AboutPage />, "https://balizero.com/about"],
    ["/services", () => <ServicesPage />, "https://balizero.com/services"],
    ["/property", () => <PropertyPage />, "https://balizero.com/property"],
    ["/book", () => <BookRootPage />, "https://balizero.com/book"],
    ["/taxes/gap", () => <TaxGapPage />, "https://balizero.com/taxes/gap"],
  ])("%s emits BreadcrumbList JSON-LD ending at %s", (_path, renderFn, url) => {
    const html = renderToStaticMarkup(renderFn());
    const blocks = extractJsonLdBlocks(html);
    const bc = blocks.find(
      (b) => (b as Record<string, unknown>)["@type"] === "BreadcrumbList",
    ) as { itemListElement?: Array<{ item?: string }> } | undefined;
    expect(bc).toBeDefined();
    const last = bc?.itemListElement?.[bc.itemListElement.length - 1];
    expect(last?.item).toBe(url);
  });

  it("CategoryPage places numberOfItems inside CollectionPage.mainEntity ItemList", async () => {
    const el = await CategoryPage({ params: Promise.resolve({ category: "visas" }) });
    const html = renderToStaticMarkup(el);
    const blocks = extractJsonLdBlocks(html);
    const col = blocks.find(
      (b) => (b as Record<string, unknown>)["@type"] === "CollectionPage",
    ) as Record<string, unknown> | undefined;
    expect(col).toBeDefined();
    expect(col?.numberOfItems).toBeUndefined();
    expect(col?.mainEntity).toEqual({
      "@type": "ItemList",
      numberOfItems: 42,
    });
  });
});
