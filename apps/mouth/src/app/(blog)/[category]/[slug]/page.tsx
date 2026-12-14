import type { Metadata } from "next";
import {
  generateArticlePageMetadata,
  renderArticlePage,
} from "./article-route";

interface PageProps {
  params: Promise<{
    category: string;
    slug: string;
  }>;
  searchParams: Promise<{ [key: string]: string | string[] | undefined }>;
}

/**
 * Generate dynamic metadata for SEO
 */
export async function generateMetadata({
  params,
  searchParams,
}: PageProps): Promise<Metadata> {
  const { category, slug } = await params;
  const sp = await searchParams;
  const lang = typeof sp.lang === "string" ? sp.lang : undefined;
  return generateArticlePageMetadata({ category, slug, lang });
}

/**
 * Article page - Server component that renders the client component
 */
export default async function ArticlePage({ params, searchParams }: PageProps) {
  const { category, slug } = await params;
  const sp = await searchParams;
  const lang = typeof sp.lang === "string" ? sp.lang : undefined;
  return renderArticlePage({ category, slug, lang });
}
