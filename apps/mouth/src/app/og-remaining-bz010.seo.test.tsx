import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { extractJsonLdBlocks } from "@/lib/seo/ssr-html-contract";

vi.mock("@balizero/core", () => ({
  NavShell: () => <nav>Nav</nav>,
  BZLogo: () => <span>BZ</span>,
}));
vi.mock("@/components/funnel/SessionInit", () => ({
  SessionInit: () => null,
}));
vi.mock("@/components/funnel/HeaderWhatsAppCTA", () => ({
  HeaderWhatsAppCTA: () => null,
}));
vi.mock("@/components/site/MobileNav", () => ({
  MobileNav: () => null,
}));
vi.mock("@/components/site/Footer", () => ({
  Footer: () => <footer>Footer</footer>,
}));
vi.mock("@/components/r19/R19Presentation", () => ({
  R19Presentation: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  R19HomeProvider: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
}));
vi.mock("@/components/blog/ArticleIndex", () => ({
  default: ({ children }: { children: React.ReactNode }) => (
    <main>{children}</main>
  ),
}));
vi.mock("@/app/(blog)/news/SearchField", () => ({
  default: () => <input />,
}));
vi.mock("@/lib/blog/news-page", async () => {
  const actual =
    await vi.importActual<typeof import("@/lib/blog/news-page")>(
      "@/lib/blog/news-page",
    );
  return {
    ...actual,
    getNewsPage: vi.fn(async () => ({
      query: "",
      category: undefined,
      page: 1,
      totalPages: 1,
      total: 10,
      articles: [],
    })),
  };
});

import { metadata as homeMeta } from "./(marketing)/page";
import VisaClockLayout, { metadata as clockMeta } from "./visa/clock/layout";
import PropertyEligLayout, {
  metadata as propertyEligMeta,
} from "./property/eligibility/layout";
import ContactPage from "./(blog)/contact/page";
import { metadata as contactMeta } from "./(blog)/contact/layout";
import NewsRoute, { generateMetadata as generateNewsMeta } from "./(blog)/news/page";

function extractImageUrls(images: unknown): string[] {
  const list = Array.isArray(images) ? images : images ? [images] : [];
  return list.map((img) =>
    typeof img === "string"
      ? img
      : img instanceof URL
        ? img.toString()
        : (img as { url: string | URL }).url.toString(),
  );
}

describe("BZ-010 remaining Open Graph, Twitter Card, and BreadcrumbList metadata", () => {
  it.each([
    ["/", homeMeta, "https://balizero.com", "Bali Zero | Visa & PT PMA Experts"],
    [
      "/visa/clock",
      clockMeta,
      "https://balizero.com/visa/clock",
      "Visa Stay Calculator & Overstay Clock",
    ],
    [
      "/property/eligibility",
      propertyEligMeta,
      "https://balizero.com/property/eligibility",
      "Property Eligibility Check",
    ],
    [
      "/contact",
      contactMeta,
      "https://balizero.com/contact",
      "Contact Bali Zero",
    ],
  ])(
    "%s exports page-specific og:url, og:image, and summary_large_image twitter card",
    (_path, meta, url, expectedTitlePart) => {
      expect(meta.alternates?.canonical).toBe(url);
      expect(meta.openGraph?.url).toBe(url);
      expect(meta.openGraph?.siteName).toBe("Bali Zero");
      expect(
        extractImageUrls(meta.openGraph?.images).some((u) =>
          u.endsWith("/static/og-image.jpg"),
        ),
      ).toBe(true);

      const tw = meta.twitter as
        | {
            card?: string;
            site?: string;
            title?: string;
            description?: string;
            images?: unknown;
          }
        | undefined;
      expect(tw).toBeDefined();
      expect(tw?.card).toBe("summary_large_image");
      expect(tw?.site).toBe("@balizero");
      expect(String(tw?.title ?? "")).toContain(expectedTitlePart);
      expect(String(tw?.description ?? "").length).toBeGreaterThan(20);
      if (_path === "/") {
        // Homepage omits bare twitter.images so Next.js inherits full openGraph.images (incl. twitter:image:alt/width/height).
        expect(tw?.images).toBeUndefined();
      } else {
        expect(
          extractImageUrls(tw?.images).some((u) =>
            u.endsWith("/static/og-image.jpg"),
          ),
        ).toBe(true);
      }
    },
  );

  it("/news exports twitter site and og-image", async () => {
    const meta = await generateNewsMeta({ searchParams: Promise.resolve({}) });
    const tw = meta.twitter as
      | { card?: string; site?: string; title?: string; images?: unknown }
      | undefined;
    expect(tw?.card).toBe("summary_large_image");
    expect(tw?.site).toBe("@balizero");
    expect(String(tw?.title ?? "")).toContain("Indonesia News");
    expect(
      extractImageUrls(tw?.images).some((u) =>
        u.endsWith("/static/og-image.jpg"),
      ),
    ).toBe(true);
  });

  it.each([
    [
      "/visa/clock",
      () => <VisaClockLayout><div>clock</div></VisaClockLayout>,
      "https://balizero.com/visa/clock",
    ],
    [
      "/property/eligibility",
      () => <PropertyEligLayout><div>elig</div></PropertyEligLayout>,
      "https://balizero.com/property/eligibility",
    ],
    ["/contact", () => <ContactPage />, "https://balizero.com/contact"],
  ])("%s emits BreadcrumbList JSON-LD ending at %s", (_path, renderFn, url) => {
    const html = renderToStaticMarkup(renderFn());
    const blocks = extractJsonLdBlocks(html);
    const bc = blocks.find(
      (b) => (b as Record<string, unknown>)["@type"] === "BreadcrumbList",
    ) as { itemListElement?: Array<{ item?: string }> } | undefined;
    expect(bc).toBeDefined();
    const items = bc?.itemListElement ?? [];
    expect(items.some((el) => el.item === "https://balizero.com/visa")).toBe(
      false,
    );
    const last = items[items.length - 1];
    expect(last?.item).toBe(url);
  });

  it("/news emits BreadcrumbList JSON-LD ending at https://balizero.com/news", async () => {
    const el = await NewsRoute({ searchParams: Promise.resolve({}) });
    const html = renderToStaticMarkup(el);
    const blocks = extractJsonLdBlocks(html);
    const bc = blocks.find(
      (b) => (b as Record<string, unknown>)["@type"] === "BreadcrumbList",
    ) as { itemListElement?: Array<{ item?: string }> } | undefined;
    expect(bc).toBeDefined();
    const last = bc?.itemListElement?.[bc.itemListElement.length - 1];
    expect(last?.item).toBe("https://balizero.com/news");
  });
});
