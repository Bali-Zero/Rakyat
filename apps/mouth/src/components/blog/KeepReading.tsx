import type { Locale } from "@/i18n/types";
import { articleHref } from "@/lib/blog/article-href";
import type { ArticleListItem } from "@/lib/blog/types";
import { ArticleRow } from "./ArticleIndex";
import styles from "./ArticleIndex.module.css";

const HEADING: Record<Locale, string> = {
  en: "Keep reading",
  id: "Baca juga",
  it: "Continua a leggere",
  fr: "À lire aussi",
  ru: "Читайте также",
};

/** What to read after an article, in the rows /news uses. */
export function KeepReading({
  articles,
  locale,
}: {
  articles: ArticleListItem[];
  locale: Locale;
}): React.JSX.Element {
  return (
    <section aria-labelledby="keep-reading" lang={locale}>
      <h2 id="keep-reading" className={styles.month}>
        {HEADING[locale]}
      </h2>
      <ul className={styles.list}>
        {articles.map((article) => (
          <ArticleRow
            key={article.slug}
            article={article}
            href={`${locale === "en" ? "" : `/${locale}`}${articleHref(article)}`}
          />
        ))}
      </ul>
    </section>
  );
}
