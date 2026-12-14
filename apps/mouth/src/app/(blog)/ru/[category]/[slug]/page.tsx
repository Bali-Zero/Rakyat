import type { Metadata } from "next";
import {
  generateArticlePageMetadata,
  renderArticlePage,
} from "@/app/(blog)/[category]/[slug]/article-route";

interface LocalizedPageProps {
  params: Promise<{
    category: string;
    slug: string;
  }>;
}

export async function generateMetadata({
  params,
}: LocalizedPageProps): Promise<Metadata> {
  const { category, slug } = await params;
  return generateArticlePageMetadata({
    category,
    slug,
    lang: "ru",
    explicitPathLocale: true,
  });
}

export default async function RussianArticlePage({ params }: LocalizedPageProps) {
  const { category, slug } = await params;
  return renderArticlePage({
    category,
    slug,
    lang: "ru",
    explicitPathLocale: true,
  });
}
