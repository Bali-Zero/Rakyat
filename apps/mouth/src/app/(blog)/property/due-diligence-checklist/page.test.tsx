import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { cleanup, fireEvent, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { isR19Route } from "@/components/r19/routePolicy";
import { buildCoreSitemapEntries } from "@/lib/seo/sitemap-data";
import PropertyDueDiligenceChecklistPage, { metadata } from "./page";
import { PropertyDueDiligenceTool } from "./_components/PropertyDueDiligenceTool";

afterEach(cleanup);

vi.mock("@/components/lead/WhatsAppLeadButton", () => ({
  WhatsAppLeadButton: ({ source, children }: { source: string; children: React.ReactNode }) => (
    <a data-lead-source={source} href="https://wa.me/test">{children}</a>
  ),
}));

describe("/property/due-diligence-checklist SSR & SEO contract", () => {
  it("exports title <= 60ch single Bali Zero, desc <= 155ch, and self-canonical", () => {
    const title = (metadata.title as { absolute?: string }).absolute ?? "";
    expect(title.length).toBeLessThanOrEqual(60);
    expect(title.match(/Bali Zero/g)?.length).toBe(1);
    expect((metadata.description as string).length).toBeLessThanOrEqual(155);
    expect(metadata.alternates?.canonical).toBe("https://balizero.com/property/due-diligence-checklist");
  });

  it("renders SSR HTML with no nested <main>, valid cta_handoff lead, and verbatim JSON-LD", () => {
    const html = renderToStaticMarkup(<PropertyDueDiligenceChecklistPage />);
    expect(html).toContain("<h1");
    expect(html).not.toContain("<main");
    expect(html).toContain('data-lead-source="cta_handoff"');
    expect(html).toContain("Responsible desk:");
    expect(html).toContain("Perda Bali 4/2026");
    expect(html).toContain("on State or HPL land");
    expect(html).toContain("Art. 37(2)");
    expect(html).toContain("not a law firm");
    expect(html).toContain("jdih.baliprov.go.id");
    const match = html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/);
    expect(match).toBeTruthy();
    const graph = JSON.parse(match![1])["@graph"] as Array<Record<string, unknown>>;
    expect(graph.some((n) => n["@type"] === "WebApplication")).toBe(true);
    expect(graph.some((n) => n["@type"] === "BreadcrumbList")).toBe(true);
    const faq = graph.find((n) => n["@type"] === "FAQPage") as { mainEntity: Array<{ name: string; acceptedAnswer: { text: string } }> };
    expect(faq.mainEntity.length).toBe(4);
    const visible = html.replace(/<script[\s\S]*?<\/script>/g, "").replace(/&#x27;/g, "'").replace(/&amp;/g, "&");
    for (const item of faq.mainEntity) {
      expect(visible).toContain(item.name);
      expect(visible).toContain(item.acceptedAnswer.text);
    }
  });

  it("clears zoning_kkpr confirmation and revokes READY_FOR_PPAT when switching spatial zoning", () => {
    const { getByLabelText, getAllByRole, getByRole } = render(<PropertyDueDiligenceTool />);
    const zoningSelect = getByLabelText(/Bali Spatial Zoning Status/i) as HTMLSelectElement;
    fireEvent.change(zoningSelect, { target: { value: "pink_tourism" } });
    for (const cb of getAllByRole("checkbox")) {
      fireEvent.click(cb);
    }
    expect(getByRole("status").textContent).toContain("Pre-Screening Complete");

    fireEvent.change(zoningSelect, { target: { value: "yellow_residential" } });
    expect(getByRole("status").textContent).toContain("Unverified Items Remain");
    expect(getByRole("status").textContent).toContain("zoning/LP2B");
  });

  it("is registered in sitemap-core and R19 routePolicy", () => {
    const urls = buildCoreSitemapEntries().map((e) => e.url);
    expect(urls).toContain("https://balizero.com/property/due-diligence-checklist");
    expect(isR19Route("/property/due-diligence-checklist")).toBe(true);
  });
});
