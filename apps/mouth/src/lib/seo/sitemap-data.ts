import fs from "fs";
import path from "path";
import type { MetadataRoute } from "next";
import {
  getAllArticles,
  getIndexableArticleLocaleInventory,
  getNoIndexSlugs,
} from "@/lib/blog/articles";
import {
  articleLanguageAlternates,
  articleLanguageUrl,
} from "@/lib/blog/article-language-urls";
import {
  LOCALE_HOME_ALTERNATES,
  COMPANY_SERVICE_ALTERNATES,
  VISA_SERVICE_ALTERNATES,
  PROPERTY_SERVICE_ALTERNATES,
  TAX_SERVICE_ALTERNATES,
  KBLI_HUB_ALTERNATES,
} from "@/lib/seo/hreflang-alternates";
import { getAllCodes, getSections } from "@/lib/kbli-data.server";
import { getAllVideoShorts } from "@/lib/video-shorts";
import { logger } from "@/lib/logger";

export const SITEMAP_BASE_URL = "https://balizero.com";

export const ARTICLE_SITEMAP_LOCALES = ["en", "id", "it", "ru", "fr"] as const;
export type ArticleSitemapLocale = (typeof ARTICLE_SITEMAP_LOCALES)[number];

export const SITEMAP_INDEX_PATHS = [
  "/sitemap-core.xml",
  "/sitemap-kbli.xml",
  "/sitemap-articles-en.xml",
  "/sitemap-articles-id.xml",
  "/sitemap-articles-it.xml",
  "/sitemap-articles-ru.xml",
  "/sitemap-articles-fr.xml",
  "/video-sitemap.xml",
] as const;

const SECOND_HOME_ALTERNATES: Record<string, string> = {
  en: `${SITEMAP_BASE_URL}/visa/second-home`,
  it: `${SITEMAP_BASE_URL}/visa/second-home/it`,
  id: `${SITEMAP_BASE_URL}/visa/second-home/id`,
  "x-default": `${SITEMAP_BASE_URL}/visa/second-home`,
};

const SITEMAP_BLOCKED_SLUGS = new Set(["test-article"]);

function toValidDate(val: unknown): Date | undefined {
  if (!(val instanceof Date) && typeof val !== "string") {
    return undefined;
  }
  const d = new Date(val);
  return Number.isNaN(d.getTime()) ? undefined : d;
}

export function buildCoreSitemapEntries(): MetadataRoute.Sitemap {
  const routes: MetadataRoute.Sitemap = [];

  // 1. Homepage + localized home hubs with reciprocal hreflang
  const homeAlternates = { languages: { ...LOCALE_HOME_ALTERNATES } };
  routes.push(
    { url: SITEMAP_BASE_URL, alternates: homeAlternates },
    { url: `${SITEMAP_BASE_URL}/id`, alternates: homeAlternates },
    { url: `${SITEMAP_BASE_URL}/it`, alternates: homeAlternates },
    { url: `${SITEMAP_BASE_URL}/ru`, alternates: homeAlternates },
    { url: `${SITEMAP_BASE_URL}/fr`, alternates: homeAlternates },
  );

  // 2. Core static & hub HTML pages (llms*.txt excluded — HTML pages only;
  // /tax-calendar excluded because its canonical points to tax.balizero.com)
  const staticPaths = [
    "/services",
    "/news",
    "/about",
    "/book",
    "/team",
    "/contact",
    "/property/due-diligence-checklist",
    "/property/eligibility",
    "/business/pt-pma-cost-calculator",
    "/taxes/183-day-calculator",
    "/taxes/gap",
    "/v",
  ];
  routes.push(...staticPaths.map((p) => ({ url: `${SITEMAP_BASE_URL}${p}` })));

  // 3. Service money pages (4 main services + localized PT PMA, Visa, Tax & Property hubs)
  const companyAlternates = { languages: { ...COMPANY_SERVICE_ALTERNATES } };
  const visaAlternates = { languages: { ...VISA_SERVICE_ALTERNATES } };
  const taxAlternates = { languages: { ...TAX_SERVICE_ALTERNATES } };
  const propertyAlternates = { languages: { ...PROPERTY_SERVICE_ALTERNATES } };
  routes.push(
    { url: `${SITEMAP_BASE_URL}/services/visa`, alternates: visaAlternates },
    { url: `${SITEMAP_BASE_URL}/it/services/visa`, alternates: visaAlternates },
    { url: `${SITEMAP_BASE_URL}/id/services/visa`, alternates: visaAlternates },
    { url: `${SITEMAP_BASE_URL}/fr/services/visa`, alternates: visaAlternates },
    { url: `${SITEMAP_BASE_URL}/ru/services/visa`, alternates: visaAlternates },
    { url: `${SITEMAP_BASE_URL}/services/company`, alternates: companyAlternates },
    { url: `${SITEMAP_BASE_URL}/it/services/company`, alternates: companyAlternates },
    { url: `${SITEMAP_BASE_URL}/id/services/company`, alternates: companyAlternates },
    { url: `${SITEMAP_BASE_URL}/fr/services/company`, alternates: companyAlternates },
    { url: `${SITEMAP_BASE_URL}/ru/services/company`, alternates: companyAlternates },
    { url: `${SITEMAP_BASE_URL}/services/tax`, alternates: taxAlternates },
    { url: `${SITEMAP_BASE_URL}/it/services/tax`, alternates: taxAlternates },
    { url: `${SITEMAP_BASE_URL}/id/services/tax`, alternates: taxAlternates },
    { url: `${SITEMAP_BASE_URL}/fr/services/tax`, alternates: taxAlternates },
    { url: `${SITEMAP_BASE_URL}/ru/services/tax`, alternates: taxAlternates },
    { url: `${SITEMAP_BASE_URL}/services/property`, alternates: propertyAlternates },
    { url: `${SITEMAP_BASE_URL}/it/services/property`, alternates: propertyAlternates },
    { url: `${SITEMAP_BASE_URL}/fr/services/property`, alternates: propertyAlternates },
    { url: `${SITEMAP_BASE_URL}/id/services/property`, alternates: propertyAlternates },
    { url: `${SITEMAP_BASE_URL}/ru/services/property`, alternates: propertyAlternates },
  );

  // 4. Category hubs (match actual routes: /{category})
  const categories = [
    "visas",
    "business",
    "taxes",
    "property",
    "living",
    "trends",
  ];
  routes.push(...categories.map((c) => ({ url: `${SITEMAP_BASE_URL}/${c}` })));

  // 5. Public indexable visa funnel pages (retired /visa, /visa/match, dark
  // /visa/voa, and noindex /visa-oracle/{privacy,unlock} stay unlisted)
  const secondHomeAlternates = { languages: { ...SECOND_HOME_ALTERNATES } };
  routes.push(
    { url: `${SITEMAP_BASE_URL}/visa-oracle` },
    { url: `${SITEMAP_BASE_URL}/visa/clock` },
    {
      url: `${SITEMAP_BASE_URL}/visa/second-home`,
      alternates: secondHomeAlternates,
    },
    {
      url: `${SITEMAP_BASE_URL}/visa/second-home/it`,
      alternates: secondHomeAlternates,
    },
    {
      url: `${SITEMAP_BASE_URL}/visa/second-home/id`,
      alternates: secondHomeAlternates,
    },
    { url: `${SITEMAP_BASE_URL}/visa/second-home/studio` },
  );

  // 6. Video briefing pages (/v/[slug]) — static manifest catalog
  const videoShortPages = getAllVideoShorts().map((short) => ({
    url: `${SITEMAP_BASE_URL}/v/${short.slug}`,
  }));
  routes.push(...videoShortPages);

  return routes;
}

export function buildKbliSitemapEntries(): MetadataRoute.Sitemap {
  const routes: MetadataRoute.Sitemap = [
    { url: `${SITEMAP_BASE_URL}/kbli` },
    { url: `${SITEMAP_BASE_URL}/kbli-explorer` },
  ];

  // KBLI Codes (1,559 pages) — lastmod comes from data/kbli-dataset-version.json
  // (actual dataset vintage, never git/Vercel checkout mtime).
  try {
    const codes = getAllCodes();
    let kbliLastModified: Date;
    try {
      const version = JSON.parse(
        fs.readFileSync(
          path.join(process.cwd(), "data", "kbli-dataset-version.json"),
          "utf-8",
        ),
      ) as { lastModified: string };
      kbliLastModified = new Date(version.lastModified);
    } catch {
      kbliLastModified = new Date("2026-06-19");
    }
    routes.push(
      ...codes.map((c) => ({
        url: `${SITEMAP_BASE_URL}/kbli/${c.code}`,
        lastModified: kbliLastModified,
      })),
    );
    const kbliForeignAlternates = {
      languages: { ...KBLI_HUB_ALTERNATES },
    };
    routes.push(
      {
        url: `${SITEMAP_BASE_URL}/kbli/foreign-ownership-index`,
        lastModified: kbliLastModified,
        alternates: kbliForeignAlternates,
      },
      {
        url: `${SITEMAP_BASE_URL}/id/kbli`,
        lastModified: kbliLastModified,
        alternates: kbliForeignAlternates,
      },
      {
        url: `${SITEMAP_BASE_URL}/it/kbli`,
        lastModified: kbliLastModified,
        alternates: kbliForeignAlternates,
      },
      {
        url: `${SITEMAP_BASE_URL}/ru/kbli`,
        lastModified: kbliLastModified,
        alternates: kbliForeignAlternates,
      },
      {
        url: `${SITEMAP_BASE_URL}/fr/kbli`,
        lastModified: kbliLastModified,
        alternates: kbliForeignAlternates,
      },
      {
        url: `${SITEMAP_BASE_URL}/kbli/2020-to-2025`,
        lastModified: kbliLastModified,
      },
    );
  } catch (error) {
    logger.error(
      "[SITEMAP] Failed to load KBLI codes",
      {},
      error instanceof Error ? error : new Error(String(error)),
    );
  }

  // KBLI Sector pages (/kbli/sectors + /kbli/sectors/[id]) — omit
  // changeFrequency and priority per signal discipline.
  try {
    routes.push({ url: `${SITEMAP_BASE_URL}/kbli/sectors` });

    const sections = getSections().filter(
      (s) => s.codeCount > 0 && /^[A-Z]$/.test(s.id),
    );
    routes.push(
      ...sections.map((s) => ({
        url: `${SITEMAP_BASE_URL}/kbli/sectors/${s.id}`,
      })),
    );
  } catch (error) {
    logger.error(
      "[SITEMAP] Failed to load KBLI sectors",
      {},
      error instanceof Error ? error : new Error(String(error)),
    );
  }

  return routes;
}

type ArticleSitemapBuckets = Record<
  ArticleSitemapLocale,
  MetadataRoute.Sitemap
>;

async function computeArticleSitemapEntriesByLocale(): Promise<ArticleSitemapBuckets> {
  const buckets: ArticleSitemapBuckets = {
    en: [],
    id: [],
    it: [],
    ru: [],
    fr: [],
  };

  try {
    // Run corpus scans sequentially so peak V8 heap never holds two full-corpus
    // MDX scans (5,300+ files each) in memory simultaneously.
    const { articles } = await getAllArticles({ limit: 10000 });
    const noIndexSlugs = await getNoIndexSlugs();
    const localeInventory = await getIndexableArticleLocaleInventory();

    for (const article of articles) {
      if (article.slug.includes("?")) continue;
      if (SITEMAP_BLOCKED_SLUGS.has(article.slug)) continue;
      if (noIndexSlugs.has(article.slug)) continue;

      const pub = toValidDate(article.publishedAt);
      const upd = toValidDate(article.updatedAt);
      const lastMod = pub ? (upd && upd > pub ? upd : pub) : undefined;

      const locales = localeInventory.get(
        `${article.category}/${article.slug}`,
      );
      const variants = locales?.length ? locales : ["en"];
      const alternates =
        variants.length > 1
          ? articleLanguageAlternates(article.category, article.slug, variants)
          : undefined;

      for (const locale of variants) {
        const entry: MetadataRoute.Sitemap[number] = {
          url: articleLanguageUrl(article.category, article.slug, locale),
          ...(lastMod ? { lastModified: lastMod } : {}),
          ...(alternates ? { alternates: { languages: alternates } } : {}),
        };
        if (locale in buckets) {
          buckets[locale as ArticleSitemapLocale].push(entry);
        } else {
          buckets.en.push(entry);
        }
      }
    }
    return buckets;
  } catch (error) {
    logger.error(
      "[SITEMAP] Failed to load articles",
      {},
      error instanceof Error ? error : new Error(String(error)),
    );
    return buckets;
  }
}

export async function buildArticleSitemapEntriesByLocale(): Promise<ArticleSitemapBuckets> {
  return computeArticleSitemapEntriesByLocale();
}

export async function buildArticleSitemapEntriesForLocale(
  locale: ArticleSitemapLocale,
): Promise<MetadataRoute.Sitemap> {
  const buckets = await buildArticleSitemapEntriesByLocale();
  return buckets[locale];
}

export async function buildAllSitemapEntries(): Promise<MetadataRoute.Sitemap> {
  const core = buildCoreSitemapEntries();
  const kbli = buildKbliSitemapEntries();
  const articleBuckets = await buildArticleSitemapEntriesByLocale();
  return [
    ...core,
    ...kbli,
    ...articleBuckets.en,
    ...articleBuckets.id,
    ...articleBuckets.it,
    ...articleBuckets.ru,
    ...articleBuckets.fr,
  ];
}

function escapeXml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

export function renderUrlsetXml(entries: MetadataRoute.Sitemap): string {
  const hasAlternates = entries.some(
    (e) =>
      e.alternates?.languages && Object.keys(e.alternates.languages).length > 0,
  );
  const openTag = hasAlternates
    ? '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">'
    : '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">';

  const lines: string[] = ['<?xml version="1.0" encoding="UTF-8"?>', openTag];

  for (const entry of entries) {
    lines.push("  <url>");
    lines.push(`    <loc>${escapeXml(entry.url)}</loc>`);
    if (entry.lastModified) {
      const iso =
        entry.lastModified instanceof Date
          ? entry.lastModified.toISOString()
          : new Date(entry.lastModified).toISOString();
      lines.push(`    <lastmod>${escapeXml(iso)}</lastmod>`);
    }
    if (entry.alternates?.languages) {
      for (const [lang, href] of Object.entries(entry.alternates.languages)) {
        if (!href) continue;
        lines.push(
          `    <xhtml:link rel="alternate" hreflang="${escapeXml(lang)}" href="${escapeXml(String(href))}" />`,
        );
      }
    }
    lines.push("  </url>");
  }

  lines.push("</urlset>");
  return `${lines.join("\n")}\n`;
}

export function renderSitemapIndexXml(
  paths: readonly string[] = SITEMAP_INDEX_PATHS,
): string {
  const lines: string[] = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
  ];
  for (const p of paths) {
    const loc = p.startsWith("http") ? p : `${SITEMAP_BASE_URL}${p}`;
    lines.push("  <sitemap>");
    lines.push(`    <loc>${escapeXml(loc)}</loc>`);
    lines.push("  </sitemap>");
  }
  lines.push("</sitemapindex>");
  return `${lines.join("\n")}\n`;
}

export function createSitemapXmlResponse(xml: string): Response {
  return new Response(xml, {
    status: 200,
    headers: {
      "Content-Type": "application/xml; charset=utf-8",
      "Cache-Control": "public, s-maxage=3600, stale-while-revalidate=86400",
    },
  });
}
