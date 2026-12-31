import fs from "fs";
import path from "path";
import { getArticleByLocale, getIndexableArticleLocales } from "./articles";
import type { ArticleListItem } from "./types";

/**
 * `category/slug` → the articles to read next, best first. Written by
 * scripts/generate-related-articles.ts before every `next build`, so a visit
 * costs three file reads and no ranking.
 */
export const RELATED_ARTICLES_FILE = path.join(
  process.cwd(),
  "data/related-articles.json",
);

export interface RankedArticle {
  /** `category/slug`. */
  key: string;
  /** Title, excerpt and headings: what the article says it is about. */
  text: string;
  /** Slugs its editor chose, best first. They come before any computed one. */
  picks: readonly string[];
}

const SAME_CATEGORY = 1.3;

/**
 * Editors' picks, then the closest articles by shared rare words (TF-IDF
 * cosine), those of the same category a little ahead. Checked on 2026-12-31
 * against the 903 picks in the corpus: half are among its first eight.
 */
export function rankRelated(
  articles: readonly RankedArticle[],
  limit: number,
): Record<string, string[]> {
  const keyOfSlug = new Map(articles.map((a) => [a.key.split("/")[1], a.key]));
  const counts = articles.map((a) => {
    const words = new Map<string, number>();
    for (const word of a.text.toLowerCase().match(/[\p{L}\d]{3,}/gu) ?? []) {
      words.set(word, (words.get(word) ?? 0) + 1);
    }
    return words;
  });

  const holders = new Map<string, number>();
  for (const words of counts) {
    for (const word of words.keys()) {
      holders.set(word, (holders.get(word) ?? 0) + 1);
    }
  }

  // word → the articles that use it, with its weight in each.
  const index = new Map<string, [article: number, weight: number][]>();
  const vectors = counts.map((words, article) => {
    const vector = [...words].map(([word, n]): [string, number] => [
      word,
      (1 + Math.log(n)) * Math.log(articles.length / holders.get(word)!),
    ]);
    const length = Math.hypot(...vector.map(([, weight]) => weight)) || 1;
    for (const entry of vector) {
      entry[1] /= length;
      if (!index.has(entry[0])) index.set(entry[0], []);
      index.get(entry[0])!.push([article, entry[1]]);
    }
    return vector;
  });

  const related: Record<string, string[]> = {};
  articles.forEach((article, self) => {
    const category = article.key.split("/")[0];
    const scores = new Map<number, number>();
    for (const [word, weight] of vectors[self]) {
      for (const [other, otherWeight] of index.get(word)!) {
        scores.set(other, (scores.get(other) ?? 0) + weight * otherWeight);
      }
    }
    const closest = [...scores]
      .map(([other, score]): [string, number] => {
        const { key } = articles[other];
        return [
          key,
          key.startsWith(`${category}/`) ? score * SAME_CATEGORY : score,
        ];
      })
      .filter(([, score]) => score > 0)
      .sort((a, b) => b[1] - a[1])
      .map(([key]) => key);
    const picks = article.picks.flatMap((slug) => keyOfSlug.get(slug) ?? []);
    related[article.key] = [...new Set([...picks, ...closest])]
      .filter((key) => key !== article.key)
      .slice(0, limit);
  });
  return related;
}

let related: Record<string, string[]> | undefined;

function readRelated(): Record<string, string[]> {
  if (!related) {
    // `next dev` and the tests run without the file: no section, no error.
    related = fs.existsSync(RELATED_ARTICLES_FILE)
      ? (JSON.parse(fs.readFileSync(RELATED_ARTICLES_FILE, "utf8")) as Record<
          string,
          string[]
        >)
      : {};
  }
  return related;
}

/** Up to three articles to read next, all of them in the reader's language. */
export async function getRelatedArticles(
  category: string,
  slug: string,
  locale: string,
): Promise<ArticleListItem[]> {
  const found: ArticleListItem[] = [];
  for (const key of readRelated()[`${category}/${slug}`] ?? []) {
    const [otherCategory, otherSlug] = key.split("/");
    // The file only names articles published in English.
    if (
      locale !== "en" &&
      !getIndexableArticleLocales(otherCategory, otherSlug).includes(locale)
    ) {
      continue;
    }
    const article = await getArticleByLocale(otherCategory, otherSlug, locale);
    if (article) {
      // An undated article shows no date, as in the lists.
      found.push({
        ...article,
        publishedAt: article.publishedAt ?? new Date(NaN),
      });
    }
    if (found.length === 3) break;
  }
  return found;
}
