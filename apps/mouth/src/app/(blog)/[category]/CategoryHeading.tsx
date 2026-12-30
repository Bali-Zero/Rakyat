"use client";

import { useTranslation } from "@/i18n";
import type { ArticleCategory } from "@/lib/blog/types";

/** The only part of the index that follows the reader's language. */
export default function CategoryHeading({
  category,
}: {
  category: ArticleCategory;
}): React.JSX.Element {
  const { t } = useTranslation();
  return (
    <>
      <h1>{t(`news.categories.${category}`)}</h1>
      <p>{t(`news.categoryDescriptions.${category}`)}</p>
    </>
  );
}
