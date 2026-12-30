import type { Metadata } from "next";
import { notFound } from "next/navigation";
import {
  getCategoryPage,
  INDEXED_CATEGORIES,
  isIndexedCategory,
} from "@/lib/blog/category-page";
import { CATEGORY_SEO } from "@/lib/blog/category-seo";
import { generateCategoryMetadata } from "@/lib/blog/metadata";
import CategoryIndex from "./CategoryIndex";

interface PageProps {
  params: Promise<{ category: string }>;
}

export function generateStaticParams(): { category: string }[] {
  return INDEXED_CATEGORIES.map((category) => ({ category }));
}

// `[category]` sits at the root of the route tree. With the default
// `dynamicParams: true`, every unknown single-segment URL was rendered on
// demand, cached as a prerender and served with a 200 status (live
// 2026-09-27, Googlebot UA included). With `false`, a category outside
// generateStaticParams is a real 404 (measured on a local production build).
export const dynamicParams = false;

export async function generateMetadata({
  params,
}: PageProps): Promise<Metadata> {
  const { category } = await params;
  // `[category]` sits at the ROOT of the route tree, so it matches every
  // unknown single-segment URL on the domain. `generateMetadata` runs before
  // the component's `notFound()` guard, so without this check the title was
  // minted from whatever the caller put in the path: measured live on
  // 2026-08-27, `/nope-single-segment` answered 200 with
  // `<title>Nope-single-segment Insights | Bali Zero</title>` over a body that
  // renders "Article not found". Guard the metadata with the SAME list the
  // component guards with, so an unknown segment can never place
  // attacker-chosen text in a Bali Zero title.
  //
  // The string is deliberately bare: the root layout sets the title template
  // `%s | Bali Zero`, so it renders as "Page not found | Bali Zero". Writing
  // the suffix here would produce it twice. It matches `layout.tsx` verbatim.
  if (!Object.prototype.hasOwnProperty.call(CATEGORY_SEO, category)) {
    return {
      title: "Page not found",
      robots: { index: false, follow: false },
    };
  }
  return generateCategoryMetadata(category);
}

export default async function CategoryPage({
  params,
}: PageProps): Promise<React.JSX.Element> {
  const { category } = await params;

  // Guard: only serve known categories — everything else is a 404
  if (!isIndexedCategory(category)) {
    notFound();
  }

  // Later pages are real links (/<category>/page/<n>), so a crawler still
  // reaches every article without one page carrying all of them.
  const index = await getCategoryPage(category, 1);
  if (!index) notFound();

  return <CategoryIndex {...index} />;
}
