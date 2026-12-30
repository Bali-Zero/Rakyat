import { getArticlesByCategory } from "./articles";
import { CATEGORY_SEO } from "./category-seo";
import type { ArticleCategory, ArticleListItem } from "./types";

/** Articles on one page of a category index. */
export const CATEGORY_PAGE_SIZE = 24;

/** Read from the SEO table, the one list every real category must be in. */
export const ARTICLE_CATEGORIES = Object.keys(
  CATEGORY_SEO,
) as ArticleCategory[];

/**
 * `/property` is a landing page of its own (`(blog)/property`), so that
 * category has no page 1 here and must not offer a page 2 either.
 */
export type IndexedCategory = Exclude<ArticleCategory, "property">;

export const INDEXED_CATEGORIES = ARTICLE_CATEGORIES.filter(
  (category): category is IndexedCategory => category !== "property",
);

export function isIndexedCategory(value: string): value is IndexedCategory {
  return (INDEXED_CATEGORIES as string[]).includes(value);
}

/** Page 1 is the category URL itself; later pages are `/<category>/page/<n>`. */
export function categoryPageHref(category: string, page: number): string {
  return page <= 1 ? `/${category}` : `/${category}/page/${page}`;
}

/**
 * The page number of a `/page/<n>` segment, or null when it is not the one
 * canonical spelling of a later page. "1", "02", "2x" and "1e3" are null, so
 * no second URL can serve the same list. Three digits bound how many distinct
 * URLs can ever be rendered: 999 pages hold 23,976 articles, and the largest
 * category had 456 when this was written.
 */
export function parseCategoryPage(segment: string): number | null {
  if (!/^[1-9]\d{0,2}$/.test(segment)) return null;
  const page = Number(segment);
  return page >= 2 ? page : null;
}

export interface CategoryPage {
  category: IndexedCategory;
  articles: ArticleListItem[];
  page: number;
  totalPages: number;
  total: number;
}

/**
 * One page of a category, or null when the page is past the last one.
 *
 * It pages what `getAllArticles` lists: every article file, plus the newest
 * 100 rows of each backend category. Older backend rows with no file stay
 * unlisted, as before; on 2026-12-30 they were 11 staging rows, 5 of them
 * copies of published articles.
 */
export async function getCategoryPage(
  category: IndexedCategory,
  page: number,
): Promise<CategoryPage | null> {
  const { articles, total } = await getArticlesByCategory(
    category,
    CATEGORY_PAGE_SIZE,
    (page - 1) * CATEGORY_PAGE_SIZE,
  );
  const totalPages = Math.max(1, Math.ceil(total / CATEGORY_PAGE_SIZE));
  if (page > totalPages) return null;
  return { category, articles, page, totalPages, total };
}

/**
 * Page numbers to link: first, last, and the neighbours of the current page.
 * `null` marks a gap. A gap of one page is filled with that page, because an
 * ellipsis there would take the same room and link nothing.
 */
export function pageLinks(current: number, total: number): (number | null)[] {
  const wanted = [1, current - 1, current, current + 1, total].filter(
    (n, i, all) => n >= 1 && n <= total && all.indexOf(n) === i,
  );
  const links: (number | null)[] = [];
  let previous = 0;
  for (const n of wanted) {
    if (n - previous === 2) links.push(n - 1);
    else if (n - previous > 2) links.push(null);
    links.push(n);
    previous = n;
  }
  return links;
}
