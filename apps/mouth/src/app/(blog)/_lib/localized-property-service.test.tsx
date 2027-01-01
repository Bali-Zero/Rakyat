import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import ItalianPropertyServicePage, {
  metadata as itMetadata,
} from "@/app/(blog)/it/services/property/page";
import FrenchPropertyServicePage, {
  metadata as frMetadata,
} from "@/app/(blog)/fr/services/property/page";
import { generateMetadata as enServiceMetadata } from "@/app/(blog)/services/[slug]/page";
import { buildCoreSitemapEntries } from "@/lib/seo/sitemap-data";
import { isR19Route } from "@/components/r19/routePolicy";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";

describe("localized Property Due Diligence money pages (/it/services/property & /fr/services/property)", () => {
  it("emits self-canonicals, reciprocal 5-way hreflang with /services/property, and inherits twitter:image:alt", async () => {
    const enMeta = await enServiceMetadata({ params: Promise.resolve({ slug: "property" }) });
    const expectedLangs = {
      en: "https://balizero.com/services/property",
      it: "https://balizero.com/it/services/property",
      fr: "https://balizero.com/fr/services/property",
      id: "https://balizero.com/id/services/property",
      ru: "https://balizero.com/ru/services/property",
      "x-default": "https://balizero.com/services/property",
    };

    expect(enMeta.alternates?.languages).toEqual(expectedLangs);
    expect(itMetadata.alternates?.canonical).toBe("https://balizero.com/it/services/property");
    expect(itMetadata.alternates?.languages).toEqual(expectedLangs);
    expect(frMetadata.alternates?.canonical).toBe("https://balizero.com/fr/services/property");
    expect(frMetadata.alternates?.languages).toEqual(expectedLangs);

    for (const meta of [enMeta, itMetadata, frMetadata]) {
      const titleObj = meta.title as { absolute?: string } | undefined;
      expect(typeof titleObj?.absolute).toBe("string");
      expect(titleObj!.absolute!.length).toBeLessThanOrEqual(60);
      expect(titleObj!.absolute!).not.toContain("2026");
      expect(titleObj!.absolute!.match(/Bali Zero/g)?.length).toBe(1);
      expect(String(meta.description ?? "").length).toBeLessThanOrEqual(155);
    }
    expect(itMetadata.twitter).not.toHaveProperty("images");
    expect(frMetadata.twitter).not.toHaveProperty("images");
    expect(itMetadata.openGraph?.images).toBeTruthy();
    expect(frMetadata.openGraph?.images).toBeTruthy();
  });

  it.each([
    ["it", ItalianPropertyServicePage, "https://balizero.com/it/services/property"],
    ["fr", FrenchPropertyServicePage, "https://balizero.com/fr/services/property"],
  ] as const)("/%s/services/property renders live PricingTool fees, comparison table, leads, and verbatim Service/Breadcrumb/FAQPage JSON-LD", (locale, PageComponent, url) => {
    const html = renderToStaticMarkup(<PageComponent />);
    const pmaPrice = getExactSnapshotPrice("company_services", "New Company (PT PMA)");
    const slsPrice = getExactSnapshotPrice("company_services", "SLS — Villa & Boutique Accommodation");

    expect(html).toContain(`lang="${locale}"`);
    expect(html).toContain('href="/team"');
    expect(html).toContain('href="/property/due-diligence-checklist"');
    expect(html).toContain("UU 5/1960");
    expect(html).toContain("UU 41/2009");
    expect(html).toContain("PP 18/2021");
    expect(html).toContain("37(2)");
    expect(html).toContain("52(3)");
    expect(html).toContain("Perda Bali 4/2026");
    if (locale === "it") {
      expect(html).toContain("Legge Agraria UU 5/1960");
      expect(html).not.toContain("regolamento fondiario");
    }
    expect(html).not.toContain("GovernmentService");
    expect(html).not.toContain("droit des investissements indonésien");
    expect(html).not.toContain("vietato da Perda Bali 4/2026");
    expect(html).not.toContain("interdit par Perda Bali 4/2026");
    expect(html).not.toContain("interdit par le Perda Bali 4/2026");
    expect(pmaPrice).toBeTruthy();
    expect(html).toContain(pmaPrice!);
    expect(slsPrice).toBeTruthy();
    expect(html).toContain(slsPrice!);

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

  it("includes both localized property money pages in sitemap-core and R19 routePolicy", () => {
    const entries = buildCoreSitemapEntries();
    const byUrl = new Map(entries.map((e) => [e.url, e]));
    expect(byUrl.get("https://balizero.com/it/services/property")?.alternates?.languages?.en).toBe("https://balizero.com/services/property");
    expect(byUrl.get("https://balizero.com/fr/services/property")?.alternates?.languages?.it).toBe("https://balizero.com/it/services/property");
    expect(byUrl.get("https://balizero.com/services/property")?.alternates?.languages?.fr).toBe("https://balizero.com/fr/services/property");
    expect(isR19Route("/it/services/property")).toBe(true);
    expect(isR19Route("/fr/services/property")).toBe(true);
  });
});
