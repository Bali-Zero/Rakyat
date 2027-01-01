import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { buildCoreSitemapEntries } from "@/lib/seo/sitemap-data";
import { isR19Route } from "@/components/r19/routePolicy";
import { getKbliCtaPrices } from "@/lib/bali-zero-prices";
import {
  buildCompanyFrRuMetadata,
  COMPANY_FR_RU_ALTERNATES,
  LocalizedCompanyFrRuPage,
} from "./localized-company-fr-ru";

vi.mock("@/i18n/ContentLangSync", () => ({ ContentLangSync: () => null }));

describe("FR & RU PT PMA money pages (/fr/services/company, /ru/services/company)", () => {
  it("exports absolute titles <= 60 chars with single Bali Zero, descriptions <= 155 chars, and 5-way reciprocal hreflang", () => {
    for (const locale of ["fr", "ru"] as const) {
      const m = buildCompanyFrRuMetadata(locale);
      const titleObj = m.title as { absolute?: string };
      expect(titleObj.absolute).toBeTruthy();
      expect(titleObj.absolute!.length).toBeLessThanOrEqual(60);
      expect(titleObj.absolute!.match(/Bali Zero/g)?.length).toBe(1);
      expect((m.description as string).length).toBeLessThanOrEqual(155);
      expect(m.alternates?.canonical).toBe(COMPANY_FR_RU_ALTERNATES[locale]);
      expect(m.alternates?.languages).toEqual(COMPANY_FR_RU_ALTERNATES);
    }
  });

  it("renders SSR HTML with unconditional live PT PMA & Virtual Office prices, Service/FAQPage JSON-LD matching visible FAQs verbatim, and team desk link without staff PII", () => {
    const prices = getKbliCtaPrices();
    expect(prices.ptPma).toBeTruthy();
    expect(prices.virtualOffice).toBeTruthy();

    for (const locale of ["fr", "ru"] as const) {
      const html = renderToStaticMarkup(<LocalizedCompanyFrRuPage locale={locale} />);
      expect(html).toContain(`lang="${locale}"`);
      expect(html).toContain('href="/team"');
      expect(html).toContain("Perka BKPM 7/2026");
      expect(html).toContain("27(1)");
      if (locale === "fr") {
        expect(html).toContain("bloqué au moins 12 mois");
      }
      expect(html).toContain(prices.ptPma!);
      expect(html).toContain(prices.virtualOffice!);
      expect(html).toContain(`href="/${locale}/kbli"`);
      expect(html).toContain('href="/business/pt-pma-cost-calculator"');
      expect(html).toContain('href="/kbli/2020-to-2025"');
      expect(html).toContain("27/2026");
      expect(html).not.toContain("GovernmentService");
      expect(html).not.toMatch(/18 secteurs|18 ограниченных/);
      expect(html).not.toContain("оборотные средства");
      expect(html).not.toContain("Full English guide");

      const scripts = [
        ...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g),
      ].map((m) => JSON.parse(m[1]));
      expect(scripts.some((s) => s["@type"] === "Service")).toBe(true);
      const faq = scripts.find((s) => s["@type"] === "FAQPage") as {
        mainEntity: Array<{ name: string; acceptedAnswer: { text: string } }>;
      };
      expect(faq.mainEntity.length).toBe(4);
      const visibleHtml = html
        .replace(/<script[\s\S]*?<\/script>/g, "")
        .replace(/&#x27;/g, "'")
        .replace(/&amp;/g, "&");
      for (const item of faq.mainEntity) {
        expect(visibleHtml).toContain(item.name);
        expect(visibleHtml).toContain(item.acceptedAnswer.text);
      }
    }
  });

  it("registers both pages in sitemap-core and R19 routePolicy", () => {
    const urls = buildCoreSitemapEntries().map((e) => e.url);
    expect(urls).toContain("https://balizero.com/fr/services/company");
    expect(urls).toContain("https://balizero.com/ru/services/company");
    expect(isR19Route("/fr/services/company")).toBe(true);
    expect(isR19Route("/ru/services/company")).toBe(true);
  });
});
