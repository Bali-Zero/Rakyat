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
import sitemap, { revalidate as sitemapRevalidate } from "@/app/sitemap";
import { GET as getSitemapIndex } from "@/app/sitemap-index.xml/route";
import { GET as getSitemapCore } from "@/app/sitemap-core.xml/route";
import { GET as getSitemapKbli } from "@/app/sitemap-kbli.xml/route";
import {
  GET as getSitemapArticlesEn,
  revalidate as sitemapArticlesEnRevalidate,
} from "@/app/sitemap-articles-en.xml/route";
import {
  GET as getSitemapArticlesId,
  revalidate as sitemapArticlesIdRevalidate,
} from "@/app/sitemap-articles-id.xml/route";
import {
  GET as getSitemapArticlesIt,
  revalidate as sitemapArticlesItRevalidate,
} from "@/app/sitemap-articles-it.xml/route";
import {
  GET as getSitemapArticlesRu,
  revalidate as sitemapArticlesRuRevalidate,
} from "@/app/sitemap-articles-ru.xml/route";
import {
  GET as getSitemapArticlesFr,
  revalidate as sitemapArticlesFrRevalidate,
} from "@/app/sitemap-articles-fr.xml/route";
import {
  buildAllSitemapEntries,
  buildArticleSitemapEntriesByLocale,
  buildArticleSitemapEntriesForLocale,
  buildCoreSitemapEntries,
  buildKbliSitemapEntries,
  renderSitemapIndexXml,
  renderUrlsetXml,
  resetBuildPhaseSitemapCacheForTests,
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
    expect(urls).not.toContain(`${SITEMAP_BASE_URL}/tax-calendar`);
    expect(urls).not.toContain(`${SITEMAP_BASE_URL}/visa-oracle`);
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

  it("memoizes article sitemap buckets across build-phase static generation calls without caching runtime requests or errors", async () => {
    const getAllMock = vi.mocked(getAllArticles);
    const noIndexMock = vi.mocked(getNoIndexSlugs);
    const invMock = vi.mocked(getIndexableArticleLocaleInventory);

    resetBuildPhaseSitemapCacheForTests();
    vi.stubEnv("NEXT_PHASE", "phase-production-build");
    try {
      getAllMock.mockClear();
      noIndexMock.mockClear();
      invMock.mockClear();

      const [en, id, itEntries, ru, fr, all] = await Promise.all([
        buildArticleSitemapEntriesForLocale("en"),
        buildArticleSitemapEntriesForLocale("id"),
        buildArticleSitemapEntriesForLocale("it"),
        buildArticleSitemapEntriesForLocale("ru"),
        buildArticleSitemapEntriesForLocale("fr"),
        buildAllSitemapEntries(),
      ]);

      expect(en).toHaveLength(1);
      expect(id).toHaveLength(1);
      expect(itEntries).toHaveLength(1);
      expect(ru).toHaveLength(1);
      expect(fr).toHaveLength(1);
      expect(all.length).toBeGreaterThan(5);
      // All 6 build-phase sitemap builds share ONE corpus scan per worker
      expect(getAllMock).toHaveBeenCalledTimes(1);
      expect(noIndexMock).toHaveBeenCalledTimes(1);
      expect(invMock).toHaveBeenCalledTimes(1);

      // Mutating a returned array does not corrupt the cached bucket
      en.pop();
      expect(await buildArticleSitemapEntriesForLocale("en")).toHaveLength(1);

      // Transient build-phase failure is NOT cached
      resetBuildPhaseSitemapCacheForTests();
      getAllMock.mockClear();
      getAllMock.mockRejectedValueOnce(new Error("transient read failure"));
      const failed = await buildArticleSitemapEntriesForLocale("en");
      expect(failed).toEqual([]);
      const recovered = await buildArticleSitemapEntriesForLocale("en");
      expect(recovered).toHaveLength(1);
      expect(getAllMock).toHaveBeenCalledTimes(2);
    } finally {
      vi.unstubAllEnvs();
      resetBuildPhaseSitemapCacheForTests();
    }

    // Outside build phase (runtime ISR), calls do NOT reuse build cache
    getAllMock.mockClear();
    await buildArticleSitemapEntriesForLocale("en");
    await buildArticleSitemapEntriesForLocale("id");
    expect(getAllMock).toHaveBeenCalledTimes(2);
  });

  it("pins explicit ISR revalidate on /sitemap.xml and all 5 locale article sitemaps so build-phase memoization cannot freeze them", () => {
    expect(sitemapRevalidate).toBe(60);
    expect(sitemapArticlesEnRevalidate).toBe(3600);
    expect(sitemapArticlesIdRevalidate).toBe(3600);
    expect(sitemapArticlesItRevalidate).toBe(3600);
    expect(sitemapArticlesRuRevalidate).toBe(3600);
    expect(sitemapArticlesFrRevalidate).toBe(3600);
  });
});
