import fs from "fs";
import { articleHeadings } from "../src/lib/blog/article-language-urls";
import {
  getAllArticleSlugs,
  getArticleBySlug,
  getIndexableArticleLocales,
} from "../src/lib/blog/articles";
import {
  RELATED_ARTICLES_FILE,
  rankRelated,
  type RankedArticle,
} from "../src/lib/blog/related-articles";

/**
 * Build step: ranks what to read after every published English article.
 * Eight are kept because a translated page shows only the translated ones.
 */
async function main(): Promise<void> {
  const articles = new Map<string, RankedArticle>();
  for (const { category, slug } of await getAllArticleSlugs()) {
    if (!getIndexableArticleLocales(category, slug).includes("en")) continue;
    // The file exists, so this reads it and never asks the backend.
    const article = await getArticleBySlug(category, slug);
    if (!article) continue;
    const key = `${category}/${slug}`;
    articles.set(key, {
      key,
      text: [
        article.title,
        article.excerpt,
        article.seoDescription ?? "",
        ...articleHeadings(article.content).map((heading) => heading.text),
      ].join(" "),
      picks: article.relatedArticleIds ?? [],
    });
  }
  if (articles.size === 0) throw new Error("no published article found");
  fs.writeFileSync(
    RELATED_ARTICLES_FILE,
    JSON.stringify(rankRelated([...articles.values()], 8)),
  );
  console.log(`related articles: ${articles.size}`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
