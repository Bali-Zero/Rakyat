import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import ServicesPage, { revalidate as hubRevalidate } from "../page";
import ServiceDetailPage, {
  dynamicParams,
  generateMetadata,
  generateStaticParams,
  revalidate as detailRevalidate,
} from "./page";
import { SERVICES_DATA } from "@/data/services_data";
import { buildServiceOffers } from "@/components/seo/service-schema";

vi.mock("../../_components/GoogleReviewsBlock", () => ({
  GoogleReviewsBlock: () => <div data-testid="google-reviews" />,
}));
vi.mock("@/components/video/ServiceVideoBriefings", () => ({
  ServiceVideoBriefings: () => null,
}));
vi.mock("@/components/services/ServicePricing", () => ({
  default: () => <div data-testid="service-pricing" />,
}));

describe("Services hub & detail pages: ISR caching, hub linking, BZ-012 and Service JSON-LD", () => {
  it("exports ISR revalidate = 3600 on hub and detail pages and pre-renders all service slugs", () => {
    expect(hubRevalidate).toBe(3600);
    expect(detailRevalidate).toBe(3600);
    expect(dynamicParams).toBe(false);
    expect(generateStaticParams()).toEqual(
      Object.keys(SERVICES_DATA).map((slug) => ({ slug })),
    );
  });

  it("links directly from /services hub to all four service money pages and emits ItemList JSON-LD", () => {
    const html = renderToStaticMarkup(<ServicesPage />);
    for (const slug of ["visa", "company", "tax", "property"]) {
      expect(html).toContain(`href="/services/${slug}"`);
    }
    expect(html).toContain('id="services-itemlist-jsonld"');
    expect(html).toContain('"@type":"ItemList"');
    expect(html).not.toContain("GovernmentService");
  });

  it.each(["visa", "company", "tax", "property"] as const)(
    "/services/%s emits Service JSON-LD with ProfessionalService provider, live SSOT offers, no GovernmentService, and valid microdata",
    async (slug) => {
      const meta = await generateMetadata({
        params: Promise.resolve({ slug }),
      });
      expect(meta.alternates?.canonical).toBe(
        `https://balizero.com/services/${slug}`,
      );
      expect(meta.openGraph?.url).toBe(`https://balizero.com/services/${slug}`);

      const element = await ServiceDetailPage({
        params: Promise.resolve({ slug }),
      });
      const html = renderToStaticMarkup(element);

      expect(html).not.toContain("GovernmentService");
      expect(html).not.toContain('itemProp="hoursAvailable"');
      expect(html).not.toContain('itemProp="documentation"');
      expect(html).not.toContain('itemProp="validity"');
      expect(html).toContain('itemType="https://schema.org/Service"');
      expect(html).toContain(
        'itemType="https://schema.org/ProfessionalService"',
      );

      const scripts = [
        ...html.matchAll(
          /<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g,
        ),
      ].map((m) => JSON.parse(m[1]));

      const serviceNode = scripts.find((s) => s["@type"] === "Service");
      expect(serviceNode).toBeDefined();
      expect(serviceNode["@id"]).toBe(
        `https://balizero.com/services/${slug}#service`,
      );
      expect(serviceNode.provider["@type"]).toBe("ProfessionalService");
      expect(serviceNode.provider["@id"]).toBe(
        "https://balizero.com/#organization",
      );
      expect(serviceNode.offers).toEqual(
        buildServiceOffers(SERVICES_DATA[slug]),
      );

      const faqNodes = scripts.filter((s) => s["@type"] === "FAQPage");
      expect(faqNodes.length).toBeLessThanOrEqual(1);
    },
  );
});
