import Link from "next/link";
import { ArrowRight } from "lucide-react";
import ArticleIndex from "@/components/blog/ArticleIndex";
import styles from "@/components/blog/ArticleIndex.module.css";
import {
  categoryPageHref,
  type CategoryPage,
  type IndexedCategory,
} from "@/lib/blog/category-page";
import CategoryHeading from "./CategoryHeading";

/** The one page on this site that answers the category's question directly. */
const ANSWERS: Record<IndexedCategory, { href: string; label: string }> = {
  visas: { href: "/visa-oracle", label: "Find the visa for your stay" },
  business: { href: "/kbli", label: "Look up a KBLI business code" },
  taxes: { href: "/tax-calendar", label: "See the tax deadlines" },
  living: { href: "/contact", label: "Ask the team" },
  trends: { href: "/contact", label: "Ask the team" },
};

/** A category index, 24 articles to a page. */
export default function CategoryIndex({
  category,
  articles,
  page,
  totalPages,
}: CategoryPage): React.JSX.Element {
  const answer = ANSWERS[category];

  return (
    <ArticleIndex
      articles={articles}
      page={page}
      totalPages={totalPages}
      pageHref={(n) => categoryPageHref(category, n)}
      current={{ key: category, value: page === 1 ? "page" : "true" }}
      emptyMessage="No articles in this category yet."
      newsletterCategories={[category]}
    >
      <CategoryHeading category={category} />
      <Link href={answer.href} className={styles.answer}>
        {answer.label}
        <ArrowRight size={16} aria-hidden="true" />
      </Link>
    </ArticleIndex>
  );
}
