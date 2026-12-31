import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { isR19Route } from "@/components/r19/routePolicy";
import { OFFERED_LOCALES } from "@/i18n/types";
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
const ARTICLES_DIR = path.join(MOUTH_ROOT, "src/content/articles");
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

function findMdxForLocale(slug: string, locale: string): string | null {
  const stack = [ARTICLES_DIR];
  const target = `${slug}.${locale}.mdx`;
  while (stack.length) {
    const dir = stack.pop()!;
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) stack.push(full);
      else if (entry.name === target) return full;
    }
  }
  return null;
}

describe("localized home hubs (/id, /it, /ru, /fr)", () => {
  it.each(LOCALE_HUBS)(
    "/%s exports static self-canonical, reciprocal hreflang, and native hub markup",
    (locale) => {
      const mod = HUB_MODULES[locale];
      const meta = mod.metadata;
      expect(meta?.alternates?.canonical).toBe(`${ORIGIN}/${locale}`);
      expect(meta?.alternates?.languages).toEqual(EXPECTED_HOME_LANGUAGES);

      const html = renderToString(mod.default());
      const doc = new DOMParser().parseFromString(html, "text/html");
      const h1s = doc.querySelectorAll("h1");
      expect(h1s.length).toBe(1);
      expect(h1s[0].textContent?.trim().length).toBeGreaterThan(15);

      const hrefs = Array.from(doc.querySelectorAll("a"), (a) =>
        a.getAttribute("href"),
      );
      expect(hrefs).toContain("/services/visa");
      expect(hrefs).toContain("/services/company");
      expect(hrefs).toContain("/services/tax");
      expect(hrefs).toContain("/services/property");
      expect(hrefs).toContain("/contact");

      const guideLinks = hrefs.filter(
        (h): h is string =>
          typeof h === "string" &&
          h.startsWith(`/${locale}/`) &&
          h.split("/").filter(Boolean).length === 3,
      );
      expect(guideLinks.length).toBeGreaterThanOrEqual(8);
      for (const href of guideLinks) {
        const slug = href.split("/").filter(Boolean)[2];
        const filePath = findMdxForLocale(slug, locale);
        expect(filePath, `missing ${locale} MDX for ${href}`).not.toBeNull();
        const head = fs.readFileSync(filePath!, "utf8").slice(0, 1500);
        expect(head).not.toContain("noIndex: true");
        expect(head).not.toContain("draft: true");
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
});
