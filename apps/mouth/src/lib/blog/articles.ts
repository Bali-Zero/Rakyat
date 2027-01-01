/**
 * Blog Article Reader - Hybrid: Backend API + Local MDX fallback
 * For Nuzantara/Bali Zero Insights Blog
 *
 * Priority: Backend API (news_items table) > Local MDX files
 * Backend articles come from the intel pipeline (scraper → staging → approval → publish)
 * MDX articles are legacy static content
 */

import fs from "fs";
import path from "path";
import matter from "gray-matter";
import { unstable_cache } from "next/cache";
import type { Article, ArticleListItem, ArticleCategory } from "./types";
import {
  backendCategoriesFor,
  CATEGORY_MAP,
  normalizeCategory,
} from "./categories";
import { isPublishedFrontmatter } from "./publication";
import {
  sanitizeArticleAuthor,
  sanitizeArticleMarkdown,
  sanitizeArticleSummary,
} from "./sanitize-article";
import { stripImports } from "./strip-imports";

// gray-matter caches by content string when called without options, so a file with broken YAML
// throws on the first parse and returns empty data from the cache on the second. An options object
// bypasses the cache, keeping the throw that callers use to skip corrupted articles.
function parseFrontmatter(fileContents: string) {
  return matter(fileContents, {});
}

const ARTICLES_PATH = path.join(process.cwd(), "src/content/articles");
const ARTICLE_FOLDER_NAMES = Object.freeze([
  "immigration",
  "business",
  "business_regulations",
  "news",
  "tax-legal",
  "tax",
  "property",
  "lifestyle",
  "digital-nomad",
  "bali_news",
  "emerging_trends",
  "tech",
  "social_media",
] as const);
type ArticleFolderName = (typeof ARTICLE_FOLDER_NAMES)[number];
const ARTICLE_FOLDER_SET = new Set<string>(ARTICLE_FOLDER_NAMES);

const BACKEND_URL =
  process.env.BACKEND_RAG_URL ||
  process.env.NEXT_PUBLIC_BACKEND_URL ||
  "https://nuzantara-rag.fly.dev";

// The folder→category table lives in `./categories` so the build-time AI-export
// generator can read the same one; this module imports `next/cache`, which that
// script cannot. See that file's header for what the duplicate cost us.

/**
 * Coerce a raw `tags` value (from MDX frontmatter or the backend `ai_tags`
 * field) into a guaranteed `string[]`. Both sources are untrusted at runtime:
 *  - MDX frontmatter `tags:` can be mis-indented so gray-matter parses it as an
 *    object (real bug: bali-ota-purge-2026.mdx had every later field nested
 *    under `tags`, making it a non-iterable object).
 *  - The backend `ai_tags` is typed `string[] | null` but can arrive as a JSON
 *    string, a single string, or null.
 * Anything that is not an array of strings becomes `[]` (a single string is
 * wrapped). This is the single boundary where tags become iterable — every
 * downstream consumer (`.map`, `.length`, `[...tags]`) is then safe.
 */
// Render-layer backstop for the 2026-07-21 "/insights?tag= prompt leak": an old
// translation pipeline wrote raw LLM chain-of-thought into `tags:` frontmatter
// ("Wait, the input text is:", "Input:", "Thinking..."). Those tags rendered as
// `/insights?tag=<garbage>` links that Google crawled. The durable fixes are the
// CI guard (scripts/lint_content_reasoning_leak.py) + content re-translation, but
// this is the LAST boundary before a tag becomes a crawlable URL, so it drops any
// unmistakable reasoning-leak tag and trims the title-split punctuation artefacts
// ("unexpected:" -> "unexpected"). Conservative by design — legit multi-word tags
// ("pt pma", "second home visa", "output vat") must survive (see articles.test.ts).
const REASONING_LEAK_TAG = [
  /(^|\W)(input|output)\s*:/i, // "Input:" / "Output:" (colon = the leak form; "output vat" is safe)
  /(^|\W)wait\s*,/i, // "Wait, looking at the input..."
  /\bthinking\.\.\./i,
  /\bthe (input|source|original)\b/i,
  /\blooking at the\b/i,
  /\bword for word\b/i,
  /\bno explanations?\b[\s.,:*]*(only|output|the translation)/i,
  /\bas an ai\b/i,
  /\brispondi solo\b/i,
  /\btesto da tradurre\b/i,
  /\*+\s*self[-\s]?correction/i,
] as const;

function isReasoningLeakTag(tag: string): boolean {
  if (tag.length > 45) return true; // tags are short labels, not sentences
  if (tag.trim().split(/\s+/).length >= 5) return true; // sentence-like
  return REASONING_LEAK_TAG.some((rx) => rx.test(tag));
}

/** Strip title-split punctuation artefacts: "unexpected:" -> "unexpected". Keeps
 *  internal apostrophes/hyphens/spaces ("tempeh's", "pt pma"). */
function cleanTag(tag: string): string {
  return tag
    .replace(/^[\s"'*.:,;–—-]+/, "")
    .replace(/[\s"'*.:,;–—-]+$/, "")
    .trim();
}

export function normalizeTags(raw: unknown): string[] {
  const arr = Array.isArray(raw)
    ? raw.filter((t): t is string => typeof t === "string")
    : typeof raw === "string" && raw.trim().length > 0
      ? [raw.trim()]
      : [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const t of arr) {
    if (isReasoningLeakTag(t)) continue; // drop garbage before it can become a URL
    const c = cleanTag(t);
    if (!c) continue;
    const key = c.toLowerCase();
    if (seen.has(key)) continue; // de-dup after cleaning ("roots:" and "roots")
    seen.add(key);
    out.push(c);
  }
  return out;
}

/**
 * Resolve a requested category param to its canonical category, if known.
 * Returns null for unknown categories (caller keeps current behavior).
 * Used by the article page to issue a permanent redirect from alias
 * categories (e.g. /immigration/X) to the canonical URL (/visas/X).
 */
export function resolveCategoryAlias(
  rawCategory: string,
): ArticleCategory | null {
  return Object.prototype.hasOwnProperty.call(CATEGORY_MAP, rawCategory)
    ? CATEGORY_MAP[rawCategory]
    : null;
}

/** Strip markdown headings and formatting from excerpt text (used for frontmatter/backend strings) */
function cleanExcerpt(text: string | null): string {
  if (!text) return "";
  return text
    .replace(/^#{1,6}\s+.*$/gm, "") // remove ## heading lines entirely
    .replace(/\*\*(.*?)\*\*/g, "$1") // **bold**
    .replace(/\*(.*?)\*/g, "$1") // *italic*
    .replace(/\[(.*?)\]\(.*?\)/g, "$1") // [link](url)
    .replace(/\[([^\]]+)\]\([^)]*$/g, "$1") // truncated [link](url... at end of string
    .replace(/`(.*?)`/g, "$1") // `code`
    .replace(/\n{2,}/g, " ") // collapse blank lines
    .trim();
}

/**
 * Extract the first meaningful paragraph from MDX body content.
 * Skips all heading lines (## ...) and their immediate content blocks,
 * picks the first paragraph longer than 60 characters.
 */
export function extractBodyExcerpt(body: string): string {
  if (!body) return "";

  // Split into lines and process
  const lines = body.split("\n");
  let inHeadingBlock = false;
  // Depth of the JSX component we are inside, if any. A component's OPENING
  // line is not the whole component — see the skip rule below.
  let jsxDepth = 0;
  const paragraphLines: string[] = [];

  for (const line of lines) {
    const trimmed = line.trim();

    // A JSX block spans MANY lines, and only its first one starts with `<`:
    //
    //     <InfoCard
    //       title="Quick Summary"
    //       items={[{ label: "Should I Worry?", value: "Yes" }]}
    //     />
    //
    // Skipping on `^<[A-Z]` alone therefore dropped `<InfoCard` and accepted
    // everything after it as prose. Measured live 2026-08-11: 52 articles whose
    // meta description — the sentence Google prints under the link — read
    // `title="Quick Summary" items={[ { label: "Should I Worry?", value: "Yes" }…`.
    // So the block is tracked to its close, not just recognised at its start.
    if (jsxDepth > 0) {
      jsxDepth += (trimmed.match(/\{/g) || []).length;
      jsxDepth -= (trimmed.match(/\}/g) || []).length;
      if (/\/>\s*$|^<\/[A-Za-z]/.test(trimmed) && jsxDepth <= 1) jsxDepth = 0;
      continue;
    }
    if (/^<[A-Z]/.test(trimmed)) {
      // Self-closing on its own line is over immediately; otherwise stay inside.
      const opens = (trimmed.match(/\{/g) || []).length;
      const closes = (trimmed.match(/\}/g) || []).length;
      jsxDepth = /\/>\s*$/.test(trimmed) ? 0 : 1 + opens - closes;
      continue;
    }

    // New heading encountered — reset block accumulator and skip
    if (/^#{1,6}\s/.test(trimmed)) {
      // If we already have paragraph lines, stop here (we're past first para)
      if (paragraphLines.length > 0) break;
      inHeadingBlock = true;
      continue;
    }

    // Blank line after a heading block — heading block ends, but skip blank
    if (inHeadingBlock && trimmed === "") {
      inHeadingBlock = false;
      continue;
    }

    // Skip JSX/import lines and HTML-ish tags
    if (/^import\s|^export\s|^<[A-Z]|^<\//.test(trimmed)) continue;

    // Skip lines that are only markdown decorators (hr, list bullets, blockquote markers)
    if (/^[-*_]{3,}$|^>\s/.test(trimmed)) continue;

    if (trimmed !== "") {
      paragraphLines.push(trimmed);
    } else if (paragraphLines.length > 0) {
      // Blank line = paragraph break; check if accumulated text is long enough
      const candidate = paragraphLines
        .join(" ")
        .replace(/\*\*(.*?)\*\*/g, "$1")
        .replace(/\*(.*?)\*/g, "$1")
        .replace(/\[(.*?)\]\(.*?\)/g, "$1")
        .replace(/`(.*?)`/g, "$1")
        .trim();
      if (candidate.length > 60) return candidate;
      // Too short — reset and keep looking
      paragraphLines.length = 0;
    }
  }

  // End of file — check whatever is accumulated
  if (paragraphLines.length > 0) {
    const candidate = paragraphLines
      .join(" ")
      .replace(/\*\*(.*?)\*\*/g, "$1")
      .replace(/\*(.*?)\*/g, "$1")
      .replace(/\[(.*?)\]\(.*?\)/g, "$1")
      .replace(/`(.*?)`/g, "$1")
      .trim();
    if (candidate.length > 60) return candidate;
  }

  return "";
}

/** A translation's first, plain Markdown H1 is an editorial headline, not text to infer. */
function translatedBodyHeadline(content: string): string | undefined {
  const [firstLine] = stripImports(content).split("\n", 1);
  const match = firstLine?.match(/^#\s+(.+)$/);
  const headline = match?.[1]?.trim();
  // Keep this intentionally narrow: no JSX, links, interpolation, or Markdown
  // decoration is promoted into the document title.
  if (!headline || headline.length > 180 || /[<>{}\[\]`*_]/.test(headline)) {
    return undefined;
  }
  return headline;
}

/** Default cover images per normalized category (files that actually exist in public/static/blog/) */
const CATEGORY_COVER_DEFAULTS: Record<string, string> = {
  visas: "/static/blog/kitas-guide.jpg",
  business: "/static/blog/oss-guide.jpg",
  taxes: "/static/blog/tax-calendar.jpg",
  property: "/static/blog/golden-visa.jpg",
  living: "/static/blog/north-bali.jpg",
  trends: "/static/blog/nomad-comparison.jpg",
};

function defaultCoverImage(category: ArticleCategory): string {
  return CATEGORY_COVER_DEFAULTS[category] || "/static/blog/golden-visa.jpg";
}

/**
 * An article's cover: a browser image URL, or the category's shipped cover.
 * Reject bare storage keys before next/image. Remote URLs must still satisfy
 * the separate host/protocol allowlist in next.config.ts.
 *
 * What it replaced was `frontmatter.coverImage || frontmatter.image?.src ||
 * `/static/blog/${folder}/${slug}.jpg`` — a guess nobody verified. Measured
 * across the corpus on 2026-08-27, 57 articles in six folders emitted a path
 * with no file behind it, so `/_next/image` answered 400: 30 fell through to
 * the per-slug guess (their images had been generated into a different tree,
 * `static/insights/`, which that line never looked at) and 27 named a cover
 * explicitly that is not in the repo under any path. `/news` showed three of
 * them because it lists one page.
 *
 * The tempting fix — stat the candidates and keep the one that exists — was
 * built, and is wrong HERE, which is worth recording so it is not rebuilt:
 * `next.config.ts` excludes `./public/static/**` from serverless tracing
 * (public/ is 537MB, the function limit is 300MB) while explicitly including
 * `src/content/articles/**`. In the Vercel function the articles are present
 * and the images are NOT, so `existsSync` would answer false for every cover
 * and quietly collapse all ~3,300 articles onto their category default. A
 * runtime existence check cannot be honest in this deployment.
 *
 * So the guess is simply gone. Frontmatter is the authority; when it is silent
 * the article gets its category cover, a file we ship. The paths frontmatter
 * DOES state are held true by a corpus test that runs in CI, where public/ is
 * present — see `resolveCoverImage.test.ts`. That is the right place for the
 * check: a build-time fact, proven once, instead of a per-request stat that
 * production cannot answer.
 */
export function resolveCoverImage(
  explicit: string | null | undefined,
  category: ArticleCategory,
): string {
  if (explicit?.startsWith("/") && !explicit.startsWith("//")) return explicit;

  if (explicit) {
    try {
      const url = new URL(explicit);
      if (
        url.protocol === "http:" ||
        url.protocol === "https:" ||
        explicit.startsWith("data:image/") ||
        url.protocol === "blob:"
      ) {
        return explicit;
      }
    } catch {
      // Storage keys such as "covers/file.jpg" are not browser image URLs.
    }
  }

  return defaultCoverImage(category);
}

/**
 * Derive the homepage-card (16:10) variant path from a news cover image.
 * The poller writes `/static/news/{slug}.jpg` (hero) + `/static/news/{slug}_card.jpg`
 * (card). When an explicit cardImage isn't in frontmatter, derive it only for the
 * news-cover pattern; otherwise return undefined so consumers fall back to coverImage.
 */
function deriveCardImage(coverImage?: string | null): string | undefined {
  if (!coverImage) return undefined;
  const m = coverImage.match(/^(\/static\/news\/.+)\.(jpg|jpeg|png)$/i);
  return m ? `${m[1]}_card.${m[2]}` : undefined;
}

function isArticleFolderName(value: string): value is ArticleFolderName {
  return ARTICLE_FOLDER_SET.has(value);
}

function articleFolderPath(folder: ArticleFolderName): string {
  return path.join(/*turbopackIgnore: true*/ ARTICLES_PATH, folder);
}

// The closed grammar of a corpus file name (every real .mdx slug matches it, one ends in a
// hyphen, so it is not PIN_SLUG). A slug outside it never becomes part of a file path.
const ARTICLE_SLUG_FILE = /^[a-z0-9][a-z0-9-]*$/;

function isArticleFileSlug(slug: string): boolean {
  return typeof slug === "string" && ARTICLE_SLUG_FILE.test(slug);
}

function articleMdxPath(folder: ArticleFolderName, slug: string): string {
  if (!isArticleFileSlug(slug)) {
    throw new Error("articleMdxPath: slug outside the article file grammar");
  }
  return path.join(
    /*turbopackIgnore: true*/ articleFolderPath(folder),
    `${slug}.mdx`,
  );
}

// The translation locales an article file can carry. The one list: a locale from a request
// is never joined into a path unless it is in it.
const ARTICLE_TRANSLATION_LOCALES = ["id", "it", "ru", "fr"] as const;
type ArticleTranslationLocale = (typeof ARTICLE_TRANSLATION_LOCALES)[number];

function isArticleTranslationLocale(
  value: string,
): value is ArticleTranslationLocale {
  return (ARTICLE_TRANSLATION_LOCALES as readonly string[]).includes(value);
}

function articleLocaleMdxPath(
  folder: ArticleFolderName,
  slug: string,
  locale: string,
): string {
  if (!isArticleTranslationLocale(locale)) {
    throw new Error("articleLocaleMdxPath: unknown article locale");
  }
  if (!isArticleFileSlug(slug)) {
    throw new Error(
      "articleLocaleMdxPath: slug outside the article file grammar",
    );
  }
  return path.join(
    /*turbopackIgnore: true*/ articleFolderPath(folder),
    `${slug}.${locale}.mdx`,
  );
}

// ============================================================================
// Backend API Functions
// ============================================================================

interface BackendNewsItem {
  id: string;
  title: string;
  slug: string;
  summary: string | null;
  content: string | null;
  source: string;
  source_url: string | null;
  category: string;
  priority: string;
  status: string;
  image_url: string | null;
  view_count: number;
  published_at: string | null;
  created_at: string;
  ai_summary: string | null;
  ai_tags: string[] | null;
}

function backendToArticleListItem(item: BackendNewsItem): ArticleListItem {
  return {
    id: item.id,
    slug: item.slug,
    title: item.title,
    excerpt: sanitizeArticleSummary(cleanExcerpt(item.summary || item.ai_summary)),
    coverImage: resolveCoverImage(
      item.image_url,
      normalizeCategory(item.category),
    ),
    cardImage: deriveCardImage(item.image_url),
    category: normalizeCategory(item.category),
    author: {
      id: "zantara-ai",
      name: "Zantara AI",
      avatar: "/static/zantara-avatar.png",
      role: "AI Research Assistant",
      isAI: true,
    },
    publishedAt: item.published_at
      ? new Date(item.published_at)
      : new Date(item.created_at),
    readingTime: item.content
      ? Math.ceil(item.content.split(/\s+/).length / 200)
      : 5,
    viewCount: item.view_count || 0,
    featured: item.priority === "high",
    trending: false,
    aiGenerated: true,
  };
}

function backendToArticle(item: BackendNewsItem): Article {
  const sanitizedContent = sanitizeArticleMarkdown(item.content || "");
  return {
    id: item.id,
    slug: item.slug,
    title: item.title,
    excerpt: sanitizeArticleSummary(cleanExcerpt(item.summary || item.ai_summary)),
    content: sanitizedContent,
    coverImage: resolveCoverImage(
      item.image_url,
      normalizeCategory(item.category),
    ),
    cardImage: deriveCardImage(item.image_url),
    coverImageAlt: item.title,
    category: normalizeCategory(item.category),
    tags: normalizeTags(item.ai_tags),
    author: {
      id: "zantara-ai",
      name: "Zantara AI",
      avatar: "/static/zantara-avatar.png",
      role: "AI Research Assistant",
      isAI: true,
    },
    createdAt: new Date(item.created_at),
    updatedAt: new Date(item.created_at),
    publishedAt: item.published_at ? new Date(item.published_at) : undefined,
    status: "published",
    featured: item.priority === "high",
    trending: false,
    readingTime: item.content
      ? Math.ceil(item.content.split(/\s+/).length / 200)
      : 5,
    viewCount: item.view_count || 0,
    shareCount: 0,
    likeCount: 0,
    commentCount: 0,
    aiGenerated: true,
    relatedArticleIds: [],
    locale: "en",
  };
}

async function fetchBackendArticles(options?: {
  category?: string;
  limit?: number;
  page?: number;
  search?: string;
}): Promise<{ items: BackendNewsItem[]; total: number } | null> {
  try {
    const params = new URLSearchParams();
    if (options?.category) params.set("category", options.category);
    if (options?.limit) params.set("limit", String(options.limit));
    if (options?.page) params.set("page", String(options.page));
    if (options?.search) params.set("search", options.search);
    params.set("status", "approved");

    const url = `${BACKEND_URL}/api/news?${params.toString()}`;
    const res = await fetch(url, {
      next: { revalidate: 60 },
      signal: AbortSignal.timeout(5000),
    });

    if (!res.ok) return null;

    const data = await res.json();
    if (!data.success) return null;

    return { items: data.data || [], total: data.total || 0 };
  } catch {
    // Backend unavailable — silent fallback to MDX
    return null;
  }
}

// Which slugs may go to GET /api/news/{slug}: every one in the safe alphabet. The producers
// (generate_news_slug incl. a leading "-" and unbounded length, staging ids, composer, and
// caller-supplied scraper slugs) are tabulated in the 2026-11-09 slug spec. The security
// property is the alphabet alone: no slash, backslash, dot, %, ?, #, whitespace, control or non-ASCII character, so
// no accepted slug changes meaning on either hop. No position rule, no length cap. Declared
// loss: a scraper slug outside the alphabet gets a 404 here (0 such rows on prod).
const BACKEND_NEWS_SLUG = /^[A-Za-z0-9_-]+$/;

async function fetchBackendArticleBySlug(
  slug: string,
): Promise<BackendNewsItem | null> {
  // Only a slug the backend can have generated goes out. The backend proxy decodes the path
  // again on its second hop, so an encoded "/", "?", "#" or ".." would change meaning there.
  if (typeof slug !== "string" || !BACKEND_NEWS_SLUG.test(slug)) return null;
  try {
    const url = `${BACKEND_URL}/api/news/${encodeURIComponent(slug)}`;
    const res = await fetch(url, {
      next: { revalidate: 60 },
      signal: AbortSignal.timeout(5000),
    });

    if (!res.ok) return null;

    const data = await res.json();
    if (!data.success) return null;

    return data.data || null;
  } catch {
    return null;
  }
}

// ============================================================================
// Local MDX Functions (fallback)
// ============================================================================

/**
 * Reverse mapping: normalized category to possible folder names
 */
const CATEGORY_FOLDERS: Record<ArticleCategory, string[]> = {
  visas: ["immigration"],
  business: ["business", "business_regulations", "news"],
  taxes: ["tax-legal", "tax"],
  property: ["property"],
  living: ["lifestyle", "digital-nomad", "bali_news"],
  trends: ["emerging_trends", "tech", "social_media"],
};

/** Enumerate each content folder once, including its translation files. */
function articleFilesByFolder(): Map<ArticleFolderName, Set<string>> {
  const folders = new Map<ArticleFolderName, Set<string>>();
  for (const folder of ARTICLE_FOLDER_NAMES) {
    const dir = articleFolderPath(folder);
    if (fs.existsSync(dir) && fs.statSync(dir).isDirectory()) {
      folders.set(folder, new Set(fs.readdirSync(dir)));
    }
  }
  return folders;
}

async function getAllMdxSlugs(
  filesByFolder = articleFilesByFolder(),
): Promise<
  { folderCategory: string; category: ArticleCategory; slug: string }[]
> {
  const slugs: {
    folderCategory: string;
    category: ArticleCategory;
    slug: string;
  }[] = [];

  for (const [folderCategory, files] of filesByFolder) {
    for (const file of files) {
      if (!file.endsWith(".mdx") || !isArticleFileSlug(file.slice(0, -4)))
        continue;
      slugs.push({
        folderCategory,
        category: normalizeCategory(folderCategory),
        slug: file.replace(".mdx", ""),
      });
    }
  }

  return slugs;
}

/** Parse one MDX file through parseFrontmatter, so a broken file stays broken. */
function readMdxFile(
  filePath: string,
): { data: Record<string, any>; content: string } | null {
  try {
    const parsed = parseFrontmatter(fs.readFileSync(filePath, "utf8"));
    return { data: parsed.data, content: parsed.content };
  } catch {
    return null;
  }
}

/** The MDX file the page for this category and slug resolves to, if any. */
function findMdxFile(category: string, slug: string): string | null {
  // No file can carry such a slug: no MDX, and no path is built from it.
  if (!isArticleFileSlug(slug)) return null;
  const normalizedCategory = normalizeCategory(category);
  const possibleFolders = CATEGORY_FOLDERS[normalizedCategory] || [category];
  for (const folder of possibleFolders) {
    if (!isArticleFolderName(folder)) continue;
    const tryPath = articleMdxPath(folder, slug);
    if (fs.existsSync(tryPath)) return tryPath;
  }
  if (isArticleFolderName(category)) {
    const directPath = articleMdxPath(category, slug);
    if (fs.existsSync(directPath)) return directPath;
  }
  return null;
}

/**
 * When the page finds its MDX file, that file decides: an unpublished or
 * unreadable file hides the article, and no backend row or stand-in replaces it.
 */
export function isArticleHidden(category: string, slug: string): boolean {
  const filePath = findMdxFile(category, slug);
  if (!filePath) return false;
  const parsed = readMdxFile(filePath);
  return !parsed || !isPublishedFrontmatter(parsed.data);
}

/**
 * True when any category folder holds <slug>.mdx. The reviewed file is the
 * artifact: a backend row for such a slug is never listed, whatever its own
 * category says, and the file loop decides (its category, draft, noIndex).
 */
function hasArticleFile(slug: string): boolean {
  if (!isArticleFileSlug(slug)) return false;
  return ARTICLE_FOLDER_NAMES.some((folder) =>
    fs.existsSync(articleMdxPath(folder, slug)),
  );
}

const PIN_SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

/**
 * The editors' Insight pins, read from their MDX files and nothing else: a pin
 * counts only when exactly one article folder holds <slug>.mdx, the page for
 * that folder's category resolves that same file, and the page's own reader
 * returns it published and indexed. Backend rows and listings are not read, so
 * a pin links to the page of the very file that was checked. A pin the page
 * could not render (a non-text title, a date toISOString rejects) or whose
 * read throws is skipped alone; the other pins stay.
 */
export async function getPinnedMdxArticles(
  slugs: readonly (string | undefined)[],
): Promise<ArticleListItem[]> {
  const pins: ArticleListItem[] = [];
  for (const slug of slugs) {
    if (!slug || !PIN_SLUG.test(slug)) continue;
    let article: Article | null;
    let category: ArticleCategory;
    try {
      const folders = ARTICLE_FOLDER_NAMES.filter((folder) =>
        fs.existsSync(articleMdxPath(folder, slug)),
      );
      if (folders.length !== 1) continue;
      category = normalizeCategory(folders[0]);
      if (findMdxFile(category, slug) !== articleMdxPath(folders[0], slug))
        continue;
      article = await getMdxArticleBySlug(category, slug);
    } catch {
      continue;
    }
    if (!article || article.noIndex || !isRenderablePin(article)) continue;
    pins.push({
      id: article.id,
      slug,
      title: article.title,
      excerpt: article.excerpt,
      coverImage: article.coverImage,
      category,
      author: article.author,
      publishedAt: article.publishedAt ?? new Date(NaN),
      readingTime: article.readingTime,
      viewCount: article.viewCount,
      featured: article.featured,
      trending: article.trending,
      aiGenerated: article.aiGenerated,
    });
  }
  return pins;
}

const isValidDate = (date: unknown): boolean =>
  date instanceof Date && !Number.isNaN(date.getTime());

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null;

const isAbsentOrRecords = (value: unknown): boolean =>
  value === undefined ||
  value === null ||
  (Array.isArray(value) && value.every(isRecord));

/**
 * What the article page dereferences without a guard (page.tsx, metadata.ts,
 * EnhancedJsonLd.tsx, ArticleClient.tsx): a text title, the dates it formats,
 * an author object with a name, and faq / entityMentions as lists of objects.
 */
function isRenderablePin(article: Article): boolean {
  const fields = article as unknown as Record<string, unknown>;
  const ai = fields.aiOptimization;
  return (
    typeof article.title === "string" &&
    article.title.trim() !== "" &&
    isValidDate(article.createdAt) &&
    isValidDate(article.updatedAt) &&
    (article.publishedAt === undefined || isValidDate(article.publishedAt)) &&
    isRecord(fields.author) &&
    typeof fields.author.name === "string" &&
    isAbsentOrRecords(fields.faq) &&
    (!isRecord(ai) || isAbsentOrRecords(ai.entityMentions))
  );
}

/** Whole minutes. Editors also write "18 min read"; anything else is counted. */
function readingMinutes(value: unknown, content: string): number {
  return (
    Number.parseInt(String(value), 10) ||
    Math.ceil(content.split(/\s+/).length / 200)
  );
}

async function getMdxArticleBySlug(
  category: string,
  slug: string,
): Promise<Article | null> {
  const filePath = findMdxFile(category, slug);
  if (!filePath) return null;

  // Unreadable (bad YAML) and unpublished files do not exist for readers.
  const parsed = readMdxFile(filePath);
  if (!parsed || !isPublishedFrontmatter(parsed.data)) return null;
  const frontmatter = parsed.data;
  const content = sanitizeArticleMarkdown(parsed.content);
  const author = sanitizeArticleAuthor(frontmatter.author);

  return {
    id: frontmatter.id || slug,
    slug,
    title: frontmatter.title || "Untitled",
    subtitle: frontmatter.subtitle,
    excerpt: sanitizeArticleSummary(
      frontmatter.excerpt
        ? cleanExcerpt(frontmatter.excerpt)
        : extractBodyExcerpt(content),
    ),
    content,
    coverImage: resolveCoverImage(
      frontmatter.coverImage || frontmatter.image?.src,
      normalizeCategory(category),
    ),
    cardImage:
      frontmatter.cardImage ||
      deriveCardImage(frontmatter.coverImage || frontmatter.image?.src),
    coverImageAlt:
      frontmatter.coverImageAlt || frontmatter.image?.alt || frontmatter.title,
    category: normalizeCategory(category),
    tags: normalizeTags(frontmatter.tags),
    author,
    createdAt: new Date(frontmatter.publishedAt || Date.now()),
    updatedAt: new Date(
      frontmatter.updatedAt || frontmatter.publishedAt || Date.now(),
    ),
    publishedAt: frontmatter.publishedAt
      ? new Date(frontmatter.publishedAt)
      : undefined,
    status: frontmatter.status || "published",
    featured: frontmatter.featured || false,
    trending: frontmatter.trending || false,
    seoTitle: frontmatter.seoTitle,
    seoDescription: frontmatter.seoDescription
      ? sanitizeArticleSummary(frontmatter.seoDescription)
      : frontmatter.seoDescription,
    readingTime: readingMinutes(frontmatter.readingTime, content),
    viewCount: frontmatter.viewCount || 0,
    shareCount: frontmatter.shareCount || 0,
    likeCount: frontmatter.likeCount || 0,
    commentCount: frontmatter.commentCount || 0,
    aiGenerated: frontmatter.aiGenerated || false,
    aiConfidenceScore: frontmatter.aiConfidenceScore,
    aiOptimization: frontmatter.aiOptimization
      ? {
          ...frontmatter.aiOptimization,
          answerSnippet: frontmatter.aiOptimization.answerSnippet
            ? sanitizeArticleSummary(frontmatter.aiOptimization.answerSnippet)
            : frontmatter.aiOptimization.answerSnippet,
        }
      : undefined,
    faq: frontmatter.faq || undefined,
    contentStructure: frontmatter.contentStructure || undefined,
    relatedArticleIds: frontmatter.relatedArticles || [],
    locale: frontmatter.locale || "en",
    noIndex: frontmatter.noIndex || false,
  };
}

// ============================================================================
// Public API (Hybrid: Backend + MDX)
// ============================================================================

/**
 * Get all article slugs grouped by category (MDX only, for sitemap/feed)
 */
export async function getAllArticleSlugs(): Promise<
  { folderCategory: string; category: ArticleCategory; slug: string }[]
> {
  return getAllMdxSlugs();
}

/**
 * Get a single article by category and slug
 * Tries backend first, then MDX fallback
 */
export async function getArticleBySlug(
  category: string,
  slug: string,
): Promise<Article | null> {
  // Local MDX first: it's the reviewed, composed artifact (TL;DR <InfoCard>,
  // SEO frontmatter, aiOptimization, translations). The `news_items` row for
  // the same slug carries the raw staging body used for listings/API, not
  // what should render on the article page.
  const mdxArticle = await getMdxArticleBySlug(category, slug);
  if (mdxArticle) {
    return mdxArticle;
  }
  // A slug with a reviewed file in any category folder is never served from its
  // backend row: not under another category, and not when the file is hidden.
  if (hasArticleFile(slug)) return null;

  // Fallback to backend API (news_items) when no local MDX exists, and only
  // under the row's own category: the page of another category is not this one.
  const backendItem = await fetchBackendArticleBySlug(slug);
  if (
    backendItem &&
    normalizeCategory(backendItem.category) === normalizeCategory(category)
  ) {
    return backendToArticle(backendItem);
  }

  return null;
}

/**
 * Get an article in a specific locale.
 * Looks for {slug}.{locale}.mdx, falls back to {slug}.mdx (English).
 */
export async function getArticleByLocale(
  category: string,
  slug: string,
  locale: string,
): Promise<Article | null> {
  if (!locale || locale === "en") {
    return getArticleBySlug(category, slug);
  }
  // A locale outside the allowlist is an unknown language: the English article, and no path
  // is ever built from the request value (it used to reach path.join as "<slug>.<locale>.mdx").
  if (!isArticleTranslationLocale(locale) || !isArticleFileSlug(slug)) {
    return getArticleBySlug(category, slug);
  }
  const basePath = findMdxFile(category, slug);
  const base = basePath ? readMdxFile(basePath) : null;
  if (basePath && (!base || !isPublishedFrontmatter(base.data))) return null;

  // An English file owns its sibling's folder. Legacy translation-only links
  // can still be read directly, but never create an English alternate.
  const folders = basePath
    ? [path.basename(path.dirname(basePath))]
    : CATEGORY_FOLDERS[normalizeCategory(category)] || [category];
  let translation;
  for (const folder of folders) {
    if (!isArticleFolderName(folder)) continue;
    const file = articleLocaleMdxPath(folder, slug, locale);
    if (!fs.existsSync(file)) continue;
    const parsed = readMdxFile(file);
    if (parsed && isPublishedLocaleFrontmatter(parsed.data, locale)) {
      translation = { ...parsed, folder };
      break;
    }
  }
  if (!translation) return getArticleBySlug(category, slug);
  const { data: frontmatter, content: rawContent, folder } = translation;
  const content = sanitizeArticleMarkdown(rawContent);
  const canonicalCategory = normalizeCategory(folder);
  const baseHeadlines = new Set(
    [
      base?.data.title,
      base?.data.seoTitle,
      base && translatedBodyHeadline(base.content),
    ]
      .filter((value): value is string => typeof value === "string")
      .map((value) => value.trim()),
  );
  function localized(value: unknown): string | undefined {
    if (typeof value !== "string") return undefined;
    const headline = value.trim();
    return headline && !baseHeadlines.has(headline) ? headline : undefined;
  }
  const localizedSeoTitle = localized(frontmatter.seoTitle);
  const localizedTitle =
    localized(frontmatter.title) ??
    localizedSeoTitle ??
    localized(translatedBodyHeadline(content));
  const title = localizedTitle ?? base?.data.title ?? "Untitled";
  const seoTitle = localizedSeoTitle ?? localizedTitle ?? base?.data.seoTitle;

  const author = sanitizeArticleAuthor(frontmatter.author);

  return {
    id: frontmatter.id || slug,
    slug,
    title,
    ...(!localizedTitle && base && { titleLocale: base.data.locale || "en" }),
    subtitle: frontmatter.subtitle,
    excerpt: sanitizeArticleSummary(
      frontmatter.excerpt
        ? cleanExcerpt(frontmatter.excerpt)
        : extractBodyExcerpt(content),
    ),
    content,
    coverImage: resolveCoverImage(
      frontmatter.coverImage || frontmatter.image?.src,
      canonicalCategory,
    ),
    cardImage:
      frontmatter.cardImage ||
      deriveCardImage(frontmatter.coverImage || frontmatter.image?.src),
    coverImageAlt:
      frontmatter.coverImageAlt || frontmatter.image?.alt || frontmatter.title,
    category: canonicalCategory,
    tags: normalizeTags(frontmatter.tags),
    author,
    createdAt: new Date(frontmatter.publishedAt || Date.now()),
    updatedAt: new Date(
      frontmatter.updatedAt || frontmatter.publishedAt || Date.now(),
    ),
    publishedAt: frontmatter.publishedAt
      ? new Date(frontmatter.publishedAt)
      : undefined,
    status: frontmatter.status || "published",
    featured: frontmatter.featured || false,
    trending: frontmatter.trending || false,
    seoTitle,
    seoDescription: frontmatter.seoDescription
      ? sanitizeArticleSummary(frontmatter.seoDescription)
      : frontmatter.seoDescription,
    readingTime: readingMinutes(frontmatter.readingTime, content),
    viewCount: frontmatter.viewCount || 0,
    shareCount: frontmatter.shareCount || 0,
    likeCount: frontmatter.likeCount || 0,
    commentCount: frontmatter.commentCount || 0,
    aiGenerated: frontmatter.aiGenerated || false,
    aiConfidenceScore: frontmatter.aiConfidenceScore,
    aiOptimization: frontmatter.aiOptimization
      ? {
          ...frontmatter.aiOptimization,
          answerSnippet: frontmatter.aiOptimization.answerSnippet
            ? sanitizeArticleSummary(frontmatter.aiOptimization.answerSnippet)
            : frontmatter.aiOptimization.answerSnippet,
        }
      : undefined,
    faq: frontmatter.faq || undefined,
    contentStructure: frontmatter.contentStructure || undefined,
    relatedArticleIds: frontmatter.relatedArticles || [],
    locale:
      (frontmatter.locale as "en" | "id" | "it" | "ru" | "fr") ||
      (locale as "en" | "id" | "it" | "ru" | "fr"),
    noIndex: Boolean(frontmatter.noIndex) || Boolean(base?.data.noIndex),
  };
}

/**
 * Check which locales are available for a given article slug.
 * Returns an array of available locale codes.
 */
export function getAvailableLocales(category: string, slug: string): string[] {
  const locales = ["en"]; // English always available
  if (!isArticleFileSlug(slug)) return locales;
  const normalizedCategory = normalizeCategory(category);
  const possibleFolders = CATEGORY_FOLDERS[normalizedCategory] || [category];

  for (const locale of ARTICLE_TRANSLATION_LOCALES) {
    for (const folder of possibleFolders) {
      if (!isArticleFolderName(folder)) continue;
      const localePath = articleLocaleMdxPath(folder, slug, locale);
      if (!fs.existsSync(localePath)) continue;
      const parsed = readMdxFile(localePath);
      if (parsed && isPublishedFrontmatter(parsed.data)) {
        locales.push(locale);
        break;
      }
    }
  }

  return locales;
}

type IndexableLocalArticle = {
  folder: ArticleFolderName;
  category: ArticleCategory;
};

function isPublishedLocaleFrontmatter(
  data: Record<string, any>,
  locale: ArticleTranslationLocale,
): boolean {
  return (
    isPublishedFrontmatter(data) && (!data.locale || data.locale === locale)
  );
}

/**
 * Resolve the reviewed English file that owns this public route. This is kept
 * deliberately local and route-scoped: SSR language metadata must never need
 * to enumerate the corpus to answer for one article.
 */
function getIndexableLocalArticle(
  category: string,
  slug: string,
): IndexableLocalArticle | null {
  const filePath = findMdxFile(category, slug);
  if (!filePath) return null;

  const parsed = readMdxFile(filePath);
  if (!parsed || !isPublishedFrontmatter(parsed.data) || parsed.data.noIndex) {
    return null;
  }
  if (parsed.data.locale && parsed.data.locale !== "en") return null;
  const folder = path.basename(path.dirname(filePath));
  if (!isArticleFolderName(folder)) return null;
  const canonicalCategory = normalizeCategory(folder);
  if (normalizeCategory(category) !== canonicalCategory) return null;
  return { folder, category: canonicalCategory };
}

function indexableLocalesForLocalArticle(
  slug: string,
  base: IndexableLocalArticle,
  files?: ReadonlySet<string>,
): string[] {
  const locales = ["en"];
  for (const locale of ARTICLE_TRANSLATION_LOCALES) {
    const file = articleLocaleMdxPath(base.folder, slug, locale);
    if (files ? !files.has(`${slug}.${locale}.mdx`) : !fs.existsSync(file))
      continue;
    const parsed = readMdxFile(file);
    if (
      !parsed ||
      !isPublishedLocaleFrontmatter(parsed.data, locale) ||
      parsed.data.noIndex
    ) {
      continue;
    }
    locales.push(locale);
  }
  return locales;
}

/**
 * Public, indexable local variants for one canonical article route. Backend
 * articles intentionally return no variants: their English URL is handled by
 * the caller without making a filesystem inventory scan.
 */
export function getIndexableArticleLocales(
  category: string,
  slug: string,
): string[] {
  if (!isArticleFileSlug(slug)) return [];
  const base = getIndexableLocalArticle(category, slug);
  return base ? indexableLocalesForLocalArticle(slug, base) : [];
}

export type IndexableArticleLocaleInventory = ReadonlyMap<
  string,
  readonly string[]
>;

function articleLocaleInventoryKey(category: string, slug: string): string {
  return `${category}/${slug}`;
}

// A Vercel deployment has an immutable MDX corpus. Key persistent cache
// entries by its commit so a new release cannot inherit the old inventory.
const corpusRevision = process.env.VERCEL_GIT_COMMIT_SHA;
const getIndexableArticleLocaleInventoryCached = unstable_cache(
  async (): Promise<[string, string[]][]> => {
    const inventory = new Map<string, readonly string[]>();
    const seen = new Set<string>();
    const folders = articleFilesByFolder();
    for (const { category, slug } of await getAllMdxSlugs(folders)) {
      const key = articleLocaleInventoryKey(category, slug);
      if (seen.has(key)) continue;
      seen.add(key);
      const base = getIndexableLocalArticle(category, slug);
      if (base) {
        inventory.set(
          articleLocaleInventoryKey(base.category, slug),
          indexableLocalesForLocalArticle(slug, base, folders.get(base.folder)),
        );
      }
    }
    return Array.from(inventory, ([key, locales]) => [key, [...locales]]);
  },
  ["indexable-article-locale-inventory-v1", corpusRevision || "local"],
  { revalidate: corpusRevision ? false : 60 },
);

/** One cached full-corpus snapshot for bulk consumers such as the sitemap. */
export async function getIndexableArticleLocaleInventory(): Promise<IndexableArticleLocaleInventory> {
  return new Map(await getIndexableArticleLocaleInventoryCached());
}

/**
 * Get all articles with optional filtering
 * Merges backend API articles + local MDX articles, deduped by slug
 * Cached with ISR - revalidates every 60 seconds
 */
export type ArticleListItemWithUpdated = ArticleListItem & {
  updatedAt?: Date;
};

const listAllArticles = unstable_cache(
  async (options?: {
    category?: string;
    featured?: boolean;
  }): Promise<{ articles: ArticleListItemWithUpdated[]; total: number }> => {
    const allArticles: ArticleListItemWithUpdated[] = [];
    const seenSlugs = new Set<string>();

    // 1. Fetch from backend API (priority). The public category is translated
    // to the backend's stored names first (visas → immigration, taxes → tax +
    // legal, …): one request per name, merged.
    const backendCategories = options?.category
      ? backendCategoriesFor(options.category)
      : [undefined];
    const backendResults = await Promise.all(
      backendCategories.map((category) =>
        fetchBackendArticles({
          category,
          limit: 100, // fetch more, we'll merge with MDX
        }),
      ),
    );
    const backendItems = backendResults.flatMap((r) => r?.items ?? []);
    const backendResult = backendResults.some(Boolean)
      ? { items: backendItems }
      : null;

    if (backendResult) {
      for (const item of backendResult.items) {
        const listItem = backendToArticleListItem(item);
        if (hasArticleFile(item.slug)) continue;
        if (
          options?.featured !== undefined &&
          listItem.featured !== options.featured
        ) {
          continue;
        }
        allArticles.push(listItem);
        seenSlugs.add(item.slug);
      }
    }

    // 2. Add MDX articles not already in backend (dedup by slug)
    const allSlugs = await getAllMdxSlugs();
    let filteredSlugs = options?.category
      ? allSlugs.filter((s) => s.category === options.category)
      : allSlugs;

    for (const { folderCategory, slug } of filteredSlugs) {
      if (seenSlugs.has(slug)) continue;

      // One file that cannot be built is skipped alone; the listing, the feed
      // and the sitemap keep the others. Its content is never logged.
      let article: Article | null;
      try {
        article = await getMdxArticleBySlug(folderCategory, slug);
      } catch (error) {
        console.error(
          `[articles] skipped unbuildable article file ${folderCategory}/${slug}.mdx: ${
            error instanceof Error ? error.name : typeof error
          }`,
        );
        continue;
      }
      if (!article) continue;

      // noIndex articles leave every listing/feed surface (sitemap/robots
      // already exclude them via getNoIndexSlugs) but stay on disk and remain
      // reachable at their direct URL: the article page resolves single
      // articles through getArticleBySlug/getArticleByLocale, not this fn.
      if (article.noIndex) continue;

      if (
        options?.featured !== undefined &&
        article.featured !== options.featured
      ) {
        continue;
      }

      allArticles.push({
        id: article.id,
        slug: article.slug,
        title: article.title,
        excerpt: article.excerpt,
        coverImage: article.coverImage,
        category: article.category,
        author: article.author,
        publishedAt: article.publishedAt ?? new Date(NaN),
        updatedAt: article.publishedAt ? article.updatedAt : undefined,
        readingTime: article.readingTime,
        viewCount: article.viewCount,
        featured: article.featured,
        trending: article.trending,
        aiGenerated: article.aiGenerated,
      });
      seenSlugs.add(slug);
    }

    // Sort by publishedAt descending (invalid/missing dates sort last)
    allArticles.sort((a, b) => {
      const dateA = new Date(a.publishedAt).getTime();
      const dateB = new Date(b.publishedAt).getTime();
      return (
        (Number.isNaN(dateB) ? 0 : dateB) - (Number.isNaN(dateA) ? 0 : dateA)
      );
    });

    return { articles: allArticles, total: allArticles.length };
  },
  ["articles"],
  {
    tags: ["articles"],
    revalidate: 60,
  },
);

export async function getAllArticles(options?: {
  category?: string;
  featured?: boolean;
  limit?: number;
  offset?: number;
}): Promise<{ articles: ArticleListItemWithUpdated[]; total: number }> {
  // A category filter is a category or one of its aliases (immigration lists
  // as visas). It is resolved before the cached list is asked, so an alias
  // shares its category's entry and its local files, and a name that is no
  // category asks nothing: no cache entry, no backend call, an empty list.
  let category: ArticleCategory | undefined;
  if (options?.category) {
    const canonical = resolveCategoryAlias(options.category);
    if (canonical === null) return { articles: [], total: 0 };
    category = canonical;
  }
  // The cached list is keyed by category/featured only; pagination happens
  // here so distinct limit/offset values never create cache entries.
  const { articles, total } = await listAllArticles({
    category,
    featured: options?.featured,
  });
  let result = articles;
  if (options?.offset) {
    result = result.slice(options.offset);
  }
  if (options?.limit) {
    result = result.slice(0, options.limit);
  }
  return { articles: result, total };
}

/**
 * Get featured articles
 */
export async function getFeaturedArticles(
  limit = 6,
): Promise<ArticleListItem[]> {
  const { articles } = await getAllArticles({ featured: true, limit });
  return articles;
}

/**
 * Get articles by category
 */
export async function getArticlesByCategory(
  category: string,
  limit = 20,
  offset = 0,
): Promise<{ articles: ArticleListItem[]; total: number }> {
  return getAllArticles({ category, limit, offset });
}

/**
 * Get category counts (uses normalized categories)
 */
export async function getCategoryCounts(): Promise<
  Record<ArticleCategory, number>
> {
  const { articles } = await getAllArticles();
  const counts: Record<string, number> = {};

  for (const article of articles) {
    counts[article.category] = (counts[article.category] || 0) + 1;
  }

  return counts as Record<ArticleCategory, number>;
}

/**
 * Get set of slugs marked as noIndex (for sitemap exclusion)
 * Only checks MDX articles since backend articles don't have noIndex
 */
export async function getNoIndexSlugs(): Promise<Set<string>> {
  const noIndexSlugs = new Set<string>();
  const allSlugs = await getAllMdxSlugs();

  for (const { folderCategory, slug } of allSlugs) {
    try {
      if (!isArticleFolderName(folderCategory)) continue;
      const filePath = articleMdxPath(folderCategory, slug);
      if (!fs.existsSync(filePath)) continue;
      const fileContents = fs.readFileSync(filePath, "utf8");
      const { data: frontmatter } = parseFrontmatter(fileContents);
      if (frontmatter.noIndex) {
        noIndexSlugs.add(slug);
      }
    } catch {
      // Skip articles that can't be read
    }
  }

  return noIndexSlugs;
}

/**
 * Search articles by query
 * Tries backend search first, then falls back to in-memory filtering
 */
export async function searchArticles(
  query: string,
  limit = 20,
): Promise<ArticleListItem[]> {
  // Try backend search
  const backendResult = await fetchBackendArticles({
    search: query,
    limit,
  });

  if (backendResult && backendResult.items.length > 0) {
    return backendResult.items
      .map(backendToArticleListItem)
      .filter((article) => !hasArticleFile(article.slug));
  }

  // Fallback to in-memory MDX search
  const { articles } = await getAllArticles({ limit: 200 });
  const lowerQuery = query.toLowerCase();

  const results = articles.filter((article) => {
    return (
      article.title.toLowerCase().includes(lowerQuery) ||
      article.excerpt.toLowerCase().includes(lowerQuery)
    );
  });

  return results.slice(0, limit);
}

// ─── Homepage layout slug-drift guard ───────────────────────────────────────
// The homepage curates hero_main..hero_N + latest_1..N (+ insight_*) slugs in
// content/homepage-layout.json, resolved against getAllArticles() in
// (marketing)/page.tsx with a silent `.filter(Boolean)`. A deleted/renamed
// slug therefore silently drops with NO signal — and Next.js notFound() returns
// HTTP 200, so status-only monitoring also misses it. This guard makes the
// drift LOUD at build/test time. (Antonello flagged 2026-06-11.)

/** Keys in homepage-layout.json that hold a curated article slug. Non-slug
 *  metadata keys (anything starting with `_`, e.g. `_comment`) are ignored. */
function isCuratedSlugKey(key: string): boolean {
  return !key.startsWith("_");
}

export interface HomepageLayoutValidation {
  ok: boolean;
  /** [layoutKey, slug] pairs whose slug does not resolve to a real article. */
  missing: { key: string; slug: string }[];
  checked: number;
}

/**
 * Pure validator: assert every curated slug in `layout` resolves to a real
 * article slug in `knownSlugs`. When supplied, `pinnableSlugs` is used for
 * `insight_` keys. No I/O — feed it a fixture in tests or the real MDX index
 * (via {@link validateHomepageLayoutFromDisk}) in CI.
 */
export function validateHomepageLayout(
  layout: Record<string, unknown>,
  knownSlugs: Iterable<string>,
  pinnableSlugs?: Iterable<string>,
): HomepageLayoutValidation {
  const slugSet = new Set(knownSlugs);
  const pinnableSlugSet = pinnableSlugs ? new Set(pinnableSlugs) : undefined;
  const missing: { key: string; slug: string }[] = [];
  let checked = 0;

  for (const [key, value] of Object.entries(layout)) {
    if (!isCuratedSlugKey(key)) continue;
    if (typeof value !== "string" || value.length === 0) continue;
    checked += 1;
    const allowedSlugs = key.startsWith("insight_")
      ? (pinnableSlugSet ?? slugSet)
      : slugSet;
    if (!allowedSlugs.has(value)) {
      missing.push({ key, slug: value });
    }
  }

  return { ok: missing.length === 0, missing, checked };
}

/**
 * Offline/deterministic CI helper: validate `layout` against the canonical
 * MDX articles the homepage can show on disk (no network, no backend). Throws
 * with a readable message listing every unavailable slug so a build/test fails
 * loudly.
 */
export async function validateHomepageLayoutFromDisk(
  layout: Record<string, unknown>,
): Promise<HomepageLayoutValidation> {
  const curated = Object.entries(layout).filter(
    (entry): entry is [string, string] =>
      isCuratedSlugKey(entry[0]) &&
      typeof entry[1] === "string" &&
      entry[1].length > 0,
  );
  const isInsight = ([key]: [string, string]) => key.startsWith("insight_");
  const feedSlugs = new Set(
    curated.filter((entry) => !isInsight(entry)).map(([, slug]) => slug),
  );
  // The rule of the MDX loop of getAllArticles: some file of the slug reads,
  // is published and is not kept out of search.
  const knownSlugs = new Set<string>();
  for (const { folderCategory, slug } of await getAllMdxSlugs()) {
    if (!feedSlugs.has(slug) || knownSlugs.has(slug)) continue;
    let article: Article | null;
    try {
      article = await getMdxArticleBySlug(folderCategory, slug);
    } catch {
      article = null;
    }
    if (article && !article.noIndex) knownSlugs.add(slug);
  }
  const pins = await getPinnedMdxArticles(
    curated.filter(isInsight).map(([, slug]) => slug),
  );
  const result = validateHomepageLayout(
    layout,
    knownSlugs,
    pins.map((pin) => pin.slug),
  );
  if (!result.ok) {
    const detail = result.missing
      .map((m) => `  - ${m.key}: "${m.slug}"`)
      .join("\n");
    throw new Error(
      `homepage-layout.json references ${result.missing.length} ` +
        `slug(s) the homepage cannot show (no article file, unpublished, kept out of search, or unreadable):\n${detail}\n` +
        `Fix the slug(s) in apps/mouth/src/content/homepage-layout.json.`,
    );
  }
  return result;
}
