import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SERVICES_DATA } from "@/data/services_data";
import { DynamicJsonLd } from "./DynamicJsonLd";
import { ServiceJsonLd, buildServiceSchema } from "./service-schema";

vi.mock("next/navigation", () => ({ usePathname: () => "/services/tax" }));

/**
 * ServiceJsonLd Offer contract (formerly DynamicJsonLd, moved to SSR for
 * crawler visibility and BZ-012/BZ-013 deduplication).
 */
function serviceOffers(slug: string): Record<string, unknown>[] {
  const schema = buildServiceSchema(SERVICES_DATA[slug]);
  expect(schema.offers).toBeDefined();
  return schema.offers as unknown as Record<string, unknown>[];
}

describe("SSR ServiceJsonLd & DynamicJsonLd deduplication", () => {
  it('Monthly Tax Report is a priceSpecification.minPrice Offer, never a plain "price"', () => {
    const monthly = serviceOffers("tax").find(
      (offer) => offer.name === "Monthly Tax Report",
    );
    expect(monthly).toBeDefined();
    expect(monthly).not.toHaveProperty("price");
    expect(monthly?.priceSpecification).toEqual({
      "@type": "UnitPriceSpecification",
      minPrice: 1_800_000,
      priceCurrency: "IDR",
      unitText: "MONTH",
    });
  });

  it('an exact-SKU package (NPWP Personal + Coretax) keeps a plain "price", not priceSpecification', () => {
    const npwp = serviceOffers("tax").find(
      (offer) => offer.name === "NPWP Personal + Coretax",
    );
    expect(npwp).toBeDefined();
    expect(npwp).not.toHaveProperty("priceSpecification");
    expect(npwp?.price).toBe("1000000");
    expect(npwp?.priceCurrency).toBe("IDR");
  });

  it("Contact-only packages (SPT Annual Company (Operational)) emit no Offer at all", () => {
    const names = serviceOffers("tax").map((offer) => offer.name);
    expect(names).not.toContain("SPT Annual Company (Operational)");
  });

  it("BZ-012: /services/visa renders SSR Service JSON-LD with ProfessionalService provider, never GovernmentService", () => {
    const { container } = render(
      <ServiceJsonLd service={SERVICES_DATA.visa} />,
    );
    const script = container.querySelector(
      'script[type="application/ld+json"]',
    );
    expect(script).not.toBeNull();
    const parsed = JSON.parse(script!.textContent ?? "{}");
    expect(parsed["@type"]).toBe("Service");
    expect(parsed.provider?.["@type"]).toBe("ProfessionalService");
    expect(parsed).not.toHaveProperty("hoursAvailable");
    expect(script!.textContent).not.toContain("GovernmentService");
  });

  it("BZ-013: DynamicJsonLd does not duplicate Service or FAQPage schemas on /services/tax", () => {
    const { container } = render(<DynamicJsonLd />);
    expect(container.querySelectorAll("script").length).toBe(0);
  });
});
