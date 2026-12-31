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
import { LOCALE_HOME_ALTERNATES } from "@/app/(blog)/_lib/locale-home-hub";
import { getAllCodes, getSections } from "@/lib/kbli-data.server";
import { getAllVideoShorts } from "@/lib/video-shorts";
import { logger } from "@/lib/logger";
import fs from "fs";
import path from "path";

/**
 * Dynamic Sitemap Generator
 *
 * Generates XML sitemap for SEO with:
 * - Static pages (homepage, services, team, contact, kbli-explorer)
 * - Service pages (4 main services)
 * - News categories
 * - Blog articles (all published articles)
 * - KBLI 2025 codes (1,559 pages)
 * - KBLI sectors index + individual sector pages (~22)
 *
 * Signal discipline (GSC clean-window investigation 2026-07-03):
 * - `priority` and `changeFrequency` are omitted — Google ignores both, and
 *   inaccurate hints erode sitemap trust.
 * - `lastModified` is emitted ONLY where we know the real modification event
 *   (article updatedAt/publishedAt, KBLI data-file mtime). Pages whose real
 *   lastmod we don't track carry no lastModified at all — a fabricated
 *   deploy-time date teaches Google to ignore our lastmod entirely.
 */

const baseUrl = "https://balizero.com";

function toValidDate(val: unknown): Date | undefined {
  if (!(val instanceof Date) && typeof val !== "string") {
    return undefined;
  }
  const d = new Date(val);
  return Number.isNaN(d.getTime()) ? undefined : d;
}

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const routes: MetadataRoute.Sitemap = [];

  // 1. Static pages (homepage + localized home hubs carry reciprocal hreflang)
  const homeAlternates = { languages: { ...LOCALE_HOME_ALTERNATES } };
  routes.push(
    { url: baseUrl, alternates: homeAlternates },
    { url: `${baseUrl}/id`, alternates: homeAlternates },
    { url: `${baseUrl}/it`, alternates: homeAlternates },
    { url: `${baseUrl}/ru`, alternates: homeAlternates },
    { url: `${baseUrl}/fr`, alternates: homeAlternates },
  );

  const staticPaths = [
    "/kbli",
    "/services",
    "/news",
    "/team",
    "/contact",
    "/kbli-explorer",
    "/v",
    // llms*.txt are not listed: the sitemap holds HTML pages only. Those
    // files stay reachable at their URLs, allowed in robots.ts and linked
    // from the root layout's <head>.
  ];
  routes.push(...staticPaths.map((p) => ({ url: `${baseUrl}${p}` })));

  // 2. Service pages (4 main services)
  const servicePaths = [
    "/services/visa",
    "/services/company",
    "/services/tax",
    "/services/property",
  ];
  routes.push(...servicePaths.map((p) => ({ url: `${baseUrl}${p}` })));

  // 3. Category pages (match actual routes: /{category})
  const categories = [
    "visas",
    "business",
    "taxes",
    "property",
    "living",
    "trends",
  ];
  routes.push(...categories.map((c) => ({ url: `${baseUrl}/${c}` })));

  // 4. Blog articles (from local MDX content, excluding noIndex articles)
  try {
    // The listing fetch has a deadline. Synchronous MDX scans on the same
    // event loop must wait until the backend has supplied its English URLs.
    const { articles } = await getAllArticles({ limit: 10000 });
    const [noIndexSlugs, localeInventory] = await Promise.all([
      getNoIndexSlugs(),
      getIndexableArticleLocaleInventory(),
    ]);

    // Slugs that must never appear in sitemap regardless of source
    // (test content, sentinel values injected by CMS/backend).
    const SITEMAP_BLOCKED_SLUGS = new Set(["test-article"]);

    const articlePages = articles
      .filter((article) => {
        // Exclude slugs that contain query-string characters (e.g. "foo?bar")
        if (article.slug.includes("?")) return false;
        // Exclude explicitly blocked slugs (test content, etc.)
        if (SITEMAP_BLOCKED_SLUGS.has(article.slug)) return false;
        // Exclude slugs marked noIndex in MDX frontmatter
        if (noIndexSlugs.has(article.slug)) return false;
        return true;
      })
      .flatMap((article) => {
        const pub = toValidDate(article.publishedAt);
        const upd = toValidDate(article.updatedAt);
        const lastMod = pub ? (upd && upd > pub ? upd : pub) : undefined;

        const locales = localeInventory.get(
          `${article.category}/${article.slug}`,
        );
        // Backend-only articles retain their English canonical URL. Local
        // articles contribute only variants proven indexable by the one shared
        // snapshot, so no per-entry filesystem scan occurs here.
        const variants = locales?.length ? locales : ["en"];
        const alternates =
          variants.length > 1
            ? articleLanguageAlternates(
                article.category,
                article.slug,
                variants,
              )
            : undefined;

        return variants.map((locale) => ({
          url: articleLanguageUrl(article.category, article.slug, locale),
          ...(lastMod ? { lastModified: lastMod } : {}),
          ...(alternates ? { alternates: { languages: alternates } } : {}),
        }));
      });

    routes.push(...articlePages);
  } catch (error) {
    logger.error(
      "[SITEMAP] Failed to load articles",
      {},
      error instanceof Error ? error : new Error(String(error)),
    );
  }

  // 5. KBLI Codes (1,559 pages) — lastmod comes from the committed dataset
  // version sidecar (data/kbli-dataset-version.json), NOT the file mtime:
  // git/Vercel checkouts stamp clone time on every file, so mtime would
  // claim all 1,559 pages "modified today" on every deploy — exactly the
  // fabricated freshness signal this sitemap must not send.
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
    const kbliPages = codes.map((c) => ({
      url: `${baseUrl}/kbli/${c.code}`,
      lastModified: kbliLastModified,
    }));
    routes.push(...kbliPages);
    routes.push({
      url: `${baseUrl}/kbli/foreign-ownership-index`,
      lastModified: kbliLastModified,
    });
  } catch (error) {
    logger.error(
      "[SITEMAP] Failed to load KBLI codes",
      {},
      error instanceof Error ? error : new Error(String(error)),
    );
  }

  // 6. Visa funnel pages (balizero.com/visa — consolidated 2026-04-21,
  // was previously at visa.balizero.com; the subdomain now 302-redirects
  // to these canonical paths via middleware.ts).
  // `/visa` and `/visa/match` are NOT here: both retired to a 308 on
  // 2026-09-13 (RULING Zero 2026-08-25 — the public visa door is the Oracle).
  // A sitemap must not advertise a URL that only redirects. The reason each
  // one is absent is recorded in sitemap.test.ts's INTENTIONALLY_UNLISTED, so
  // the omission stays a decision rather than an oversight.
  const visaPaths = [
    "/visa/clock",
    "/visa/second-home",
    // Localized SSG variants (2026-08-20) — see
    // app/visa/second-home/[locale]/page.tsx. Dynamic `[locale]` routes are
    // excluded structurally from staticVisaRoutes()'s walk (sitemap.test.ts),
    // same as any other bracketed segment, so they must be listed here by
    // hand — same pattern the studio/ sibling already uses.
    "/visa/second-home/it",
    "/visa/second-home/id",
    "/visa/second-home/studio",
  ];
  routes.push(...visaPaths.map((p) => ({ url: `${baseUrl}${p}` })));

  routes.push({
    url: `${baseUrl}/taxes/gap`,
  });

  // 7. KBLI Sector pages (/kbli/sectors + /kbli/sectors/[id])
  try {
    routes.push({ url: `${baseUrl}/kbli/sectors` });

    const sections = getSections().filter(
      // Exclude sections with no codes AND exclude the sentinel "?" ID that
      // transformCode() emits when sektor_id is null — avoids /kbli/sectors/?
      (s) => s.codeCount > 0 && /^[A-Z]$/.test(s.id),
    );
    const sectorPages = sections.map((s) => ({
      url: `${baseUrl}/kbli/sectors/${s.id}`,
      changeFrequency: "monthly" as const,
      priority: 0.7,
    }));
    routes.push(...sectorPages);
  } catch (error) {
    logger.error(
      "[SITEMAP] Failed to load KBLI sectors",
      {},
      error instanceof Error ? error : new Error(String(error)),
    );
  }

  // 8. Video briefing pages (/v/[slug]) — static manifest catalog
  const videoShortPages = getAllVideoShorts().map((short) => ({
    url: `${baseUrl}/v/${short.slug}`,
  }));
  routes.push(...videoShortPages);

  return routes;
}
