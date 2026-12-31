import type { Metadata } from "next";
import Form from "next/form";
import Link from "next/link";
import ArticleIndex from "@/components/blog/ArticleIndex";
import styles from "@/components/blog/ArticleIndex.module.css";
import { NotFoundBody } from "@/components/r19/NotFoundBody";
import { BreadcrumbJsonLd } from "@/components/seo";
import {
  getNewsPage,
  newsHref,
  parseNewsParams,
  type NewsSearchParams,
} from "@/lib/blog/news-page";
import SearchField from "./SearchField";

// Force dynamic rendering to avoid prerender failures when APIs are unreachable
export const dynamic = "force-dynamic";

const baseUrl = process.env.NEXT_PUBLIC_PUBLIC_URL || "https://balizero.com";
const TITLE = "Indonesia News & Regulatory Intelligence";
const DESCRIPTION =
  "Latest Indonesia news on visas, immigration policy, business regulations, tax updates, and KBLI changes. AI-curated intelligence from Bali Zero.";
const TWITTER_DESCRIPTION =
  "Latest Indonesia news on visas, immigration, business regulations, and tax updates.";

interface NewsRouteProps {
  searchParams: Promise<NewsSearchParams>;
}

export async function generateMetadata({
  searchParams,
}: NewsRouteProps): Promise<Metadata> {
  const request = parseNewsParams(await searchParams);
  if (!request || !(await getNewsPage(request))) {
    return { title: "Page not found", robots: { index: false, follow: false } };
  }
  const title = request.page > 1 ? `${TITLE} – Page ${request.page}` : TITLE;
  // Always this URL: a filtered one is noindex, and naming another page as
  // canonical as well would give a crawler two contradicting answers.
  const url = `${baseUrl}${newsHref(request)}`;

  return {
    title,
    description: DESCRIPTION,
    openGraph: {
      type: "website",
      locale: "en_US",
      url,
      title: `${title} | Bali Zero`,
      description: DESCRIPTION,
      siteName: "Bali Zero",
      images: [
        {
          url: `${baseUrl}/static/og-image.jpg`,
          width: 1200,
          height: 630,
          alt: TITLE,
        },
      ],
    },
    twitter: {
      card: "summary_large_image",
      site: "@balizero",
      title: `${title} | Bali Zero`,
      description: TWITTER_DESCRIPTION,
      creator: "@balizero",
      images: [`${baseUrl}/static/og-image.jpg`],
    },
    alternates: { canonical: url },
    ...(request.filtered && { robots: { index: false, follow: true } }),
  };
}

/**
 * The news index, rendered on the server: 24 articles to a page, and a search
 * that is a plain GET form, so the whole list never travels to the browser.
 */
export default async function NewsRoute({
  searchParams,
}: NewsRouteProps): Promise<React.JSX.Element> {
  const request = parseNewsParams(await searchParams);
  const news = request && (await getNewsPage(request));
  // Not notFound(): its boundary resets only when the pathname changes, so the
  // News link on that page would lead back to the same "doesn't exist".
  if (!request || !news) return <NotFoundBody />;

  const { query, category, page, total } = news;
  const searching = query !== "";

  return (
    <ArticleIndex
      articles={news.articles}
      page={page}
      totalPages={news.totalPages}
      pageHref={(n) => newsHref({ query, category, page: n })}
      current={
        request.category
          ? category && { key: category, value: "true" }
          : { key: "all", value: page === 1 && !searching ? "page" : "true" }
      }
      withLead={!searching}
      emptyMessage={
        searching
          ? "No articles match your search."
          : "No articles are available yet."
      }
      newsletterCategories={category && [category]}
    >
      <BreadcrumbJsonLd
        items={[
          { name: "Home", url: "https://balizero.com" },
          { name: "News", url: "https://balizero.com/news" },
        ]}
      />
      <h1>Bali Zero News</h1>
      <p>Visas, business, tax and life in Indonesia.</p>
      <Form action="/news" role="search" className={styles.search}>
        <label htmlFor="news-q">Search articles</label>
        <div className={styles.searchRow}>
          <SearchField query={query} />
          {category && <input type="hidden" name="category" value={category} />}
          <button type="submit">Search</button>
        </div>
      </Form>
      {/* The status stays mounted, so screen readers announce a new count. */}
      <div className={styles.results}>
        <p role="status">
          {searching &&
            `${total} ${total === 1 ? "result" : "results"} for “${query}”`}
        </p>
        {searching && <Link href="/news">Clear</Link>}
      </div>
    </ArticleIndex>
  );
}
