import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { isR19Route } from "@/components/r19/routePolicy";
import { buildCoreSitemapEntries } from "@/lib/seo/sitemap-data";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { PROPERTY_ID_RU_ALTERNATES } from "./localized-property-id-ru";
import IndonesianPropertyServicePage, { metadata as idMeta } from "../id/services/property/page";
import RussianPropertyServicePage, { metadata as ruMeta } from "../ru/services/property/page";

describe("localized Property Due Diligence money pages (/id/services/property & /ru/services/property)", () => {
  it("emits self-canonicals, reciprocal 5-way hreflang, title <= 60ch single Bali Zero, and desc <= 155ch", () => {
    expect(Object.keys(PROPERTY_ID_RU_ALTERNATES).sort()).toEqual([
      "en",
      "fr",
      "id",
      "it",
      "ru",
      "x-default",
    ]);
    for (const [locale, meta] of [["id", idMeta], ["ru", ruMeta]] as const) {
      const title = (meta.title as { absolute?: string }).absolute ?? "";
      expect(title.length).toBeLessThanOrEqual(60);
      expect(title.match(/Bali Zero/g)?.length).toBe(1);
      expect((meta.description as string).length).toBeLessThanOrEqual(155);
      expect(meta.alternates?.canonical).toBe(PROPERTY_ID_RU_ALTERNATES[locale]);
      expect(meta.alternates?.languages).toEqual(PROPERTY_ID_RU_ALTERNATES);
    }
  });

  it("renders live snapshot prices, KAN lab & KBLI 55203 disclosures, native KBLI/company links, no nested <main>, and verbatim JSON-LD", () => {
    const pmaPrice = getExactSnapshotPrice("company_services", "New Company (PT PMA)");
    const slsPrice = getExactSnapshotPrice("company_services", "SLS — Villa & Boutique Accommodation");
    expect(pmaPrice).toBeTruthy();
    expect(slsPrice).toBeTruthy();

    for (const [locale, Page] of [
      ["id", IndonesianPropertyServicePage],
      ["ru", RussianPropertyServicePage],
    ] as const) {
      const html = renderToStaticMarkup(<Page />);
      expect(html).toContain(`lang="${locale}"`);
      expect(html).toContain("<h1");
      expect(html).not.toContain("<main");
      expect(html).not.toContain("GovernmentService");
      expect(html).toContain('href="/team"');
      expect(html).toContain(`href="/${locale}/kbli"`);
      expect(html).toContain(`href="/${locale}/services/company"`);
      expect(html).toContain(pmaPrice!);
      expect(html).toContain(slsPrice!);
      expect(html).toContain("55203");
      expect(html).toContain("KAN");
      expect(html).toContain("PP 18/2021");
      expect(html).toContain("ATR/BPN");
      expect(html).not.toContain("отменило IMB");
      expect(html).not.toContain("SIMBG bersama kesesuaian tata ruang");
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

  it("registers /id/services/property and /ru/services/property in sitemap-core and R19 routePolicy", () => {
    const urls = buildCoreSitemapEntries().map((e) => e.url);
    expect(urls).toContain("https://balizero.com/id/services/property");
    expect(urls).toContain("https://balizero.com/ru/services/property");
    expect(isR19Route("/id/services/property")).toBe(true);
    expect(isR19Route("/ru/services/property")).toBe(true);
  });
});
