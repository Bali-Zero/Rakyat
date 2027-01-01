import { existsSync } from "node:fs";
import path from "node:path";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { isR19Route } from "@/components/r19/routePolicy";
import { buildCoreSitemapEntries } from "@/lib/seo/sitemap-data";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import {
  LIVE_TAX_FR_RU_NPWP_WITHOUT_KITAS_SKU,
  LIVE_TAX_FR_RU_SKUS,
  TAX_SERVICE_ALTERNATES,
} from "./localized-tax-fr-ru";
import FrenchTaxServicePage, { metadata as frMeta } from "../fr/services/tax/page";
import RussianTaxServicePage, { metadata as ruMeta } from "../ru/services/tax/page";

const EXPECTED_5WAY_TAX = {
  en: "https://balizero.com/services/tax",
  it: "https://balizero.com/it/services/tax",
  id: "https://balizero.com/id/services/tax",
  fr: "https://balizero.com/fr/services/tax",
  ru: "https://balizero.com/ru/services/tax",
  "x-default": "https://balizero.com/services/tax",
};

describe("localized Tax & CoreTax money pages (/fr/services/tax & /ru/services/tax)", () => {
  it("emits self-canonicals, 5-way reciprocal hreflang, evergreen title <= 60ch single Bali Zero, and desc <= 155ch", () => {
    expect(TAX_SERVICE_ALTERNATES).toEqual(EXPECTED_5WAY_TAX);
    for (const [locale, meta] of [
      ["fr", frMeta],
      ["ru", ruMeta],
    ] as const) {
      const title = (meta.title as { absolute?: string }).absolute ?? "";
      expect(title.length).toBeLessThanOrEqual(60);
      expect(title).not.toContain("2026");
      expect(title.match(/Bali Zero/g)?.length).toBe(1);
      expect((meta.description as string).length).toBeLessThanOrEqual(155);
      expect(meta.alternates?.canonical).toBe(EXPECTED_5WAY_TAX[locale]);
      expect(meta.alternates?.languages).toEqual(EXPECTED_5WAY_TAX);
      expect(meta.twitter).not.toHaveProperty("images");
      expect(meta.openGraph?.images).toBeTruthy();
    }
  });

  it.each([
    ["fr", FrenchTaxServicePage, "https://balizero.com/fr/services/tax"],
    ["ru", RussianTaxServicePage, "https://balizero.com/ru/services/tax"],
  ] as const)(
    "/%s/services/tax renders live snapshot prices, statutory citations, SKD SPDN/WPDN, valid localized guide slugs, and verbatim JSON-LD",
    (locale, Page, url) => {
      const html = renderToStaticMarkup(<Page />);
      expect(html).toContain(`lang="${locale}"`);
      expect(html).toContain("<h1");
      expect(html).not.toContain("<main");
      expect(html).not.toContain("GovernmentService");
      expect(html).toContain('href="/team"');
      expect(html).toContain('href="/taxes/183-day-calculator"');
      expect(html).toContain("PER-23/PJ/2025");
      expect(html).toContain("PER-3/PJ/2026");
      expect(html).toContain("PMK 112/2025");
      expect(html).toContain("SKD SPDN");
      expect(html).toContain("SKD WPDN");

      for (const sku of LIVE_TAX_FR_RU_SKUS) {
        const price = getExactSnapshotPrice(sku.category, sku.key);
        expect(price).toBeTruthy();
        expect(html).toContain(price!);
      }
      const withoutKitasPrice = getExactSnapshotPrice(
        LIVE_TAX_FR_RU_NPWP_WITHOUT_KITAS_SKU.category,
        LIVE_TAX_FR_RU_NPWP_WITHOUT_KITAS_SKU.key,
      );
      expect(withoutKitasPrice).toBeTruthy();
      expect(html).toContain(withoutKitasPrice!);

      const scripts = [...html.matchAll(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g)].map(
        (m) => JSON.parse(m[1]),
      );
      const service = scripts.find((s) => s["@type"] === "Service");
      const crumbs = scripts.find((s) => s["@type"] === "BreadcrumbList");
      const faq = scripts.find((s) => s["@type"] === "FAQPage");
      expect(service?.url).toBe(url);
      expect(service?.inLanguage).toBe(locale);
      expect(crumbs?.itemListElement?.length).toBe(2);
      expect(faq?.mainEntity?.length).toBe(4);
      const visible = html
        .replace(/<script[\s\S]*?<\/script>/g, "")
        .replace(/&#x27;/g, "'")
        .replace(/&amp;/g, "&")
        .replace(/&quot;/g, '"');
      for (const item of faq.mainEntity) {
        expect(visible).toContain(item.name);
        expect(visible).toContain(item.acceptedAnswer.text);
      }

      const guideHrefs = [...html.matchAll(new RegExp(`href="/${locale}/taxes/([^"]+)"`, "g"))].map((m) => m[1]);
      expect(guideHrefs.length).toBe(3);
      for (const slug of guideHrefs) {
        const inTax = existsSync(path.resolve(process.cwd(), "src/content/articles/tax", `${slug}.${locale}.mdx`));
        const inTaxLegal = existsSync(
          path.resolve(process.cwd(), "src/content/articles/tax-legal", `${slug}.${locale}.mdx`),
        );
        expect(inTax || inTaxLegal, `Missing localized tax guide: ${slug}.${locale}.mdx`).toBe(true);
      }
    },
  );

  it("registers /fr/services/tax and /ru/services/tax in sitemap-core (5-way) and R19 routePolicy", () => {
    const byUrl = new Map(buildCoreSitemapEntries().map((e) => [e.url, e]));
    expect(byUrl.get("https://balizero.com/fr/services/tax")?.alternates?.languages).toEqual(EXPECTED_5WAY_TAX);
    expect(byUrl.get("https://balizero.com/ru/services/tax")?.alternates?.languages).toEqual(EXPECTED_5WAY_TAX);
    expect(byUrl.get("https://balizero.com/services/tax")?.alternates?.languages).toEqual(EXPECTED_5WAY_TAX);
    expect(isR19Route("/fr/services/tax")).toBe(true);
    expect(isR19Route("/ru/services/tax")).toBe(true);
  });
});
