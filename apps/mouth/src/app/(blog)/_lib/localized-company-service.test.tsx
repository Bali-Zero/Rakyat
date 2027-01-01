import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { isR19Route } from "@/components/r19/routePolicy";
import { getKbliCtaPrices } from "@/lib/bali-zero-prices";
import { extractJsonLdBlocks } from "@/lib/seo/ssr-html-contract";
import { generateMetadata as generateEnServiceMeta } from "../services/[slug]/page";
import ItalianCompanyServicePage, { metadata as itMeta } from "../it/services/company/page";
import IndonesianCompanyServicePage, { metadata as idMeta } from "../id/services/company/page";
import { COMPANY_SERVICE_ALTERNATES } from "./localized-company-service";

describe("Localized PT PMA commercial service pages (/it/services/company & /id/services/company)", () => {
  it("resolves both routes in R19 presentation and exports 3-way reciprocal hreflang with /services/company", async () => {
    expect(isR19Route("/it/services/company")).toBe(true);
    expect(isR19Route("/id/services/company")).toBe(true);

    const enMeta = await generateEnServiceMeta({ params: Promise.resolve({ slug: "company" }) });
    expect(enMeta.alternates?.languages).toEqual(COMPANY_SERVICE_ALTERNATES);
    expect(itMeta.alternates?.canonical).toBe("https://balizero.com/it/services/company");
    expect(itMeta.alternates?.languages).toEqual(COMPANY_SERVICE_ALTERNATES);
    expect(idMeta.alternates?.canonical).toBe("https://balizero.com/id/services/company");
    expect(idMeta.alternates?.languages).toEqual(COMPANY_SERVICE_ALTERNATES);

    for (const meta of [itMeta, idMeta]) {
      const titleObj = meta.title as { absolute?: string } | undefined;
      expect(typeof titleObj?.absolute).toBe("string");
      expect(titleObj!.absolute!.length).toBeLessThanOrEqual(60);
      expect(titleObj!.absolute).not.toContain("2026");
      expect(titleObj!.absolute!.match(/Bali Zero/g)?.length).toBe(1);
      expect(String(meta.description ?? "").length).toBeLessThanOrEqual(155);
      expect(meta.openGraph?.siteName).toBe("Bali Zero");
      const tw = meta.twitter as { card?: string; site?: string; creator?: string; images?: unknown } | undefined;
      expect(tw?.card).toBe("summary_large_image");
      expect(tw?.site).toBe("@balizero");
      expect(tw?.creator).toBe("@balizero");
      expect(tw?.images).toBeUndefined();
    }
  });

  it.each([
    ["it", () => <ItalianCompanyServicePage />, "https://balizero.com/it/services/company"],
    ["id", () => <IndonesianCompanyServicePage />, "https://balizero.com/id/services/company"],
  ])("/%s/services/company renders live PricingTool fees, comparison table, leads, and verbatim Service/Breadcrumb/FAQPage JSON-LD", (locale, renderFn, url) => {
    const html = renderToStaticMarkup(renderFn());
    const prices = getKbliCtaPrices();
    expect(html.match(/<h1\b/g)?.length).toBe(1);
    expect(html).toContain(`lang="${locale}"`);
    expect(html).toContain('scope="col"');
    expect(html).toContain('scope="row"');
    expect(html).toContain("Adit");
    expect(html).toContain("Dian Purnomo");
    expect(html).toContain(`href="/${locale}/kbli"`);
    expect(html).toContain(`href="/${locale}/services/visa"`);
    expect(html).toContain(`href="/${locale}/services/tax"`);
    expect(html).toContain('href="/business/pt-pma-cost-calculator"');
    expect(html).toContain('href="/kbli/2020-to-2025"');
    expect(html).toContain("SK Kementerian Hukum");
    expect(html).not.toContain("Kemenkumham");
    if (prices.ptPma) expect(html).toContain(prices.ptPma);

    const blocks = extractJsonLdBlocks(html);
    const service = blocks.find((b) => (b as Record<string, unknown>)["@type"] === "Service") as { url?: string } | undefined;
    expect(service?.url).toBe(url);
    expect(blocks.some((b) => (b as Record<string, unknown>)["@type"] === "BreadcrumbList")).toBe(true);
    const faq = blocks.find((b) => (b as Record<string, unknown>)["@type"] === "FAQPage") as
      | { mainEntity?: Array<{ name?: string; acceptedAnswer?: { text?: string } }> }
      | undefined;
    expect(faq?.mainEntity?.length).toBe(4);
    const visibleHtml = html
      .replace(/<script\b[^>]*type="application\/ld\+json"[^>]*>[\s\S]*?<\/script>/g, "")
      .replace(/&#x27;/g, "'");
    for (const q of faq?.mainEntity ?? []) {
      expect(visibleHtml).toContain(q.name ?? "");
      expect(visibleHtml).toContain(q.acceptedAnswer?.text ?? "");
    }
  });
});
