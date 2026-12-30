import { getAllArticles, resolveCategoryAlias } from "./articles";
import { CATEGORY_PAGE_SIZE, parseCategoryPage } from "./category-page";
import type { ArticleCategory, ArticleListItem } from "./types";

const QUERY_MAX_LENGTH = 100;

export type NewsSearchParams = Record<string, string | string[] | undefined>;

export interface NewsRequest {
  /** Trimmed and capped; "" means the reader is browsing. */
  query: string;
  /** As asked, aliases included; the article list resolves it. */
  category?: string;
  page: number;
  /** True when a query or category is in force, so it must not be indexed. */
  filtered: boolean;
}

const first = (value: string | string[] | undefined): string | undefined =>
  Array.isArray(value) ? value[0] : value;

/** The /news query string, or null when `page` is not a valid later page. */
export function parseNewsParams(params: NewsSearchParams): NewsRequest | null {
  let page = 1;
  if (params.page !== undefined) {
    const parsed =
      typeof params.page === "string" ? parseCategoryPage(params.page) : null;
    if (parsed === null) return null;
    page = parsed;
  }
  // Cut by code point, so the cap never leaves half a character behind.
  const query = Array.from((first(params.q) ?? "").trim())
    .slice(0, QUERY_MAX_LENGTH)
    .join("")
    .trim();
  const category = first(params.category)?.trim() || undefined;
  return {
    query,
    category,
    page,
    filtered: query !== "" || category !== undefined,
  };
}

export function newsHref({
  query,
  category,
  page,
}: {
  query?: string;
  category?: string;
  page?: number;
}): string {
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (category) params.set("category", category);
  if (page && page > 1) params.set("page", String(page));
  const search = params.toString();
  return search ? `/news?${search}` : "/news";
}

export interface NewsPage {
  query: string;
  /** The canonical category being filtered, when the name asked is one. */
  category?: ArticleCategory;
  articles: ArticleListItem[];
  page: number;
  totalPages: number;
  total: number;
}

/** One page of /news, or null when the page is past the last one. */
export async function getNewsPage({
  query,
  category,
  page,
}: NewsRequest): Promise<NewsPage | null> {
  const { articles } = await getAllArticles(category ? { category } : {});
  const needle = query.toLowerCase();
  const matches = needle
    ? articles.filter((article) =>
        [article.title, article.excerpt, article.category].some((text) =>
          text?.toLowerCase().includes(needle),
        ),
      )
    : articles;
  const totalPages = Math.max(
    1,
    Math.ceil(matches.length / CATEGORY_PAGE_SIZE),
  );
  if (page > totalPages) return null;
  const start = (page - 1) * CATEGORY_PAGE_SIZE;
  return {
    query,
    category: (category && resolveCategoryAlias(category)) || undefined,
    articles: matches.slice(start, start + CATEGORY_PAGE_SIZE),
    page,
    totalPages,
    total: matches.length,
  };
}
