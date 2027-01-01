import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { isR19Route } from "@/components/r19/routePolicy";
import { buildCoreSitemapEntries } from "@/lib/seo/sitemap-data";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { LIVE_VISA_FR_RU_SKUS, VISA_FR_RU_ALTERNATES } from "./localized-visa-fr-ru";
import FrenchVisaServicePage, { metadata as frMeta } from "../fr/services/visa/page";
import RussianVisaServicePage, { metadata as ruMeta } from "../ru/services/visa/page";

describe("localized Visa & KITAS money pages (/fr/services/visa & /ru/services/visa)", () => {
  it("emits self-canonicals, reciprocal 5-way hreflang, title <= 60ch single Bali Zero, and desc <= 155ch", () => {
    for (const [locale, meta] of [["fr", frMeta], ["ru", ruMeta]] as const) {
      const title = (meta.title as { absolute?: string }).absolute ?? "";
      expect(title.length).toBeLessThanOrEqual(60);
      expect(title.match(/Bali Zero/g)?.length).toBe(1);
      expect((meta.description as string).length).toBeLessThanOrEqual(155);
      expect(meta.alternates?.canonical).toBe(VISA_FR_RU_ALTERNATES[locale]);
      expect(meta.alternates?.languages).toEqual(VISA_FR_RU_ALTERNATES);
    }
  });

  it("renders all 6 live snapshot prices unconditionally, no nested <main>, R19 tokens, and verbatim Service/Breadcrumb/FAQPage JSON-LD", () => {
    const expectedPrices = LIVE_VISA_FR_RU_SKUS.map((sku) => {
      const price = getExactSnapshotPrice(sku.category, sku.key);
      expect(price).toBeTruthy();
      return price!;
    });

    for (const Page of [FrenchVisaServicePage, RussianVisaServicePage]) {
      const html = renderToStaticMarkup(<Page />);
      expect(html).toContain("<h1");
      expect(html).not.toContain("<main");
      for (const price of expectedPrices) {
        expect(html).toContain(price);
      }
      expect(html).toContain("Kepmen M.IP-08.GR.01.01/2025");
      expect(html).toContain("UU 27/2026");
      expect(html).toContain("UU 6/2011");
      expect(html).toContain("E31A");
      expect(html).not.toContain("PP 34/2021");
      expect(html).not.toContain("famille (E31) ne donnent pas droit");
      expect(html).not.toContain("семейные (E31) не дают права");
      expect(html).toContain('href="/team"');
      expect(html).not.toContain("GovernmentService");
      const scripts = [...html.matchAll(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g)].map((m) => JSON.parse(m[1]));
      expect(scripts.some((s) => s["@type"] === "Service")).toBe(true);
      expect(scripts.some((s) => s["@type"] === "BreadcrumbList")).toBe(true);
      const faq = scripts.find((s) => s["@type"] === "FAQPage");
      expect(faq.mainEntity.length).toBe(4);
      const visible = html.replace(/<script[\s\S]*?<\/script>/g, "").replace(/&#x27;/g, "'").replace(/&amp;/g, "&").replace(/&quot;/g, '"');
      for (const item of faq.mainEntity) {
        expect(visible).toContain(item.name);
        expect(visible).toContain(item.acceptedAnswer.text);
      }
    }
  });

  it("registers /fr/services/visa and /ru/services/visa in sitemap-core and R19 routePolicy", () => {
    const urls = buildCoreSitemapEntries().map((e) => e.url);
    expect(urls).toContain("https://balizero.com/fr/services/visa");
    expect(urls).toContain("https://balizero.com/ru/services/visa");
    expect(isR19Route("/fr/services/visa")).toBe(true);
    expect(isR19Route("/ru/services/visa")).toBe(true);
  });
});
