import type { Metadata } from "next";
import type { ReactNode } from "react";
import { notFound } from "next/navigation";
import type { Locale } from "@/i18n/types";
import type { ArticleCategory } from "@/lib/blog/types";
import { CATEGORY_SEO } from "@/lib/blog/category-seo";
import { articleOgLocales } from "@/lib/blog/article-language-urls";

const baseUrl = process.env.NEXT_PUBLIC_PUBLIC_URL || "https://balizero.com";

export function isValidBlogCategory(category: string): category is ArticleCategory {
  return Object.prototype.hasOwnProperty.call(CATEGORY_SEO, category);
}

/**
 * Shared metadata builder for localized blog category segments (`/{locale}/[category]`).
 */
export function buildLocaleCategoryMetadata(
  locale: Exclude<Locale, "en">,
  category: string,
  canonicalUrl: string,
): Metadata {
  if (!isValidBlogCategory(category)) {
    return {
      title: "Page not found",
      robots: { index: false, follow: false },
    };
  }

  const seo = CATEGORY_SEO[category];
  return {
    title: seo.title,
    description: seo.description,
    openGraph: {
      type: "website",
      locale: articleOgLocales[locale],
      url: canonicalUrl,
      title: `${seo.title} | Bali Zero`,
      description: seo.description,
      siteName: "Bali Zero",
      images: [
        {
          url: `${baseUrl}/static/og-image.jpg`,
          width: 1200,
          height: 630,
          alt: seo.title,
        },
      ],
    },
    twitter: {
      card: "summary_large_image",
      title: `${seo.title} | Bali Zero`,
      description: seo.description,
      creator: "@balizero",
    },
    alternates: {
      canonical: canonicalUrl,
    },
  };
}

/**
 * Shared category validator for localized blog category layouts (`/{locale}/[category]`).
 */
export function assertValidBlogCategoryOrNotFound(
  category: string,
  children: ReactNode,
): ReactNode {
  if (!isValidBlogCategory(category)) {
    notFound();
  }
  return children;
}
