import fs from "fs";
import { articleHeadings } from "../src/lib/blog/article-language-urls";
import {
  getAllArticleSlugs,
  getArticleByLocale,
  getIndexableArticleLocales,
} from "../src/lib/blog/articles";
import {
  RELATED_ARTICLES_FILE,
  rankRelated,
  type RankedArticle,
} from "../src/lib/blog/related-articles";

/** `prebuild` step: chooses what to read after every published article. */
async function main(): Promise<void> {
  const articles = new Map<string, RankedArticle>();
  for (const { category, slug } of await getAllArticleSlugs()) {
    const key = `${category}/${slug}`;
    // English first; the text of an article is that of its English file.
    let text = "";
    let picks: string[] = [];
    const locales: string[] = [];
    for (const locale of getIndexableArticleLocales(category, slug)) {
      try {
        // The file exists, so this reads it and never asks the backend.
        const article = await getArticleByLocale(category, slug, locale);
        if (typeof article?.title !== "string") continue;
        if (locale === "en") {
          text = [
            article.title,
            article.excerpt,
            article.seoDescription ?? "",
            ...articleHeadings(article.content).map((h) => h.text),
          ].join(" ");
          // Frontmatter is hand-written: one slug may stand without its list.
          picks = [article.relatedArticleIds ?? []].flat();
        }
        locales.push(locale);
      } catch (error) {
        // As in the lists, a file that cannot be built is skipped alone.
        console.error(
          `[related] skipped ${key} (${locale}): ${
            error instanceof Error ? error.name : typeof error
          }`,
        );
      }
    }
    if (locales.length > 0) articles.set(key, { key, text, picks, locales });
  }
  if (articles.size === 0) throw new Error("no published article found");
  fs.writeFileSync(
    RELATED_ARTICLES_FILE,
    JSON.stringify(rankRelated([...articles.values()])),
  );
  console.log(`related articles: ${articles.size}`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
