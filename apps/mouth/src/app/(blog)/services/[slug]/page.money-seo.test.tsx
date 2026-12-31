import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { SERVICE_DOSSIERS } from "@/data/service-dossiers";
import { SERVICES_DATA } from "@/data/services_data";
import { getArticleBySlug } from "@/lib/blog/articles";
import {
  assertInitialSsrHtml,
  extractJsonLdBlocks,
} from "@/lib/seo/ssr-html-contract";
import ServicesPage, { metadata as servicesIndexMeta } from "../page";
import ServiceDetailPage, { generateStaticParams } from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/services/visa",
  notFound: () => {
    throw new Error("NEXT_NOT_FOUND");
  },
}));
vi.mock("@/components/video/ServiceVideoBriefings", () => ({
  ServiceVideoBriefings: () => null,
}));
vi.mock("../../_components/GoogleReviewsBlock", () => ({
  GoogleReviewsBlock: () => null,
}));

describe("U2: Money pages (/services + /services/[slug]) SEO/GEO & BZ-012 contract", () => {
  it("/services index has commercial title and links directly to all four /services/[slug] money pages", () => {
    expect(String(servicesIndexMeta.title)).toMatch(
      /Visa|PT PMA|Tax|Property/i,
    );
    expect(servicesIndexMeta.alternates?.canonical).toBe(
      "https://balizero.com/services",
    );

    const html = renderToString(<ServicesPage />);
    const doc = new DOMParser().parseFromString(html, "text/html");
    const hrefs = Array.from(doc.querySelectorAll("a"), (a) =>
      a.getAttribute("href"),
    );
    expect(hrefs).toContain("/services/visa");
    expect(hrefs).toContain("/services/company");
    expect(hrefs).toContain("/services/tax");
    expect(hrefs).toContain("/services/property");

    const blocks = extractJsonLdBlocks(html);
    expect(JSON.stringify(blocks)).toContain('"@type":"ItemList"');
  });

  it("pre-generates all 4 service slugs statically via generateStaticParams", () => {
    const params = generateStaticParams();
    expect(params.map((p) => p.slug).sort()).toEqual([
      "company",
      "property",
      "tax",
      "visa",
    ]);
  });

  it.each(["visa", "company", "tax", "property"] as const)(
    "/services/%s emits SSR ProfessionalService JSON-LD (never GovernmentService), dossier sections, sources, and responsible lead",
    async (slug) => {
      const element = await ServiceDetailPage({
        params: Promise.resolve({ slug }),
      });
      const html = renderToString(element);
      const doc = new DOMParser().parseFromString(html, "text/html");

      // BZ-012: private Bali Zero service must NEVER be labeled GovernmentService
      // Offering uses Schema.org Service; provider uses ProfessionalService; no hoursAvailable misuse.
      expect(html).not.toContain("GovernmentService");
      expect(html).toContain("https://schema.org/Service");
      expect(html).toContain("https://schema.org/ProfessionalService");
      expect(html).not.toContain('itemProp="hoursAvailable"');
      expect(html).not.toContain('itemprop="hoursAvailable"');

      // SSR JSON-LD includes BreadcrumbList, FAQPage, and Service with ProfessionalService provider
      const blocks = extractJsonLdBlocks(html);
      const serialized = JSON.stringify(blocks);
      const serviceBlock = blocks.find(
        (b): b is Record<string, unknown> =>
          typeof b === "object" &&
          b !== null &&
          (b as Record<string, unknown>)["@type"] === "Service",
      );
      expect(serviceBlock).toBeDefined();
      expect(
        (serviceBlock?.provider as Record<string, unknown> | undefined)?.[
          "@type"
        ],
      ).toBe("ProfessionalService");
      expect(serviceBlock).not.toHaveProperty("hoursAvailable");
      expect(serialized).toContain('"@type":"BreadcrumbList"');
      expect(serialized).toContain('"@type":"FAQPage"');

      // Direct answer, steps, comparison table, common mistakes, official sources, responsible lead
      expect(doc.querySelector("[data-direct-answer]")).not.toBeNull();
      expect(doc.querySelector("table")).not.toBeNull();
      expect(doc.querySelector("[data-official-sources]")).not.toBeNull();
      expect(doc.querySelector("[data-service-lead]")).not.toBeNull();

      // Wrap in full HTML shell and verify BZ-025 initial SSR contract
      const fullDoc = `<!DOCTYPE html><html><head><link rel="canonical" href="https://balizero.com/services/${slug}" /><meta property="og:url" content="https://balizero.com/services/${slug}" /></head><body>${html}</body></html>`;
      expect(() =>
        assertInitialSsrHtml(fullDoc, slug, { requireExactOgUrl: true }),
      ).not.toThrow();

      // Tax Offer pricing parity (never plain price for Monthly Tax Report)
      if (slug === "tax") {
        const offers = serviceBlock?.offers as
          Record<string, unknown>[] | undefined;
        expect(offers).toBeDefined();
        const monthly = offers!.find((o) => o.name === "Monthly Tax Report");
        expect(monthly).toBeDefined();
        expect(monthly).not.toHaveProperty("price");
        expect(monthly?.priceSpecification).toEqual({
          "@type": "UnitPriceSpecification",
          minPrice: 1_800_000,
          priceCurrency: "IDR",
          unitText: "MONTH",
        });
      }

      // Ensure service exists in SERVICES_DATA
      expect(SERVICES_DATA[slug]).toBeDefined();

      // Visa comparison dossier must not claim unconditional local sponsor requirements for C1, D1/D2, or E33G
      if (slug === "visa") {
        const rows = SERVICE_DOSSIERS.visa.comparison.rows;
        const c1Row = rows.find((r) => r[0].startsWith("C1 "));
        const dRow = rows.find((r) => r[0].startsWith("D1 / D2"));
        const e33gRow = rows.find((r) => r[0].startsWith("E33G "));
        expect(c1Row?.[2]).toMatch(/no local sponsor/i);
        expect(dRow?.[2]).toMatch(/no local sponsor/i);
        expect(e33gRow?.[2]).toMatch(/no local sponsor/i);
      }

      // Verify every pillar guide link in SERVICE_DOSSIERS resolves to an indexable article or app route
      const dossier = SERVICE_DOSSIERS[slug];
      for (const guide of dossier.pillarGuides) {
        const parts = guide.href.split("/").filter(Boolean);
        if (
          parts.length === 2 &&
          ["visas", "business", "taxes", "property"].includes(parts[0]) &&
          parts[1] !== "eligibility"
        ) {
          const article = await getArticleBySlug(parts[0], parts[1]);
          expect(
            article,
            `missing pillar article for ${guide.href}`,
          ).not.toBeNull();
          expect(
            article?.noIndex,
            `pillar article ${guide.href} is noIndex`,
          ).not.toBe(true);
          expect(article?.category).toBe(parts[0]);
        }
      }
    },
  );
});
