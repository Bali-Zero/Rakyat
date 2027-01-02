import type { Metadata } from "next";
import { cache, type ReactNode } from "react";
import { notFound, permanentRedirect } from "next/navigation";
import {
  getArticleBySlug,
  getArticleByLocale,
  getIndexableArticleLocales,
  resolveCategoryAlias,
} from "@/lib/blog/articles";
import { resolveContentLocale } from "@/i18n/content-locale";
import { LOCALES, LOCALE_NAMES } from "@/i18n/types";
import {
  articleLanguageUrl,
  articleHeadings,
  type ArticleBodyLinks,
} from "@/lib/blog/article-language-urls";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { generateArticleMetadata } from "@/lib/blog/metadata";
import { CATEGORY_SEO } from "@/lib/blog/category-seo";
import { stripImports } from "@/lib/blog/strip-imports";
import { getRelatedArticles } from "@/lib/blog/related-articles";
import { KeepReading } from "@/components/blog/KeepReading";
import { renderMDXBody } from "@/components/blog/MDXContentRSC";
import {
  ArticleClient,
  type SerializedArticleForClient,
} from "./ArticleClient";
import {
  ArticleWithFAQJsonLd,
  EnhancedArticleJsonLd,
  BreadcrumbJsonLd,
} from "@/components/seo";
import { filterVisibleFaqItems } from "@/lib/seo/visible-faq";
import {
  LOCALE_HUB_HOME_LABEL,
  type HubLocale,
} from "@/app/(blog)/_lib/locale-home-hub";
import { logger } from "@/lib/logger";

// Metadata and the rendered page resolve the same article within a request.
const readArticle = cache((category: string, slug: string, lang?: string) =>
  lang
    ? getArticleByLocale(category, slug, lang)
    : getArticleBySlug(category, slug),
);
const indexableLocales = cache(getIndexableArticleLocales);

// These legacy paths are in published article bodies. Match only the exact
// retired URL, never another site's path or a reader's explicit query string.
const guideReplacements: Record<string, string> = {
  "/immigration/kitas-application-2026":
    "/visas/from-visitor-to-resident-bali-visas-vskitas",
  "/insights/immigration/understanding-kitas-permits":
    "/visas/from-visitor-to-resident-bali-visas-vskitas",
  "/visa/kitas": "/visas/from-visitor-to-resident-bali-visas-vskitas",
  "/insights/understanding-kitas-permits":
    "/visas/kitas-extension-renewal-guide",
  "/insights/property/imb-pbg-building-permit":
    "/property/property-due-diligence-bali",
  "/immigration/kitas-vs-kitap-everything-you-need-to-know":
    "/visas/kitap-permanent-residence-guide",
  "/guides/immigration-offices":
    "/visas/wajib-lapor-reporting-obligations-guide",
  "/business/indonesias-kbli-2026-what-foreign-investors-must-know":
    "/business/indonesias-kbli-2026-what-foreign-investors-must-know-now",
};

function repairedLinks(source: string, locale: string, slug: string) {
  const exact: Record<string, string> = {};
  for (const [path, replacement] of Object.entries(guideReplacements)) {
    if (!source.includes(path)) continue;
    const [, category, article] = replacement.split("/");
    const supported = indexableLocales(category, article);
    if (supported.includes("en")) {
      exact[path] =
        locale !== "en" && supported.includes(locale)
          ? `/${locale}${replacement}`
          : replacement;
    }
  }
  if (source.includes("/guides/kpp-locations")) {
    exact["/guides/kpp-locations"] =
      "https://www.google.com/maps/search/?api=1&query=KPP%20Pratama%20Bali";
  }
  // The original comparisons and customs instructions are in these very
  // guides. Use the heading in the served language, not the English fragment.
  if (
    slug === "airport-procedures" ||
    slug === "starting-a-business-in-indonesia-complete-guide"
  ) {
    const airport = slug === "airport-procedures";
    const title = airport
      ? /^(Customs|Douanes|Dogana|Bea Cukai|Таможня)$/i
      : /^(Understanding Indonesian Company Types|Comprendre les types d'entreprises indonésiennes|Comprendere i tipi di società indonesiane|Memahami Jenis-Jenis Perusahaan di Indonesia|Понимание типов индонезийских компаний)$/i;
    const section = articleHeadings(source).find(
      (h) => h.level === 2 && title.test(h.text),
    );
    if (section) {
      exact[
        airport
          ? "/insights/immigration/customs-declaration"
          : "/insights/business/pt-pma-vs-pt-pmdn-comparison"
      ] = "#" + section.id;
    }
  }
  return exact;
}

// Resolve only routes mentioned by this article. The same request cache serves
// repeated links, the article head and its language switcher.
function articleBodyLinks(
  source: string,
  locale: ArticleBodyLinks["locale"],
  slug: string,
): ArticleBodyLinks | undefined {
  const exact = repairedLinks(source, locale, slug);
  if (locale === "en")
    return Object.keys(exact).length
      ? { locale, targets: {}, exact }
      : undefined;
  const targets: Record<string, string> = {};
  const route =
    /(?:^|[\s(<"'])((https:\/\/balizero\.com)?\/(?:insights\/)?([\w-]+)\/([\w-]+)\/?)(?=[?#\s)"'>]|$)/g;
  for (const [, path, origin, category, slug] of source.matchAll(route)) {
    // /news has its own router, even though "news" is an MDX folder alias.
    if (category === "news") continue;
    const canonical = resolveCategoryAlias(category);
    if (canonical && indexableLocales(canonical, slug).includes(locale)) {
      targets[path] = `${origin ?? ""}/${canonical}/${slug}`;
    }
  }
  return { locale, targets, exact };
}

// Static file paths that should NOT be handled by this route
// 'images' included for backward compatibility (old URLs should 404, not render broken page)
const STATIC_PATHS = [
  "static",
  "assets",
  "fonts",
  "_next",
  "api",
  "images",
  "avatars",
  "blueprints",
  "videos",
  "admin",
  "dashboard",
  "login",
  "chat",
  "clients",
  "settings",
];

// The parent layout and article metadata share one raw-category boundary.
const VALID_CATEGORIES = Object.keys(CATEGORY_SEO);

/**
 * Check if this request is for a static file (should return 404 to let Next.js serve static)
 */
function isStaticFilePath(category: string, slug: string): boolean {
  // If category is a known static path, reject
  if (STATIC_PATHS.includes(category)) return true;
  // If slug has a file extension, reject
  if (slug.includes(".")) return true;
  return false;
}

// Category labels for breadcrumbs
const CATEGORY_LABELS: Record<string, string> = {
  visas: "Immigration",
  business: "Business",
  taxes: "Tax & Legal",
  property: "Property",
  living: "Lifestyle",
  "digital-nomad": "Digital Nomad",
  trends: "Tech",
};

interface ArticleRouteInput {
  category: string;
  slug: string;
  lang?: string;
  explicitPathLocale?: boolean;
}

/**
 * Shared dynamic metadata generator for root English (`/[category]/[slug]`)
 * and localized subfolder (`/{locale}/[category]/[slug]`) article routes.
 */
export async function generateArticlePageMetadata({
  category,
  slug,
  lang,
  explicitPathLocale = false,
}: ArticleRouteInput): Promise<Metadata> {
  // Reject static file paths - let Next.js serve them from /public
  if (isStaticFilePath(category, slug)) {
    return { title: "Not Found" };
  }

  // Aliases are not routable in the parent layout, even when article lookup
  // could resolve them. Reject the raw segment before either lookup.
  if (!VALID_CATEGORIES.includes(category)) {
    return {
      title: "Page not found",
      robots: { index: false, follow: false },
    };
  }

  try {
    const article = await readArticle(category, slug, lang);

    if (article) {
      const contentLocale = resolveContentLocale(lang, [article.locale]);
      const availableLocales = article.noIndex
        ? []
        : indexableLocales(category, slug);

      // When an explicit subfolder locale URL (e.g. /it/visas/foo) falls back
      // to English because no translation exists, keep metadata pointed at the
      // English canonical and non-indexable while renderArticlePage redirects.
      if (explicitPathLocale && lang && contentLocale !== lang) {
        const fallbackMeta = generateArticleMetadata(
          article,
          "en",
          availableLocales,
        );
        return {
          ...fallbackMeta,
          robots: { index: false, follow: true },
        };
      }

      return generateArticleMetadata(article, contentLocale, availableLocales);
    }
  } catch (err) {
    logger.error(
      "Error generating metadata:",
      {},
      err instanceof Error ? err : new Error(String(err)),
    );

    // Genuine lookup error (distinct from "article missing"): keep the page
    // renderable but never indexable under invented metadata.
    return {
      title: "Bali Zero",
      robots: { index: false, follow: false },
    };
  }

  // Article does not exist: render the 404 boundary. Title-casing the slug
  // here used to fabricate a phantom 200 page for ANY url (soft-404, D12).
  notFound();
}

/**
 * Shared server-rendered article page for root English (`/[category]/[slug]`)
 * and localized subfolder (`/{locale}/[category]/[slug]`) article routes.
 */
export async function renderArticlePage({
  category,
  slug,
  lang,
  explicitPathLocale = false,
}: ArticleRouteInput) {
  // Reject static file paths - return 404 so Next.js can serve from /public
  if (isStaticFilePath(category, slug)) {
    notFound();
  }

  // Fetch article (locale-aware) for JSON-LD injection AND SSR content
  const article = await readArticle(category, slug, lang);

  // No article in backend NOR local MDX: hard 404 (D12 soft-404 fix).
  if (!article) {
    notFound();
  }

  const contentLocale = resolveContentLocale(lang, [article.locale]);
  const canonical = resolveCategoryAlias(category);

  // Localized subfolder path without a matching translation redirects
  // permanently to the canonical English article URL.
  if (explicitPathLocale && lang && contentLocale !== lang) {
    const targetCategory = canonical ?? category;
    permanentRedirect(`/${targetCategory}/${slug}`);
  }

  // Category-alias canonicalization: issue a 308 permanent redirect to the
  // canonical category URL (preserving subfolder locale when non-English).
  // NOTE: permanentRedirect throws NEXT_REDIRECT — must stay outside try/catch.
  if (canonical && canonical !== category && article.category === canonical) {
    const prefix = contentLocale !== "en" ? `/${contentLocale}` : "";
    permanentRedirect(`${prefix}/${canonical}/${slug}`);
  }

  const articleUrl = articleLanguageUrl(category, slug, contentLocale);
  const locales = article.noIndex ? [] : indexableLocales(category, slug);
  const related = await getRelatedArticles(category, slug, contentLocale);

  const isLocalizedHub =
    contentLocale === "id" ||
    contentLocale === "it" ||
    contentLocale === "ru" ||
    contentLocale === "fr";
  const hubLocale: HubLocale | null = isLocalizedHub ? contentLocale : null;

  const breadcrumbItems = [
    hubLocale
      ? { name: LOCALE_HUB_HOME_LABEL[hubLocale], url: `/${hubLocale}` }
      : { name: "Home", url: "/" },
    { name: CATEGORY_LABELS[category] || category, url: `/${category}` },
    { name: article.title, url: articleUrl },
  ];

  const articleProps = article
    ? {
        title: article.title,
        description: article.seoDescription || article.excerpt,
        canonicalUrl: articleUrl,
        locale: contentLocale,
        slug: article.slug,
        category: article.category,
        publishedAt: (article.publishedAt || article.createdAt).toISOString(),
        updatedAt: article.updatedAt.toISOString(),
        author: article.author,
        image: article.coverImage,
        tags: article.tags,
        readingTime: article.readingTime,
        answerSnippet: article.aiOptimization?.answerSnippet,
        entityMentions: article.aiOptimization?.entityMentions,
      }
    : null;

  const initialArticle: SerializedArticleForClient = {
    ...article,
    createdAt: article.createdAt.toISOString(),
    updatedAt: article.updatedAt.toISOString(),
    publishedAt: article.publishedAt?.toISOString() ?? null,
  };
  let mdxBody: ReactNode = null;
  const bodyLinks = articleBodyLinks(article.content, contentLocale, slug);
  try {
    mdxBody = await renderMDXBody(stripImports(article.content), bodyLinks);
  } catch (err) {
    logger.error(
      "Article MDX rendering failed, using markdown",
      {},
      err instanceof Error ? err : new Error(String(err)),
    );
  }

  const visibleFaq = filterVisibleFaqItems(article.content, article.faq);

  return (
    <>
      {/* Declares the language this page's BODY was served in, and holds
          `<html lang>` against the I18nProvider, whose locale is the UI
          chrome's and can legitimately differ. See i18n/content-locale.ts. */}
      <ContentLangSync locale={contentLocale} />
      <BreadcrumbJsonLd items={breadcrumbItems} />
      {articleProps && visibleFaq.length > 0 ? (
        <ArticleWithFAQJsonLd {...articleProps} faq={visibleFaq} />
      ) : articleProps ? (
        <EnhancedArticleJsonLd {...articleProps} />
      ) : null}
      <ArticleClient
        key={articleUrl}
        languageLinks={
          (locales.length > 1 || hubLocale) && (
            <nav
              aria-label="Article languages"
              className="flex flex-wrap gap-x-4 gap-y-2 mb-4 text-sm"
            >
              {hubLocale && (
                <a
                  href={`/${hubLocale}`}
                  hrefLang={hubLocale}
                  lang={hubLocale}
                  className="font-medium underline underline-offset-4"
                >
                  {LOCALE_HUB_HOME_LABEL[hubLocale]}
                </a>
              )}
              {locales.length > 1 &&
                LOCALES.filter((locale) => locales.includes(locale)).map(
                  (locale) => (
                    <a
                      key={locale}
                      href={articleLanguageUrl(category, slug, locale)}
                      hrefLang={locale}
                      lang={locale}
                      aria-current={
                        locale === contentLocale ? "page" : undefined
                      }
                      className="underline underline-offset-4"
                    >
                      {LOCALE_NAMES[locale]}
                    </a>
                  ),
                )}
            </nav>
          )
        }
        category={category}
        slug={slug}
        initialArticle={initialArticle}
        mdxBody={mdxBody}
        fallbackLinks={mdxBody ? undefined : bodyLinks}
        keepReading={
          related.length > 0 && (
            <KeepReading articles={related} locale={contentLocale} />
          )
        }
      />
    </>
  );
}
