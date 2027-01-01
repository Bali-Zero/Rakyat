import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import ItalianVisaServicePage, {
  metadata as itMetadata,
} from "@/app/(blog)/it/services/visa/page";
import IndonesianVisaServicePage, {
  metadata as idMetadata,
} from "@/app/(blog)/id/services/visa/page";
import { generateMetadata as enServiceMetadata } from "@/app/(blog)/services/[slug]/page";
import { buildCoreSitemapEntries } from "@/lib/seo/sitemap-data";
import { isR19Route } from "@/components/r19/routePolicy";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { LIVE_VISA_SKUS } from "@/app/(blog)/_lib/localized-visa-service";

describe("localized Visa & KITAS money pages (/it/services/visa & /id/services/visa)", () => {
  it("emits self-canonicals, reciprocal 3-way hreflang with /services/visa, accurate 1200x630 OG image metadata, and omits twitter.images", async () => {
    const enMeta = await enServiceMetadata({ params: Promise.resolve({ slug: "visa" }) });
    const expectedLangs = {
      en: "https://balizero.com/services/visa",
      it: "https://balizero.com/it/services/visa",
      id: "https://balizero.com/id/services/visa",
      fr: "https://balizero.com/fr/services/visa",
      ru: "https://balizero.com/ru/services/visa",
      "x-default": "https://balizero.com/services/visa",
    };

    expect(enMeta.alternates?.languages).toEqual(expectedLangs);
    expect(itMetadata.alternates?.canonical).toBe("https://balizero.com/it/services/visa");
    expect(itMetadata.alternates?.languages).toEqual(expectedLangs);
    expect(idMetadata.alternates?.canonical).toBe("https://balizero.com/id/services/visa");
    expect(idMetadata.alternates?.languages).toEqual(expectedLangs);

    for (const meta of [itMetadata, idMetadata]) {
      const titleObj = meta.title as { absolute?: string } | undefined;
      expect(typeof titleObj?.absolute).toBe("string");
      expect(titleObj!.absolute!.length).toBeLessThanOrEqual(60);
      expect(titleObj!.absolute!.match(/Bali Zero/g)?.length).toBe(1);
      expect(String(meta.description ?? "").length).toBeLessThanOrEqual(155);
    }
    expect(itMetadata.twitter).not.toHaveProperty("images");
    expect(idMetadata.twitter).not.toHaveProperty("images");
    for (const meta of [itMetadata, idMetadata]) {
      const imgs = meta.openGraph?.images;
      expect(Array.isArray(imgs)).toBe(true);
      const first = (imgs as Array<{ url: string; width?: number; height?: number }>)[0];
      expect(first?.url).toBe("/static/og-image.jpg");
      expect(first?.width).toBe(1200);
      expect(first?.height).toBe(630);
    }
  });

  it.each([
    ["it", ItalianVisaServicePage, "https://balizero.com/it/services/visa", "Bali Zero Immigration"],
    ["id", IndonesianVisaServicePage, "https://balizero.com/id/services/visa", "Tim Imigrasi"],
  ] as const)("/%s/services/visa renders all 6 live snapshot prices, comparison table, team link without staff PII, and verbatim Service/Breadcrumb/FAQPage JSON-LD", (locale, PageComponent, url, teamLabel) => {
    const html = renderToStaticMarkup(<PageComponent />);

    expect(html).toContain(`lang="${locale}"`);
    expect(html).toContain('href="/team"');
    expect(html).toContain(teamLabel);
    expect(html).toContain("evisa.imigrasi.go.id");
    expect(html).not.toContain("molina.imigrasi.go.id");
    expect(html).not.toContain("GovernmentService");
    for (const sku of LIVE_VISA_SKUS) {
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
    expect(faq?.mainEntity?.length).toBe(4);
    const visibleText = html
      .replace(/<script[\s\S]*?<\/script>/g, "")
      .replace(/&#x27;/g, "'")
      .replace(/&amp;/g, "&")
      .replace(/&quot;/g, '"');
    for (const q of faq.mainEntity) {
      expect(visibleText).toContain(q.name);
      expect(visibleText).toContain(q.acceptedAnswer.text);
    }
  });

  it("includes both localized visa money pages in sitemap-core and R19 routePolicy", () => {
    const entries = buildCoreSitemapEntries();
    const byUrl = new Map(entries.map((e) => [e.url, e]));
    expect(byUrl.get("https://balizero.com/it/services/visa")?.alternates?.languages?.en).toBe("https://balizero.com/services/visa");
    expect(byUrl.get("https://balizero.com/id/services/visa")?.alternates?.languages?.it).toBe("https://balizero.com/it/services/visa");
    expect(byUrl.get("https://balizero.com/services/visa")?.alternates?.languages?.id).toBe("https://balizero.com/id/services/visa");
    expect(isR19Route("/it/services/visa")).toBe(true);
    expect(isR19Route("/id/services/visa")).toBe(true);
  });
});
