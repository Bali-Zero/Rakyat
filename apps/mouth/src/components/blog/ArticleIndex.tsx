import type { ReactNode } from "react";
import Image from "next/image";
import Link from "next/link";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { NewsletterSidebar } from "@/components/blog/NewsletterForm";
import { articleHref } from "@/lib/blog/article-href";
import {
  ARTICLE_CATEGORIES,
  categoryPageHref,
  pageLinks,
} from "@/lib/blog/category-page";
import {
  formatArticleDate,
  formatArticleMonth,
} from "@/lib/blog/format-article-date";
import type { ArticleCategory, ArticleListItem } from "@/lib/blog/types";
import styles from "./ArticleIndex.module.css";

const LABELS: Record<ArticleCategory, string> = {
  visas: "Visas",
  business: "Business",
  taxes: "Taxes",
  property: "Property",
  living: "Living",
  trends: "Trends",
};

/** Consecutive articles of the same month. The list is already newest first. */
function byMonth(
  articles: ArticleListItem[],
): { month: string; articles: ArticleListItem[] }[] {
  const groups: { month: string; articles: ArticleListItem[] }[] = [];
  for (const article of articles) {
    const month = formatArticleMonth(article.publishedAt) || "Undated";
    const last = groups[groups.length - 1];
    if (last?.month === month) last.articles.push(article);
    else groups.push({ month, articles: [article] });
  }
  return groups;
}

function Meta({ article }: { article: ArticleListItem }): React.JSX.Element {
  const date = formatArticleDate(article.publishedAt);
  return (
    <p className={styles.meta}>
      {date ? `${date} · ` : ""}
      {article.readingTime} min read
    </p>
  );
}

/** One article of a dated list: title, excerpt, date and a small cover. */
export function ArticleRow({
  article,
  href,
}: {
  article: ArticleListItem;
  href: string;
}): React.JSX.Element {
  return (
    <li>
      <Link href={href} className={styles.row}>
        <div>
          <h3 lang={article.titleLocale}>{article.title}</h3>
          <p className={styles.excerpt}>{article.excerpt}</p>
          <Meta article={article} />
        </div>
        <div className={styles.cover}>
          {article.coverImage && (
            <Image src={article.coverImage} alt="" width={176} height={110} />
          )}
        </div>
      </Link>
    </li>
  );
}

interface ArticleIndexProps {
  /** The articles of this page only, newest first. */
  articles: ArticleListItem[];
  page: number;
  totalPages: number;
  pageHref: (page: number) => string;
  /** The menu entry to mark; "true" when the reader is inside it, not on it. */
  current?: { key: ArticleCategory | "all"; value: "page" | "true" };
  /** Whether page 1 opens with its newest article. Search results do not. */
  withLead?: boolean;
  emptyMessage: string;
  newsletterCategories?: ArticleCategory[];
  /** Masthead content under the eyebrow. */
  children: ReactNode;
}

/**
 * The list behind /news and the category indexes: the newest article, then a
 * dated list, one page at a time.
 *
 * Rendered on the server. Covers carry an empty alt because the title sits in
 * the same link; if one fails to load, its plain backing stays.
 */
export default function ArticleIndex({
  articles,
  page,
  totalPages,
  pageHref,
  current,
  withLead = true,
  emptyMessage,
  newsletterCategories,
  children,
}: ArticleIndexProps): React.JSX.Element {
  const lead = withLead && page === 1 ? articles[0] : undefined;
  const groups = byMonth(lead ? articles.slice(1) : articles);

  return (
    <div className={styles.page}>
      <header className={styles.masthead}>
        <p className={styles.eyebrow}>
          Bali Zero · Journal
          {page > 1 && ` · Page ${page} of ${totalPages}`}
        </p>
        {children}
      </header>

      <nav aria-label="Article categories" className={styles.categories}>
        <Link
          href="/news"
          aria-current={current?.key === "all" ? current.value : undefined}
        >
          All
        </Link>
        {ARTICLE_CATEGORIES.map((c) => (
          <Link
            key={c}
            href={categoryPageHref(c, 1)}
            aria-current={c === current?.key ? current.value : undefined}
          >
            {LABELS[c]}
          </Link>
        ))}
      </nav>

      {lead && (
        <article className={styles.lead}>
          <Link href={articleHref(lead)}>
            <div className={styles.leadCover}>
              {lead.coverImage && (
                <Image
                  src={lead.coverImage}
                  alt=""
                  fill
                  preload
                  sizes="(max-width: 900px) 100vw, 760px"
                />
              )}
            </div>
            <div className={styles.leadText}>
              <h2>{lead.title}</h2>
              <p>{lead.excerpt}</p>
              <Meta article={lead} />
            </div>
          </Link>
        </article>
      )}

      <div className={styles.body}>
        <div>
          {articles.length === 0 && (
            <h2 className={styles.month}>{emptyMessage}</h2>
          )}
          {groups.map((group) => (
            <section key={group.month} aria-label={group.month}>
              <h2 className={styles.month}>{group.month}</h2>
              <ul className={styles.list}>
                {group.articles.map((article) => (
                  <ArticleRow
                    key={article.id}
                    article={article}
                    href={articleHref(article)}
                  />
                ))}
              </ul>
            </section>
          ))}

          {totalPages > 1 && (
            <nav aria-label="Pages" className={styles.pages}>
              {page > 1 && (
                <Link href={pageHref(page - 1)} rel="prev">
                  <ArrowLeft size={16} aria-hidden="true" />
                  Newer
                </Link>
              )}
              {pageLinks(page, totalPages).map((n, i) =>
                n === null ? (
                  <span key={`gap-${i}`} aria-hidden="true">
                    …
                  </span>
                ) : (
                  <Link
                    key={n}
                    href={pageHref(n)}
                    aria-label={`Page ${n}`}
                    aria-current={n === page ? "page" : undefined}
                    className={styles.number}
                  >
                    {n}
                  </Link>
                ),
              )}
              {page < totalPages && (
                <Link href={pageHref(page + 1)} rel="next">
                  Older
                  <ArrowRight size={16} aria-hidden="true" />
                </Link>
              )}
            </nav>
          )}
        </div>

        <aside className={styles.aside}>
          {/* Keyed: the form reads its default topics only when it mounts. */}
          <NewsletterSidebar
            key={newsletterCategories?.join()}
            defaultCategories={newsletterCategories}
          />
        </aside>
      </div>
    </div>
  );
}
