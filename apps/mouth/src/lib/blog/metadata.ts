/**
 * Blog Metadata Generation
 * SEO-optimized metadata for articles and category pages
 */

import type { Metadata } from "next";
import type { Locale } from "@/i18n/types";
import {
  articleLanguageAlternates,
  articleLanguageUrl,
  articleOgLocales,
} from "./article-language-urls";
import { CATEGORY_SEO } from "./category-seo";
import type { Article, ArticleCategory } from "./types";

const baseUrl = process.env.NEXT_PUBLIC_PUBLIC_URL || "https://balizero.com";

// Category metadata
const CATEGORY_META: Record<
  string,
  { title: string; description: string; keywords: string[] }
> = {
  visas: {
    title: "Indonesia Visa & Immigration Guides",
    description:
      "Expert guides on Indonesia visas: KITAS, KITAP, Golden Visa, work permits, retirement visa, digital nomad visa. Updated 2026 requirements and processes.",
    keywords: [
      "indonesia visa",
      "kitas",
      "kitap",
      "work permit indonesia",
      "golden visa indonesia",
      "retirement visa bali",
    ],
  },
  business: {
    title: "Starting a Business in Indonesia",
    description:
      "Complete guides to PT PMA company setup, business licenses, OSS registration, capital requirements. Expert advice for foreign entrepreneurs.",
    keywords: [
      "pt pma",
      "company setup indonesia",
      "business license bali",
      "oss registration",
      "foreign investment indonesia",
    ],
  },
  taxes: {
    title: "Indonesia Tax & Legal Guides",
    description:
      "Tax compliance guides for expats and businesses in Indonesia. Personal tax, corporate tax, Coretax system, tax deadlines, legal requirements.",
    keywords: [
      "indonesia tax",
      "expat tax indonesia",
      "corporate tax indonesia",
      "coretax",
      "tax deadline indonesia",
    ],
  },
  property: {
    title: "Property Investment in Bali & Indonesia",
    description:
      "Property guides for foreigners: Hak Pakai, leasehold, villa investment, Airbnb regulations, buying property in Bali. Expert real estate advice.",
    keywords: [
      "property bali",
      "villa investment bali",
      "foreigner property indonesia",
      "hak pakai",
      "airbnb bali",
    ],
  },
  living: {
    title: "Living in Bali - Expat Lifestyle Guides",
    description:
      "Guides for living in Bali: cost of living, healthcare, banking, culture, digital nomad life, expat community. Everything you need to know.",
    keywords: [
      "living in bali",
      "expat bali",
      "cost of living bali",
      "digital nomad bali",
      "bali lifestyle",
    ],
  },
  "digital-nomad": {
    title: "Digital Nomad Life in Bali",
    description:
      "Complete guide for digital nomads in Bali: visa options, coworking spaces, internet, banking, community. Work remotely from paradise.",
    keywords: [
      "digital nomad bali",
      "remote work indonesia",
      "coworking bali",
      "digital nomad visa",
    ],
  },
};

/**
 * Generate metadata for an article
 */
export function generateArticleMetadata(
  article: Article,
  locale: Locale = "en",
  indexableLocales: readonly string[] = [],
): Metadata {
  const articleUrl = articleLanguageUrl(article.category, article.slug, locale);
  const languages =
    !article.noIndex && indexableLocales.length > 1
      ? articleLanguageAlternates(
          article.category,
          article.slug,
          indexableLocales,
        )
      : undefined;
  const imageUrl = article.coverImage?.startsWith("http")
    ? article.coverImage
    : `${baseUrl}${article.coverImage || "/static/og-image.jpg"}`;

  // Build keywords from tags and category. `article.tags` is normalized to a
  // string[] at the data-layer boundary (normalizeTags), but spread (`[...x]`)
  // throws "is not iterable" on any non-array, so guard here too — a malformed
  // article must never crash metadata generation (which runs in SSR before the
  // page even renders).
  const safeTags = Array.isArray(article.tags) ? article.tags : [];
  const keywords = [
    ...safeTags,
    article.category,
    "bali",
    "indonesia",
    "bali zero",
  ];

  const metaTitle = article.seoTitle || article.title;
  const metaDescription =
    article.seoDescription ||
    article.excerpt ||
    article.subtitle ||
    article.title;

  return {
    title: metaTitle,
    description: metaDescription,
    keywords: keywords,
    authors: [{ name: article.author.name }],
    other: {
      // AI citation meta tags (used by Perplexity, ChatGPT browse, Google AI Overviews)
      ...(article.aiOptimization?.answerSnippet
        ? { "data-ai-summary": article.aiOptimization.answerSnippet }
        : {}),
      // Citation meta (academic/AI citation format - Perplexity prioritizes these)
      citation_title: metaTitle,
      citation_author: article.author.name,
      ...(article.publishedAt
        ? {
            citation_publication_date: new Date(article.publishedAt)
              .toISOString()
              .split("T")[0],
          }
        : {}),
      citation_publisher: "Bali Zero",
    },
    openGraph: {
      type: "article",
      locale: articleOgLocales[locale],
      url: articleUrl,
      title: metaTitle,
      description: metaDescription,
      siteName: "Bali Zero",
      images: [
        {
          url: imageUrl,
          width: 1200,
          height: 630,
          alt: article.coverImageAlt || article.title,
        },
      ],
      publishedTime: article.publishedAt?.toString(),
      modifiedTime: article.updatedAt?.toString(),
      authors: [article.author.name],
      section: article.category,
      tags: safeTags,
    },
    twitter: {
      card: "summary_large_image",
      site: "@balizero",
      title: metaTitle,
      description: metaDescription,
      images: [imageUrl],
      creator: "@balizero",
    },
    alternates: {
      canonical: articleUrl,
      ...(languages && { languages }),
    },
    robots: article.noIndex
      ? { index: false, follow: false }
      : {
          index: true,
          follow: true,
          googleBot: {
            index: true,
            follow: true,
            "max-video-preview": -1,
            "max-image-preview": "large",
            "max-snippet": -1,
          },
        },
  };
}

/**
 * Generate metadata for a category page
 */
export function generateCategoryMetadata(category: string): Metadata {
  const generic = {
    title: `${category.charAt(0).toUpperCase() + category.slice(1)} Insights`,
    description: `Expert guides and insights about ${category} in Indonesia and Bali.`,
    keywords: [category, "indonesia", "bali", "guide"],
  };
  // A category with no entry above still has its own title and description
  // in CATEGORY_SEO, the table every real category must be in. They come
  // before the generic sentence, which is left for a name that is no category.
  const written = Object.prototype.hasOwnProperty.call(CATEGORY_SEO, category)
    ? { ...generic, ...CATEGORY_SEO[category as ArticleCategory] }
    : generic;
  const meta = CATEGORY_META[category] || written;

  const categoryUrl = `${baseUrl}/${category}`;

  return {
    title: meta.title,
    description: meta.description,
    keywords: meta.keywords,
    openGraph: {
      type: "website",
      locale: "en_US",
      url: categoryUrl,
      title: `${meta.title} | Bali Zero`,
      description: meta.description,
      siteName: "Bali Zero",
      images: [
        {
          url: `${baseUrl}/static/og-image.jpg`,
          width: 1200,
          height: 630,
          alt: meta.title,
        },
      ],
    },
    twitter: {
      card: "summary_large_image",
      site: "@balizero",
      title: meta.title,
      description: meta.description,
      images: [`${baseUrl}/static/og-image.jpg`],
      creator: "@balizero",
    },
    alternates: {
      canonical: categoryUrl,
    },
  };
}

/**
 * Generate metadata for insights home
 */
export function generateInsightsMetadata(): Metadata {
  return {
    title:
      "Bali Zero | Visa, Business & Immigration Experts in Bali, Indonesia",
    description:
      "Expert guides on Indonesia visas, company setup, tax compliance, property investment, and expat life in Bali. Updated 2026 information from Bali Zero.",
    keywords: [
      "indonesia visa guide",
      "bali business",
      "pt pma setup",
      "expat indonesia",
      "living in bali",
      "indonesia immigration",
      "bali zero",
    ],
    openGraph: {
      type: "website",
      locale: "en_US",
      url: baseUrl,
      title: "Bali Zero | Visa & Business Experts in Bali",
      description:
        "Expert guides on Indonesia visas, business, tax, and life in Bali.",
      siteName: "Bali Zero",
      images: [
        {
          url: `${baseUrl}/static/og-image.jpg`,
          width: 1200,
          height: 630,
          alt: "Bali Zero - Visa & Business Experts",
        },
      ],
    },
    twitter: {
      card: "summary_large_image",
      site: "@balizero",
      title: "Bali Zero | Visa & Business Experts in Bali",
      description:
        "Expert guides on Indonesia visas, business, tax, and life in Bali.",
      images: [`${baseUrl}/static/og-image.jpg`],
      creator: "@balizero",
    },
    alternates: {
      canonical: baseUrl,
    },
  };
}
