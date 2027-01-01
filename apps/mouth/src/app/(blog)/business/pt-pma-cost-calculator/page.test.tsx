import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { buildCoreSitemapEntries } from "@/lib/seo/sitemap-data";
import { isR19Route } from "@/components/r19/routePolicy";
import PtPmaCostCalculatorPage, { metadata } from "./page";

vi.mock("@/components/lead/WhatsAppLeadButton", () => ({
  WhatsAppLeadButton: ({
    source,
    children,
  }: {
    source: string;
    children: React.ReactNode;
  }) => (
    <a data-lead-source={source} href="https://wa.me/test">
      {children}
    </a>
  ),
}));

describe("/business/pt-pma-cost-calculator SSR & SEO contract", () => {
  it("exports an absolute title <= 60 chars with a single Bali Zero suffix and description <= 155 chars", () => {
    const titleObj = metadata.title as { absolute?: string };
    expect(titleObj.absolute).toBeTruthy();
    expect(titleObj.absolute!.length).toBeLessThanOrEqual(60);
    expect(titleObj.absolute!.match(/Bali Zero/g)?.length).toBe(1);
    expect(typeof metadata.description).toBe("string");
    expect((metadata.description as string).length).toBeLessThanOrEqual(155);
    expect(metadata.alternates?.canonical).toBe(
      "https://balizero.com/business/pt-pma-cost-calculator",
    );
  });

  it("renders SSR HTML with no nested <main>, Art. 27(1) lock-in, no 'working capital', and verbatim FAQPage JSON-LD", () => {
    const html = renderToStaticMarkup(<PtPmaCostCalculatorPage />);
    expect(html).toContain("<h1");
    expect(html).not.toContain("<main");
    expect(html).not.toMatch(/working capital/i);
    expect(html).toContain("Art. 27(1)");
    expect(html).toContain("12 months");
    expect(html).toContain("IDR 10,000,000,000 Paid-Up Minimum");
    expect(html).toContain("Responsible desk:");
    expect(html).toContain("Adit (Director)");
    expect(html).toContain("Dian Purnomo (Corporate Manager)");
    expect(html).toContain("Ari (Tax)");
    expect(html).toContain('data-lead-source="cta_handoff"');
    expect(html).toContain("https://oss.go.id/");
    expect(html).toContain("https://pajak.go.id/");

    const match = html.match(
      /<script type="application\/ld\+json">([\s\S]*?)<\/script>/,
    );
    expect(match).toBeTruthy();
    const graph = JSON.parse(match![1])["@graph"] as Array<Record<string, unknown>>;
    expect(graph.some((n) => n["@type"] === "WebApplication")).toBe(true);
    expect(graph.some((n) => n["@type"] === "BreadcrumbList")).toBe(true);

    const faqNode = graph.find((n) => n["@type"] === "FAQPage") as {
      mainEntity: Array<{ name: string; acceptedAnswer: { text: string } }>;
    };
    expect(faqNode.mainEntity.length).toBe(4);

    const visibleHtml = html
      .replace(/<script[\s\S]*?<\/script>/g, "")
      .replace(/&#x27;/g, "'")
      .replace(/&amp;/g, "&");
    for (const item of faqNode.mainEntity) {
      expect(visibleHtml).toContain(item.name);
      expect(visibleHtml).toContain(item.acceptedAnswer.text);
    }
  });

  it("is listed in sitemap-core and recognized as an R19 public route", () => {
    const urls = buildCoreSitemapEntries().map((e) => e.url);
    expect(urls).toContain("https://balizero.com/business/pt-pma-cost-calculator");
    expect(isR19Route("/business/pt-pma-cost-calculator")).toBe(true);
  });
});
