import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import ItalianTaxServicePage, {
  metadata as itMetadata,
} from "@/app/(blog)/it/services/tax/page";
import IndonesianTaxServicePage, {
  metadata as idMetadata,
} from "@/app/(blog)/id/services/tax/page";
import { generateMetadata as enServiceMetadata } from "@/app/(blog)/services/[slug]/page";
import { buildCoreSitemapEntries } from "@/lib/seo/sitemap-data";
import { isR19Route } from "@/components/r19/routePolicy";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import {
  LIVE_TAX_NPWP_WITHOUT_KITAS_SKU,
  LIVE_TAX_SKUS,
} from "@/app/(blog)/_lib/localized-tax-service";

describe("localized Tax & CoreTax money pages (/it/services/tax & /id/services/tax)", () => {
  it("emits self-canonicals, reciprocal 5-way hreflang with /services/tax, and inherits twitter:image:alt", async () => {
    const enMeta = await enServiceMetadata({ params: Promise.resolve({ slug: "tax" }) });
    const expectedLangs = {
      en: "https://balizero.com/services/tax",
      it: "https://balizero.com/it/services/tax",
      id: "https://balizero.com/id/services/tax",
      fr: "https://balizero.com/fr/services/tax",
      ru: "https://balizero.com/ru/services/tax",
      "x-default": "https://balizero.com/services/tax",
    };

    expect(enMeta.alternates?.languages).toEqual(expectedLangs);
    expect(itMetadata.alternates?.canonical).toBe("https://balizero.com/it/services/tax");
    expect(itMetadata.alternates?.languages).toEqual(expectedLangs);
    expect(idMetadata.alternates?.canonical).toBe("https://balizero.com/id/services/tax");
    expect(idMetadata.alternates?.languages).toEqual(expectedLangs);

    for (const meta of [enMeta, itMetadata, idMetadata]) {
      const titleObj = meta.title as { absolute?: string } | undefined;
      expect(typeof titleObj?.absolute).toBe("string");
      expect(titleObj!.absolute!.length).toBeLessThanOrEqual(60);
      expect(titleObj!.absolute!).not.toContain("2026");
      expect(titleObj!.absolute!.match(/Bali Zero/g)?.length).toBe(1);
      expect(String(meta.description ?? "").length).toBeLessThanOrEqual(155);
    }
    expect(itMetadata.twitter).not.toHaveProperty("images");
    expect(idMetadata.twitter).not.toHaveProperty("images");
    expect(itMetadata.openGraph?.images).toBeTruthy();
    expect(idMetadata.openGraph?.images).toBeTruthy();
  });

  it.each([
    ["it", ItalianTaxServicePage, "https://balizero.com/it/services/tax"],
    ["id", IndonesianTaxServicePage, "https://balizero.com/id/services/tax"],
  ] as const)("/%s/services/tax renders live PricingTool fees, comparison table, leads, and verbatim Service/Breadcrumb/FAQPage JSON-LD", (locale, PageComponent, url) => {
    const html = renderToStaticMarkup(<PageComponent />);

    expect(html).toContain(`lang="${locale}"`);
    expect(html).toContain('href="/team"');
    expect(html).toContain('href="/taxes/183-day-calculator"');
    expect(html).toContain("PER-23/PJ/2025");
    expect(html).toContain("PER-3/PJ/2026");
    expect(html).toContain("PMK 112/2025");
    expect(html).toContain("SKD SPDN");
    expect(html).toContain("SKD WPDN");
    expect(html).toContain(locale === "it" ? "(con KITAS)" : "(dengan KITAS)");
    expect(html).toContain(locale === "it" ? "3 mesi" : "3 bulan");
    expect(html).toContain(locale === "it" ? "4 mesi" : "4 bulan");
    const withoutKitasPrice = getExactSnapshotPrice(
      LIVE_TAX_NPWP_WITHOUT_KITAS_SKU.category,
      LIVE_TAX_NPWP_WITHOUT_KITAS_SKU.key,
    );
    expect(withoutKitasPrice).toBeTruthy();
    expect(html).toContain(withoutKitasPrice!);
    expect(html).not.toContain("GovernmentService");
    for (const sku of LIVE_TAX_SKUS) {
      const price = getExactSnapshotPrice(sku.category, sku.key);
      expect(price).toBeTruthy();
      expect(html).toContain(price!);
    }

    const ldMatches = [...html.matchAll(/<script\b[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g)];
    const parsed = ldMatches.map((m) => JSON.parse(m[1]));
    const service = parsed.find((n) => n["@type"] === "Service");
    const faq = parsed.find((n) => n["@type"] === "FAQPage");
    const crumbs = parsed.find((n) => n["@type"] === "BreadcrumbList");

    expect(service?.url).toBe(url);
    expect(service?.inLanguage).toBe(locale);
    expect(crumbs?.itemListElement?.length).toBe(2);
    const visibleHtml = html
      .replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, "")
      .replace(/&#x27;/g, "'")
      .replace(/&amp;/g, "&")
      .replace(/&quot;/g, '"');
    expect(faq?.mainEntity?.length).toBe(4);
    for (const q of faq.mainEntity) {
      expect(visibleHtml).toContain(q.name);
      expect(visibleHtml).toContain(q.acceptedAnswer.text);
    }
  });

  it("includes both localized tax money pages in sitemap-core and R19 routePolicy", () => {
    const entries = buildCoreSitemapEntries();
    const byUrl = new Map(entries.map((e) => [e.url, e]));
    expect(byUrl.get("https://balizero.com/it/services/tax")?.alternates?.languages?.en).toBe("https://balizero.com/services/tax");
    expect(byUrl.get("https://balizero.com/id/services/tax")?.alternates?.languages?.it).toBe("https://balizero.com/it/services/tax");
    expect(byUrl.get("https://balizero.com/services/tax")?.alternates?.languages?.id).toBe("https://balizero.com/id/services/tax");
    expect(isR19Route("/it/services/tax")).toBe(true);
    expect(isR19Route("/id/services/tax")).toBe(true);
  });
});
