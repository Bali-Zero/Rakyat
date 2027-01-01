import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/blog/articles", () => ({
  getAllArticles: vi.fn(async () => ({
    articles: [
      {
        id: "1",
        slug: "e33g-remote-worker-visa-guide",
        title: "E33G Guide",
        excerpt: "Guide",
        coverImage: "/static/og.jpg",
        category: "visas",
        author: { id: "a", name: "Bali Zero", avatar: "", role: "Editorial", isAI: true },
        publishedAt: new Date("2026-06-01T00:00:00.000Z"),
        updatedAt: new Date("2026-12-10T00:00:00.000Z"),
        readingTime: 6,
        viewCount: 0,
        featured: false,
        trending: false,
        aiGenerated: false,
      },
      {
        id: "2",
        slug: "hidden-draft-guide",
        title: "Hidden",
        excerpt: "Hidden",
        coverImage: "/static/og.jpg",
        category: "business",
        author: { id: "a", name: "Bali Zero", avatar: "", role: "Editorial", isAI: true },
        publishedAt: new Date("2026-06-01T00:00:00.000Z"),
        readingTime: 3,
        viewCount: 0,
        featured: false,
        trending: false,
        aiGenerated: false,
      },
      {
        id: "3",
        slug: "test-article",
        title: "Sentinel",
        excerpt: "Sentinel",
        coverImage: "/static/og.jpg",
        category: "visas",
        author: { id: "a", name: "Bali Zero", avatar: "", role: "Editorial", isAI: true },
        publishedAt: new Date("2026-06-01T00:00:00.000Z"),
        readingTime: 1,
        viewCount: 0,
        featured: false,
        trending: false,
        aiGenerated: false,
      },
    ],
    total: 3,
  })),
  getNoIndexSlugs: vi.fn(async () => new Set(["hidden-draft-guide"])),
  getIndexableArticleLocaleInventory: vi.fn(
    async () =>
      new Map([
        ["visas/e33g-remote-worker-visa-guide", ["en", "id", "it", "ru", "fr"]],
      ]),
  ),
}));

import {
  getAllArticles,
  getIndexableArticleLocaleInventory,
  getNoIndexSlugs,
} from "@/lib/blog/articles";
import sitemap, { dynamic as sitemapDynamic } from "@/app/sitemap";
import { dynamic as feedDynamic } from "@/app/feed/route";
import {
  GET as getSitemapIndex,
  dynamic as sitemapIndexDynamic,
} from "@/app/sitemap-index.xml/route";
import {
  GET as getSitemapCore,
  dynamic as sitemapCoreDynamic,
} from "@/app/sitemap-core.xml/route";
import {
  GET as getSitemapKbli,
  dynamic as sitemapKbliDynamic,
} from "@/app/sitemap-kbli.xml/route";
import {
  GET as getSitemapArticlesEn,
  dynamic as sitemapArticlesEnDynamic,
} from "@/app/sitemap-articles-en.xml/route";
import {
  GET as getSitemapArticlesId,
  dynamic as sitemapArticlesIdDynamic,
} from "@/app/sitemap-articles-id.xml/route";
import {
  GET as getSitemapArticlesIt,
  dynamic as sitemapArticlesItDynamic,
} from "@/app/sitemap-articles-it.xml/route";
import {
  GET as getSitemapArticlesRu,
  dynamic as sitemapArticlesRuDynamic,
} from "@/app/sitemap-articles-ru.xml/route";
import {
  GET as getSitemapArticlesFr,
  dynamic as sitemapArticlesFrDynamic,
} from "@/app/sitemap-articles-fr.xml/route";
import {
  buildAllSitemapEntries,
  buildArticleSitemapEntriesByLocale,
  buildArticleSitemapEntriesForLocale,
  buildCoreSitemapEntries,
  buildKbliSitemapEntries,
  renderSitemapIndexXml,
  renderUrlsetXml,
  SITEMAP_BASE_URL,
  SITEMAP_INDEX_PATHS,
} from "./sitemap-data";

describe("Split sitemap index and per-type/language sitemaps", () => {
  it("sitemap-index.xml lists all 8 child sitemaps as valid XML with cache headers", async () => {
    const res = getSitemapIndex();
    expect(res.status).toBe(200);
    expect(res.headers.get("content-type")).toBe(
      "application/xml; charset=utf-8",
    );
    expect(res.headers.get("cache-control")).toContain("s-maxage=3600");

    const xml = await res.text();
    expect(xml).toContain("<sitemapindex");
    for (const p of SITEMAP_INDEX_PATHS) {
      expect(xml).toContain(`<loc>${SITEMAP_BASE_URL}${p}</loc>`);
    }
  });

  it("core sitemap includes /about, /property/eligibility, language hubs, and reciprocal /visa/second-home hreflang without /tax-calendar or noindex routes", async () => {
    const core = buildCoreSitemapEntries();
    const urls = core.map((e) => e.url);

    expect(urls).toContain(`${SITEMAP_BASE_URL}/about`);
    expect(urls).toContain(`${SITEMAP_BASE_URL}/property/eligibility`);
    expect(urls).toContain(`${SITEMAP_BASE_URL}/id`);
    expect(urls).toContain(`${SITEMAP_BASE_URL}/it`);
    expect(urls).toContain(`${SITEMAP_BASE_URL}/ru`);
    expect(urls).toContain(`${SITEMAP_BASE_URL}/fr`);
    expect(urls).toContain(`${SITEMAP_BASE_URL}/visa-oracle`);
    expect(urls).not.toContain(`${SITEMAP_BASE_URL}/tax-calendar`);
    expect(urls).not.toContain(`${SITEMAP_BASE_URL}/visa-oracle/privacy`);
    expect(urls).not.toContain(`${SITEMAP_BASE_URL}/visa-oracle/unlock`);
    expect(urls).not.toContain(`${SITEMAP_BASE_URL}/visa/voa`);

    for (const shPath of [
      "/visa/second-home",
      "/visa/second-home/it",
      "/visa/second-home/id",
    ]) {
      const entry = core.find((e) => e.url === `${SITEMAP_BASE_URL}${shPath}`);
      expect(entry?.alternates?.languages).toEqual({
        en: `${SITEMAP_BASE_URL}/visa/second-home`,
        it: `${SITEMAP_BASE_URL}/visa/second-home/it`,
        id: `${SITEMAP_BASE_URL}/visa/second-home/id`,
        "x-default": `${SITEMAP_BASE_URL}/visa/second-home`,
      });
    }

    const res = getSitemapCore();
    const xml = await res.text();
    expect(xml).toContain('xmlns:xhtml="http://www.w3.org/1999/xhtml"');
    expect(xml).not.toContain("<changefreq>");
    expect(xml).not.toContain("<priority>");
  });

  it("kbli sitemap strips changeFrequency/priority from sectors and emits dataset lastModified on codes", async () => {
    const kbli = buildKbliSitemapEntries();
    const sectorA = kbli.find(
      (e) => e.url === `${SITEMAP_BASE_URL}/kbli/sectors/A`,
    );
    expect(sectorA).toBeDefined();
    expect(sectorA).not.toHaveProperty("changeFrequency");
    expect(sectorA).not.toHaveProperty("priority");
    expect(sectorA?.lastModified).toBeUndefined();

    const res = getSitemapKbli();
    const xml = await res.text();
    expect(xml).toContain(`${SITEMAP_BASE_URL}/kbli/foreign-ownership-index`);
    expect(xml).not.toContain("<changefreq>");
    expect(xml).not.toContain("<priority>");
  });

  it("split buckets partition buildAllSitemapEntries() cleanly by locale and exclude noIndex/blocked slugs", async () => {
    const [all, fullViaDefault, core, kbli, articlesByLocale] =
      await Promise.all([
        buildAllSitemapEntries(),
        sitemap(),
        Promise.resolve(buildCoreSitemapEntries()),
        Promise.resolve(buildKbliSitemapEntries()),
        buildArticleSitemapEntriesByLocale(),
      ]);

    const combined = [
      ...core,
      ...kbli,
      ...articlesByLocale.en,
      ...articlesByLocale.id,
      ...articlesByLocale.it,
      ...articlesByLocale.ru,
      ...articlesByLocale.fr,
    ];

    expect(combined.length).toBe(all.length);
    expect(fullViaDefault.length).toBe(all.length);
    expect(new Set(combined.map((e) => e.url)).size).toBe(combined.length);

    // Excludes noIndex and sentinel slugs
    const allUrls = new Set(combined.map((e) => e.url));
    expect(allUrls.has(`${SITEMAP_BASE_URL}/business/hidden-draft-guide`)).toBe(
      false,
    );
    expect(allUrls.has(`${SITEMAP_BASE_URL}/visas/test-article`)).toBe(false);

    // Every locale bucket holds only URLs for that locale + reciprocal hreflang
    expect(articlesByLocale.en.map((e) => e.url)).toEqual([
      `${SITEMAP_BASE_URL}/visas/e33g-remote-worker-visa-guide`,
    ]);
    for (const loc of ["id", "it", "ru", "fr"] as const) {
      expect(articlesByLocale[loc].map((e) => e.url)).toEqual([
        `${SITEMAP_BASE_URL}/${loc}/visas/e33g-remote-worker-visa-guide`,
      ]);
      expect(
        Object.keys(articlesByLocale[loc][0].alternates?.languages ?? {}).sort(),
      ).toEqual(["en", "fr", "id", "it", "ru", "x-default"]);
    }

    // Exercise all 5 article route handlers
    for (const [loc, handler] of [
      ["en", getSitemapArticlesEn],
      ["id", getSitemapArticlesId],
      ["it", getSitemapArticlesIt],
      ["ru", getSitemapArticlesRu],
      ["fr", getSitemapArticlesFr],
    ] as const) {
      const res = await handler();
      expect(res.status).toBe(200);
      const xml = await res.text();
      expect(xml).toContain("<urlset");
      expect(xml).toContain('xmlns:xhtml="http://www.w3.org/1999/xhtml"');
      expect(xml).toContain("<lastmod>2026-12-10T00:00:00.000Z</lastmod>");
      const expectedLoc =
        loc === "en"
          ? `${SITEMAP_BASE_URL}/visas/e33g-remote-worker-visa-guide`
          : `${SITEMAP_BASE_URL}/${loc}/visas/e33g-remote-worker-visa-guide`;
      expect(xml).toContain(`<loc>${expectedLoc}</loc>`);
      expect(xml).not.toContain("<changefreq>");
      expect(xml).not.toContain("<priority>");
    }
  });

  it("XML renderer escapes special characters safely", () => {
    const xml = renderUrlsetXml([
      {
        url: "https://balizero.com/test?a=1&b=2",
        lastModified: new Date("2026-12-01T00:00:00.000Z"),
      },
    ]);
    expect(xml).toContain("<loc>https://balizero.com/test?a=1&amp;b=2</loc>");
    expect(xml).toContain("<lastmod>2026-12-01T00:00:00.000Z</lastmod>");

    const indexXml = renderSitemapIndexXml(["/sitemap-core.xml"]);
    expect(indexXml).toContain(
      "<loc>https://balizero.com/sitemap-core.xml</loc>",
    );
  });

  it("runs getNoIndexSlugs and getIndexableArticleLocaleInventory sequentially to bound peak MDX-scan memory", async () => {
    const noIndexMock = vi.mocked(getNoIndexSlugs);
    const invMock = vi.mocked(getIndexableArticleLocaleInventory);

    let inFlight = 0;
    let maxInFlight = 0;
    const origNoIndex = noIndexMock.getMockImplementation();
    const origInv = invMock.getMockImplementation();

    noIndexMock.mockImplementationOnce(async () => {
      inFlight += 1;
      maxInFlight = Math.max(maxInFlight, inFlight);
      await new Promise((r) => setTimeout(r, 10));
      inFlight -= 1;
      return new Set(["hidden-draft-guide"]);
    });
    invMock.mockImplementationOnce(async () => {
      inFlight += 1;
      maxInFlight = Math.max(maxInFlight, inFlight);
      await new Promise((r) => setTimeout(r, 10));
      inFlight -= 1;
      return new Map([
        ["visas/e33g-remote-worker-visa-guide", ["en", "id", "it", "ru", "fr"]],
      ]);
    });

    try {
      const buckets = await buildArticleSitemapEntriesByLocale();
      expect(buckets.en).toHaveLength(1);
      expect(maxInFlight).toBe(1);
    } finally {
      if (origNoIndex) noIndexMock.mockImplementation(origNoIndex);
      if (origInv) invMock.mockImplementation(origInv);
    }
  });

  it("serves /sitemap.xml, /feed, and all split sitemap routes force-dynamic to bound build-time heap on CI and Vercel containers", async () => {
    expect(sitemapDynamic).toBe("force-dynamic");
    expect(feedDynamic).toBe("force-dynamic");
    expect(sitemapIndexDynamic).toBe("force-dynamic");
    expect(sitemapCoreDynamic).toBe("force-dynamic");
    expect(sitemapKbliDynamic).toBe("force-dynamic");
    expect(sitemapArticlesEnDynamic).toBe("force-dynamic");
    expect(sitemapArticlesIdDynamic).toBe("force-dynamic");
    expect(sitemapArticlesItDynamic).toBe("force-dynamic");
    expect(sitemapArticlesRuDynamic).toBe("force-dynamic");
    expect(sitemapArticlesFrDynamic).toBe("force-dynamic");

    for (const res of [
      getSitemapIndex(),
      getSitemapCore(),
      getSitemapKbli(),
      await getSitemapArticlesEn(),
    ]) {
      expect(res.headers.get("cache-control")).toContain("s-maxage=3600");
    }
  });

  it("keeps sitemap-data.ts and services/[slug]/page.tsx decoupled from heavy TSX page components via pure hreflang-alternates module", async () => {
    const fs = await import("node:fs");
    const path = await import("node:path");
    const sitemapDataSrc = fs.readFileSync(
      path.resolve(__dirname, "sitemap-data.ts"),
      "utf8",
    );
    const serviceSlugSrc = fs.readFileSync(
      path.resolve(__dirname, "../../app/(blog)/services/[slug]/page.tsx"),
      "utf8",
    );
    expect(sitemapDataSrc).toContain("@/lib/seo/hreflang-alternates");
    expect(sitemapDataSrc).not.toContain("@/app/(blog)/_lib/");
    expect(serviceSlugSrc).toContain("@/lib/seo/hreflang-alternates");
    expect(serviceSlugSrc).not.toContain("@/app/(blog)/_lib/");

    const pure = await import("@/lib/seo/hreflang-alternates");
    const homeHub = await import("@/app/(blog)/_lib/locale-home-hub");
    const companyHub = await import("@/app/(blog)/_lib/localized-company-service");
    expect(pure.LOCALE_HOME_ALTERNATES).toEqual(homeHub.LOCALE_HOME_ALTERNATES);
    expect(pure.COMPANY_SERVICE_ALTERNATES).toEqual(
      companyHub.COMPANY_SERVICE_ALTERNATES,
    );
  });
});
