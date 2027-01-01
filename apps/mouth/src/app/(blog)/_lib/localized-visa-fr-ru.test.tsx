import fs from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import FrenchVisaServicePage, {
  metadata as frMetadata,
} from "@/app/(blog)/fr/services/visa/page";
import RussianVisaServicePage, {
  metadata as ruMetadata,
} from "@/app/(blog)/ru/services/visa/page";
import FrenchHomePage from "@/app/(blog)/fr/page";
import RussianHomePage from "@/app/(blog)/ru/page";
import FrenchCompanyServicePage from "@/app/(blog)/fr/services/company/page";
import RussianCompanyServicePage from "@/app/(blog)/ru/services/company/page";
import { generateMetadata as enServiceMetadata } from "@/app/(blog)/services/[slug]/page";
import { buildCoreSitemapEntries } from "@/lib/seo/sitemap-data";
import { isR19Route } from "@/components/r19/routePolicy";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { LIVE_VISA_SKUS } from "@/app/(blog)/_lib/localized-visa-service";

const ARTICLES_ROOT = path.resolve(
  __dirname,
  "../../../content/articles/immigration",
);

describe("native French & Russian Visa & KITAS money pages (/fr/services/visa & /ru/services/visa — Units 63A & 63B)", () => {
  it("emits exact self-canonicals, 5-way reciprocal hreflang, 1200x630 OG image, evergreen <=60ch single-brand titles, and omits twitter.images", async () => {
    const enMeta = await enServiceMetadata({
      params: Promise.resolve({ slug: "visa" }),
    });
    const expectedLangs = {
      en: "https://balizero.com/services/visa",
      it: "https://balizero.com/it/services/visa",
      id: "https://balizero.com/id/services/visa",
      fr: "https://balizero.com/fr/services/visa",
      ru: "https://balizero.com/ru/services/visa",
      "x-default": "https://balizero.com/services/visa",
    };

    expect(enMeta.alternates?.languages).toEqual(expectedLangs);
    expect(frMetadata.alternates?.canonical).toBe(
      "https://balizero.com/fr/services/visa",
    );
    expect(frMetadata.alternates?.languages).toEqual(expectedLangs);
    expect(ruMetadata.alternates?.canonical).toBe(
      "https://balizero.com/ru/services/visa",
    );
    expect(ruMetadata.alternates?.languages).toEqual(expectedLangs);

    for (const meta of [frMetadata, ruMetadata]) {
      const titleObj = meta.title as { absolute?: string } | undefined;
      expect(typeof titleObj?.absolute).toBe("string");
      expect(titleObj!.absolute!.length).toBeLessThanOrEqual(60);
      expect(titleObj!.absolute!.match(/Bali Zero/g)?.length).toBe(1);
      expect(titleObj!.absolute).not.toContain("2026");
      expect(String(meta.description ?? "").length).toBeLessThanOrEqual(155);
      expect(meta.twitter).not.toHaveProperty("images");

      const imgs = meta.openGraph?.images;
      expect(Array.isArray(imgs)).toBe(true);
      const first = (
        imgs as Array<{ url: string; width?: number; height?: number }>
      )[0];
      expect(first?.url).toBe("/static/og-image.jpg");
      expect(first?.width).toBe(1200);
      expect(first?.height).toBe(630);
    }
  });

  it.each([
    [
      "fr",
      FrenchVisaServicePage,
      "https://balizero.com/fr/services/visa",
      "UU 6/2011 art. 61",
      "art. 52(f)",
      "UU 27/2026 art. 62(4)",
      "UU 27/2026 art. 63",
    ],
    [
      "ru",
      RussianVisaServicePage,
      "https://balizero.com/ru/services/visa",
      "UU 6/2011 ст. 61",
      "ст. 52(f)",
      "UU 27/2026 ст. 62(4)",
      "UU 27/2026 ст. 63",
    ],
  ] as const)(
    "/%s/services/visa renders all 6 live snapshot prices, 3-tier E31 statutory framework (incl. E31D & art. 52(f)/61 separation), UU 27/2026 RPTKA accuracy, zero staff PII, and verbatim JSON-LD",
    (locale, PageComponent, url, art61Cite, art52fCite, art62Cite, art63Cite) => {
      const html = renderToStaticMarkup(<PageComponent />);

      expect(html).toContain(`lang="${locale}"`);
      expect(html).toContain('href="/team"');
      expect(html).toContain("evisa.imigrasi.go.id");
      expect(html).not.toContain("molina.imigrasi.go.id");
      expect(html).not.toContain("GovernmentService");
      expect(html).not.toContain("PP 34/2021");

      // 3-tier E31 statutory distinction (residence vs employment authorization)
      expect(html).toContain("E31A");
      expect(html).toContain(art61Cite);
      expect(html).toContain(art62Cite);
      expect(html).toContain("E31C");
      expect(html).toContain("E31D");
      expect(html).toContain(art52fCite);
      expect(html).toContain(art63Cite);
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
        expect(html).toContain(`href="/${locale}/visas/${slug}"`);
        expect(
          fs.existsSync(path.join(ARTICLES_ROOT, `${slug}.${locale}.mdx`)),
          `Missing ${locale} visa guide ${slug}.${locale}.mdx`,
        ).toBe(true);
      }
      expect(html).toContain(`href="/${locale}/services/company"`);
      expect(html).toContain(`href="/${locale}/services/tax"`);

      const ldMatches = [
        ...html.matchAll(
          /<script\b[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g,
        ),
      ];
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

      // Scoped assertions on Tier 2 card and FAQ #3: preserve E31C/E31D art. 52(f)+61
      // while scoping UU 27/2026 art. 63 specifically to E31C (not auto-extending to E31D).
      const doc = new DOMParser().parseFromString(html, "text/html");
      const e31Cards = Array.from(
        doc.querySelectorAll('section[aria-labelledby="e31-heading"] > div > div'),
      );
      expect(e31Cards).toHaveLength(3);
      const tier2Text = e31Cards[1]?.textContent ?? "";
      const faq3Text: string = faq.mainEntity[2]?.acceptedAnswer?.text ?? "";
      for (const block of [tier2Text, faq3Text]) {
        expect(block).toContain("E31C");
        expect(block).toContain("E31D");
        expect(block).toContain(art52fCite);
        expect(block).toMatch(locale === "fr" ? /art(?:icle|\.)\s*61/ : /ст\.\s*61/);
        expect(block).toContain(art63Cite);
        expect(block).toContain(
          locale === "fr"
            ? "mariage légal WNA–WNI (E31C)"
            : "брака WNA–WNI (E31C)",
        );
      }
      if (locale === "fr") {
        expect(tier2Text).toContain("E31D seul n'ouvre pas automatiquement l'article 63");
        expect(faq3Text).toContain("E31D seul n'ouvre pas automatiquement l'art. 63");
        expect(tier2Text).toContain("autorisation de travail distincte");
        expect(faq3Text).toContain("autorisation de travail distincte");
      } else {
        expect(tier2Text).toContain("статус E31D не даёт автоматического права на ст. 63");
        expect(faq3Text).toContain("статус E31D автоматически ст. 63 не открывает");
        expect(tier2Text).toContain("проверки правовых оснований или отдельного разрешения на работу");
        expect(faq3Text).toContain("проверки оснований или отдельного разрешения на работу");
      }
    },
  );

  it("registers /fr/services/visa and /ru/services/visa in sitemap-core, R19 routePolicy, /fr & /ru home hubs, and company pages", () => {
    const entries = buildCoreSitemapEntries();
    const byUrl = new Map(entries.map((e) => [e.url, e]));
    expect(
      byUrl.get("https://balizero.com/fr/services/visa")?.alternates?.languages
        ?.ru,
    ).toBe("https://balizero.com/ru/services/visa");
    expect(
      byUrl.get("https://balizero.com/ru/services/visa")?.alternates?.languages
        ?.en,
    ).toBe("https://balizero.com/services/visa");
    expect(
      byUrl.get("https://balizero.com/services/visa")?.alternates?.languages
        ?.ru,
    ).toBe("https://balizero.com/ru/services/visa");
    expect(isR19Route("/fr/services/visa")).toBe(true);
    expect(isR19Route("/ru/services/visa")).toBe(true);

    const frHomeHtml = renderToStaticMarkup(<FrenchHomePage />);
    expect(frHomeHtml).toContain('href="/fr/services/visa"');
    const ruHomeHtml = renderToStaticMarkup(<RussianHomePage />);
    expect(ruHomeHtml).toContain('href="/ru/services/visa"');

    const frCompanyHtml = renderToStaticMarkup(<FrenchCompanyServicePage />);
    expect(frCompanyHtml).toContain('href="/fr/services/visa"');
    const ruCompanyHtml = renderToStaticMarkup(<RussianCompanyServicePage />);
    expect(ruCompanyHtml).toContain('href="/ru/services/visa"');
  });
});
