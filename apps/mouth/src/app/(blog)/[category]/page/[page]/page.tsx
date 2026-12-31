import type { Metadata } from "next";
import { notFound } from "next/navigation";
import {
  categoryPageHref,
  getCategoryPage,
  isIndexedCategory,
  parseCategoryPage,
  type CategoryPage,
} from "@/lib/blog/category-page";
import { generateCategoryMetadata } from "@/lib/blog/metadata";
import CategoryIndex from "../../CategoryIndex";

interface PageProps {
  params: Promise<{ category: string; page: string }>;
}

/** Rendered on first request, then served from the cache like page 1. */
export function generateStaticParams(): { page: string }[] {
  return [];
}

async function load({ params }: PageProps): Promise<CategoryPage | null> {
  const { category, page } = await params;
  const number = parseCategoryPage(page);
  if (number === null || !isIndexedCategory(category)) return null;
  return getCategoryPage(category, number);
}

export async function generateMetadata(props: PageProps): Promise<Metadata> {
  const index = await load(props);
  if (!index) {
    return {
      title: "Page not found",
      robots: { index: false, follow: false },
    };
  }
  const base = generateCategoryMetadata(index.category);
  const title = `${base.title} – Page ${index.page}`;
  const url = new URL(
    categoryPageHref(index.category, index.page),
    String(base.alternates?.canonical),
  ).toString();
  return {
    ...base,
    title,
    openGraph: { ...base.openGraph, title: `${title} | Bali Zero`, url },
    twitter: { ...base.twitter, title },
    alternates: { canonical: url },
  };
}

export default async function CategoryLaterPage(
  props: PageProps,
): Promise<React.JSX.Element> {
  const index = await load(props);
  if (!index) notFound();
  return <CategoryIndex {...index} />;
}
