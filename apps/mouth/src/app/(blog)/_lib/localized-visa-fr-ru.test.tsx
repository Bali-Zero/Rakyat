import fs from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import FrenchVisaServicePage, {
  metadata as frMetadata,
} from "@/app/(blog)/fr/services/visa/page";
import FrenchHomePage from "@/app/(blog)/fr/page";
import FrenchCompanyServicePage from "@/app/(blog)/fr/services/company/page";
import { generateMetadata as enServiceMetadata } from "@/app/(blog)/services/[slug]/page";
import { buildCoreSitemapEntries } from "@/lib/seo/sitemap-data";
import { isR19Route } from "@/components/r19/routePolicy";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { LIVE_VISA_SKUS } from "@/app/(blog)/_lib/localized-visa-service";

const ARTICLES_ROOT = path.resolve(
  __dirname,
  "../../../content/articles/immigration",
);

describe("native French Visa & KITAS money page (/fr/services/visa — Unit 63A)", () => {
  it("emits exact self-canonical, 4-way reciprocal hreflang, 1200x630 OG image, evergreen <=60ch single-brand title, and omits twitter.images", async () => {
    const enMeta = await enServiceMetadata({
      params: Promise.resolve({ slug: "visa" }),
    });
    const expectedLangs = {
      en: "https://balizero.com/services/visa",
      it: "https://balizero.com/it/services/visa",
      id: "https://balizero.com/id/services/visa",
      fr: "https://balizero.com/fr/services/visa",
      "x-default": "https://balizero.com/services/visa",
    };

    expect(enMeta.alternates?.languages).toEqual(expectedLangs);
    expect(frMetadata.alternates?.canonical).toBe(
      "https://balizero.com/fr/services/visa",
    );
    expect(frMetadata.alternates?.languages).toEqual(expectedLangs);

    const titleObj = frMetadata.title as { absolute?: string } | undefined;
    expect(typeof titleObj?.absolute).toBe("string");
    expect(titleObj!.absolute!.length).toBeLessThanOrEqual(60);
    expect(titleObj!.absolute!.match(/Bali Zero/g)?.length).toBe(1);
    expect(titleObj!.absolute).not.toContain("2026");
    expect(String(frMetadata.description ?? "").length).toBeLessThanOrEqual(
      155,
    );
    expect(frMetadata.twitter).not.toHaveProperty("images");

    const imgs = frMetadata.openGraph?.images;
    expect(Array.isArray(imgs)).toBe(true);
    const first = (
      imgs as Array<{ url: string; width?: number; height?: number }>
    )[0];
    expect(first?.url).toBe("/static/og-image.jpg");
    expect(first?.width).toBe(1200);
    expect(first?.height).toBe(630);
  });

  it("renders all 6 live snapshot prices, 3-tier E31 statutory framework, UU 27/2026 RPTKA accuracy, zero staff PII, and verbatim JSON-LD", () => {
    const html = renderToStaticMarkup(<FrenchVisaServicePage />);

    expect(html).toContain('lang="fr"');
    expect(html).toContain('href="/team"');
    expect(html).toContain("evisa.imigrasi.go.id");
    expect(html).not.toContain("molina.imigrasi.go.id");
    expect(html).not.toContain("GovernmentService");
    expect(html).not.toContain("PP 34/2021");

    // 3-tier E31 statutory distinction (residence vs employment authorization)
    expect(html).toContain("E31A");
    expect(html).toContain("UU 6/2011 art. 61");
    expect(html).toContain("UU 27/2026 art. 62(4)");
    expect(html).toContain("E31C");
    expect(html).toContain("UU 27/2026 art. 63");
    expect(html).toContain("E31B");
    expect(html).toContain("E31E");

    for (const sku of LIVE_VISA_SKUS) {
      const price = getExactSnapshotPrice(sku.category, sku.key);
      expect(price).toBeTruthy();
      expect(html).toContain(price!);
    }

    const expectedGuideSlugs = [
      "e28a-investor-kitas-guide",
      "e33g-remote-worker-visa-guide",
      "e23-employee-kitas-guide",
      "kitas-extension-renewal-guide",
      "tourist-visa-extension-indonesia-guide",
    ];
    for (const slug of expectedGuideSlugs) {
      expect(html).toContain(`href="/fr/visas/${slug}"`);
      expect(
        fs.existsSync(path.join(ARTICLES_ROOT, `${slug}.fr.mdx`)),
        `Missing French visa guide ${slug}.fr.mdx`,
      ).toBe(true);
    }

    const ldMatches = [
      ...html.matchAll(
        /<script\b[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g,
      ),
    ];
    const parsed = ldMatches.map((m) => JSON.parse(m[1]));
    const service = parsed.find((n) => n["@type"] === "Service");
    const faq = parsed.find((n) => n["@type"] === "FAQPage");
    const crumbs = parsed.find((n) => n["@type"] === "BreadcrumbList");

    expect(service?.url).toBe("https://balizero.com/fr/services/visa");
    expect(service?.inLanguage).toBe("fr");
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

  it("registers /fr/services/visa in sitemap-core, R19 routePolicy, /fr home hub, and /fr/services/company", () => {
    const entries = buildCoreSitemapEntries();
    const byUrl = new Map(entries.map((e) => [e.url, e]));
    expect(
      byUrl.get("https://balizero.com/fr/services/visa")?.alternates?.languages
        ?.en,
    ).toBe("https://balizero.com/services/visa");
    expect(
      byUrl.get("https://balizero.com/services/visa")?.alternates?.languages
        ?.fr,
    ).toBe("https://balizero.com/fr/services/visa");
    expect(isR19Route("/fr/services/visa")).toBe(true);

    const frHomeHtml = renderToStaticMarkup(<FrenchHomePage />);
    expect(frHomeHtml).toContain('href="/fr/services/visa"');

    const frCompanyHtml = renderToStaticMarkup(<FrenchCompanyServicePage />);
    expect(frCompanyHtml).toContain('href="/fr/services/visa"');
  });
});
