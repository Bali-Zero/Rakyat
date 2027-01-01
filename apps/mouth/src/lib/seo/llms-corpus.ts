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
const NON_CORPUS_LOCALE_FILE = /\.(it|ru|fr)\.mdx$/;

export const LLMS_TOPICS = [
  "visas",
  "business",
  "taxes",
  "property",
  "living",
  "trends",
] as const;

export type LlmsTopic = (typeof LLMS_TOPICS)[number];

export interface CollectLlmsArticlesOptions {
  /** Locales to include; defaults to both English and Indonesian. */
  locales?: readonly ("en" | "id")[];
  /** When set, only read category folders that normalize to this topic. */
  topic?: LlmsTopic;
  /** When false, leave `content` empty to avoid holding article bodies in memory. */
  includeContent?: boolean;
}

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

function formatPublishedAt(rawPublishedAt: unknown): string {
  if (rawPublishedAt instanceof Date) {
    return rawPublishedAt.toISOString().split("T")[0];
  }
  return rawPublishedAt ? String(rawPublishedAt) : "not stated";
}

function parseMdxFrontmatter(
  filePath: string,
  skippedFrontmatterFiles: string[],
): { frontmatter: Record<string, unknown>; content: string } | null {
  const fileContents = fs.readFileSync(filePath, "utf8");
  try {
    const parsed = matter(fileContents, {});
    return {
      frontmatter: parsed.data as Record<string, unknown>,
      content: parsed.content,
    };
  } catch (error) {
    const message =
      error instanceof Error ? error.message.split("\n")[0] : String(error);
    const relativePath = path.relative(process.cwd(), filePath);
    skippedFrontmatterFiles.push(`${relativePath}: ${message}`);
    console.warn(`Skipping ${relativePath}: ${message}`);
    return null;
  }
}

export function collectLlmsArticles(
  articlesDir: string,
  baseUrl = "https://balizero.com",
  options?: CollectLlmsArticlesOptions,
): LlmsCorpusCollection {
  const wantEn = options?.locales ? options.locales.includes("en") : true;
  const wantId = options?.locales ? options.locales.includes("id") : true;
  const topicFilter = options?.topic;
  const includeContent = options?.includeContent ?? true;

  if (!wantEn && !wantId) {
    return { enArticles: [], idArticles: [], skippedFrontmatterFiles: [] };
  }

  const categories = fs.readdirSync(articlesDir).filter((item) => {
    const itemPath = path.join(articlesDir, item);
    return fs.statSync(itemPath).isDirectory() && !item.startsWith(".");
  });

  const rawEnArticles: LlmsArticleEntry[] = [];
  const rawIdArticles: LlmsArticleEntry[] = [];
  const skippedFrontmatterFiles: string[] = [];

  for (const category of categories) {
    const normalizedCategory = normalizeCategory(category) as LlmsTopic;
    if (topicFilter && normalizedCategory !== topicFilter) continue;

    const categoryPath = path.join(articlesDir, category);
    const baseFiles: string[] = [];
    const idFiles: string[] = [];

    for (const file of fs.readdirSync(categoryPath)) {
      if (!file.endsWith(".mdx") || file.includes(".sync-conflict-")) continue;
      // Keep llms-full.txt strictly English and llms-id.txt strictly Indonesian.
      // Skip .it/.fr/.ru before reading from disk so unused translations never
      // consume static-generation memory or CPU.
      if (NON_CORPUS_LOCALE_FILE.test(file)) continue;
      if (LOCALE_FILE.test(file)) {
        if (wantId) idFiles.push(file);
      } else {
        baseFiles.push(file);
      }
    }

    // Track lightweight base-article flags and dates only when Indonesian
    // translations are requested, so hidden bases still suppress .id.mdx and
    // undated translations still inherit the English dates without retaining
    // parsed bodies in memory.
    const baseMeta = wantId
      ? new Map<
          string,
          { hidden: boolean; publishedAt: unknown; updatedAt: unknown }
        >()
      : null;

    for (const file of baseFiles) {
      const parsed = parseMdxFrontmatter(
        path.join(categoryPath, file),
        skippedFrontmatterFiles,
      );
      if (!parsed) continue;
      const { frontmatter, content } = parsed;
      const hidden =
        !isPublishedFrontmatter(frontmatter) || Boolean(frontmatter.noIndex);

      if (baseMeta) {
        baseMeta.set(file, {
          hidden,
          publishedAt: frontmatter.publishedAt,
          updatedAt: frontmatter.updatedAt,
        });
      }

      if (hidden || !wantEn) continue;
      if (fileLocale(file) !== "en") continue;

      rawEnArticles.push({
        title: String(frontmatter.title ?? ""),
        isCanonical: file === `${publicSlug(file)}.mdx`,
        category: normalizedCategory,
        url: localizedArticleUrl(category, file, baseUrl),
        publishedAt: formatPublishedAt(frontmatter.publishedAt),
        freshnessAt: effectiveFreshnessAt(
          frontmatter.publishedAt,
          frontmatter.updatedAt,
        ),
        excerpt: String(frontmatter.excerpt ?? frontmatter.description ?? ""),
        content: includeContent ? content.trim() : "",
      });
    }

    for (const file of idFiles) {
      const parsed = parseMdxFrontmatter(
        path.join(categoryPath, file),
        skippedFrontmatterFiles,
      );
      if (!parsed) continue;
      const { frontmatter, content } = parsed;
      if (!isPublishedFrontmatter(frontmatter) || frontmatter.noIndex) continue;

      const base = baseMeta?.get(file.replace(LOCALE_FILE, ".mdx"));
      if (base?.hidden) continue;
      if (fileLocale(file) !== "id") continue;

      const rawPublishedAt = frontmatter.publishedAt ?? base?.publishedAt;
      rawIdArticles.push({
        title: String(frontmatter.title ?? ""),
        isCanonical: file === `${publicSlug(file)}.mdx`,
        category: normalizedCategory,
        url: localizedArticleUrl(category, file, baseUrl),
        publishedAt: formatPublishedAt(rawPublishedAt),
        freshnessAt: effectiveFreshnessAt(
          rawPublishedAt,
          frontmatter.updatedAt ?? base?.updatedAt,
        ),
        excerpt: String(frontmatter.excerpt ?? frontmatter.description ?? ""),
        content: includeContent ? content.trim() : "",
      });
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
  const { enArticles, skippedFrontmatterFiles } = collectLlmsArticles(
    articlesDir,
    "https://balizero.com",
    target === "index"
      ? { locales: ["en"], includeContent: false }
      : { locales: ["en"], topic: target, includeContent: true },
  );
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
