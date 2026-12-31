import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import {
  fileLocale,
  localizedArticleUrl,
  normalizeCategory,
  publicSlug,
} from "../blog/categories";
import { isPublishedFrontmatter } from "../blog/publication";

const LOCALE_FILE = /\.(id|it|ru|fr)\.mdx$/;

export const LLMS_TOPICS = [
  "visas",
  "business",
  "taxes",
  "property",
  "living",
  "trends",
] as const;

export type LlmsTopic = (typeof LLMS_TOPICS)[number];

export interface LlmsArticleEntry {
  title: string;
  isCanonical: boolean;
  category: LlmsTopic;
  url: string;
  publishedAt: string;
  freshnessAt: string;
  excerpt: string;
  content: string;
}

export interface LlmsCorpusCollection {
  enArticles: LlmsArticleEntry[];
  idArticles: LlmsArticleEntry[];
  skippedFrontmatterFiles: string[];
}

export function endOfBaliDayMs(nowMs: number = Date.now()): number {
  const baliCalendar = new Date(nowMs + 8 * 60 * 60 * 1000);
  return Date.UTC(
    baliCalendar.getUTCFullYear(),
    baliCalendar.getUTCMonth(),
    baliCalendar.getUTCDate(),
    23,
    59,
    59,
    999,
  );
}

export function parseValidTime(
  value: unknown,
  maxValidMs: number = endOfBaliDayMs(),
): number | null {
  let t: number;
  if (value instanceof Date) {
    t = value.getTime();
  } else if (typeof value === "string" || typeof value === "number") {
    t = new Date(value).getTime();
  } else {
    return null;
  }
  // Ignore future placeholder timestamps so they cannot hijack freshness order.
  if (Number.isNaN(t) || t > maxValidMs) return null;
  return t;
}

/**
 * Returns the latest valid timestamp between publishedAt and updatedAt so
 * evergreen pillars updated after initial publication stay at the top.
 * An undated article sorts last: the day of the build is not a date it carries.
 */
export function effectiveFreshnessAt(
  publishedAt: unknown,
  updatedAt: unknown,
): string {
  const pubTime = parseValidTime(publishedAt);
  const updTime = parseValidTime(updatedAt);
  if (pubTime !== null && updTime !== null) {
    return new Date(Math.max(pubTime, updTime)).toISOString();
  }
  if (pubTime !== null) return new Date(pubTime).toISOString();
  if (updTime !== null) return new Date(updTime).toISOString();
  return new Date(0).toISOString();
}

export function byFreshnessThenUrl(
  a: { freshnessAt: string; url: string },
  b: { freshnessAt: string; url: string },
): number {
  const byDate =
    new Date(b.freshnessAt).getTime() - new Date(a.freshnessAt).getTime();
  return byDate !== 0 ? byDate : a.url.localeCompare(b.url);
}

function dedupeSortedByUrl(articles: LlmsArticleEntry[]): LlmsArticleEntry[] {
  const byUrl = new Map<string, LlmsArticleEntry>();
  for (const article of articles) {
    // First sighting wins because `articles` is already sorted freshness-DESC.
    if (!byUrl.has(article.url)) {
      byUrl.set(article.url, article);
    }
  }
  return [...byUrl.values()];
}

export function resolveArticlesDir(cwd: string = process.cwd()): string {
  const direct = path.join(cwd, "src/content/articles");
  if (fs.existsSync(direct)) return direct;
  const nested = path.join(cwd, "apps/mouth/src/content/articles");
  if (fs.existsSync(nested)) return nested;
  return direct;
}

export function collectLlmsArticles(
  articlesDir: string,
  baseUrl = "https://balizero.com",
): LlmsCorpusCollection {
  const categories = fs.readdirSync(articlesDir).filter((item) => {
    const itemPath = path.join(articlesDir, item);
    return fs.statSync(itemPath).isDirectory() && !item.startsWith(".");
  });

  const rawEnArticles: LlmsArticleEntry[] = [];
  const rawIdArticles: LlmsArticleEntry[] = [];
  const skippedFrontmatterFiles: string[] = [];

  for (const category of categories) {
    const categoryPath = path.join(articlesDir, category);
    const files = fs
      .readdirSync(categoryPath)
      .filter(
        (file) => file.endsWith(".mdx") && !file.includes(".sync-conflict-"),
      );

    const parsedFiles: {
      file: string;
      frontmatter: Record<string, unknown>;
      content: string;
    }[] = [];

    for (const file of files) {
      const filePath = path.join(categoryPath, file);
      const fileContents = fs.readFileSync(filePath, "utf8");
      let parsed: ReturnType<typeof matter>;
      try {
        parsed = matter(fileContents, {});
      } catch (error) {
        const message =
          error instanceof Error ? error.message.split("\n")[0] : String(error);
        const relativePath = path.relative(process.cwd(), filePath);
        skippedFrontmatterFiles.push(`${relativePath}: ${message}`);
        console.warn(`Skipping ${relativePath}: ${message}`);
        continue;
      }
      parsedFiles.push({
        file,
        frontmatter: parsed.data as Record<string, unknown>,
        content: parsed.content,
      });
    }

    const frontmatterByFile = new Map(
      parsedFiles.map(({ file, frontmatter }) => [file, frontmatter]),
    );

    // Only published, indexable articles count; a translation is hidden when
    // its base English article is unpublished or noIndex.
    const hiddenBases = new Set(
      parsedFiles
        .filter(
          ({ file, frontmatter }) =>
            !LOCALE_FILE.test(file) &&
            (!isPublishedFrontmatter(frontmatter) ||
              Boolean(frontmatter.noIndex)),
        )
        .map(({ file }) => file),
    );

    for (const { file, frontmatter, content } of parsedFiles) {
      if (!isPublishedFrontmatter(frontmatter) || frontmatter.noIndex) continue;
      if (hiddenBases.has(file.replace(LOCALE_FILE, ".mdx"))) continue;

      const locale = fileLocale(file);
      // Keep llms-full.txt strictly English and llms-id.txt strictly Indonesian.
      // Translated .it/.fr/.ru variants must not inflate the English corpus.
      if (locale !== "en" && locale !== "id") continue;

      const base = frontmatterByFile.get(file.replace(LOCALE_FILE, ".mdx"));
      const rawPublishedAt = frontmatter.publishedAt ?? base?.publishedAt;
      const publishedAt =
        rawPublishedAt instanceof Date
          ? rawPublishedAt.toISOString().split("T")[0]
          : rawPublishedAt
            ? String(rawPublishedAt)
            : "not stated";

      const normalizedCategory = normalizeCategory(category) as LlmsTopic;
      const entry: LlmsArticleEntry = {
        title: String(frontmatter.title ?? ""),
        isCanonical: file === `${publicSlug(file)}.mdx`,
        category: normalizedCategory,
        url: localizedArticleUrl(category, file, baseUrl),
        publishedAt,
        freshnessAt: effectiveFreshnessAt(
          rawPublishedAt,
          frontmatter.updatedAt ?? base?.updatedAt,
        ),
        excerpt: String(frontmatter.excerpt ?? frontmatter.description ?? ""),
        content: content.trim(),
      };

      if (locale === "id") {
        rawIdArticles.push(entry);
      } else {
        rawEnArticles.push(entry);
      }
    }
  }

  rawEnArticles.sort(byFreshnessThenUrl);
  rawIdArticles.sort(byFreshnessThenUrl);

  return {
    enArticles: dedupeSortedByUrl(rawEnArticles),
    idArticles: dedupeSortedByUrl(rawIdArticles),
    skippedFrontmatterFiles,
  };
}

export function formatLlmsCorpus(
  articles: readonly LlmsArticleEntry[],
  headerLines: readonly string[],
  labels: { summaryHeading: string; contentLabel: string },
): string {
  const parts: string[] = [`${headerLines.join("\n")}\n\n`];
  for (const a of articles) {
    parts.push(
      `\n---\nTITLE: ${a.title}\nCATEGORY: ${a.category}\nURL: ${a.url}\nPUBLISHED: ${a.publishedAt}\n\n### ${labels.summaryHeading}\n${a.excerpt}\n\n${labels.contentLabel}:\n${a.content}\n`,
    );
  }
  return parts.join("");
}

function latestIsoDate(articles: readonly LlmsArticleEntry[]): string {
  if (articles.length === 0) return "not stated";
  const topTime = new Date(articles[0].freshnessAt).getTime();
  return topTime > 0 ? new Date(topTime).toISOString().split("T")[0] : "not stated";
}

export function buildTopicDirectory(
  enArticles: readonly LlmsArticleEntry[],
  baseUrl = "https://balizero.com",
): string {
  const topicLines = LLMS_TOPICS.map((topic) => {
    const items = enArticles.filter((a) => a.category === topic);
    const updated = latestIsoDate(items);
    return `- [${topic}](${baseUrl}/llms-${topic}.txt) — ${items.length} published English guides (latest update: ${updated})`;
  });

  return [
    "# Bali Zero — Topic-Scoped AI Corpus Directory",
    `# Latest article update: ${latestIsoDate(enArticles)}`,
    `# Total published English guides: ${enArticles.length}`,
    "",
    "Use these topic-scoped plain-text corpora instead of downloading the full site archive when answering a domain-specific question about Indonesia or Bali.",
    "",
    "## Topic Feeds (English)",
    ...topicLines,
    "",
    "## Core AI Discovery Files",
    `- [Executive Directory](${baseUrl}/llms.txt)`,
    `- [KBLI 2025 Master Dataset](${baseUrl}/llms-kbli.txt)`,
    `- [Bahasa Indonesia Full Corpus](${baseUrl}/llms-id.txt)`,
    `- [English Full Corpus](${baseUrl}/llms-full.txt)`,
    "",
  ].join("\n");
}

export function buildTopicCorpus(
  enArticles: readonly LlmsArticleEntry[],
  topic: LlmsTopic,
): string {
  const topicArticles = enArticles.filter((a) => a.category === topic);
  return formatLlmsCorpus(
    topicArticles,
    [
      `# Bali Zero — AI Topic Corpus (${topic}, EN)`,
      `# Latest article update: ${latestIsoDate(topicArticles)}`,
      `# Articles: ${topicArticles.length}`,
    ],
    {
      summaryHeading: "ZANTARA AI SUMMARY",
      contentLabel: "CONTENT",
    },
  );
}

const LLMS_FEED_HEADERS = {
  "Content-Type": "text/plain; charset=utf-8",
  "Cache-Control":
    "public, max-age=3600, s-maxage=3600, stale-while-revalidate=86400",
};

export function createLlmsTopicResponse(
  target: "index" | LlmsTopic,
  articlesDir: string = resolveArticlesDir(),
): Response {
  const { enArticles, skippedFrontmatterFiles } =
    collectLlmsArticles(articlesDir);
  if (skippedFrontmatterFiles.length > 0) {
    throw new Error(
      `Refusing to serve AI topic feed with ${skippedFrontmatterFiles.length} malformed MDX frontmatter file(s): ${skippedFrontmatterFiles.join(", ")}`,
    );
  }
  const body =
    target === "index"
      ? buildTopicDirectory(enArticles)
      : buildTopicCorpus(enArticles, target);
  return new Response(body, { status: 200, headers: LLMS_FEED_HEADERS });
}
