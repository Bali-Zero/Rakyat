import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { render, cleanup } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { isR19Route } from "@/components/r19/routePolicy";
import { I18nProvider } from "@/i18n";
import { LANG_OWNER_ATTR, LANG_OWNER_CONTENT } from "@/i18n/content-locale";
import { OFFERED_LOCALES } from "@/i18n/types";
import {
  getArticleByLocale,
  getIndexableArticleLocales,
} from "@/lib/blog/articles";
import * as idPage from "../id/page";
import * as itPage from "../it/page";
import * as ruPage from "../ru/page";
import * as frPage from "../fr/page";
import * as homePage from "../../(marketing)/page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/",
}));
vi.mock("@/lib/blog/articles", async (original) => {
  const mod = await original<typeof import("@/lib/blog/articles")>();
  return {
    ...mod,
    getAllArticles: vi.fn(async () => ({ articles: [], total: 0 })),
    getNoIndexSlugs: vi.fn(async () => new Set<string>()),
    getIndexableArticleLocaleInventory: vi.fn(async () => new Map()),
  };
});
vi.mock("@/lib/kbli-data.server", () => ({
  getAllCodes: vi.fn(() => []),
  getSections: vi.fn(() => []),
}));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));
vi.mock("@/components/blog", () => ({
  CategoryBadge: () => null,
  TableOfContents: () => null,
  FloatingToc: () => null,
  ReadingProgress: () => null,
  ArticleCard: () => null,
  NewsletterSidebar: () => null,
  ArticleEngagement: () => null,
}));
vi.mock("@/components/lead/WhatsAppLeadButton", () => ({
  WhatsAppLeadButton: () => null,
}));
vi.mock("@/lib/api", () => ({ api: { blog: { getArticle: vi.fn() } } }));

const THIS_DIR = path.dirname(fileURLToPath(import.meta.url));
const MOUTH_ROOT = path.resolve(THIS_DIR, "../../../..");
const ORIGIN = "https://balizero.com";

const EXPECTED_HOME_LANGUAGES = {
  en: ORIGIN,
  id: `${ORIGIN}/id`,
  it: `${ORIGIN}/it`,
  ru: `${ORIGIN}/ru`,
  fr: `${ORIGIN}/fr`,
  "x-default": ORIGIN,
};

const HUB_MODULES = {
  id: idPage,
  it: itPage,
  ru: ruPage,
  fr: frPage,
} as const;

const LOCALE_HUBS = ["id", "it", "ru", "fr"] as const;

afterEach(() => {
  cleanup();
  localStorage.clear();
  document.documentElement.removeAttribute(LANG_OWNER_ATTR);
  document.documentElement.lang = "en";
});

describe("localized home hubs (/id, /it, /ru, /fr)", () => {
  it.each(LOCALE_HUBS)(
    "/%s exports static self-canonical, reciprocal hreflang, indexable guides via production resolver, and native hub markup",
    async (locale) => {
      const mod = HUB_MODULES[locale];
      const meta = mod.metadata;
      expect(meta?.alternates?.canonical).toBe(`${ORIGIN}/${locale}`);
      expect(meta?.alternates?.languages).toEqual(EXPECTED_HOME_LANGUAGES);
      const titleObj = meta?.title as { absolute?: string } | string | undefined;
      const titleText =
        typeof titleObj === "string" ? titleObj : (titleObj?.absolute ?? "");
      expect(titleText.length).toBeLessThanOrEqual(60);
      expect(String(meta?.description ?? "").length).toBeLessThanOrEqual(155);

      const html = renderToString(mod.default());
      const doc = new DOMParser().parseFromString(html, "text/html");
      const h1s = doc.querySelectorAll("h1");
      expect(h1s.length).toBe(1);
      expect(h1s[0].textContent?.trim().length).toBeGreaterThan(15);

      const hrefs = Array.from(doc.querySelectorAll("a"), (a) =>
        a.getAttribute("href"),
      );
      expect(hrefs).toContain(`/${locale}/services/visa`);
      expect(hrefs).toContain(`/${locale}/services/company`);
      expect(hrefs).toContain(`/${locale}/kbli`);
      expect(hrefs).toContain(`/${locale}/services/tax`);
      expect(hrefs).toContain(`/${locale}/services/property`);
      expect(hrefs).toContain("/kbli/foreign-ownership-index");
      expect(hrefs).toContain("/contact");

      const guideLinks = hrefs.filter(
        (h): h is string =>
          typeof h === "string" &&
          h.startsWith(`/${locale}/`) &&
          !h.startsWith(`/${locale}/services/`) &&
          h.split("/").filter(Boolean).length === 3,
      );
      expect(guideLinks.length).toBeGreaterThanOrEqual(8);
      for (const href of guideLinks) {
        const [, category, slug] = href.split("/").filter(Boolean);
        const indexableLocales = await getIndexableArticleLocales(
          category,
          slug,
        );
        expect(
          indexableLocales,
          `guide ${href} is not indexable in ${locale} (base or locale noIndex/draft)`,
        ).toContain(locale);

        const article = await getArticleByLocale(category, slug, locale);
        expect(
          article,
          `production resolver returned null for ${href}`,
        ).not.toBeNull();
        expect(
          article?.noIndex,
          `guide ${href} resolved with noIndex=true`,
        ).not.toBe(true);
        expect(article?.category, `guide ${href} category mismatch`).toBe(
          category,
        );
      }

      const scripts = Array.from(
        doc.querySelectorAll('script[type="application/ld+json"]'),
        (s) => s.textContent ?? "",
      );
      expect(scripts.some((s) => s.includes(`"inLanguage":"${locale}"`))).toBe(
        true,
      );
      expect(scripts.some((s) => s.includes('"@type":"BreadcrumbList"'))).toBe(
        true,
      );

      expect(html).not.toMatch(/PT\s+Bali\s+Zero\s+(?:Indonesia|Investama)/i);
      expect(html).not.toMatch(/hello@balizero\.com/i);
    },
  );

  it.each(LOCALE_HUBS)(
    "leaving /%s hub for an English page under persistent I18nProvider restores <html lang='en'>",
    (locale) => {
      const mod = HUB_MODULES[locale];
      const { rerender } = render(<I18nProvider>{mod.default()}</I18nProvider>);

      expect(document.documentElement.lang).toBe(locale);
      expect(document.documentElement.getAttribute(LANG_OWNER_ATTR)).toBe(
        LANG_OWNER_CONTENT,
      );

      rerender(
        <I18nProvider>
          <main>English Services</main>
        </I18nProvider>,
      );

      expect(document.documentElement.getAttribute(LANG_OWNER_ATTR)).toBeNull();
      expect(document.documentElement.lang).toBe("en");
    },
  );

  it("homepage (/) declares reciprocal hreflang to /id, /it, /ru, /fr and root layout drops bogus id-ID->/", () => {
    expect(homePage.metadata.alternates?.canonical).toBe(ORIGIN);
    expect(homePage.metadata.alternates?.languages).toEqual(
      EXPECTED_HOME_LANGUAGES,
    );

    const rootLayoutSrc = fs.readFileSync(
      path.join(MOUTH_ROOT, "src/app/layout.tsx"),
      "utf8",
    );
    expect(rootLayoutSrc).not.toContain('"id-ID": appUrl');
  });

  it("R19 routePolicy includes /id, /it, /ru, /fr", () => {
    for (const locale of LOCALE_HUBS) {
      expect(isR19Route(`/${locale}`)).toBe(true);
    }
  });

  it("homepage footer links only offered locale hubs (/id, /it) and keeps FR/RU pickers off", async () => {
    expect(OFFERED_LOCALES).toEqual(["en", "id", "it"]);
    const { Footer } = await import("@/components/r19/home/Footer");
    const html = renderToString(<Footer />);
    const doc = new DOMParser().parseFromString(html, "text/html");
    const hrefs = Array.from(doc.querySelectorAll("a"), (a) =>
      a.getAttribute("href"),
    );
    expect(hrefs).toContain("/id");
    expect(hrefs).toContain("/it");
    expect(hrefs).not.toContain("/ru");
    expect(hrefs).not.toContain("/fr");
  });

  it("translated articles link back to their language home hub (id/it/ru/fr)", async () => {
    const { renderArticlePage } =
      await import("../[category]/[slug]/article-route");
    for (const locale of LOCALE_HUBS) {
      const el = await renderArticlePage({
        category: "visas",
        slug: "e33g-remote-worker-visa-guide",
        lang: locale,
        explicitPathLocale: true,
      });
      const html = renderToString(el);
      const doc = new DOMParser().parseFromString(html, "text/html");
      const navLinks = Array.from(
        doc.querySelectorAll('nav[aria-label="Article languages"] a'),
        (a) => a.getAttribute("href"),
      );
      expect(navLinks).toContain(`/${locale}`);
    }
  });

  it("sitemap includes /id, /it, /ru, /fr with reciprocal alternates matching /", async () => {
    const sitemapMod = await import("../../sitemap");
    const entries = await sitemapMod.default();
    for (const url of [
      ORIGIN,
      `${ORIGIN}/id`,
      `${ORIGIN}/it`,
      `${ORIGIN}/ru`,
      `${ORIGIN}/fr`,
    ]) {
      const entry = entries.find((e) => e.url === url);
      expect(entry, `missing sitemap entry for ${url}`).toBeDefined();
      expect(entry?.alternates?.languages).toEqual(EXPECTED_HOME_LANGUAGES);
    }
  });

  it.each(LOCALE_HUBS)(
    "/%s renders visible native FAQ matching FAQPage JSON-LD text verbatim (BZ-013 parity)",
    (locale) => {
      const mod = HUB_MODULES[locale];
      const html = renderToString(mod.default());
      const doc = new DOMParser().parseFromString(html, "text/html");

      const questions = Array.from(
        doc.querySelectorAll('[data-locale-hub-faq="true"] [data-faq-question="true"]'),
        (el) => el.textContent?.trim() ?? "",
      );
      const answers = Array.from(
        doc.querySelectorAll('[data-locale-hub-faq="true"] [data-faq-answer="true"]'),
        (el) => el.textContent?.trim() ?? "",
      );
      expect(questions).toHaveLength(4);
      expect(answers).toHaveLength(4);

      const scripts = Array.from(
        doc.querySelectorAll('script[type="application/ld+json"]'),
      ).map((s) => JSON.parse(s.textContent || "{}"));
      const faqSchemas = scripts.filter((s) => s["@type"] === "FAQPage");
      expect(faqSchemas).toHaveLength(1);
      expect(faqSchemas[0].inLanguage).toBe(locale);
      expect(faqSchemas[0].mainEntity).toHaveLength(4);

      faqSchemas[0].mainEntity.forEach(
        (q: { name: string; acceptedAnswer: { text: string } }, i: number) => {
          expect(q.name).toBe(questions[i]);
          expect(q.name).not.toMatch(/\b(?:nel|en)\s+2026\b/i);
          expect(q.acceptedAnswer.text).toBe(answers[i]);
        },
      );

      const faqCtaHrefs = Array.from(
        doc.querySelectorAll('[data-locale-hub-faq="true"] a[href]'),
        (a) => a.getAttribute("href") ?? "",
      );
      expect(faqCtaHrefs).toHaveLength(4);
      for (const href of faqCtaHrefs) {
        expect(href.startsWith(`/${locale}/`)).toBe(true);
      }
    },
  );

  it.each(LOCALE_HUBS)(
    "/%s renders accessible primary-source regulatory comparison table with official .go.id links",
    (locale) => {
      const mod = HUB_MODULES[locale];
      const html = renderToString(mod.default());
      const doc = new DOMParser().parseFromString(html, "text/html");

      const matrix = doc.querySelector('[data-locale-hub-matrix="true"]');
      expect(matrix).not.toBeNull();
      const headers = matrix?.querySelectorAll('thead th[scope="col"]') ?? [];
      expect(headers.length).toBe(4);
      const rows = matrix?.querySelectorAll("tbody tr") ?? [];
      expect(rows.length).toBe(4);
      const rowHeaders = matrix?.querySelectorAll('tbody th[scope="row"]') ?? [];
      expect(rowHeaders.length).toBe(4);

      const matrixText = matrix?.textContent ?? "";
      expect(matrixText).toContain("55203");
      expect(matrixText).toContain("PMK 112/2025");
      expect(matrixText).toContain("UU HPP 7/2021");
      expect(matrixText).toContain("Form DGT");
      expect(matrixText).toContain("SKD SPDN");
      expect(matrixText).toContain("183");
      expect(matrixText).not.toContain("IRES");

      const extHrefs = Array.from(matrix?.querySelectorAll("a[href]") ?? [], (a) =>
        a.getAttribute("href"),
      );
      expect(extHrefs).toContain("https://evisa.imigrasi.go.id/");
      expect(extHrefs).toContain("https://oss.go.id/");
      expect(extHrefs).toContain("https://www.pajak.go.id/");
      expect(extHrefs).toContain("https://peraturan.go.id/");
      expect(extHrefs).toContain(`/${locale}/services/visa`);
      expect(extHrefs).toContain(`/${locale}/kbli`);
      expect(extHrefs).toContain(`/${locale}/services/tax`);
      expect(extHrefs).toContain("/property/eligibility");
      if (locale === "it") {
        const titleObj = mod.metadata?.title as { absolute?: string } | string | undefined;
        const titleText = typeof titleObj === "string" ? titleObj : titleObj?.absolute ?? "";
        expect(titleText).toContain("Consulente Visti");
        expect(titleText.length).toBeLessThanOrEqual(60);
      }
    },
  );
});
