import fs from "fs";
import path from "path";
import { getArticleByLocale } from "./articles";
import type { ArticleListItem } from "./types";

/** language → `category/slug` → the articles to read next, best first. */
type Related = Record<string, Record<string, string[]>>;

/**
 * Written by scripts/generate-related-articles.ts before every `next build`,
 * so a visit reads the three chosen files and ranks nothing.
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
  /** The languages its page exists in. */
  locales: readonly string[];
}

const SAME_CATEGORY = 1.3;

/**
 * The first three for each language an article exists in: editors' picks, then
 * the closest articles by shared rare words (TF-IDF cosine), those of the same
 * category a little ahead. Checked on 2026-12-31 against the 903 picks in the
 * corpus: half are among its first eight.
 */
export function rankRelated(articles: readonly RankedArticle[]): Related {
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

  const localesOf = new Map(articles.map((a) => [a.key, a.locales]));
  const related: Related = {};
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
    const ranked = [...new Set([...picks, ...closest])].filter(
      (key) => key !== article.key,
    );
    for (const locale of article.locales) {
      related[locale] ??= {};
      related[locale][article.key] = ranked
        .filter((key) => localesOf.get(key)!.includes(locale))
        .slice(0, 3);
    }
  });
  return related;
}

let related: Related | undefined;

function readRelated(): Related {
  // `next dev` and the tests run without the file: no section, no error.
  related ??= fs.existsSync(RELATED_ARTICLES_FILE)
    ? (JSON.parse(fs.readFileSync(RELATED_ARTICLES_FILE, "utf8")) as Related)
    : {};
  return related;
}

/** Up to three articles to read next, all of them in the reader's language. */
export async function getRelatedArticles(
  category: string,
  slug: string,
  locale: string,
): Promise<ArticleListItem[]> {
  const keys = readRelated()[locale]?.[`${category}/${slug}`] ?? [];
  const articles = await Promise.all(
    keys.map((key) => {
      const [otherCategory, otherSlug] = key.split("/");
      return getArticleByLocale(otherCategory, otherSlug, locale);
    }),
  );
  return articles.flatMap((article) =>
    // An undated article shows no date, as in the lists.
    article
      ? { ...article, publishedAt: article.publishedAt ?? new Date(NaN) }
      : [],
  );
}
