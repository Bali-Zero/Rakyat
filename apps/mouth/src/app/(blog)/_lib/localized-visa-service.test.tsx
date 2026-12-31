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

describe("localized Visa & KITAS money pages (/it/services/visa & /id/services/visa)", () => {
  it("emits self-canonicals, reciprocal 3-way hreflang with /services/visa, and inherits twitter:image:alt", async () => {
    const enMeta = await enServiceMetadata({ params: Promise.resolve({ slug: "visa" }) });
    const expectedLangs = {
      en: "https://balizero.com/services/visa",
      it: "https://balizero.com/it/services/visa",
      id: "https://balizero.com/id/services/visa",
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
    expect(itMetadata.openGraph?.images).toBeTruthy();
    expect(idMetadata.openGraph?.images).toBeTruthy();
  });

  it.each([
    ["it", ItalianVisaServicePage, "https://balizero.com/it/services/visa"],
    ["id", IndonesianVisaServicePage, "https://balizero.com/id/services/visa"],
  ] as const)("/%s/services/visa renders live PricingTool fees, comparison table, leads, and verbatim Service/Breadcrumb/FAQPage JSON-LD", (locale, PageComponent, url) => {
    const html = renderToStaticMarkup(<PageComponent />);
    const c1Price = getExactSnapshotPrice("single_entry_visas", "C1 Tourism");
    const e28aPrice = getExactSnapshotPrice("kitas_permits", "Investor KITAS 2 Years (Offshore)");

    expect(html).toContain(`lang="${locale}"`);
    expect(html).toContain("Zainal Abidin");
    expect(html).toContain("Dian Purnomo");
    expect(html).toContain("evisa.imigrasi.go.id");
    expect(html).not.toContain("molina.imigrasi.go.id");
    expect(html).not.toContain("GovernmentService");
    if (c1Price) expect(html).toContain(c1Price);
    if (e28aPrice) expect(html).toContain(e28aPrice);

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
