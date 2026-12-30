import Image from "next/image";
import Link from "next/link";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { NewsletterSidebar } from "@/components/blog/NewsletterForm";
import { articleHref } from "@/lib/blog/article-href";
import {
  ARTICLE_CATEGORIES,
  categoryPageHref,
  pageLinks,
  type CategoryPage,
  type IndexedCategory,
} from "@/lib/blog/category-page";
import {
  formatArticleDate,
  formatArticleMonth,
} from "@/lib/blog/format-article-date";
import type { ArticleCategory, ArticleListItem } from "@/lib/blog/types";
import CategoryHeading from "./CategoryHeading";
import styles from "./CategoryIndex.module.css";

const LABELS: Record<ArticleCategory, string> = {
  visas: "Visas",
  business: "Business",
  taxes: "Taxes",
  property: "Property",
  living: "Living",
  trends: "Trends",
};

/** The one page on this site that answers the category's question directly. */
const ANSWERS: Record<IndexedCategory, { href: string; label: string }> = {
  visas: { href: "/visa-oracle", label: "Find the visa for your stay" },
  business: { href: "/kbli", label: "Look up a KBLI business code" },
  taxes: { href: "/tax-calendar", label: "See the tax deadlines" },
  living: { href: "/contact", label: "Ask the team" },
  trends: { href: "/contact", label: "Ask the team" },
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

/**
 * A category index: the newest article, then a dated list, 24 to a page.
 *
 * Rendered on the server. Covers carry an empty alt because the title sits in
 * the same link; if one fails to load, its plain backing stays.
 */
export default function CategoryIndex({
  category,
  articles,
  page,
  totalPages,
  total,
}: CategoryPage): React.JSX.Element {
  const lead = page === 1 ? articles[0] : undefined;
  const groups = byMonth(lead ? articles.slice(1) : articles);
  const answer = ANSWERS[category];

  return (
    <div className={styles.page}>
      <header className={styles.masthead}>
        <p className={styles.eyebrow}>
          Bali Zero · Journal
          {page > 1 && ` · Page ${page} of ${totalPages}`}
        </p>
        <CategoryHeading category={category} />
        <Link href={answer.href} className={styles.answer}>
          {answer.label}
          <ArrowRight size={16} aria-hidden="true" />
        </Link>
      </header>

      <nav aria-label="Article categories" className={styles.categories}>
        <Link href="/news">All</Link>
        {ARTICLE_CATEGORIES.map((c) => (
          <Link
            key={c}
            href={categoryPageHref(c, 1)}
            aria-current={
              c === category ? (page === 1 ? "page" : "true") : undefined
            }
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
          {total === 0 && <p>No articles in this category yet.</p>}
          {groups.map((group) => (
            <section key={group.month} aria-label={group.month}>
              <h2 className={styles.month}>{group.month}</h2>
              <ul className={styles.list}>
                {group.articles.map((article) => (
                  <li key={article.id}>
                    <Link href={articleHref(article)} className={styles.row}>
                      <div>
                        <h3>{article.title}</h3>
                        <p className={styles.excerpt}>{article.excerpt}</p>
                        <Meta article={article} />
                      </div>
                      <div className={styles.cover}>
                        {article.coverImage && (
                          <Image
                            src={article.coverImage}
                            alt=""
                            width={176}
                            height={110}
                          />
                        )}
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ))}

          {totalPages > 1 && (
            <nav aria-label="Pages" className={styles.pages}>
              {page > 1 && (
                <Link href={categoryPageHref(category, page - 1)} rel="prev">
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
                    href={categoryPageHref(category, n)}
                    aria-label={`Page ${n}`}
                    aria-current={n === page ? "page" : undefined}
                    className={styles.number}
                  >
                    {n}
                  </Link>
                ),
              )}
              {page < totalPages && (
                <Link href={categoryPageHref(category, page + 1)} rel="next">
                  Older
                  <ArrowRight size={16} aria-hidden="true" />
                </Link>
              )}
            </nav>
          )}
        </div>

        <aside className={styles.aside}>
          <NewsletterSidebar defaultCategories={[category]} />
        </aside>
      </div>
    </div>
  );
}
